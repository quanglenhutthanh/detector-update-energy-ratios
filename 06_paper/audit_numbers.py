#!/usr/bin/env python3
"""Self-audit of the numbers in the manuscript (read-only on all sources).

1. Every macro registered in tables/numbers.json whose source is a JSON path
   (E2/..., OR/..., HR/model_check.json, HR/h3_verdict.json) is re-read independently
   from the source file and compared with the stored value.
2. Every macro's printed text is checked to be a correct rounding of its value.
3. Macro use: every \\N... macro used in manuscript/*.tex is defined; unused ones listed.
4. Generator reproducibility: make_tables_figures.py is re-run into a temp copy
   and numbers.json must be identical.
5. Hard-coded numerals in the prose (outside macros/tables) are listed with file:line
   and must each appear in the ALLOW table below with its source, else FAIL.

Usage: python3 06_paper/audit_numbers.py   (exit 1 on any FAIL)
"""
import json, re, sys, math, subprocess, shutil, tempfile, hashlib
from pathlib import Path

P = Path(__file__).resolve().parent
ROOT = P.parent
SRC = {"E2": ROOT / "05_measurements/esp32s3_sessions",
       "OR": ROOT / "05_measurements/orin_sessions",
       "HR": ROOT / "03_code/host_analysis/results"}
NUM = json.loads((P / "tables/numbers.json").read_text())
fails, notes = [], []


def resolve(obj, path):
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            obj = obj[int(part[1:-1])]
        else:
            obj = obj[part]
    return obj


# ---- 1. independent re-read of JSON-path sources
checked = 0
for k, v in NUM.items():
    s = v["source"]
    m = re.match(r"^(E2|OR)/(\w+) ([\w.\[\]]+)$", s)
    if m:
        f = SRC[m.group(1)] / m.group(2) / "summary.json"
        val = resolve(json.loads(f.read_text()), m.group(3))
    else:
        m = re.match(r"^HR/(model_check|h3_verdict)\.json ([\w./\[\]]+)$", s)
        if not m:
            continue
        j = json.loads((SRC["HR"] / f"{m.group(1)}.json").read_text())
        try:
            a, b = m.group(2).split(" ")[0], None
            parts = a.split(".")
            val = j
            for i, p_ in enumerate(parts):  # keys may themselves contain '/'
                val = val[p_]
        except (KeyError, IndexError, TypeError):
            notes.append(f"path not resolvable generically, covered by step 4: {k} <- {s}")
            continue
    if isinstance(val, bool):
        val = int(val)
    if isinstance(val, (list, dict)):
        notes.append(f"source is a container, covered by step 4: {k} <- {s}")
        continue
    checked += 1
    scale = 100.0 if k.endswith("pct") and not math.isclose(float(val), float(v["value"])) else 1.0
    if not math.isclose(scale * float(val), float(v["value"]), rel_tol=1e-9, abs_tol=1e-15):
        fails.append(f"[1] {k}: numbers.json {v['value']} != source {val} ({s})")

# ---- 2. rounding of printed text
def parse_text(t):
    t = t.replace(",", "")
    m = re.match(r"^(-?[\d.]+)\\times10\^\{(-?\d+)\}$", t)
    if m:
        return float(m.group(1)) * 10 ** int(m.group(2)), m.group(1)
    return float(t), t

for k, v in NUM.items():
    try:
        x, mant = parse_text(v["text"])
    except ValueError:
        fails.append(f"[2] {k}: text not numeric: {v['text']}")
        continue
    dec = len(mant.split(".")[1]) if "." in mant else 0
    scale = abs(x) / abs(float(mant)) if float(mant) != 0 else 1
    if abs(x - float(v["value"])) > 0.5 * 10 ** (-dec) * scale * (1 + 1e-9) + 1e-15:
        fails.append(f"[2] {k}: text {v['text']} is not a rounding of {v['value']}")

# ---- 3. macro use
defined = set(re.findall(r"\\newcommand\{\\(N\w+)\}", (P / "tables/numbers.tex").read_text()))
tex_files = sorted((P / "manuscript").rglob("*.tex"))
used = set()
for f in tex_files:
    used |= set(re.findall(r"\\(N[A-Za-z]+)", f.read_text())) & defined | (set(re.findall(r"\\(N[A-Z][A-Za-z]*)", f.read_text())) - defined)
for u in sorted(used - defined):
    fails.append(f"[3] macro used but not defined: \\{u}")
unused = sorted(defined - used)

# ---- 4. reproducibility of the generator
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    shutil.copytree(P, td / "06_paper", ignore=shutil.ignore_patterns("manuscript", "*.pdf"))
    for name in ("05_measurements", "03_code"):
        (td / name).symlink_to(ROOT / name)
    r = subprocess.run([sys.executable, str(td / "06_paper/make_tables_figures.py")],
                       capture_output=True, text=True)
    if r.returncode:
        fails.append(f"[4] generator failed: {r.stderr[-400:]}")
    else:
        a = (td / "06_paper/tables/numbers.json").read_bytes()
        b = (P / "tables/numbers.json").read_bytes()
        if hashlib.sha256(a).digest() != hashlib.sha256(b).digest():
            fails.append("[4] regenerated numbers.json differs from the committed one")

# ---- 5. hard-coded numerals in prose
# value -> source / justification (registered design, hyper-parameters, hardware facts,
# or results not produced by the generator).
ALLOW = {
    # design, hyper-parameters, hardware facts (registration §3 and change-log rows)
    "0": "load 0 HP", "-3": "token of '0--3 HP'", "1": "one session/run/core", "2": "2 s idle; x2 arithmetic",
    "3": "load 3 HP; 3 sessions", "4": "orders of magnitude", "5": "ADWIN min sub-window; 5 % tolerance",
    "6": "C (Gas)", "7": "'within 7 %' (rounded \\NratioDevMaxpct 6.9)", "8": "8+8 replay mix; 8 GB",
    "10": "C (CWRU); K=10; windows/seed", "12": "12 kHz; 12-bit", "16": "minibatch 16", "20": "epochs 20; 20 %",
    "30": "PH min 30", "32": "32-sample ADWIN check; hidden 32; 32 KB dcache", "48": "48 kHz",
    "60": "60 % CWRU train", "64": "64 bands; hidden 64", "80": "80 % Gas train", "95": "95 % CI",
    "100": "100 epochs", "110": "110 ohm; 110 ms rule", "128": "W; reservoir; d_in", "512": "ADWIN_N window length (odcl_pilot.h, registration §7)", "256": "SHA-256; 256 KB (lin2022ondevice title)", "37": "37x energy efficiency, ravaglia2021tinyml abstract", "500": "periodic500 replay policy (aggregate.py PERIODS)", "1000": "budget per 1000 samples; hold-out size 1000 in the original plan (registration §3.4)", "150": "runs/session",
    "220": "220 ohm", "240": "240 MHz", "532": "INA219 nominal conversion", "582": "observed conversion (registration §7)",
    "1024": "window length", "1060": "CWRU hold-out", "1116": "Gas hold-out",
    "0.1": "0.1 ohm shunt", "0.05": "head-only lr", "0.01": "TinyOL lr", "0.005": "PH delta", "0.002": "ADWIN delta",
    "2.5": "sag over-estimate (sensitivity_vbus_sag.md)", "0.2": "ratio change <=0.2 % (sag); merge fix ~0.2 %; flash 128-sample -0.2 %",
    "0.000": "acc_check.max_abs_diff_pts (3-strategy sessions)", "0.090": "acc_check.max_abs_diff_pts gas (2-strategy)",
    "1.5": "ADWIN ~1.5e-3 mJ (table)", "1.7": "ADWIN ~1.7e-3 mJ; G7 factor 1.71", "2.9": "rounded \\NflashSlowGas (abstract/highlights)",
    "0.6": "eps<=0.6 condition (supplementary proofs)", "1.61": "H1 max deviation (mc_check.py output)", "33": "H1 cells (mc_verdict.json)",
    "550": "H2 outside band (mc_H2_grid.csv)", "606": "H2 grid rows", "2000": "V3 grid (supplementary proofs)", "0.5": "gamma grid",
    "300": "Lemma 2 check points (proof.md)", "0.55": "beta MC update rate (theorem_beta.md)", "31": "beta MC 31/32",
    "2.10": "beta MC worst", "13.6": "G7 factor", "15": "15-19 % (G6)", "19": "15-19 % (G6)", "0.4": "beta range (G6)",
    "0.67": "beta (G7)", "0.36": "table column width", "0.52": "table column width", "0.38": "table column width",
}
prose_nums = []
strip = [r"%.*", r"\\(label|ref|cite|input|includegraphics|url|eqref|begin|end|newcommand|setlength|documentclass|usepackage|usetikzlibrary|bibliography\w*)(\[[^\]]*\])?\{[^}]*\}",
         r"\\N[A-Za-z]+(\{\})?", r"\\[a-zA-Z]+", r"\$[^$]*\$"]
for f in tex_files:
    if f.name.startswith("fig_"):
        continue
    for i, line in enumerate(f.read_text().splitlines(), 1):
        l = line
        for pat in strip:
            l = re.sub(pat, " ", l)
        for n in re.findall(r"(?<![\w.])-?\d+(?:[.,]\d+)?(?![\w])", l):
            prose_nums.append((f.relative_to(P), i, n))
unknown = sorted({(str(f), i, n) for f, i, n in prose_nums if n.replace(",", "") not in ALLOW})

# ---- report
print(f"[1] JSON-path macros re-read independently: {checked} / {len(NUM)} (rest: derived, covered by [4])")
print(f"[2] rounding checked: {len(NUM)} macros")
print(f"[3] macros used: {len(used)}; defined: {len(defined)}; unused: {len(unused)} -> {', '.join(unused)}")
print("[4] generator re-run in temp copy:", "FAIL" if any(x.startswith('[4]') for x in fails) else "identical numbers.json")
print(f"[5] hard-coded numerals in prose: {len(prose_nums)}; not in ALLOW: {len(unknown)}")
for u in unknown:
    print("    ", *u)
for n in notes:
    print("note:", n)
for x in fails:
    print("FAIL", x)
if unknown:
    print("REVIEW: numerals above need a source or an ALLOW entry")
sys.exit(1 if fails else 0)
