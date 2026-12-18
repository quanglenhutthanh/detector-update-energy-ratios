"""Orin — block-size flags (stdlib only).
  from-timing <ds> <target_ms> <timing1> <timing2> <timing3>  -> flags_<ds>.txt   (median of the unit durations)
  from-dry <ds> <dry events log>                              -> flags_<ds>.txt   (enlarge so that min block >= target)
Rule mirrors the ESP32-S3 rule (registration §7): smallest N such that the shortest observed block of a full
dry session reaches the target duration; flags are then frozen for the official sessions."""
import math
import os
import re
import shutil
import statistics
import sys

FD = os.environ.get("ODCL_FLAGS_DIR", ".")
KEYS = ["infer_pass", "ph_pass", "adwin_pass", "update_head_only", "update_tinyol", "adwin_check_nhold", "update_replay"]


def write(ds, f, target):
    line = ("-DODCL_N_I=%d -DODCL_N_D=%d -DODCL_N_A=%d -DODCL_N_U_HEAD=%d -DODCL_N_U_TINYOL=%d -DODCL_AN_WORK=%dL "
            "-DODCL_N_U_REPLAY=%d" % (f["N_I"], f["N_D"], f["N_A"], f["N_U_HEAD"], f["N_U_TINYOL"], f["AN_WORK"], f["N_U_REPLAY"]))
    open(os.path.join(FD, f"flags_{ds}.txt"), "w").write(line + "\n")
    open(os.path.join(FD, f"flags_{ds}.target"), "w").write(f"{target}\n")


def from_timing(ds, target_ms, files):
    us = {k: [] for k in KEYS}
    n_hold = {"gas": 1116, "cwru": 1060}[ds]
    for fn in files:
        for ln in open(fn):
            p = ln.strip().split(",")
            if p[0] == "TIMING" and p[1] in us:
                us[p[1]].append(max(int(p[2]), 1))
    med = {k: statistics.median(v) for k, v in us.items()}
    n = {k: max(1, math.ceil(1000.0 * target_ms / med[k])) for k in KEYS}
    f = dict(N_I=n["infer_pass"], N_D=n["ph_pass"], N_A=n["adwin_pass"], N_U_HEAD=n["update_head_only"],
             N_U_TINYOL=n["update_tinyol"], AN_WORK=n["adwin_check_nhold"] * n_hold, N_U_REPLAY=n["update_replay"])
    write(ds, f, target_ms)
    print("unit durations (us, median of %d):" % len(files), med)


def from_dry(ds, log):
    target = float(open(os.path.join(FD, f"flags_{ds}.target")).read())
    old = {m.group(1): int(m.group(2)) for m in re.finditer(r"-DODCL_(\w+)=(\d+)", open(os.path.join(FD, f"flags_{ds}.txt")).read())}
    mn = {}
    for ln in open(log, errors="replace"):
        p = ln.strip().split(",")
        if len(p) > 12 and p[0] == "D" and p[2] == "EV" and p[12] == "0":
            ph = p[6]
            key = {"infer": "N_I", "detect": "N_D", "adwin": "N_A", "adwin_n": "AN_WORK"}.get(ph)
            if ph == "update":
                key = {"head_only": "N_U_HEAD", "tinyol": "N_U_TINYOL", "replay": "N_U_REPLAY"}[p[3]]
            if key:
                d = (int(p[8]) - int(p[7])) / 1000.0
                mn[key] = min(mn.get(key, 1e18), d)
    new = dict(old)
    for k, d in mn.items():
        if d < target:
            new[k] = math.ceil(old[k] * target / d * 1.02)
    print("shortest block per type (ms):", {k: round(v, 2) for k, v in mn.items()}, "| target", target)
    if new == old:
        print("flags unchanged: every block type already >= target")
        return
    shutil.copy(os.path.join(FD, f"flags_{ds}.txt"), os.path.join(FD, f"flags_{ds}.before_refine.txt"))
    write(ds, new, target)
    print("flags enlarged — run 'bash run.sh dry %s' again, then refine again" % ds)


if __name__ == "__main__":
    if sys.argv[1] == "from-timing":
        from_timing(sys.argv[2], float(sys.argv[3]), sys.argv[4:])
    else:
        from_dry(sys.argv[2], sys.argv[3])
