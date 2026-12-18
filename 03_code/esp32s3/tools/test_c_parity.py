"""C (odcl_core.h, float32) vs Python (cl_models.py, float64) parity on real gas data, all 5 seeds.

Builds tools/parity_main.c with the host C compiler, feeds batch-2 samples through both
implementations with the SAME xorshift32 permutations, compares features, predictions,
heads after head-only / TinyOL updates and the Page-Hinkley alarm index.
"""
import os
import subprocess
import sys
import tempfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "host_analysis"))
import cl_models as cl  # noqa: E402
from data_prep import load_gas  # noqa: E402

MODELS = os.path.join(HERE, "..", "..", "host_analysis", "results", "models")


def xs32(s):
    s ^= (s << 13) & 0xFFFFFFFF
    s ^= s >> 17
    s ^= (s << 5) & 0xFFFFFFFF
    return s & 0xFFFFFFFF


def perm(n, s):
    p = list(range(n))
    for i in range(n - 1, 0, -1):
        s = xs32(s)
        j = s % (i + 1)
        p[i], p[j] = p[j], p[i]
    return np.array(p), s


def py_head_only(head, Z, y, s):
    n = len(y)
    for _ in range(cl.HEAD_EPOCHS):
        p, s = perm(n, s)
        for k in range(0, n, cl.HEAD_BS):
            i = p[k:k + cl.HEAD_BS]
            head.sgd_step(Z[i], y[i], cl.HEAD_LR)


def py_tinyol(head, Z, y, s):
    p, s = perm(len(y), s)
    for i in p:
        head.sgd_step(Z[i:i + 1], y[i:i + 1], cl.TINYOL_LR)


def main():
    exe = os.path.join(tempfile.mkdtemp(), "parity")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", "-o", exe, os.path.join(HERE, "parity_main.c"),
                    "-lm"], check=True)
    X, y, b = load_gas()
    ok_all = True
    for seed in range(5):
        M = np.load(os.path.join(MODELS, f"gas_seed{seed}.npz"))
        idx = M["stream_index"][:400]          # first 400 stream samples = batch 2 (shuffled)
        assert (b[idx] == 2).all()
        Xb, yb = X[idx], y[idx].astype(np.uint8)
        # python reference (float64)
        Zp = cl.Backbone.__new__(cl.Backbone)
        Zp.W1, Zp.b1, Zp.W2, Zp.b2 = M["W1"], M["b1"], M["W2"], M["b2"]
        Z = Zp.features((Xb - M["mu"]) / M["sd"])
        h0 = cl.Head(M["Wh"], M["bh"])
        pred = h0.predict(Z)
        err = (pred != yb).astype(np.uint8)
        ha, ht = cl.Head(M["Wh"], M["bh"]), cl.Head(M["Wh"], M["bh"])
        py_head_only(ha, Z[:128], yb[:128].astype(int), seed + 1)
        py_tinyol(ht, Z[:128], yb[:128].astype(int), seed + 1)
        ph = cl.PageHinkley()
        alarm = next((i for i, e in enumerate(err) if ph.update(float(e))), -1)
        # C
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "in.bin"), "wb") as f:
            np.array([len(yb), seed + 1], np.int32).tofile(f)
            for a in (M["W1"], M["b1"], M["W2"], M["b2"], M["mu"], M["sd"], M["Wh"], M["bh"], Xb):
                np.asarray(a, np.float32).ravel().tofile(f)
            yb.tofile(f), err.tofile(f)
        subprocess.run([exe, os.path.join(d, "in.bin"), os.path.join(d, "out.bin")], check=True)
        o = np.fromfile(os.path.join(d, "out.bin"), np.uint8)
        n = len(yb)
        off = 0

        def take(cnt, dt):
            nonlocal off
            a = o[off:off + 4 * cnt].view(dt)
            off += 4 * cnt
            return a
        Zc = take(n * 32, np.float32).reshape(n, 32)
        pc = take(n, np.int32)
        haW, hab = take(32 * 6, np.float32).reshape(32, 6), take(6, np.float32)
        htW, htb = take(32 * 6, np.float32).reshape(32, 6), take(6, np.float32)
        ac = take(1, np.int32)[0]
        zrel = np.abs(Zc - Z).max() / (np.abs(Z).max() + 1e-12)
        agree = (pc == pred).mean()
        ha_rel = np.abs(haW - ha.W).max() / np.abs(ha.W).max()
        ht_rel = np.abs(htW - ht.W).max() / np.abs(ht.W).max()
        ok = zrel < 1e-4 and agree >= 0.995 and ha_rel < 1e-3 and ht_rel < 1e-4 and ac == alarm
        ok_all &= ok
        print(f"seed {seed}: features rel.err {zrel:.1e} | pred agree {100*agree:.2f}% | head-only W rel {ha_rel:.1e}"
              f" | TinyOL W rel {ht_rel:.1e} | PH alarm C={ac} py={alarm} -> {'PASS' if ok else 'FAIL'}")
    print("PARITY core (features/heads/first PH alarm)", "PASS" if ok_all else "FAIL")
    ok_det = detector_parity()
    print("PARITY", "PASS" if (ok_all and ok_det) else "FAIL")
    return 0 if (ok_all and ok_det) else 1


def match_alarms(a, b, tol):
    """fraction of alarms at the identical position; worst offset of the nearest counterpart (both directions)"""
    a, b = np.asarray(a), np.asarray(b)
    if len(a) == 0 and len(b) == 0:
        return 1.0, 0
    if len(a) == 0 or len(b) == 0:
        return 0.0, np.inf
    exact = len(np.intersect1d(a, b)) / max(len(a), len(b))
    worst = max(np.abs(b[:, None] - a[None, :]).min(1).max(), np.abs(a[:, None] - b[None, :]).min(1).max())
    return exact, worst


def detector_parity():
    """Detector parity (registration §7): C float32 vs cl_models.py float64 on the replay error stream of the source model
    (policy 'none') of the 5 Gas seeds (+ 5 CWRU seeds, reported), detector reset after each alarm.
    PH: identical alarm positions. ADWIN: PASS iff >= 95 % of alarms at identical positions AND every alarm has a
    counterpart within <= 32 samples (one check period)."""
    from run_replay import prep_gas, prep_cwru
    exe = os.path.join(tempfile.mkdtemp(), "dparity")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", "-DODCL_ADWIN_CAP=16384", "-o", exe,
                    os.path.join(HERE, "detector_parity_main.c"), "-lm"], check=True)
    ok = True
    for ds, prep in (("gas", prep_gas), ("cwru", prep_cwru)):
        for seed in range(5):
            M = np.load(os.path.join(MODELS, f"{ds}_seed{seed}.npz"))
            P = prep(seed)
            bb = cl.Backbone.__new__(cl.Backbone)
            bb.W1, bb.b1, bb.W2, bb.b2 = M["W1"], M["b1"], M["W2"], M["b2"]
            err = (cl.Head(M["Wh"], M["bh"]).predict(bb.features(P["Xst"])) != P["yst"]).astype(np.uint8)
            py = {}
            for nm, det in (("PH", cl.PageHinkley()), ("ADWIN", cl.ADWIN())):
                al = []
                for i, e in enumerate(err):
                    if det.update(float(e)):
                        al.append(i)
                        det.reset()
                py[nm] = al
            fn = os.path.join(tempfile.mkdtemp(), "e.bin")
            with open(fn, "wb") as f:
                np.array([len(err)], np.int32).tofile(f)
                err.tofile(f)
            out = subprocess.run([exe, fn], check=True, capture_output=True, text=True).stdout.split()
            c = {"PH": [int(l.split(",")[1]) for l in out if l.startswith("PH,")],
                 "ADWIN": [int(l.split(",")[1]) for l in out if l.startswith("ADWIN,")]}
            ph_ok = c["PH"] == py["PH"]
            ex, worst = match_alarms(py["ADWIN"], c["ADWIN"], 32)
            ad_ok = ex >= 0.95 and worst <= 32
            if ds == "gas":
                ok &= ph_ok and ad_ok
            print(f"detectors {ds} seed {seed}: n={len(err)} | PH alarms C={len(c['PH'])} py={len(py['PH'])} "
                  f"{'identical' if ph_ok else 'DIFFER'} | ADWIN alarms C={len(c['ADWIN'])} py={len(py['ADWIN'])} "
                  f"exact {100*ex:.1f}% worst {worst} -> {'PASS' if (ph_ok and ad_ok) else 'FAIL'}"
                  f"{'' if ds == 'gas' else ' (reported, not in criterion)'}")
    print("PARITY detectors (Gas, criterion)", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(main())
