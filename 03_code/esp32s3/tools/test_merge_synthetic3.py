"""3-strategy variant of test_merge_synthetic.py (registration §7; SYNTHETIC logs, NOT measurements).

Dry-run of the 3-strategy session (dryrun_expected3.py output, pilot3_dryrun_<ds>.txt) -> make_synthetic_log.py ->
merge_logs.merge_session -> compare with the truth per block type (incl. update_replay), then run the full
merge_logs.py CLI and check the structural counts check_session.py relies on (150 ORDER, HDR3, END).
usage: python3 test_merge_synthetic3.py [--workdir DIR]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "host_analysis", "results")
sys.path.insert(0, HERE)
import merge_logs as ml  # noqa: E402
from test_merge_synthetic import compare  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=None)
    wd = ap.parse_args().workdir or tempfile.mkdtemp()
    ok = True
    for ds in ("gas", "cwru"):
        pre = os.path.join(wd, ds + "3")
        subprocess.run([sys.executable, os.path.join(HERE, "make_synthetic_log.py"),
                        os.path.join(RES, f"pilot3_dryrun_{ds}.txt"), pre], check=True, capture_output=True)
        logs = [f"{pre}_s{i}.log" for i in range(3)]
        truth = pd.concat([pd.read_csv(f"{pre}_s{i}.truth.csv") for i in range(3)])
        X = pd.concat([ml.merge_session(p, 0.1, 0.0, i)[0] for i, p in enumerate(logs)])
        r = compare(X, truth)
        print(f"\n[{ds}] 3-strategy merge vs truth (relative error), 3 sessions:")
        print((100 * r[["mean", "worst"]]).round(2).assign(n=r.n).to_string())
        ok &= "update_replay" in r.index and int(r.loc["update_replay", "n"]) == 153
        ok &= (100 * r["worst"]).max() < 5.0 and (100 * r["mean"].abs()).max() < 1.0
        out = os.path.join(wd, ds + "3_out")
        subprocess.run([sys.executable, os.path.join(HERE, "merge_logs.py"), "--out", out, *logs], check=True,
                       capture_output=True)
        res = json.load(open(os.path.join(out, "summary.json")))
        ok &= set(res["strategies"]) == {"head_only", "tinyol", "replay"} and "replay_vs" in res
        ok &= res["acc_check"]["n"] == 450 and not res["acc_check"]["flag"]
        print("  CLI: strategies", sorted(res["strategies"]), "| acc check n", res["acc_check"]["n"], "max",
              res["acc_check"]["max_abs_diff_pts"], "| E_u replay/head", round(res["replay_vs"]["head_only"]["ratio_replay_over_other"], 3),
              "| eta replay", {k: res["eta"]["replay"].get(k) for k in ("dacc_host_pts", "eta_combined_defined")})
        for p in logs:  # structural validity counts used by check_session.py (it needs a capture .meta.json itself)
            kinds = [l.strip().split(",")[2] for l in open(p) if l.startswith("D,")]
            ok &= kinds.count("ORDER") == 150 and kinds.count("HDR3") == 1 and kinds.count("END") == 1
    print("\nMERGE SYNTHETIC 3-STRATEGY", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
