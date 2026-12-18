"""CWRU leakage audit (registration §3.1 (i)–(iv)).

(i)   base-train and stream window indices are disjoint per file (no overlapping cuts)
(ii)  exact duplicate windows (SHA-1 of raw float64 bytes) anywhere in the set
(iii) max |Pearson r| between base-train and stream windows of the same file (threshold 0.999)
(iv)  cross-file duplication: does a raw fragment of file A occur verbatim in file B? (all pairs);
      plus multi-variable .mat files (e.g. 99.mat also carries X098_DE_time)
Writes results/leakage_cwru.json and prints a verdict.
"""
import json
import os
import numpy as np
import scipy.io as sio
from data_prep import CWRU_DIR, CWRU_FILES, load_cwru, cwru_split, sha1_rows, load_cwru_signal, WIN

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)


def main():
    d = load_cwru()
    tr = cwru_split(d)
    rep = {}
    # (i)
    overlap = 0
    for num in np.unique(d["fnum"]):
        m = d["fnum"] == num
        a, b = set(d["widx"][m & tr]), set(d["widx"][m & ~tr])
        overlap += len(a & b)
    rep["i_index_overlap_train_stream"] = int(overlap)
    rep["window_stride_equals_length"] = True  # by construction in data_prep.windows (reshape, no overlap)
    # (ii)
    h = sha1_rows(d["raw"])
    uniq = len(set(h))
    rep["ii_n_windows"] = len(h)
    rep["ii_exact_duplicate_windows"] = len(h) - uniq
    # (iii)
    def zn(A):
        A = A - A.mean(1, keepdims=True)
        return A / (np.linalg.norm(A, axis=1, keepdims=True) + 1e-12)
    worst = []
    for num in np.unique(d["fnum"][d["load"] == 0]):
        m = d["fnum"] == num
        A, B = zn(d["raw"][m & tr]), zn(d["raw"][m & ~tr])
        C = np.abs(A @ B.T)
        # reference: correlation among train windows themselves (off-diagonal)
        CA = np.abs(A @ A.T)
        np.fill_diagonal(CA, 0)
        worst.append(dict(file=int(num), max_r_train_stream=float(C.max()), max_r_within_train=float(CA.max())))
    rep["iii_same_file_corr"] = worst
    rep["iii_any_above_0.999"] = any(w["max_r_train_stream"] > 0.999 for w in worst)
    # (iv) cross-file verbatim fragments
    rng = np.random.default_rng(0)
    nums = [n for v in CWRU_FILES.values() for n in v]
    sig = {n: load_cwru_signal(n) for n in nums}
    raw_sig = {}
    for n in nums:  # undecimated originals for exact matching
        raw_sig[n] = sio.loadmat(os.path.join(CWRU_DIR, f"{n}.mat"))[f"X{n:03d}_DE_time"].ravel()
    dup_pairs = []
    for a in nums:
        x = raw_sig[a]
        frags = [x[s:s + 64] for s in rng.integers(0, len(x) - 64, 5)]
        for b in nums:
            if a == b:
                continue
            y = raw_sig[b]
            hits = 0
            for f in frags:
                cand = np.nonzero(y == f[0])[0]
                cand = cand[cand + 64 <= len(y)]
                if any(np.array_equal(y[c:c + 64], f) for c in cand):
                    hits += 1
            if hits:
                dup_pairs.append(dict(a=a, b=b, fragments_found=hits))
    rep["iv_cross_file_verbatim_pairs"] = dup_pairs
    multi = {}
    for n in nums:
        ks = [k for k in sio.loadmat(os.path.join(CWRU_DIR, f"{n}.mat")) if k.endswith("_DE_time")]
        if len(ks) > 1:
            multi[n] = ks
    rep["iv_multi_variable_files"] = multi
    # same-length suspicious pairs, near-identical check on aligned prefix
    near = []
    for a in nums:
        for b in nums:
            if a < b and len(raw_sig[a]) == len(raw_sig[b]):
                r = np.corrcoef(raw_sig[a][:100000], raw_sig[b][:100000])[0, 1]
                near.append(dict(a=a, b=b, r_prefix=float(r)))
    rep["iv_equal_length_pairs_corr"] = near
    rep["verdict_leakage_free"] = (overlap == 0 and rep["ii_exact_duplicate_windows"] == 0
                                   and not rep["iii_any_above_0.999"] and not dup_pairs)
    json.dump(rep, open(os.path.join(OUT, "leakage_cwru.json"), "w"), indent=2)
    print(json.dumps({k: v for k, v in rep.items() if k != "iii_same_file_corr"}, indent=1))
    print("max r train-stream:", max(w["max_r_train_stream"] for w in worst),
          " max r within-train:", max(w["max_r_within_train"] for w in worst))


if __name__ == "__main__":
    main()
