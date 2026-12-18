#!/usr/bin/env python3
"""Generate every table, figure and in-text number of the manuscript from the
measurement outputs.  Read-only on 05_measurements/ and 03_code/; writes only to
06_paper/tables/ and 06_paper/figures/.

Outputs
  tables/tab_energy.tex       T4  per-operation energy, ESP32-S3
  tables/tab_eta.tex          T5  host accuracy gain and energy per point
  tables/tab_timepower.tex    T6  time x net power per block, both devices (exploratory)
  tables/tab_flash.tex        T7  memory-placement timing test (diagnostic)
  tables/tab_modelcheck.tex   T8  registered quantitative check of the model
  tables/numbers.tex          \\newcommand macros for every number used in the text
  tables/numbers.json         same numbers, machine-readable (for audit_numbers.py)
  figures/fig_energy.pdf      F2
  figures/fig_ratios.pdf      F3
  figures/fig_kappa.pdf       F4
Also reads 03_code/host_analysis/results/explore_rho_without_detector_energy.txt (exploratory, read-only).
Usage: python3 06_paper/make_tables_figures.py
"""
import csv
import json
import re
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
E2 = ROOT / "05_measurements/esp32s3_sessions"
OR = ROOT / "05_measurements/orin_sessions"
HR = ROOT / "03_code/host_analysis/results"
DF = ROOT / "05_measurements/diag_flash/flash_placement_timing.md"
XU = OR / "explore_units_orin_vs_esp32.md"
XR = HR / "explore_robustness.json"  # exploratory, registration §7
OUT_T = ROOT / "06_paper/tables"
OUT_F = ROOT / "06_paper/figures"

DS = ["gas", "cwru"]
DSN = {"gas": "Gas", "cwru": "CWRU"}
STRAT = ["head_only", "tinyol", "replay"]
STN = {"head_only": "Head-only", "tinyol": "TinyOL", "replay": "Replay"}
DET = ["ph", "adwin"]
DETN = {"ph": "PH", "adwin": "ADWIN"}
DEV_COLOR = {"esp": "#257de0", "orin": "#f47230"}  # categorical slots 1, 2
DEV_MARK = {"esp": "o", "orin": "s"}
DEVN = {"esp": "ESP32-S3", "orin": "Orin Nano (1 CPU core)"}

NUM = {}  # name -> (value, source)


def load(p):
    with open(p) as f:
        return json.load(f)


J = {("esp", d): load(E2 / f"{d}3/summary.json") for d in DS}
J.update({("orin", d): load(OR / f"{d}3/summary.json") for d in DS})
J2 = {d: load(E2 / f"{d}/summary.json") for d in DS}  # 2-strategy pilot (registered H4)


# ---------------------------------------------------------------- formatting
def sig(x, n=4):
    """n significant figures, plain decimal (no exponent) unless very small."""
    if x is None:
        return "--"
    if x == 0:
        return "0"
    a = abs(x)
    if a < 1e-3:
        e = int(np.floor(np.log10(a)))
        m = x / 10 ** e
        return f"{m:.{n-1}f}\\times10^{{{e}}}"
    d = max(n - 1 - int(np.floor(np.log10(a))), 0)
    return f"{x:.{d}f}"


def m(x, n=4):
    s = sig(x, n)
    return f"${s}$" if "times" in s else s


def ci(lo, hi, n=4):
    t = f"[{sig(lo, n)}, {sig(hi, n)}]".replace("\\times", "\\!\\times\\!")
    return f"${t}$" if "times" in t else t


def put(name, value, source, fmt=None):
    """register an in-text number; fmt(value)->str for the macro text"""
    NUM[name] = {"value": value, "source": source,
                 "text": fmt(value) if fmt else (sig(value) if isinstance(value, float) else str(value))}


# ---------------------------------------------------------------- T4 energy
def tab_energy():
    rows = []
    for s in STRAT:
        cells = []
        for d in DS:
            st = J[("esp", d)]["strategies"][s]
            cells.append(f"{sig(st['E_u_net_mJ_mean'])} & {ci(*st['E_u_ci'])} & {100*st['E_u_cv']:.2f}")
            put(f"Eu{s}{d}", st["E_u_net_mJ_mean"], f"E2/{d}3 strategies.{s}.E_u_net_mJ_mean")
            put(f"Eu{s}{d}lo", st["E_u_ci"][0], f"E2/{d}3 strategies.{s}.E_u_ci[0]")
            put(f"Eu{s}{d}hi", st["E_u_ci"][1], f"E2/{d}3 strategies.{s}.E_u_ci[1]")
        rows.append(f"$E_u$, {STN[s]} & " + " & ".join(cells) + r" \\")
    for key, lab, mac in [("E_infer_unit_net_mJ", "$E_i$ (per sample)", "Ei"),
                          ("E_detect_unit_net_mJ", "$E_d$ PH (per step)", "Edph"),
                          ("E_adwin_unit_net_mJ", "$E_d$ ADWIN (per sample)", "Edadwin")]:
        cells = []
        for d in DS:
            o = J[("esp", d)][key]
            cells.append(f"{m(o['mean'])} & {ci(*o['ci'])} & {100*o['sd']/o['mean']:.2f}")
            put(f"{mac}{d}", o["mean"], f"E2/{d}3 {key}.mean")
        rows.append(f"{lab} & " + " & ".join(cells) + r" \\")
    spread = max((max(m) - min(m)) / min(m) for m in
                 (J[("esp", d)]["strategies"][s]["E_u_session_means"] for d in DS for s in STRAT))
    put("sessSpreadMaxpct", 100 * spread, "max (max-min)/min of E2/*3 strategies.*.E_u_session_means",
        lambda v: f"{v:.1f}")
    cv = max(J[("esp", d)]["strategies"][s]["E_u_cv"] for d in DS for s in STRAT)
    put("EuCVmaxpct", 100 * cv, "max E2/*3 strategies.*.E_u_cv", lambda v: f"{v:.1f}")
    body = "\n".join([
        r"\begin{tabular}{@{}lrrrrrr@{}}",
        r"\toprule",
        r" & \multicolumn{3}{c}{Gas} & \multicolumn{3}{c}{CWRU} \\",
        r"\cmidrule(lr){2-4}\cmidrule(l){5-7}",
        r"Quantity (mJ) & Mean & 95\,\% CI & CV\,\% & Mean & 95\,\% CI & CV\,\% \\",
        r"\midrule", *rows, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_energy.tex").write_text(body + "\n")


# ---------------------------------------------------------------- T5 eta
def pci(v, lo, hi, k=1.0, nd=2):
    t = f"{k*v:.{nd}f} [{k*lo:.{nd}f}, {k*hi:.{nd}f}]"
    return t.replace("-", "$-$")


def tab_eta():
    X = load(XR)["source_retention"]
    rows = []
    for d in DS:
        for i, s in enumerate(STRAT):
            e = J[("esp", d)]["eta"][s]
            put(f"dacc{s}{d}", e["dacc_host_pts"], f"E2/{d}3 eta.{s}.dacc_host_pts", lambda v: f"{v:.2f}")
            host = pci(e["dacc_host_pts"], *e["dacc_host_ci"])
            if e["eta_combined_defined"]:
                eta = f"{sig(e['eta_combined'], 3)} {ci(*e['eta_combined_ci'], n=3)}"
                put(f"eta{s}{d}", e["eta_combined"], f"E2/{d}3 eta.{s}.eta_combined")
                put(f"eta{s}{d}lo", e["eta_combined_ci"][0], f"E2/{d}3 eta.{s}.eta_combined_ci[0]")
                put(f"eta{s}{d}hi", e["eta_combined_ci"][1], f"E2/{d}3 eta.{s}.eta_combined_ci[1]")
            else:
                eta = "undefined"
            dev = pci(e["dacc_device_pts"], *e["dacc_device_ci"])
            put(f"daccDev{s}{d}", e["dacc_device_pts"], f"E2/{d}3 eta.{s}.dacc_device_pts", lambda v: f"{v:.2f}")
            put(f"daccDev{s}{d}lo", e["dacc_device_ci"][0], f"E2/{d}3 eta.{s}.dacc_device_ci[0]", lambda v: f"{v:.2f}")
            put(f"daccDev{s}{d}hi", e["dacc_device_ci"][1], f"E2/{d}3 eta.{s}.dacc_device_ci[1]", lambda v: f"{v:.2f}")
            if e["eta_original_defined"]:
                eto = f"{sig(e['eta_original'], 3)} {ci(*e['eta_original_ci'], n=3)}"
                put(f"etaOrig{s}{d}", e["eta_original"], f"E2/{d}3 eta.{s}.eta_original", lambda v: sig(v, 3))
                put(f"etaOrig{s}{d}lo", e["eta_original_ci"][0], f"E2/{d}3 eta.{s}.eta_original_ci[0]",
                    lambda v: sig(v, 3))
                put(f"etaOrig{s}{d}hi", e["eta_original_ci"][1], f"E2/{d}3 eta.{s}.eta_original_ci[1]",
                    lambda v: sig(v, 3))
            else:
                eto = "undefined"
            r = X[d][s]
            src = pci(r["delta"], *r["delta_ci"], k=100, nd=2)
            put(f"srcPost{s}{d}pct", 100 * r["post"], f"XR source_retention.{d}.{s}.post", lambda v: f"{v:.1f}")
            rows.append(f"{DSN[d] if i == 0 else ''} & {STN[s]} & {host} & {eta} & {dev} & {eto} & {src} \\\\")
        put(f"srcPre{d}pct", 100 * X[d]["pre"], f"XR source_retention.{d}.pre", lambda v: f"{v:.1f}")
        if d == DS[0]:
            rows.append(r"\midrule")
    put("srcGasN", X["gas"]["n_src_eval_median"], "XR source_retention.gas.n_src_eval_median", lambda v: f"{v:.0f}")
    sens = []
    for d in DS:
        for s in STRAT:
            a = J[("esp", d)]["eta"][s]["eta_combined"]
            b = J[("esp", d)]["eta_sensitivity"]["without_seed1"][s]["eta_combined"]
            if a and b:
                sens.append((d, abs(b / a - 1)))
    put("etaSeedOneGaspct", 100 * max(v for d, v in sens if d == "gas"),
        "E2/gas3 eta_sensitivity.without_seed1 vs eta", lambda v: f"{v:.1f}")
    put("etaSeedOneCwrupct", 100 * max(v for d, v in sens if d == "cwru"),
        "E2/cwru3 eta_sensitivity.without_seed1 vs eta", lambda v: f"{v:.1f}")
    put("daccSeeds", J[("esp", "gas")]["eta"]["head_only"]["dacc_host_n_seeds"],
        "E2/gas3 eta.head_only.dacc_host_n_seeds", lambda v: str(v))
    body = "\n".join([
        r"\begin{tabular}{@{}llrrrrr@{}}",
        r"\toprule",
        r" & & \multicolumn{2}{c}{Host, \NdaccSeeds{} seeds $\times$ 10 windows} & \multicolumn{2}{c}{Device, 5 seeds"
        r" (original definition)} & Source domain \\",
        r"\cmidrule(lr){3-4}\cmidrule(lr){5-6}\cmidrule(l){7-7}",
        r"Data & Strategy & $\Delta\mathrm{acc}$ (points) & $\eta$ (mJ/point) & $\Delta\mathrm{acc}$ (points)"
        r" & $\eta$ (mJ/point) & $\Delta\mathrm{acc}_\mathrm{src}$ (points) \\",
        r"\midrule", *rows, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_eta.tex").write_text(body + "\n")


# ---------------------------------------------------------------- ratios (C2) + registered H4
def ratios():
    out = {}
    for dev in ["esp", "orin"]:
        for d in DS:
            j = J[(dev, d)]
            st = j["strategies"]
            r_rep = j["replay_vs"]["head_only"]["ratio_replay_over_other"]
            r_rep_ci = j["replay_vs"]["head_only"]["ratio_ci"]
            r_tin = st["tinyol"]["E_u_net_mJ_mean"] / st["head_only"]["E_u_net_mJ_mean"]
            r_tin_ci = (j["H4_i"]["ratio_tinyol_over_head_ci"] if dev == "esp"
                        else j["tinyol_vs_head_only"]["ratio_tinyol_over_head_ci"])
            r_ei = j["E_infer_unit_net_mJ"]["mean"] / st["head_only"]["E_u_net_mJ_mean"]
            out[(dev, d)] = dict(rep=r_rep, rep_ci=r_rep_ci, tin=r_tin, tin_ci=r_tin_ci, ei=r_ei)
            src = "E2" if dev == "esp" else "OR"
            put(f"rRep{dev}{d}", r_rep, f"{src}/{d}3 replay_vs.head_only.ratio_replay_over_other")
            put(f"rRep{dev}{d}lo", r_rep_ci[0], f"{src}/{d}3 replay_vs.head_only.ratio_ci[0]")
            put(f"rRep{dev}{d}hi", r_rep_ci[1], f"{src}/{d}3 replay_vs.head_only.ratio_ci[1]")
            put(f"rTin{dev}{d}", r_tin, f"{src}/{d}3 strategies.tinyol/head_only E_u means", lambda v: sig(v, 3))
            put(f"rTin{dev}{d}lo", r_tin_ci[0], f"{src}/{d}3 tinyol ratio ci[0]")
            put(f"rTin{dev}{d}hi", r_tin_ci[1], f"{src}/{d}3 tinyol ratio ci[1]")
            put(f"rEi{dev}{d}", r_ei, f"{src}/{d}3 E_infer/E_u head_only", lambda v: sig(v, 3))
            if dev == "orin":
                for s in STRAT:
                    put(f"EuOrin{s}{d}", st[s]["E_u_net_mJ_mean"], f"OR/{d}3 strategies.{s}.E_u_net_mJ_mean")
    dev_max = max(max(abs(out[("orin", d)][k] / out[("esp", d)][k] - 1) for k in ["rep", "tin"]) for d in DS)
    dev_min = min(min(abs(out[("orin", d)][k] / out[("esp", d)][k] - 1) for k in ["rep", "tin"]) for d in DS)
    put("ratioDevMinpct", 100 * dev_min, "min |ratio_orin/ratio_esp - 1| over replay, tinyol x 2 datasets",
        lambda v: f"{v:.1f}")
    put("ratioDevMaxpct", 100 * dev_max, "max |ratio_orin/ratio_esp - 1| over replay, tinyol x 2 datasets",
        lambda v: f"{v:.1f}")
    # registered H4(i), Gas, 2-strategy pilot
    h4 = J2["gas"]["H4_i"]
    put("hFourLo", h4["ratio_tinyol_over_head_ci"][0], "E2/gas H4_i.ratio_tinyol_over_head_ci[0]")
    put("hFourHi", h4["ratio_tinyol_over_head_ci"][1], "E2/gas H4_i.ratio_tinyol_over_head_ci[1]")
    for s in ["head_only", "tinyol"]:
        put(f"EuPilot{s}gas", J2["gas"]["strategies"][s]["E_u_net_mJ_mean"], f"E2/gas strategies.{s}.E_u_net_mJ_mean")
    # between-set difference of head-only (2- vs 3-strategy firmware)
    dif = [abs(J2[d]["strategies"]["head_only"]["E_u_net_mJ_mean"] /
               J[("esp", d)]["strategies"]["head_only"]["E_u_net_mJ_mean"] - 1) for d in DS]
    rdif = [abs((J2[d]["strategies"]["tinyol"]["E_u_net_mJ_mean"] / J2[d]["strategies"]["head_only"]["E_u_net_mJ_mean"])
                / out[("esp", d)]["tin"] - 1) for d in DS]
    put("buildRatioDiffMaxpct", 100 * max(rdif), "E2/{gas,cwru} vs */3 TinyOL/head-only ratio", lambda v: f"{v:.1f}")
    put("setDiffMinpct", 100 * min(dif), "E2/{gas,cwru} vs */3 head_only E_u", lambda v: f"{v:.1f}")
    put("setDiffMaxpct", 100 * max(dif), "E2/{gas,cwru} vs */3 head_only E_u", lambda v: f"{v:.1f}")
    return out


# ---------------------------------------------------------------- Orin limits
def orin_limits():
    pid, netfr, lsb, upd, cvw, cvb, idm = [], [], [], [], [], [], []
    for d in DS:
        j = J[("orin", d)]
        for se in j["sessions"]:
            pid += list(np.atleast_1d(se["P_idle_W"]))
            lsb.append(se["current_lsb_mA"])
            upd += [se["updates_per_block_min"], se["updates_per_block_median"]]
        for s in STRAT:
            st = j["strategies"][s]
            netfr.append(st["E_u_net_mJ_mean"] / st["E_u_gross_mJ_mean"])
            cvw.append(st["E_u_cv"])
            cvb.append(st["E_u_between_session_cv"])
            idm.append(1 - st["E_u_net_idlemean_mJ_mean"] / st["E_u_net_mJ_mean"])
    blk = []
    for d in DS:
        with open(OR / f"{d}3/phases.csv") as f:
            rr = [r for r in csv.DictReader(f) if r["warmup"] == "0"]
        for ph in ["infer", "detect", "adwin", "update"]:
            x = [r for r in rr if r["phase"] == ph]
            blk.append((ph, sum(float(r["E_net_J"]) for r in x) / sum(float(r["E_gross_J"]) for r in x)))
    put("orinNetFracBlkMinpct", 100 * min(v for _, v in blk), "OR/*3 phases.csv sum E_net/sum E_gross per block type",
        lambda v: f"{v:.0f}")
    put("orinNetFracBlkMaxpct", 100 * max(v for _, v in blk), "OR/*3 phases.csv sum E_net/sum E_gross per block type",
        lambda v: f"{v:.0f}")
    put("orinIdleW", float(np.median(pid)), "OR/*3 sessions[].P_idle_W (median)", lambda v: f"{v:.1f}")
    put("orinNetFracMinpct", 100 * min(netfr), "OR/*3 E_u net/gross", lambda v: f"{v:.0f}")
    put("orinNetFracMaxpct", 100 * max(netfr), "OR/*3 E_u net/gross", lambda v: f"{v:.0f}")
    put("orinLsbmA", float(max(lsb)), "OR/*3 sessions[].current_lsb_mA", lambda v: f"{v:.0f}")
    put("orinUpdMin", float(min(upd)), "OR/*3 sessions[].updates_per_block_min", lambda v: f"{v:.0f}")
    put("orinUpdMax", float(max(upd)), "OR/*3 sessions[].updates_per_block_median", lambda v: f"{v:.0f}")
    put("orinCVMinpct", 100 * min(cvw), "OR/*3 strategies.*.E_u_cv", lambda v: f"{v:.1f}")
    put("orinCVMaxpct", 100 * max(cvw), "OR/*3 strategies.*.E_u_cv", lambda v: f"{v:.1f}")
    put("orinCVbMaxpct", 100 * max(cvb), "OR/*3 strategies.*.E_u_between_session_cv", lambda v: f"{v:.1f}")
    put("orinIdleMeanMinpct", 100 * min(idm), "OR/*3 E_u_net_idlemean vs E_u_net", lambda v: f"{v:.1f}")
    put("orinIdleMeanMaxpct", 100 * max(idm), "OR/*3 E_u_net_idlemean vs E_u_net", lambda v: f"{v:.1f}")


# ---------------------------------------------------------------- kappa (C3)
def kappa():
    rows = {}
    for dev in ["esp", "orin"]:
        for d in DS:
            for det in DET:
                for s in STRAT:
                    k = J[(dev, d)]["kappa"][f"{det}/{s}"]
                    rows[(dev, d, det, s)] = k
    for d in DS:
        ke = rows[("esp", d, "adwin", "tinyol")]
        ko = rows[("orin", d, "adwin", "tinyol")]
        put(f"kAdTin{d}esp", ke["kappa_nd0"], f"E2/{d}3 kappa.adwin/tinyol.kappa_nd0", lambda v: sig(v, 3))
        put(f"kAdTin{d}orin", ko["kappa_nd0"], f"OR/{d}3 kappa.adwin/tinyol.kappa_nd0", lambda v: sig(v, 3))
        put(f"kStarZero{d}", ke["kappa_star_g0"], f"E2/{d}3 kappa.adwin/tinyol.kappa_star_g0", lambda v: sig(v, 3))
        put(f"kStarOne{d}", ke["kappa_star_g1"], f"E2/{d}3 kappa.adwin/tinyol.kappa_star_g1", lambda v: sig(v, 3))
        put(f"kRatio{d}", ke["kappa_nd0"] / ko["kappa_nd0"], "kappa_nd0 esp / orin, adwin/tinyol",
            lambda v: f"{v:.2f}")
        # interval of kappa derived from the recorded CIs: E_d ADWIN CI / E_u TinyOL CI (bounds crossed)
        for dev, pre in [("esp", "E2"), ("orin", "OR")]:
            jj = J[(dev, d)]
            edc = jj["E_adwin_unit_net_mJ"]["ci"]
            euc = jj["strategies"]["tinyol"]["E_u_ci"]
            src = f"{pre}/{d}3 E_adwin_unit_net_mJ.ci / strategies.tinyol.E_u_ci (crossed bounds)"
            put(f"kAdTin{d}{dev}lo", edc[0] / euc[1], src, lambda v: sig(v, 3))
            put(f"kAdTin{d}{dev}hi", edc[1] / euc[0], src, lambda v: sig(v, 3))
    # count cells above threshold
    above = {dev: sum(1 for (dv, d, det, s), k in rows.items() if dv == dev and k["kappa_nd0"] >= min(
        k["kappa_star_g0"], k["kappa_star_g1"])) for dev in ["esp", "orin"]}
    put("kAboveEsp", above["esp"], "count kappa_nd0 >= kappa_star (either gamma), ESP32", lambda v: str(v))
    put("kAboveOrin", above["orin"], "count kappa_nd0 >= kappa_star (either gamma), Orin", lambda v: str(v))
    # sanity: the paper's claims
    assert above["orin"] == 0
    assert all(rows[("esp", d, "adwin", "tinyol")]["kappa_nd0"] > max(
        rows[("esp", d, "adwin", "tinyol")]["kappa_star_g0"], rows[("esp", d, "adwin", "tinyol")]["kappa_star_g1"])
        for d in DS)
    assert above["esp"] == 2
    return rows


# ---------------------------------------------------------------- T6 time x power (parse exploratory file)
def tab_timepower():
    txt = XU.read_text()
    blocks = {}
    for d in DS:
        sec = txt.split(f"## {d}")[1].split("\n## ")[0]
        tbl = {}
        for line in sec.splitlines():
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if len(c) == 9 and c[0] in ("infer", "detect", "adwin", "update_head_only", "update_tinyol",
                                         "update_replay"):
                tbl[c[0]] = [float(x) for x in c[1:]]
        blocks[d] = tbl
        mm = re.search(r"E_d ADWIN / E_u TinyOL\*\*:.*?ESP32/Orin: total ([0-9.]+) = time ([0-9.]+) × power ([0-9.]+)", sec)
        put(f"kDecTot{d}", float(mm.group(1)), "XU " + d + " E_d ADWIN/E_u TinyOL total", lambda v: f"{v:.2f}")
        put(f"kDecTime{d}", float(mm.group(2)), "XU " + d + " time factor", lambda v: f"{v:.2f}")
        put(f"kDecPow{d}", float(mm.group(3)), "XU " + d + " power factor", lambda v: f"{v:.2f}")
    names = [("infer", "Inference"), ("detect", "PH step"), ("adwin", "ADWIN sample"),
             ("update_head_only", "Update, head-only"), ("update_tinyol", "Update, TinyOL"),
             ("update_replay", "Update, replay")]
    rows = []
    for k, lab in names:
        cells = []
        for d in DS:
            t_e, t_o, rt, p_e, p_o = blocks[d][k][:5]
            cells.append(f"{sig(t_e,4)} & {sig(t_o,4)} & {rt:.1f} & {p_e:.0f} & {p_o:.0f}")
        rows.append(f"{lab} & " + " & ".join(cells) + r" \\")
    for j, dev in [(3, "Esp"), (4, "Orin")]:
        pv = [blocks[d][k][j] for d in DS for k, _ in names]
        put(f"pNet{dev}Min", min(pv), f"XU P_net {dev}", lambda v: f"{v:.0f}")
        put(f"pNet{dev}Max", max(pv), f"XU P_net {dev}", lambda v: f"{v:.0f}")
    slow = [blocks[d][k][2] for d in DS for k, _ in names if k not in ("adwin",) and not (d == "gas" and k == "infer")]
    put("slowMin", min(slow), "XU time ratio, blocks other than ADWIN and Gas inference", lambda v: f"{v:.0f}")
    put("slowMax", max(slow), "XU time ratio, blocks other than ADWIN and Gas inference", lambda v: f"{v:.0f}")
    put("slowGasInfer", blocks["gas"]["infer"][2], "XU gas infer time ratio", lambda v: f"{v:.0f}")
    put("slowAdwinMin", min(blocks[d]["adwin"][2] for d in DS), "XU adwin time ratio", lambda v: f"{v:.0f}")
    put("slowAdwinMax", max(blocks[d]["adwin"][2] for d in DS), "XU adwin time ratio", lambda v: f"{v:.0f}")
    body = "\n".join([
        r"\begin{tabular}{@{}lrrrrrrrrrr@{}}",
        r"\toprule",
        r" & \multicolumn{5}{c}{Gas} & \multicolumn{5}{c}{CWRU} \\",
        r"\cmidrule(lr){2-6}\cmidrule(l){7-11}",
        r" & \multicolumn{2}{c}{$t$ ($\mu$s)} & & \multicolumn{2}{c}{$P_\mathrm{net}$ (mW)}"
        r" & \multicolumn{2}{c}{$t$ ($\mu$s)} & & \multicolumn{2}{c}{$P_\mathrm{net}$ (mW)} \\",
        r"\cmidrule(lr){2-3}\cmidrule(lr){5-6}\cmidrule(lr){7-8}\cmidrule(l){10-11}",
        r"Unit & ESP & Orin & ratio & ESP & Orin & ESP & Orin & ratio & ESP & Orin \\",
        r"\midrule", *rows, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_timepower.tex").write_text(body + "\n")


# ---------------------------------------------------------------- T7 flash diagnostic (parse result file)
def tab_flash():
    txt = DF.read_text()
    var = {}
    for line in txt.splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 5 and re.match(r"^[ABCD]\b", c[0]):
            v = c[0][0]
            g = [float(x) for x in re.findall(r"\d+\.\d+", c[3])]
            w = [float(x) for x in re.findall(r"\d+\.\d+", c[4])]
            var[v] = dict(w=c[1], f=c[2], gas=g, cwru=w)
    assert set(var) == {"A", "B", "C", "D"}
    med = {v: {d: float(np.median(var[v][d])) for d in DS} for v in var}
    loc = {"flash": "flash", "RAM": "RAM"}
    rows = []
    for v in "ABCD":
        rows.append(f"{v}{' (as measured)' if v == 'A' else ''} & {loc.get(var[v]['w'], var[v]['w'])} & "
                    f"{loc.get(var[v]['f'], var[v]['f'])} & {med[v]['gas']:.1f} & {len(var[v]['gas'])} & "
                    f"{med[v]['cwru']:.1f} & {len(var[v]['cwru'])} \\\\")
    for v in "ABCD":
        for d in DS:
            put(f"flash{v}{d}", med[v][d], f"DF variant {v} {d} (median of visible rounds)", lambda x: f"{x:.0f}")
    put("flashSlowGas", med["A"]["gas"] / med["D"]["gas"], "DF A/D gas", lambda x: f"{x:.2f}")
    put("flashSlowCwru", med["A"]["cwru"] / med["D"]["cwru"], "DF A/D cwru", lambda x: f"{x:.2f}")
    put("flashWeightPart", med["A"]["gas"] - med["B"]["gas"], "DF A-B gas", lambda x: f"{x:.0f}")
    put("flashFeatPart", med["A"]["gas"] - med["C"]["gas"], "DF A-C gas", lambda x: f"{x:.0f}")
    put("flashRatioRam", med["D"]["gas"] / med["D"]["cwru"], "DF D gas/cwru", lambda x: f"{x:.2f}")
    mm = re.search(r"dcache ([0-9 ]+) byte", txt)
    put("dcacheB", int(mm.group(1).replace(" ", "")), "DF dcache", lambda x: f"{x:,}")
    mm = re.search(r"\*\*Gas ([0-9 ]+) bytes \(> dcache\)\*\*, \*\*CWRU ([0-9 ]+) bytes", txt)
    put("wGasB", int(mm.group(1).replace(" ", "")), "DF weights gas", lambda x: f"{x:,}")
    put("wCwruB", int(mm.group(2).replace(" ", "")), "DF weights cwru", lambda x: f"{x:,}")
    body = "\n".join([
        r"\begin{tabular}{@{}lllrrrr@{}}",
        r"\toprule",
        r" & & & \multicolumn{2}{c}{Gas} & \multicolumn{2}{c}{CWRU} \\",
        r"\cmidrule(lr){4-5}\cmidrule(l){6-7}",
        r"Variant & Weights & Features & $\mu$s/sample & rounds & $\mu$s/sample & rounds \\",
        r"\midrule", *rows, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_flash.tex").write_text(body + "\n")
    return med


# ---------------------------------------------------------------- MAC counts from model files
def macs():
    out = {}
    for d in DS:
        z = np.load(HR / f"models/{d}_seed0.npz")
        out[d] = int(z["W1"].size + z["W2"].size + z["Wh"].size)
        put(f"mac{d}", out[d], f"HR/models/{d}_seed0.npz W1+W2+Wh sizes", lambda v: f"{v:,}")
    put("macRatio", out["gas"] / out["cwru"], "MAC gas/cwru", lambda v: f"{v:.2f}")
    return out


def infer_time_ratio():
    """Gas/CWRU inference time ratio on each device, from the exploratory table (XU)."""
    txt = XU.read_text()
    t = {}
    for d in DS:
        sec = txt.split(f"## {d}")[1].split("\n## ")[0]
        for line in sec.splitlines():
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if c and c[0] == "infer":
                t[d] = (float(c[1]), float(c[2]))
    put("tInferRatioEsp", t["gas"][0] / t["cwru"][0], "XU infer t ESP gas/cwru", lambda v: f"{v:.2f}")
    put("tInferRatioOrin", t["gas"][1] / t["cwru"][1], "XU infer t Orin gas/cwru", lambda v: f"{v:.2f}")


# ---------------------------------------------------------------- T8 model check
def tab_modelcheck():
    with open(HR / "model_check.csv") as f:
        rows = [r for r in csv.DictReader(f)]
    prim = [r for r in rows if r["variant"] == "primary"]
    out = []
    for d in DS:
        for s in STRAT:
            for det in DET:
                r = next(x for x in prim if x["dataset"] == d and x["strategy"] == s and x["detector"] == det)
                yes = lambda b: "yes" if b == "True" else "no"  # noqa: E731
                out.append(f"{DSN[d]} & {STN[s]} & {DETN[det]} & {float(r['rho_pred']):.3f} & "
                           f"{float(r['rho_emp']):.3f} & {100*float(r['rel_err']):.0f} & "
                           f"{yes(r['same_side'])} & {yes(r['pass'])} \\\\")
    v = load(HR / "model_check.json")["verdict"]
    for d in DS:
        put(f"mcPass{d}", v[f"primary/{d}"]["passed"], f"HR/model_check.json verdict.primary/{d}.passed", str)
        put(f"mcCells{d}", v[f"primary/{d}"]["evaluable"], f"HR/model_check.json verdict.primary/{d}.evaluable", str)
        put(f"mcSide{d}", sum(r["same_side"] == "True" for r in prim if r["dataset"] == d),
            f"HR/model_check.csv primary {d} same_side", str)
    nd1 = [r for r in rows if r["variant"] == "nd1"]
    put("mcSideNdOne", sum(r["same_side"] == "True" for r in nd1), "HR/model_check.csv nd1 same_side", str)
    put("mcCellsNdOne", len(nd1), "HR/model_check.csv nd1 rows", str)
    mr = [float(r["miss_rate"]) for r in prim]
    put("missMinpct", 100 * min(mr), "HR/model_check.csv primary miss_rate", lambda x: f"{x:.0f}")
    put("missMaxpct", 100 * max(mr), "HR/model_check.csv primary miss_rate", lambda x: f"{x:.0f}")
    put("tolpct", 100 * load(HR / "model_check.json")["tolerance"], "HR/model_check.json tolerance", lambda x: f"{x:.0f}")
    body = "\n".join([
        r"\begin{tabular}{@{}lllrrrcc@{}}",
        r"\toprule",
        r"Data & Strategy & Detector & $\rho_\mathrm{pred}$ & $\rho_\mathrm{emp}$ & Rel.\ err.\ (\%) & Same side & Pass \\",
        r"\midrule", *out[:6], r"\midrule", *out[6:], r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_modelcheck.tex").write_text(body + "\n")


# ---------------------------------------------------------------- H3
def h3():
    h = load(HR / "h3_verdict.json")["H3"]
    for d in DS:
        rs = [x for x in h if x["dataset"] == d]
        put(f"hThree{d}", sum(1 for x in rs if x["any_pass"]), f"HR/h3_verdict.json H3 {d} any_pass", str)
        put(f"hThreeN{d}", len(rs), f"HR/h3_verdict.json H3 {d} strategies", str)


# ---------------------------------------------------------------- exploratory: rho without detector energy
def rho_no_ed():
    with open(HR / "explore_rho_without_detector_energy.txt") as f:
        rows = list(csv.DictReader(f))
    flips = {d: 0 for d in DS}
    for r in rows:
        if (float(r["rho_emp"]) >= 1) != (float(r["rho_emp_Ed0"]) >= 1):
            flips[r["dataset"]] += 1
    put("rhoFlipsGas", flips["gas"], "explore_rho_without_detector_energy.txt side changes, gas", str)
    put("rhoFlipsCwru", flips["cwru"], "explore_rho_without_detector_energy.txt side changes, cwru", str)
    r = next(x for x in rows if x["dataset"] == "cwru" and x["strategy"] == "tinyol" and x["detector"] == "adwin")
    put("rhoAdTinCwru", float(r["rho_emp"]), "explore_rho_without_detector_energy.txt cwru tinyol adwin rho_emp", lambda v: f"{v:.2f}")
    put("rhoAdTinCwruNoEd", float(r["rho_emp_Ed0"]), "explore_rho_without_detector_energy.txt cwru tinyol adwin rho_emp_Ed0",
        lambda v: f"{v:.2f}")
    gas_lose = [x for x in rows if x["dataset"] == "gas" and float(x["rho_emp"]) >= 1]
    put("gasLoseCells", len(gas_lose), "explore_rho_without_detector_energy.txt gas cells with rho_emp>=1", str)


# ---------------------------------------------------------------- exploratory (registration §7): kappa* CI,
# kappa vs ADWIN window length, energy budget per 1000 samples
def tab_kappawin(rows):
    X = load(XR)
    T1, T2 = X["T1_kappa_star_ci"], X["T2_kappa_by_window"]
    out = []
    for d in DS:
        c = T1[f"{d}/adwin/tinyol"]
        # consistency with the numbers already reported (same estimator, all seeds)
        assert abs(c["kappa_star_g0"] / rows[("esp", d, "adwin", "tinyol")]["kappa_star_g0"] - 1) < 1e-9
        put(f"kStarZero{d}lo", c["g0_ci"][0], f"XR T1.{d}/adwin/tinyol.g0_ci[0]", lambda v: sig(v, 3))
        put(f"kStarZero{d}hi", c["g0_ci"][1], f"XR T1.{d}/adwin/tinyol.g0_ci[1]", lambda v: sig(v, 3))
        put(f"kStarOne{d}lo", c["g1_ci"][0], f"XR T1.{d}/adwin/tinyol.g1_ci[0]", lambda v: sig(v, 3))
        put(f"kStarOne{d}hi", c["g1_ci"][1], f"XR T1.{d}/adwin/tinyol.g1_ci[1]", lambda v: sig(v, 3))
        for dev in ["esp", "orin"]:
            w = T2[f"{dev}/{d}"]
            ns = sorted(w["windows"], key=int)
            ks = [w["windows"][n]["kappa_tinyol"] for n in ns]
            for n, k in zip(["Short", "Mid", "Full"], ks):
                put(f"kWin{n}{dev}{d}", k, f"XR T2.{dev}/{d}.windows.*.kappa_tinyol", lambda v: sig(v, 3))
            put(f"kWinSpread{dev}{d}", max(ks) / min(ks), f"XR T2.{dev}/{d} max/min kappa over n",
                lambda v: f"{v:.1f}")
            if dev == "esp":
                put(f"nHold{d}", int(ns[-1]), f"XR T2.esp/{d} largest n", str)
                put(f"meanWin{d}", w["mean_window_measured"], f"XR T2.esp/{d}.mean_window_measured",
                    lambda v: f"{v:.0f}")
            out.append(f"{DSN[d] if dev == 'esp' else ''} & {'ESP32-S3' if dev == 'esp' else 'Orin'} & "
                       + " & ".join(m(k, 3) for k in ks)
                       + f" & {m(rows[(dev, d, 'adwin', 'tinyol')]['kappa_nd0'], 3)}"
                       + (f" & {m(c['kappa_star_g0'], 3)} {ci(*c['g0_ci'], n=3)} & {m(c['kappa_star_g1'], 3)} "
                          f"{ci(*c['g1_ci'], n=3)}" if dev == "esp" else " & & ") + r" \\")
        if d == DS[0]:
            out.append(r"\midrule")
    # claims made in Section 5.4 (positions relative to the bootstrap intervals)
    pos = lambda k, c: "above" if k > c[1] else ("below" if k < c[0] else "inside")  # noqa: E731
    g, w = T1["gas/adwin/tinyol"], T1["cwru/adwin/tinyol"]
    kk = lambda dev, d: rows[(dev, d, "adwin", "tinyol")]["kappa_nd0"]  # noqa: E731
    assert pos(kk("esp", "gas"), g["g0_ci"]) == pos(kk("esp", "gas"), g["g1_ci"]) == "above"
    assert pos(kk("orin", "gas"), g["g0_ci"]) == pos(kk("orin", "gas"), g["g1_ci"]) == "below"
    assert pos(kk("esp", "cwru"), w["g0_ci"]) == pos(kk("esp", "cwru"), w["g1_ci"]) == "above"
    assert pos(kk("orin", "cwru"), w["g0_ci"]) == "inside" and pos(kk("orin", "cwru"), w["g1_ci"]) == "below"
    # same claims with the interval of kappa itself (kAdTin*lo/hi, from the recorded E_d and E_u CIs)
    kl = lambda dev, d: NUM[f"kAdTin{d}{dev}lo"]["value"]  # noqa: E731
    kh = lambda dev, d: NUM[f"kAdTin{d}{dev}hi"]["value"]  # noqa: E731
    assert kl("esp", "gas") > max(g["g0_ci"][1], g["g1_ci"][1])
    assert kh("orin", "gas") < min(g["g0_ci"][0], g["g1_ci"][0])
    assert kl("esp", "cwru") > w["g0_ci"][1]  # above the kappa*_0 interval
    assert kl("esp", "cwru") < w["g1_ci"][1] < kh("esp", "cwru")  # overlaps the kappa*_1 interval
    assert w["g0_ci"][0] < kl("orin", "cwru") and kh("orin", "cwru") < w["g0_ci"][1]
    assert kh("orin", "cwru") < w["g1_ci"][0]
    gw = T2["esp/gas"]["windows"]["128"]["kappa_tinyol"], T2["orin/gas"]["windows"]["1116"]["kappa_tinyol"]
    assert all(pos(x, g["g0_ci"]) == "inside" for x in gw)
    for (dev, d, det, s_), k in rows.items():
        if det == "ph":
            c = T1[f"{d}/{det}/{s_}"]
            assert k["kappa_nd0"] < min(c["g0_ci"][0], c["g1_ci"][0])
    put("kSpreadAll", max(NUM[k]["value"] for k in NUM if k.startswith("kWinSpread")),
        "max kWinSpread", lambda v: f"{v:.1f}")
    put("bootB", 10000, "explore_robustness.py B", lambda v: f"{v:,}")
    body = "\n".join([
        r"\begin{tabular}{@{}llrrrrll@{}}",
        r"\toprule",
        r" & & \multicolumn{3}{c}{$\kappa$ at window length $n$} & $\kappa$ & \multicolumn{2}{c}{Threshold, estimate [95\,\% CI]} \\",
        r"\cmidrule(lr){3-5}\cmidrule(l){7-8}",
        r"Data & Device & 128 & 512 & hold-out & measured & $\kappa^*_0$ & $\kappa^*_1$ \\",
        r"\midrule", *out, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_kappawin.tex").write_text(body + "\n")
    return T1


def tab_budget():
    X = load(XR)["T3_budget_per_1000"]
    out = []
    share = []
    for d in DS:
        for i, s in enumerate(STRAT):
            b = X[f"{d}/{s}"]
            out.append(f"{DSN[d] if i == 0 else ''} & {STN[s]} & {sig(b['infer'], 3)} & {sig(b['ph'], 2)} & "
                       f"{sig(b['adwin'], 3)} & {sig(b['upd_ph'], 3)} & {sig(b['upd_adwin'], 3)} & "
                       f"{sig(b['upd_periodic500'], 3)} \\\\")
            share.append((d, (b["upd_ph"] + b["ph"]) / b["infer"], (b["upd_periodic500"]) / b["infer"]))
        if d == DS[0]:
            out.append(r"\midrule")
    for d in DS:
        put(f"budgetTrigMax{d}pct", 100 * max(a for dd, a, _ in share if dd == d),
            f"XR T3 {d} (PH + updates under PH)/inference", lambda v: f"{v:.0f}")
        put(f"budgetPerMax{d}pct", 100 * max(c for dd, _, c in share if dd == d),
            f"XR T3 {d} periodic500 updates/inference", lambda v: f"{v:.0f}")
    body = "\n".join([
        r"\begin{tabular}{@{}llrrrrrr@{}}",
        r"\toprule",
        r" & & & \multicolumn{2}{c}{Detector} & \multicolumn{3}{c}{Updates, by policy} \\",
        r"\cmidrule(lr){4-5}\cmidrule(l){6-8}",
        r"Data & Strategy & Inference & PH & ADWIN & PH-triggered & ADWIN-triggered & Every 500 \\",
        r"\midrule", *out, r"\bottomrule", r"\end{tabular}"])
    (OUT_T / "tab_budget.tex").write_text(body + "\n")


# ---------------------------------------------------------------- supplementary tables
CAL = ROOT / "05_measurements/esp32s3_calibration/calib.json"


def supp_tables(rows):
    # Supplementary table 1: full kappa table, both devices, n_d in {0,1}
    out = []
    for d in DS:
        for det in DET:
            for s in STRAT:
                e = J[("esp", d)]["kappa"][f"{det}/{s}"]
                o = J[("orin", d)]["kappa"][f"{det}/{s}"]
                out.append(f"{DSN[d]} & {DETN[det]}/{STN[s]} & {m(e['kappa_nd0'], 3)} & {m(o['kappa_nd0'], 3)} & "
                           f"{m(e['kappa_nd1'], 3)} & {m(o['kappa_nd1'], 3)} & {m(e['kappa_star_g0'], 3)} & "
                           f"{m(e['kappa_star_g1'], 3)} \\\\")
        if d == DS[0]:
            out.append(r"\midrule")
    (OUT_T / "supp_kappa.tex").write_text("\n".join([
        r"\begin{tabular}{@{}llrrrrrr@{}}", r"\toprule",
        r" & & \multicolumn{2}{c}{$\kappa$, $n_d=0$} & \multicolumn{2}{c}{$\kappa$, $n_d=1$} & & \\",
        r"\cmidrule(lr){3-4}\cmidrule(lr){5-6}",
        r"Data & Detector/strategy & ESP32-S3 & Orin & ESP32-S3 & Orin & $\kappa^*_0$ & $\kappa^*_1$ \\",
        r"\midrule", *out, r"\bottomrule", r"\end{tabular}"]) + "\n")
    # Supplementary table 2: model-check variants
    with open(HR / "model_check.csv") as f:
        cr = list(csv.DictReader(f))
    v = load(HR / "model_check.json")["verdict"]
    out = []
    for var, lab in [("gamma1", r"$\gamma=1$"), ("nd1", r"$n_d=1$")]:
        for d in DS:
            for s in STRAT:
                for det in DET:
                    r = next(x for x in cr if x["variant"] == var and x["dataset"] == d and x["strategy"] == s
                             and x["detector"] == det)
                    yes = "yes" if r["same_side"] == "True" else "no"
                    ps = "yes" if r["pass"] == "True" else "no"
                    out.append(f"{lab} & {DSN[d]} & {STN[s]} & {DETN[det]} & {float(r['rho_pred']):.3f} & "
                               f"{float(r['rho_emp']):.3f} & {100*float(r['rel_err']):.0f} & {yes} & {ps} \\\\")
            put(f"mcPass{var}{d}", v[f"{var}/{d}"]["passed"], f"HR/model_check.json verdict.{var}/{d}.passed", str)
        out.append(r"\midrule")
    out = out[:-1]
    (OUT_T / "supp_modelcheck.tex").write_text("\n".join([
        r"\begin{tabular}{@{}lllcrrrcc@{}}", r"\toprule",
        r"Variant & Data & Strategy & Detector & $\rho_\mathrm{pred}$ & $\rho_\mathrm{emp}$ & Rel.\ err.\ (\%) & Same side & Pass \\",
        r"\midrule", *out, r"\bottomrule", r"\end{tabular}"]) + "\n")
    # Supplementary table 3: calibration and supply-sag sensitivity
    c = load(CAL)
    out = []
    for pt in c["points"]:
        lab = {"open": "Open circuit", "220R": r"220\,$\Omega$", "110R": r"110\,$\Omega$ (2 $\times$ 220)"}[pt["label"]]
        out.append(f"{lab} & {pt['I_nom_mA']:.3f} & {pt['I_true_mA']:.3f} & {pt['resid_mA']:.3f} \\\\".replace("-", "$-$"))
    (OUT_T / "supp_calib.tex").write_text("\n".join([
        r"\begin{tabular}{@{}lrrr@{}}", r"\toprule",
        r"Point & Sensor (mA) & Reference (mA) & Residual (mA) \\", r"\midrule", *out,
        r"\bottomrule", r"\end{tabular}"]) + "\n")
    put("calGain", c["gain"], "CAL gain", lambda x: f"{x:.4f}")
    put("calRshunt", 1000 * c["rshunt_eff_ohm"], "CAL rshunt_eff_ohm (mOhm)", lambda x: f"{x:.2f}")
    put("calOffset", 1e6 * c["ioffset_A"], "CAL ioffset_A (uA)", lambda x: f"{x:.0f}")
    put("calResid", c["resid_max_mA"], "CAL resid_max_mA", lambda x: f"{x:.2f}")
    out = []
    lab = {"E_u_head_only": r"$\Eu$ head-only", "E_u_tinyol": r"$\Eu$ TinyOL", "E_u_replay": r"$\Eu$ replay",
           "E_i": r"$\Ei$", "E_d_ph": r"$\Ed$ PH", "E_d_adwin": r"$\Ed$ ADWIN"}
    ch = []
    for d in DS:
        sg = load(E2 / f"{d}3/sensitivity_vbus_sag.json")
        for k in ["E_u_head_only", "E_u_tinyol", "E_u_replay", "E_i", "E_d_ph", "E_d_adwin"]:
            q = sg["q"][k]
            neg = lambda x: f"{x:.2f}".replace("-", "$-$")  # noqa: E731
            out.append(f"{DSN[d]} & {lab[k]} & {neg(q['net_change_pct'])} & {neg(q['gross_change_pct'])} \\\\")
            ch.append(abs(q["net_change_pct"]))
        for a, b in [("ratio_tinyol_over_head_primary", "ratio_tinyol_over_head_corrected"),
                     ("ratio_replay_over_head_primary", "ratio_replay_over_head_corrected")]:
            ch_r = abs(sg[b] / sg[a] - 1) * 100
            put(f"sag{a.split('_')[1]}{d}pct", ch_r, f"E2/{d}3 sensitivity_vbus_sag {b}/{a}", lambda x: f"{x:.2f}")
    rch, kch = [], []
    for d in DS:
        sg = load(E2 / f"{d}3/sensitivity_vbus_sag.json")
        for x in ["tinyol", "replay"]:
            rch.append(abs(sg[f"ratio_{x}_over_head_corrected"] / sg[f"ratio_{x}_over_head_primary"] - 1) * 100)
        kch += [abs(sg["kappa_nd0_corrected"][k] / sg["kappa_nd0_primary"][k] - 1) * 100 for k in sg["kappa_nd0_primary"]]
    put("sagRatioMaxpct", max(rch), "E2/*3 sensitivity_vbus_sag ratios corrected/primary", lambda x: f"{x:.2f}")
    put("sagKappaMaxpct", max(kch), "E2/*3 sensitivity_vbus_sag kappa_nd0 corrected/primary", lambda x: f"{x:.2f}")
    put("sagNetMinpct", min(ch), "E2/*3 sensitivity_vbus_sag q.*.net_change_pct", lambda x: f"{x:.1f}")
    put("sagNetMaxpct", max(ch), "E2/*3 sensitivity_vbus_sag q.*.net_change_pct", lambda x: f"{x:.1f}")
    (OUT_T / "supp_sag.tex").write_text("\n".join([
        r"\begin{tabular}{@{}llrr@{}}", r"\toprule",
        r"Data & Quantity & Net change (\%) & Gross change (\%) \\", r"\midrule", *out,
        r"\bottomrule", r"\end{tabular}"]) + "\n")


# ---------------------------------------------------------------- figures
plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#555555", "axes.linewidth": 0.6, "grid.color": "#dddddd", "grid.linewidth": 0.5,
})


def fig_energy():
    ops = [("E_infer_unit_net_mJ", r"$E_i$"), ("E_detect_unit_net_mJ", r"$E_d$ PH"),
           ("E_adwin_unit_net_mJ", r"$E_d$ ADWIN")] + [(s, rf"$E_u$ {STN[s]}") for s in STRAT]
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.3), sharey=True)
    for ax, d in zip(axes, DS):
        j = J[("esp", d)]
        for i, (k, lab) in enumerate(ops):
            if k in STRAT:
                mval, (lo, hi) = j["strategies"][k]["E_u_net_mJ_mean"], j["strategies"][k]["E_u_ci"]
            else:
                mval, (lo, hi) = j[k]["mean"], j[k]["ci"]
            ax.plot([i, i], [lo, hi], color=DEV_COLOR["esp"], lw=2, solid_capstyle="round")
            ax.plot(i, mval, DEV_MARK["esp"], ms=5, color=DEV_COLOR["esp"], mec="white", mew=1)
        ax.set_yscale("log")
        ax.set_xticks(range(len(ops)))
        ax.set_xticklabels([lab for _, lab in ops], rotation=30, ha="right")
        ax.set_title(DSN[d])
        ax.grid(axis="y", which="major")
    axes[0].set_ylabel("Net energy per unit (mJ)")
    fig.tight_layout()
    fig.savefig(OUT_F / "fig_energy.pdf", metadata={"CreationDate": None, "Creator": "Matplotlib", "Producer": None})
    plt.close(fig)


def fig_ratios(r):
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.3))
    for ax, key, title in [(axes[0], "rep", r"$E_u$ replay / $E_u$ head-only"),
                           (axes[1], "tin", r"$E_u$ TinyOL / $E_u$ head-only")]:
        for yi, d in enumerate(DS):
            for off, dev in [(0.12, "esp"), (-0.12, "orin")]:
                v = r[(dev, d)]
                lo, hi = v[key + "_ci"]
                y = yi + off
                ax.plot([lo, hi], [y, y], color=DEV_COLOR[dev], lw=2, solid_capstyle="round")
                ax.plot(v[key], y, DEV_MARK[dev], ms=5, color=DEV_COLOR[dev], mec="white", mew=1,
                        label=DEVN[dev] if yi == 0 else None)
        ax.set_yticks(range(len(DS)))
        ax.set_yticklabels([DSN[d] for d in DS])
        ax.set_ylim(-0.6, len(DS) - 0.4)
        ax.set_title(title)
        ax.grid(axis="x")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    fig.savefig(OUT_F / "fig_ratios.pdf", metadata={"CreationDate": None, "Creator": "Matplotlib", "Producer": None})
    plt.close(fig)


def fig_kappa(rows, T1):
    cells = [(det, s) for det in DET for s in STRAT]
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.9), sharey=True)
    for ax, d in zip(axes, DS):
        for i, (det, s) in enumerate(cells):
            k0 = rows[("esp", d, det, s)]
            lo, hi = T1[f"{d}/{det}/{s}"]["g0_ci"]
            ax.fill_between([i - 0.3, i + 0.3], [max(lo, 1e-7)] * 2, [hi] * 2, color="#cccccc", lw=0,
                            label=r"95% CI of $\kappa^*_0$" if i == 0 else None)
            ax.plot([i - 0.3, i + 0.3], [k0["kappa_star_g0"]] * 2, color="#333333", lw=1.5,
                    label=r"$\kappa^*_0$ (model)" if i == 0 else None)
            ax.plot([i - 0.3, i + 0.3], [k0["kappa_star_g1"]] * 2, color="#333333", lw=1, ls=":",
                    label=r"$\kappa^*_1$ (model)" if i == 0 else None)
            for off, dev in [(-0.1, "esp"), (0.1, "orin")]:
                ax.plot(i + off, rows[(dev, d, det, s)]["kappa_nd0"], DEV_MARK[dev], ms=5,
                        color=DEV_COLOR[dev], mec="white", mew=1, label=DEVN[dev] if i == 0 else None)
        ax.set_yscale("log")
        ax.set_xticks(range(len(cells)))
        ax.set_xticklabels([f"{DETN[det]}/{STN[s]}" for det, s in cells], rotation=30, ha="right")
        ax.set_title(DSN[d])
        ax.grid(axis="y", which="major")
    axes[0].set_ylabel(r"$\kappa = E_d/E_u$ ($n_d=0$)")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=5, frameon=False, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(OUT_F / "fig_kappa.pdf", metadata={"CreationDate": None, "Creator": "Matplotlib", "Producer": None})
    plt.close(fig)


# ---------------------------------------------------------------- numbers.tex
def write_numbers():
    def macro_name(k):
        # LaTeX macro names: letters only
        k = k.replace("_", "")
        digits = {"0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four",
                  "5": "Five", "6": "Six", "7": "Seven", "8": "Eight", "9": "Nine"}
        return "N" + "".join(digits.get(c, c) for c in k)

    lines = ["% generated by make_tables_figures.py -- do not edit"]
    for k, v in sorted(NUM.items()):
        t = v["text"]
        t = f"\\ensuremath{{{t}}}" if "times" in t else t
        lines.append(f"\\newcommand{{\\{macro_name(k)}}}{{{t}}}")
        v["macro"] = macro_name(k)
    (OUT_T / "numbers.tex").write_text("\n".join(lines) + "\n")
    (OUT_T / "numbers.json").write_text(json.dumps(NUM, indent=1, default=float))


def main():
    OUT_T.mkdir(parents=True, exist_ok=True)
    OUT_F.mkdir(parents=True, exist_ok=True)
    tab_energy()
    tab_eta()
    r = ratios()
    orin_limits()
    rows = kappa()
    T1 = tab_kappawin(rows)
    tab_budget()
    supp_tables(rows)
    tab_timepower()
    tab_flash()
    macs()
    infer_time_ratio()
    tab_modelcheck()
    h3()
    rho_no_ed()
    fig_energy()
    fig_ratios(r)
    fig_kappa(rows, T1)
    write_numbers()
    print(f"{len(NUM)} numbers; tables -> {OUT_T.relative_to(ROOT)}, figures -> {OUT_F.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
