"""C (odcl_replay.h, float32) vs Python (cl_models.Head.sgd_step, float64) parity of the REPLAY update on real Gas data,
5 seeds, with the same xorshift32 permutations / buffer draws. Mirrors test_c_parity.py (which is left unchanged).
Window = first 128 samples of the batch-2 stream; buffer = 128 batch-1 samples (fixed draw, test data only —
this is NOT the definition of the pilot's buffer). PASS: head W rel. error < 1e-3 (same bound as head-only)."""
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "host_analysis"))
import cl_models as cl  # noqa: E402
from data_prep import load_gas  # noqa: E402
from test_c_parity import xs32, perm, MODELS  # noqa: E402


def py_replay(head, Z, y, Zb, yb, s):
    n, half, nb = len(y), cl.HEAD_BS // 2, len(yb)
    for _ in range(cl.HEAD_EPOCHS):
        p, s = perm(n, s)
        for k in range(0, n, half):
            i = p[k:k + half]
            j = []
            for _q in range(len(i)):
                s = xs32(s)
                j.append(s % nb)
            head.sgd_step(np.vstack([Z[i], Zb[j]]), np.concatenate([y[i], yb[j]]), cl.HEAD_LR)


def main():
    exe = os.path.join(tempfile.mkdtemp(), "rparity")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", "-o", exe,
                    os.path.join(HERE, "replay_parity_main.c"), "-lm"], check=True)
    X, y, b = load_gas()
    ok_all = True
    for seed in range(5):
        M = np.load(os.path.join(MODELS, f"gas_seed{seed}.npz"))
        idx = M["stream_index"][:128]
        assert (b[idx] == 2).all()
        ib = np.flatnonzero(b == 1)
        ib = ib[np.random.default_rng(1000 + seed).permutation(len(ib))[:128]]
        Xw, yw, Xb, yb = X[idx], y[idx].astype(np.uint8), X[ib], y[ib].astype(np.uint8)
        bbk = cl.Backbone.__new__(cl.Backbone)
        bbk.W1, bbk.b1, bbk.W2, bbk.b2 = M["W1"], M["b1"], M["W2"], M["b2"]
        Zw, Zb = bbk.features((Xw - M["mu"]) / M["sd"]), bbk.features((Xb - M["mu"]) / M["sd"])
        h_ref, h_ho = cl.Head(M["Wh"], M["bh"]), cl.Head(M["Wh"], M["bh"])
        py_replay(h_ref, Zw, yw.astype(int), Zb, yb.astype(int), seed + 1)
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "in.bin"), "wb") as f:
            np.array([len(yw), seed + 1, len(yb)], np.int32).tofile(f)
            for a in (M["W1"], M["b1"], M["W2"], M["b2"], M["mu"], M["sd"], M["Wh"], M["bh"], Xw):
                np.asarray(a, np.float32).ravel().tofile(f)
            yw.tofile(f)
            np.asarray(Xb, np.float32).ravel().tofile(f)
            yb.tofile(f)
        subprocess.run([exe, os.path.join(d, "in.bin"), os.path.join(d, "out.bin")], check=True)
        o = np.fromfile(os.path.join(d, "out.bin"), np.float32)
        Wc, bc = o[:32 * 6].reshape(32, 6), o[32 * 6:32 * 6 + 6]
        w_rel = np.abs(Wc - h_ref.W).max() / np.abs(h_ref.W).max()
        b_rel = np.abs(bc - h_ref.b).max() / (np.abs(h_ref.b).max() + 1e-12)
        moved = np.abs(h_ref.W - M["Wh"]).max() / np.abs(M["Wh"]).max()  # the update is not a no-op
        ok = w_rel < 1e-3 and moved > 1e-3
        ok_all &= ok
        print(f"seed {seed}: replay W rel {w_rel:.1e} | b rel {b_rel:.1e} | update moved W by {moved:.2f} (rel) "
              f"-> {'PASS' if ok else 'FAIL'}")
    print("PARITY replay", "PASS" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
