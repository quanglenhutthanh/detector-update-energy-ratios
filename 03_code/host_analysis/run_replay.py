"""prequential replay of real drift: Gas (batch 2->10) and CWRU (0->3 HP).

strategies: head_only / tinyol / replay       policies: none / periodic T in {200,500,1000,2000} / adwin / ph / oracle
seeds 0..4. Outputs in results/:
  replay_summary.csv   one row per (dataset, strategy, policy, seed)
  acc_segment.csv      accuracy per batch/load segment
  acc_time_<ds>.csv.gz accuracy per 100-sample bin (accuracy over time)
  models/<ds>_seed<k>.npz  frozen backbone + head + z-score (used to build the ESP32 header)

usage: python3 run_replay.py [--quick]
"""
import argparse
import csv
import gzip
import json
import os
import time
from multiprocessing import Pool

import numpy as np

import cl_models as cl
from data_prep import load_gas, load_cwru, cwru_split, CWRU_CLASSES

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(os.path.join(OUT, "models"), exist_ok=True)
SEEDS = [0, 1, 2, 3, 4]
PERIODS = [200, 500, 1000, 2000]
POLICIES = ["none"] + [f"periodic{T}" for T in PERIODS] + ["adwin", "ph", "oracle"]
BIN = 100


def prep_gas(seed):
    X, y, b = load_gas()
    rng = np.random.default_rng(seed)
    src = np.where(b == 1)[0]
    src = rng.permutation(src)
    n_tr = int(0.8 * len(src))
    tr, va = src[:n_tr], src[n_tr:]
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-12
    Xs = (X - mu) / sd
    order, seg_starts, seg_ids = [], [], []
    for k in range(2, 11):
        idx = np.where(b == k)[0]
        seg_starts.append(len(order))
        order += list(rng.permutation(idx))  # within-batch shuffle (registration §3.1)
        seg_ids += [k] * len(idx)
    order = np.array(order)
    return dict(Xtr=Xs[tr], ytr=y[tr], Xva=Xs[va], yva=y[va], Xst=Xs[order], yst=y[order],
                seg_starts=seg_starts, seg_ids=np.array(seg_ids), drift_starts=seg_starts,
                n_classes=6, mu=mu, sd=sd, stream_index=order)


_CWRU = None


def prep_cwru(seed):
    global _CWRU
    if _CWRU is None:
        _CWRU = load_cwru()
    d = _CWRU
    rng = np.random.default_rng(seed)
    tr = cwru_split(d)
    mu, sd = d["X"][tr].mean(0), d["X"][tr].std(0) + 1e-12
    Xs = (d["X"] - mu) / sd
    order, seg_starts, seg_ids = [], [], []
    for L in range(4):
        idx = np.where((d["load"] == L) & ~tr)[0]
        seg_starts.append(len(order))
        order += list(rng.permutation(idx))
        seg_ids += [L] * len(idx)
    order = np.array(order)
    return dict(Xtr=Xs[tr], ytr=d["y"][tr], Xva=None, yva=None, Xst=Xs[order], yst=d["y"][order],
                seg_starts=seg_starts, seg_ids=np.array(seg_ids), drift_starts=seg_starts[1:],
                n_classes=len(CWRU_CLASSES), mu=mu, sd=sd, stream_index=order)


def job(args):
    ds, seed, quick = args
    t0 = time.time()
    P = prep_gas(seed) if ds == "gas" else prep_cwru(seed)
    bb = cl.Backbone(P["Xtr"], P["ytr"], P["n_classes"], seed, epochs=10 if quick else 100)
    np.savez(os.path.join(OUT, "models", f"{ds}_seed{seed}.npz"), W1=bb.W1, b1=bb.b1, W2=bb.W2, b2=bb.b2,
             Wh=bb.Wh, bh=bb.bh, mu=P["mu"], sd=P["sd"], stream_index=P["stream_index"])
    head0 = cl.Head(bb.Wh, bb.bh)
    Ztr = bb.features(P["Xtr"])
    Zst = bb.features(P["Xst"])
    src_acc = float((head0.predict(Ztr) == P["ytr"]).mean())
    val_acc = float((head0.predict(bb.features(P["Xva"])) == P["yva"]).mean()) if P["Xva"] is not None else np.nan
    rows, segrows, binrows = [], [], []
    n = len(P["yst"])
    for strat in cl.STRATEGIES:
        for pol in POLICIES:
            rng = np.random.default_rng(1000 * seed + hash((strat, pol)) % 997)
            period = int(pol[8:]) if pol.startswith("periodic") else None
            polname = "periodic" if period else pol
            res = cl.run_stream(Zst, P["yst"], P["drift_starts"], head0, strat, polname, rng,
                                buf_init=(Ztr, P["ytr"]) if strat == "replay" else None, period=period)
            c = res["correct"]
            delays, extra = cl.detection_delays(res["alarms"], P["drift_starts"], n)
            rows.append(dict(dataset=ds, strategy=strat, policy=pol, seed=seed, n_stream=n,
                             mean_acc=float(c.mean()), n_updates=len(res["updates"]),
                             n_alarms=len(res["alarms"]), extra_alarms=extra,
                             delays=json.dumps([None if np.isnan(x) else int(x) for x in delays]),
                             update_macs=cl.update_macs(strat, P["n_classes"]),
                             infer_macs=cl.infer_macs(P["Xst"].shape[1], P["n_classes"]),
                             src_train_acc=src_acc, src_val_acc=val_acc,
                             updates=json.dumps(res["updates"])))
            for s in np.unique(P["seg_ids"]):
                m = P["seg_ids"] == s
                segrows.append(dict(dataset=ds, strategy=strat, policy=pol, seed=seed, segment=int(s),
                                    n=int(m.sum()), acc=float(c[m].mean())))
            for k in range(0, n, BIN):
                binrows.append((strat, pol, seed, k // BIN, k, round(float(c[k:k + BIN].mean()), 4)))
    print(f"[{ds} seed {seed}] done in {time.time()-t0:.0f}s  src_acc={src_acc:.3f} val={val_acc:.3f}", flush=True)
    return ds, rows, segrows, binrows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--datasets", default="gas,cwru")
    a = ap.parse_args()
    dss = a.datasets.split(",")
    jobs = [(ds, s, a.quick) for ds in dss for s in (SEEDS[:1] if a.quick else SEEDS)]
    with Pool(min(len(jobs), os.cpu_count() or 2)) as pool:
        res = pool.map(job, jobs)
    rows = [r for _, rr, _, _ in res for r in rr]
    segs = [r for _, _, ss, _ in res for r in ss]
    suffix = "_quick" if a.quick else ""
    with open(os.path.join(OUT, f"replay_summary{suffix}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(), w.writerows(rows)
    with open(os.path.join(OUT, f"acc_segment{suffix}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(segs[0].keys()))
        w.writeheader(), w.writerows(segs)
    for ds in dss:
        with gzip.open(os.path.join(OUT, f"acc_time_{ds}{suffix}.csv.gz"), "wt", newline="") as f:
            w = csv.writer(f)
            w.writerow(["strategy", "policy", "seed", "bin", "t_start", "acc"])
            for d_, _, _, bb in res:
                if d_ == ds:
                    w.writerows(bb)
    print("wrote", len(rows), "runs")


if __name__ == "__main__":
    main()
