"""EXPLORATORY (written AFTER seeing the Orin and ESP32-S3 energy results; registration §7).
Why does E_i/E_u (head-only) differ 3.4x between the two devices on Gas but not on CWRU?
Decompose every unit energy into  E_unit = t_unit * P_net  (t_unit = block duration / N, P_net = P_block - P_idle)
from the existing phases.csv files; no new measurement, no change to any registered number.
usage: python3 explore_orin_vs_esp32_units.py <package root> > out.md
"""
import os
import sys

import pandas as pd

root = sys.argv[1]
SRC = {("esp32", ds): os.path.join(root, "05_measurements", "esp32s3_sessions", f"{ds}3", "phases.csv") for ds in ("gas", "cwru")}
SRC.update({("orin", ds): os.path.join(root, "05_measurements", "orin_sessions", f"{ds}3", "phases.csv") for ds in ("gas", "cwru")})
T = {}
for (dev, ds), p in SRC.items():
    X = pd.read_csv(p)
    X = X[(X.warmup == 0) & X.phase.isin(["infer", "detect", "adwin", "update"])].copy()
    X["key"] = X.phase.where(X.phase != "update", "update_" + X.strategy)
    X["t_unit_us"] = 1e6 * X.dur_s / X.N
    X["P_net_mW"] = 1e3 * (X.P_mean_W - X.P_idle_W)
    g = X.groupby("key").agg(t_unit_us=("t_unit_us", "mean"), P_net_mW=("P_net_mW", "mean"), E_unit_mJ=("E_unit_net_mJ", "mean"),
                             P_net_cv=("P_net_mW", lambda v: v.std() / v.mean()), n=("N", "size"))
    T[(dev, ds)] = g
keys = ["infer", "detect", "adwin", "update_head_only", "update_tinyol", "update_replay"]
print("# EXPLORATORY: unit energy split into time × net power (Orin Nano vs ESP32-S3)\n")
print("> Exploratory analysis, done AFTER seeing the energy results of both devices (registration §7). Not used to test H1–H4 or the model check.\n")
for ds in ("gas", "cwru"):
    e, o = T[("esp32", ds)], T[("orin", ds)]
    print(f"## {ds}\n")
    print("| block (one unit) | t ESP32 (µs) | t Orin (µs) | ESP32/Orin (time) | P_net ESP32 (mW) | P_net Orin (mW) | E ESP32 (mJ) | E Orin (mJ) | ESP32/Orin (energy) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for k in keys:
        print(f"| {k} | {e.t_unit_us[k]:.4g} | {o.t_unit_us[k]:.4g} | {e.t_unit_us[k] / o.t_unit_us[k]:.1f} | {e.P_net_mW[k]:.1f} | {o.P_net_mW[k]:.1f} | "
              f"{e.E_unit_mJ[k]:.4g} | {o.E_unit_mJ[k]:.4g} | {e.E_unit_mJ[k] / o.E_unit_mJ[k]:.1f} |")
    print()
    for name, a, b in (("E_i / E_u head-only", "infer", "update_head_only"), ("E_d ADWIN / E_u TinyOL", "adwin", "update_tinyol"),
                       ("E_d PH / E_u TinyOL", "detect", "update_tinyol"), ("E_u TinyOL / E_u head-only", "update_tinyol", "update_head_only")):
        r = {}
        for dev, t in (("ESP32", e), ("Orin", o)):
            r[dev] = (t.E_unit_mJ[a] / t.E_unit_mJ[b], t.t_unit_us[a] / t.t_unit_us[b], t.P_net_mW[a] / t.P_net_mW[b])
        print(f"- **{name}**: ESP32 {r['ESP32'][0]:.4g} = time {r['ESP32'][1]:.4g} × power {r['ESP32'][2]:.3g}; "
              f"Orin {r['Orin'][0]:.4g} = time {r['Orin'][1]:.4g} × power {r['Orin'][2]:.3g}; "
              f"ESP32/Orin: total {r['ESP32'][0] / r['Orin'][0]:.2f} = time {r['ESP32'][1] / r['Orin'][1]:.2f} × power {r['ESP32'][2] / r['Orin'][2]:.2f}")
    print()
