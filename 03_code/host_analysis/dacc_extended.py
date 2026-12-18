"""Pilot design — extended host Δacc for the combined η (registration §7). Host only, no hardware.

Design (fixed in registration §7 BEFORE running):
  gas  : target = batch 2 (1244 samples), stride 111, D_IN 128, C 6   (design question 1)
  cwru : target = load 3 HP (1188 windows), stride 106, D_IN 64, C 10 (option C, exploratory)
  seeds 0..19 (0..4 = existing results/models/<ds>_seed{k}.npz; 5..19 trained here with the SAME
  run_replay.prep_<ds> / cl_models.Backbone, registration hyper-parameters, 100 epochs; no seed dropped)
  windows j = 0..9 per seed: positions [stride j, stride j + 128) of the target segment of that seed's
  stream (shuffled within segment per seed -> each window is a seed-specific random subset, NOT a
  temporal slide); hold-out = target \\ W_j; one update per strategy, rng = 1 + 1000 k + 10 j + strat.
  Arithmetic = float32 C core (esp32s3/tools/dacc_ext_main.c), identical to the DUT.
  gas only: window 0 of seeds 0..4 must reproduce rep 0 of pilot_dryrun_expected_acc.csv.

usage: python3 dacc_extended.py [--dataset gas|cwru]  -> results/dacc_extended[_cwru].csv (+ .sha256)
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cl_models as cl  # noqa: E402
from data_prep import load_gas, load_cwru, cwru_split  # noqa: E402
from run_replay import prep_gas, prep_cwru  # noqa: E402

RES = os.path.join(HERE, "results")
MODELS = os.path.join(RES, "models")
TOOLS = os.path.join(HERE, "..", "esp32s3", "tools")
SEEDS = list(range(20))
N_WIN, W = 10, 128
CFG = {"gas": dict(stride=111, d_in=128, C=6, out="dacc_extended.csv"),
       "cwru": dict(stride=106, d_in=64, C=10, out="dacc_extended_cwru.csv")}


def prep(ds, seed):
    return prep_gas(seed) if ds == "gas" else prep_cwru(seed)


def model(ds, seed):
    p = os.path.join(MODELS, f"{ds}_seed{seed}.npz")
    if os.path.exists(p):
        return dict(np.load(p))
    P = prep(ds, seed)
    bb = cl.Backbone(P["Xtr"], P["ytr"], P["n_classes"], seed, epochs=100)
    M = dict(W1=bb.W1, b1=bb.b1, W2=bb.W2, b2=bb.b2, Wh=bb.Wh, bh=bb.bh, mu=P["mu"], sd=P["sd"],
             stream_index=P["stream_index"])
    np.savez(p, **M)
    return M


def src_acc(ds, seed, M):
    P = prep(ds, seed)
    Z = cl.Backbone.__new__(cl.Backbone)
    Z.W1, Z.b1, Z.W2, Z.b2 = M["W1"], M["b1"], M["W2"], M["b2"]
    h = cl.Head(M["Wh"], M["bh"])
    tr = float((h.predict(Z.features(P["Xtr"])) == P["ytr"]).mean())
    va = float((h.predict(Z.features(P["Xva"])) == P["yva"]).mean()) if P["Xva"] is not None else float("nan")
    return tr, va


def target(ds):
    """raw features X, labels y, global indices of the target segment (file order)"""
    if ds == "gas":
        X, y, b = load_gas()
        return X, y, np.where(b == 2)[0]
    d = load_cwru()
    tr = cwru_split(d)
    return d["X"], d["y"], np.where((d["load"] == 3) & ~tr)[0]


def job(args):
    ds, seed, exe = args
    c = CFG[ds]
    X, y, tg = target(ds)
    pos = {g: i for i, g in enumerate(tg)}
    M = model(ds, seed)
    si = M["stream_index"]
    st = si[np.isin(si, tg)]  # target segment, in this seed's stream order
    assert len(st) == len(tg)
    fn = os.path.join(tempfile.mkdtemp(), "in.bin")
    with open(fn, "wb") as f:
        np.array([seed, len(tg), N_WIN], np.int32).tofile(f)
        for nm in ("W1", "b1", "W2", "b2", "mu", "sd", "Wh", "bh"):
            np.asarray(M[nm], np.float32).ravel().tofile(f)
        np.asarray(X[tg], np.float32).tofile(f)
        np.asarray(y[tg], np.uint8).tofile(f)
        for j in range(N_WIN):
            np.array([j], np.int32).tofile(f)
            np.array([pos[g] for g in st[c["stride"] * j: c["stride"] * j + W]], np.uint16).tofile(f)
    out = subprocess.run([exe, fn], check=True, capture_output=True, text=True).stdout
    sa, va = src_acc(ds, seed, M)
    return [line + f",{sa:.6f},{va:.6f}" for line in out.strip().splitlines()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["gas", "cwru"], default="gas")
    ds = ap.parse_args().dataset
    c = CFG[ds]
    exe = os.path.join(tempfile.mkdtemp(), f"dacc_ext_{ds}")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", f"-DODCL_D_IN={c['d_in']}", f"-DODCL_C={c['C']}",
                    "-o", exe, os.path.join(TOOLS, "dacc_ext_main.c"), "-lm"], check=True)
    if ds == "cwru":
        target("cwru")  # warm the .mat parsing once before forking
    with Pool(min(8, os.cpu_count() or 2)) as p:
        rows = p.map(job, [(ds, s, exe) for s in SEEDS])
    out = os.path.join(RES, c["out"])
    with open(out, "w") as f:
        f.write("seed,window,n_hold,acc_pre,acc_post_head_only,acc_post_tinyol,src_train_acc,src_val_acc\n")
        for r in rows:
            f.write("\n".join(r) + "\n")
    h = hashlib.sha256(open(out, "rb").read()).hexdigest()
    with open(out + ".sha256", "w") as f:
        f.write(f"{h}  {c['out']}\n")
        for s in SEEDS:
            mp = os.path.join(MODELS, f"{ds}_seed{s}.npz")
            f.write(f"{hashlib.sha256(open(mp, 'rb').read()).hexdigest()}  models/{ds}_seed{s}.npz\n")
    print("wrote", out, h)


if __name__ == "__main__":
    main()
