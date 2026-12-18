"""source-retention (EXPLORATORY, registration §7) on top of dacc_extended_replay.py (left untouched;
its target-domain columns must be reproduced exactly). Source eval set: gas = held-out 20 % of batch 1 of the
seed (src[n_tr:]); cwru = load-0 windows outside the training split.
--- original docstring ---
extended Δacc WITH the replay strategy (registration §7). Sibling of dacc_extended.py
(which, with its CSVs, is left untouched): same 20 seeds x 10 windows, same hold-out, same C core.

Replay buffer for (seed k, window j): reservoir (K = 128, algorithm of cl_models.replay) over the source-training
samples of seed k (order of run_replay.prep_<ds>) followed by the 128 samples of W_j in stream order;
rng = numpy.random.default_rng(7000 + 1000 k + j). Only INDICES are drawn here; features are computed by the C
core from raw X, so host and DUT share the same float32 buffer.
The head_only / tinyol columns must reproduce results/dacc_extended[_cwru].csv exactly (asserted).

usage: python3 dacc_extended_replay.py [--dataset gas|cwru] -> results/dacc_extended_replay[_cwru].csv (+ .sha256, _buffers.npz)
"""
import argparse
import hashlib
import os
import subprocess
import tempfile
from multiprocessing import Pool

import numpy as np

import dacc_extended as dx
from data_prep import load_gas, load_cwru, cwru_split

K = 128
REF = {"gas": "dacc_extended_replay.csv", "cwru": "dacc_extended_replay_cwru.csv"}
OUT = {"gas": "dacc_src_retention.csv", "cwru": "dacc_src_retention_cwru.csv"}


def source_train_index(ds, seed):
    """global indices of the source-training samples, in the order of run_replay.prep_<ds>"""
    if ds == "gas":
        _, _, b = load_gas()
        src = np.random.default_rng(seed).permutation(np.where(b == 1)[0])
        return src[:int(0.8 * len(src))]
    return np.where(cwru_split(load_cwru()))[0]


def source_eval_index(ds, seed):
    if ds == "gas":
        _, _, b = load_gas()
        src = np.random.default_rng(seed).permutation(np.where(b == 1)[0])
        return src[int(0.8 * len(src)):]
    d = load_cwru()
    return np.where((d["load"] == 0) & ~cwru_split(d))[0]


def reservoir(src_idx, win_idx, seed, j):
    """global indices held by the reservoir after source-train then W_j"""
    rng = np.random.default_rng(7000 + 1000 * seed + j)
    buf = np.array(src_idx)
    seen = len(buf)
    if seen > K:
        buf = buf[rng.choice(seen, K, replace=False)]
    assert len(buf) == K
    for g in win_idx:
        seen += 1
        r = rng.integers(0, seen)
        if r < K:
            buf[r] = g
    return buf


def job(args):
    ds, seed, exe = args
    c = dx.CFG[ds]
    X, y, tg = dx.target(ds)
    pos = {g: i for i, g in enumerate(tg)}
    M = dx.model(ds, seed)
    si = M["stream_index"]
    st = si[np.isin(si, tg)]
    src = source_train_index(ds, seed)
    bufs = []
    fn = os.path.join(tempfile.mkdtemp(), "in.bin")
    with open(fn, "wb") as f:
        np.array([seed, len(tg), dx.N_WIN], np.int32).tofile(f)
        for nm in ("W1", "b1", "W2", "b2", "mu", "sd", "Wh", "bh"):
            np.asarray(M[nm], np.float32).ravel().tofile(f)
        np.asarray(X[tg], np.float32).tofile(f)
        np.asarray(y[tg], np.uint8).tofile(f)
        ev = source_eval_index(ds, seed)
        assert len(np.intersect1d(ev, src)) == 0 and len(np.intersect1d(ev, tg)) == 0
        np.array([len(ev)], np.int32).tofile(f)
        np.asarray(X[ev], np.float32).tofile(f)
        np.asarray(y[ev], np.uint8).tofile(f)
        for j in range(dx.N_WIN):
            win = st[c["stride"] * j: c["stride"] * j + dx.W]
            buf = reservoir(src, win, seed, j)
            bufs.append(buf)
            np.array([j], np.int32).tofile(f)
            np.array([pos[g] for g in win], np.uint16).tofile(f)
            np.asarray(X[buf], np.float32).tofile(f)
            np.asarray(y[buf], np.uint8).tofile(f)
    out = subprocess.run([exe, fn], check=True, capture_output=True, text=True).stdout
    n_new = [int(np.isin(b, tg).sum()) for b in bufs]
    return [ln + f",{n}" for ln, n in zip(out.strip().splitlines(), n_new)], np.array(bufs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["gas", "cwru"], default="gas")
    ds = ap.parse_args().dataset
    c = dx.CFG[ds]
    exe = os.path.join(tempfile.mkdtemp(), f"dacc_ext_src_{ds}")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", f"-DODCL_D_IN={c['d_in']}", f"-DODCL_C={c['C']}",
                    "-o", exe, os.path.join(dx.TOOLS, "dacc_ext_src_main.c"), "-lm"], check=True)
    if ds == "cwru":
        dx.target("cwru")
    with Pool(min(8, os.cpu_count() or 2)) as p:
        res = p.map(job, [(ds, s, exe) for s in dx.SEEDS])
    rows = [r for rr, _ in res for r in rr]
    # the two existing strategies must reproduce the locked CSV exactly
    old = open(os.path.join(dx.RES, REF[ds])).read().strip().splitlines()[1:]
    for o, r in zip(old, rows):
        assert o.split(",")[:7] == r.split(",")[:7] and o.split(",")[7] == r.split(",")[-1], (o, r)
    assert len(old) == len(rows)
    out = os.path.join(dx.RES, OUT[ds])
    with open(out, "w") as f:
        f.write("seed,window,n_hold,acc_pre,acc_post_head_only,acc_post_tinyol,acc_post_replay,n_src_eval,acc_src_pre,acc_src_post_head_only,acc_src_post_tinyol,acc_src_post_replay,buf_n_target\n")
        f.write("\n".join(rows) + "\n")
    h = hashlib.sha256(open(out, "rb").read()).hexdigest()
    with open(out + ".sha256", "w") as f:
        f.write(f"{h}  {OUT[ds]}\n")
    print("wrote", out, h, "| target columns reproduce", REF[ds], ": OK")


if __name__ == "__main__":
    main()
