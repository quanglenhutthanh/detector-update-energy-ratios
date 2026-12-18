"""Host dry-run of the full pilot session (tools/host_pilot.c = same odcl_pilot.h as the DUT) for both datasets.

Writes host_analysis/results/pilot_dryrun_expected_acc_<ds>.csv (strategy, seed, rep, acc_pre, acc_post,
delta_pts; measured runs only) and host_analysis/results/pilot_dryrun_<ds>.txt (full event stream, used by
make_synthetic_log.py). merge_logs.py compares the DUT's acc_pre/acc_post against the CSV (registration §7).
usage: python3 dryrun_expected.py
"""
import os
import subprocess
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "host_analysis", "results")
FLAGS = {"gas": [], "cwru": ["-DODCL_DATASET_CWRU", "-DODCL_D_IN=64", "-DODCL_C=10"]}


def run(ds):
    exe = os.path.join(tempfile.mkdtemp(), f"hp_{ds}")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", *FLAGS[ds], "-o", exe,
                    os.path.join(HERE, "host_pilot.c"), "-lm"], check=True)
    txt = subprocess.run([exe], check=True, capture_output=True, text=True).stdout
    open(os.path.join(RES, f"pilot_dryrun_{ds}.txt"), "w").write(txt)
    rows = []
    for line in txt.splitlines():
        f = line.split(",")
        if f[0] == "EV" and f[4] == "update" and f[10] == "0":
            rows.append(dict(strategy=f[1], seed=int(f[2]), rep=int(f[3]), acc_pre=float(f[8]), acc_post=float(f[9])))
    d = pd.DataFrame(rows).sort_values(["strategy", "seed", "rep"])
    d["delta_pts"] = (100 * (d.acc_post - d.acc_pre)).round(3)
    d.to_csv(os.path.join(RES, f"pilot_dryrun_expected_acc_{ds}.csv"), index=False)
    print(ds, len(d), "runs;", d.groupby("strategy").delta_pts.mean().round(2).to_dict())
    return d


if __name__ == "__main__":
    for ds in FLAGS:
        run(ds)
