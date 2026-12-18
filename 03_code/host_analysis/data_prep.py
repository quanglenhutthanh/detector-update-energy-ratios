"""Host analysis — dataset loaders (UCI Gas Sensor Array Drift #224, CWRU 12k drive-end).

Design fixed in the registration (registration/) §3.1 (+ deviation log §7).
"""
import hashlib
import os
import numpy as np
import scipy.io as sio
from scipy import signal

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RAW = os.path.join(ROOT, "04_data", "raw")

# ----------------------------------------------------------------------------- Gas
GAS_DIR = os.path.join(RAW, "uci_gas", "Dataset")


def load_gas():
    """returns X (n,128) float64, y (n,) int in 0..5, batch (n,) int in 1..10, file order preserved"""
    X, y, b = [], [], []
    for k in range(1, 11):
        with open(os.path.join(GAS_DIR, f"batch{k}.dat")) as f:
            for line in f:
                tok = line.split()
                if not tok:
                    continue
                y.append(int(tok[0].split(";")[0]) - 1)
                row = np.zeros(128)
                for t in tok[1:]:
                    i, v = t.split(":")
                    row[int(i) - 1] = float(v)
                X.append(row)
                b.append(k)
    return np.array(X), np.array(y), np.array(b)


# ----------------------------------------------------------------------------- CWRU
CWRU_DIR = os.path.join(RAW, "cwru")
# class -> file numbers for loads 0,1,2,3 HP (12k drive-end; normal baseline is 48k)
CWRU_FILES = {
    "normal": [97, 98, 99, 100],
    "IR007": [105, 106, 107, 108], "B007": [118, 119, 120, 121], "OR007@6": [130, 131, 132, 133],
    "IR014": [169, 170, 171, 172], "B014": [185, 186, 187, 188], "OR014@6": [197, 198, 199, 200],
    "IR021": [209, 210, 211, 212], "B021": [222, 223, 224, 225], "OR021@6": [234, 235, 236, 237],
}
CWRU_CLASSES = list(CWRU_FILES.keys())
WIN = 1024
NBANDS = 64


def load_cwru_signal(num):
    m = sio.loadmat(os.path.join(CWRU_DIR, f"{num}.mat"))
    key = f"X{num:03d}_DE_time"
    x = m[key].ravel().astype(np.float64)
    if num in (97, 98, 99, 100):  # 48 kHz normal baseline -> 12 kHz (registration §7)
        x = signal.decimate(x, 4, ftype="fir", zero_phase=True)
    return x


def windows(x):
    n = len(x) // WIN
    return x[: n * WIN].reshape(n, WIN)  # stride = WIN (no overlap)


def fft_features(W):
    """64 log band energies of the one-sided spectrum (bins 1..512, 8 bins/band)"""
    P = np.abs(np.fft.rfft(W * np.hanning(WIN), axis=1)) ** 2
    P = P[:, 1:513].reshape(len(W), NBANDS, 8).mean(axis=2)
    return np.log10(P + 1e-12)


def load_cwru():
    """returns dict with raw windows, features, labels, load, file number, window index-in-file"""
    raw, F, y, load, fnum, widx = [], [], [], [], [], []
    for c, nums in CWRU_FILES.items():
        for L, num in enumerate(nums):
            W = windows(load_cwru_signal(num))
            raw.append(W)
            F.append(fft_features(W))
            y += [CWRU_CLASSES.index(c)] * len(W)
            load += [L] * len(W)
            fnum += [num] * len(W)
            widx += list(range(len(W)))
    return dict(raw=np.vstack(raw), X=np.vstack(F), y=np.array(y), load=np.array(load),
                fnum=np.array(fnum), widx=np.array(widx))


def cwru_split(d, frac_train=0.6):
    """base-train mask: first 60 % (contiguous) windows of each load-0 file; stream = rest of load 0 + loads 1..3"""
    train = np.zeros(len(d["y"]), bool)
    for num in np.unique(d["fnum"][d["load"] == 0]):
        idx = np.where(d["fnum"] == num)[0]
        n_tr = int(np.floor(frac_train * len(idx)))
        train[idx[:n_tr]] = True
    return train


def sha1_rows(A):
    return [hashlib.sha1(np.ascontiguousarray(r).tobytes()).hexdigest() for r in A]
