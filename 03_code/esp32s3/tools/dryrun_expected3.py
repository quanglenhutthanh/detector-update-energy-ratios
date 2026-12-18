"""Host dry-run of the 3-strategy session (-DODCL_WITH_REPLAY; registration §7). Sibling of
dryrun_expected.py, whose outputs are left untouched.

Writes host_analysis/results/pilot3_dryrun_expected_acc_<ds>.csv and pilot3_dryrun_<ds>.txt. Checks:
 (a) head_only / tinyol rows == those of the 2-strategy build compiled here (stored CSV: deviation printed);
 (b) replay rep 0 of seed k == window 0 of dacc_extended_replay[_cwru].csv (same buffer, same rng).
usage: python3 dryrun_expected3.py
"""
import os
import subprocess
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "host_analysis", "results")
FLAGS = {"gas": [], "cwru": ["-DODCL_DATASET_CWRU", "-DODCL_D_IN=64", "-DODCL_C=10"]}
EXT = {"gas": "dacc_extended_replay.csv", "cwru": "dacc_extended_replay_cwru.csv"}


def run(ds):
    exe = os.path.join(tempfile.mkdtemp(), f"hp3_{ds}")
    subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Wextra", "-DODCL_WITH_REPLAY", *FLAGS[ds], "-o", exe,
                    os.path.join(HERE, "host_pilot.c"), "-lm"], check=True)
    txt = subprocess.run([exe], check=True, capture_output=True, text=True).stdout
    open(os.path.join(RES, f"pilot3_dryrun_{ds}.txt"), "w").write(txt)
    rows = []
    for line in txt.splitlines():
        f = line.split(",")
        if f[0] == "EV" and f[4] == "update" and f[10] == "0":
            rows.append(dict(strategy=f[1], seed=int(f[2]), rep=int(f[3]), acc_pre=float(f[8]), acc_post=float(f[9])))
    d = pd.DataFrame(rows).sort_values(["strategy", "seed", "rep"]).reset_index(drop=True)
    d["delta_pts"] = (100 * (d.acc_post - d.acc_pre)).round(3)
    assert len(d) == 150 and d.groupby("strategy").size().eq(50).all()
    # (a) same machine, same compiler: the 2-strategy build must give identical head_only / tinyol rows
    exe2 = os.path.join(tempfile.mkdtemp(), f"hp2_{ds}")
    subprocess.run(["cc", "-O2", "-std=c99", *FLAGS[ds], "-o", exe2, os.path.join(HERE, "host_pilot.c"), "-lm"], check=True)
    r2 = []
    for line in subprocess.run([exe2], check=True, capture_output=True, text=True).stdout.splitlines():
        f = line.split(",")
        if f[0] == "EV" and f[4] == "update" and f[10] == "0":
            r2.append(dict(strategy=f[1], seed=int(f[2]), rep=int(f[3]), acc_pre=float(f[8]), acc_post=float(f[9])))
    r2 = pd.DataFrame(r2).sort_values(["strategy", "seed", "rep"]).reset_index(drop=True)
    two = d[d.strategy != "replay"].reset_index(drop=True)
    assert two[["strategy", "seed", "rep", "acc_pre", "acc_post"]].equals(r2), "2-strategy rows changed by the replay build"
    # informative: stored expectation (generated on another host; may differ by one hold-out sample, FP contraction)
    old = pd.read_csv(os.path.join(RES, f"pilot_dryrun_expected_acc_{ds}.csv")).sort_values(["strategy", "seed", "rep"]).reset_index(drop=True)
    dev_old = 100 * max((two.acc_pre - old.acc_pre).abs().max(), (two.acc_post - old.acc_post).abs().max())
    print(ds, f"max |dev| vs stored pilot_dryrun_expected_acc_{ds}.csv: {dev_old:.3f} pts")
    ext = pd.read_csv(os.path.join(RES, EXT[ds]))
    r0 = d[(d.strategy == "replay") & (d.rep == 0)].set_index("seed").acc_post
    e0 = ext[(ext.window == 0) & (ext.seed < 5)].set_index("seed").acc_post_replay
    assert (r0 - e0).abs().max() < 5e-7, (r0, e0)
    d.to_csv(os.path.join(RES, f"pilot3_dryrun_expected_acc_{ds}.csv"), index=False)
    print(ds, len(d), "runs; checks (a) (b) OK;", d.groupby("strategy").delta_pts.mean().round(2).to_dict(),
          "| order lines:", sum(l.startswith("ORDER,") for l in txt.splitlines()))


if __name__ == "__main__":
    for ds in FLAGS:
        run(ds)
