"""merge_logs.py must recover the ground truth of SYNTHETIC logs (NOT measurements).

For each dataset: host dry-run (dryrun_expected.py output) -> make_synthetic_log.py (3 sessions: SLEEP, IDLE every
K runs, warm-up, DETECT_ADWIN + ADWIN_N, baseline drift, dropped/duplicated samples, half-conversion timestamp
offset, V_bus windows, wiring drop) -> merge_logs.py -> compare E_unit_net_mJ with the truth per block type.
Reports mean and worst relative error per block type. (Both datasets use the same synthetic block durations and
powers, so their numbers coincide; the event sequences come from the respective dry-runs.)
usage: python3 test_merge_synthetic.py [--workdir DIR]
"""
import argparse
import os
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "host_analysis", "results")
sys.path.insert(0, HERE)
import merge_logs as ml  # noqa: E402


def compare(X, truth):
    key = ["session", "strategy", "seed", "rep", "phase", "warmup", "extra"]
    t = truth.copy()
    X = X.copy()
    X["extra"] = X.extra.round(3)
    t["extra"] = t.extra.round(3)
    # adwin 'extra' (mean window length) is only on the device side; match adwin on order instead
    X["k"] = X.groupby(["session", "strategy", "seed", "rep", "phase", "warmup"]).cumcount()
    t["k"] = t.groupby(["session", "strategy", "seed", "rep", "phase", "warmup"]).cumcount()
    m = X.merge(t, on=["session", "strategy", "seed", "rep", "phase", "warmup", "k"], suffixes=("", "_t"))
    assert len(m) == len(t), (len(m), len(t))
    m["rel_err"] = m.E_unit_net_mJ / m.E_unit_net_mJ_true - 1
    m["block"] = np.where(m.phase == "update", "update_" + m.strategy, m.phase)
    return m.groupby("block").rel_err.agg(mean="mean", worst=lambda x: x.abs().max(), n="size")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=None)
    wd = ap.parse_args().workdir or tempfile.mkdtemp()
    ok = True
    for ds in ("gas", "cwru"):
        dry = os.path.join(RES, f"pilot_dryrun_{ds}.txt")
        pre = os.path.join(wd, ds)
        subprocess.run([sys.executable, os.path.join(HERE, "make_synthetic_log.py"), dry, pre], check=True,
                       capture_output=True)
        logs = [f"{pre}_s{i}.log" for i in range(3)]
        truth = pd.concat([pd.read_csv(f"{pre}_s{i}.truth.csv") for i in range(3)])
        X = pd.concat([ml.merge_session(p, 0.1, 0.0, i)[0] for i, p in enumerate(logs)])
        r = compare(X, truth)
        print(f"\n[{ds}] merge vs truth (E_unit_net_mJ, relative error), 3 sessions:")
        print((100 * r[["mean", "worst"]]).round(2).assign(n=r.n).to_string())
        bad = (100 * r["worst"]).max()
        ok &= bad < 5.0 and (100 * r["mean"].abs()).max() < 1.0
    print("\nMERGE SYNTHETIC", "PASS" if ok else "FAIL", "(criterion: |mean| < 1 %, worst < 5 % per block type)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
