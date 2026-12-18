"""Host analysis — frozen backbone + CL strategies + drift detectors + update policies.

All hyper-parameters are fixed by the registration (registration/) §3.2–3.3. Supervised (labelled, prequential) CL only — no TTA.
The same arithmetic is ported to C in 03_code/esp32s3/common/odcl_core.h (parity test: test_c_parity.py).
"""
import math
import warnings
import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.neural_network import MLPClassifier

W_WIN = 128          # labelled window used by every update
HEAD_LR, HEAD_EPOCHS, HEAD_BS = 0.05, 20, 16
TINYOL_LR = 0.01
REPLAY_K = 128


# ----------------------------------------------------------------------------- backbone
class Backbone:
    """MLP d_in -> 64 -> 32 (ReLU), trained once on the source domain, then frozen."""

    def __init__(self, Xtr, ytr, n_classes, seed, epochs=100):
        clf = MLPClassifier(hidden_layer_sizes=(64, 32), activation="relu", solver="sgd",
                            learning_rate_init=0.05, momentum=0.9, batch_size=32, max_iter=epochs,
                            alpha=1e-4, random_state=seed, shuffle=True, early_stopping=False,
                            n_iter_no_change=10 ** 9, tol=0.0)
        # make sure every class has an output unit even if absent in training data
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            clf.fit(Xtr, ytr)
        if len(clf.classes_) != n_classes:
            raise ValueError("source domain must contain all classes")
        self.W1, self.b1 = clf.coefs_[0], clf.intercepts_[0]
        self.W2, self.b2 = clf.coefs_[1], clf.intercepts_[1]
        self.Wh, self.bh = clf.coefs_[2].copy(), clf.intercepts_[2].copy()
        self.n_classes = n_classes

    def features(self, X):
        h = np.maximum(X @ self.W1 + self.b1, 0)
        return np.maximum(h @ self.W2 + self.b2, 0)


def softmax(z):
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


class Head:
    def __init__(self, W, b):
        self.W, self.b = W.copy(), b.copy()

    def predict(self, Z):
        return np.argmax(Z @ self.W + self.b, axis=-1)

    def sgd_step(self, Z, y, lr):
        P = softmax(Z @ self.W + self.b)
        P[np.arange(len(y)), y] -= 1.0
        P /= len(y)
        self.W -= lr * (Z.T @ P)
        self.b -= lr * P.sum(axis=0)


# ----------------------------------------------------------------------------- strategies
def update_head_only(head, Zw, yw, rng, **_):
    n = len(yw)
    for _ in range(HEAD_EPOCHS):
        perm = rng.permutation(n)
        for s in range(0, n, HEAD_BS):
            i = perm[s:s + HEAD_BS]
            head.sgd_step(Zw[i], yw[i], HEAD_LR)


def update_tinyol(head, Zw, yw, rng, **_):
    # TinyOL (Ren et al. 2021): extra OL layer, initialised from current head, one pass, batch 1
    for i in rng.permutation(len(yw)):
        head.sgd_step(Zw[i:i + 1], yw[i:i + 1], TINYOL_LR)


def update_replay(head, Zw, yw, rng, buf_Z=None, buf_y=None, **_):
    n = len(yw)
    half = HEAD_BS // 2
    nb = len(buf_y)
    for _ in range(HEAD_EPOCHS):
        perm = rng.permutation(n)
        for s in range(0, n, half):
            i = perm[s:s + half]
            j = rng.integers(0, nb, len(i))
            head.sgd_step(np.vstack([Zw[i], buf_Z[j]]), np.concatenate([yw[i], buf_y[j]]), HEAD_LR)


STRATEGIES = {"head_only": update_head_only, "tinyol": update_tinyol, "replay": update_replay}


def update_macs(strategy, n_classes, d_z=32):
    """multiply-accumulates of one update on cached features (proxy, not energy)"""
    per_sample = 3 * d_z * n_classes  # fwd + grad + weight update
    if strategy == "tinyol":
        return W_WIN * per_sample
    return HEAD_EPOCHS * W_WIN * per_sample  # replay: same #samples (half window + half buffer)


def infer_macs(d_in, n_classes):
    return d_in * 64 + 64 * 32 + 32 * n_classes


# ----------------------------------------------------------------------------- detectors
class PageHinkley:
    """one-sided (increase) PH on the 0/1 prequential error stream"""
    name = "ph"

    def __init__(self, delta=0.005, lam=20.0, min_n=30):
        self.delta, self.lam, self.min_n = delta, lam, min_n
        self.reset()

    def reset(self):
        self.n, self.mean, self.cum, self.cmin = 0, 0.0, 0.0, 0.0

    def update(self, x):
        self.n += 1
        self.mean += (x - self.mean) / self.n
        self.cum += x - self.mean - self.delta
        self.cmin = min(self.cmin, self.cum)
        return self.n >= self.min_n and (self.cum - self.cmin) > self.lam


class ADWIN:
    """ADWIN2-style (Bifet & Gavaldà 2007) exact-window variant: every `clock` samples test all
    split points with the variance-based bound; drop the older sub-window on change.
    Alarm only when the newer sub-window has higher error (registration §7)."""
    name = "adwin"

    def __init__(self, delta=0.002, clock=32, min_sub=5):
        self.delta, self.clock, self.min_sub = delta, clock, min_sub
        self.reset()

    def reset(self):
        self.win = []
        self.t = 0

    def update(self, x):
        self.win.append(float(x))
        self.t += 1
        if self.t % self.clock:
            return False
        alarm = False
        changed = True
        while changed and len(self.win) >= 2 * self.min_sub:
            changed = False
            a = np.asarray(self.win)
            n = len(a)
            cs = np.cumsum(a)
            var = a.var()
            dprime = self.delta / n
            ln = math.log(2.0 / dprime)
            n0 = np.arange(self.min_sub, n - self.min_sub + 1)
            n1 = n - n0
            mu0 = cs[n0 - 1] / n0
            mu1 = (cs[-1] - cs[n0 - 1]) / n1
            m = 1.0 / (1.0 / n0 + 1.0 / n1)
            eps = np.sqrt(2.0 / m * var * ln) + 2.0 / (3.0 * m) * ln
            hit = np.nonzero(np.abs(mu0 - mu1) > eps)[0]
            if len(hit):
                k = hit[0]  # first (oldest) admissible cut, as in the sequential scan
                if mu1[k] > mu0[k]:
                    alarm = True
                self.win = self.win[int(n0[k]):]
                changed = True
        return alarm


# ----------------------------------------------------------------------------- stream runner
def run_stream(Z_stream, y_stream, seg_starts, head0, strategy, policy, rng, buf_init=None,
               period=None):
    """Prequential replay. Returns dict(correct (n,) bool, updates [t], alarms [t]).

    seg_starts: indices in the stream where a new domain (batch / load) begins (for oracle + delays).
    policy: 'none' | 'periodic' | 'adwin' | 'ph' | 'oracle'
    """
    n = len(y_stream)
    head = Head(head0.W, head0.b)
    upd = STRATEGIES[strategy]
    det = ADWIN() if policy == "adwin" else PageHinkley() if policy == "ph" else None
    oracle_t = set(int(s) + W_WIN - 1 for s in seg_starts)
    # reservoir for replay (initialised with source-domain features)
    buf_Z, buf_y = (buf_init[0].copy(), buf_init[1].copy()) if buf_init is not None else (None, None)
    seen = len(buf_y) if buf_y is not None else 0
    if buf_Z is not None and len(buf_y) > REPLAY_K:
        keep = rng.choice(len(buf_y), REPLAY_K, replace=False)
        buf_Z, buf_y = buf_Z[keep], buf_y[keep]
    correct = np.zeros(n, bool)
    updates, alarms = [], []
    for t in range(n):
        z, y = Z_stream[t], y_stream[t]
        correct[t] = head.predict(z[None])[0] == y
        # label revealed (prequential); reservoir update
        if buf_Z is not None:
            seen += 1
            j = rng.integers(0, seen)
            if j < REPLAY_K:
                buf_Z[j], buf_y[j] = z, y
        fire = False
        if policy == "periodic":
            fire = (t + 1) % period == 0
        elif policy == "oracle":
            fire = t in oracle_t
        elif det is not None:
            if det.update(0.0 if correct[t] else 1.0):
                alarms.append(t)
                fire = True
        if fire and t + 1 >= 16:
            lo = max(0, t + 1 - W_WIN)
            upd(head, Z_stream[lo:t + 1], y_stream[lo:t + 1], rng, buf_Z=buf_Z, buf_y=buf_y)
            updates.append(t)
            if det is not None:
                det.reset()
    return dict(correct=correct, updates=updates, alarms=alarms)


def detection_delays(alarms, seg_starts, n):
    """first alarm after each segment start (before the next start); extra alarms counted as false/extra"""
    bounds = list(seg_starts) + [n]
    delays, extra = [], 0
    for k in range(len(seg_starts)):
        a = [x for x in alarms if bounds[k] <= x < bounds[k + 1]]
        delays.append(a[0] - bounds[k] if a else np.nan)
        extra += max(len(a) - 1, 0)
    pre = [x for x in alarms if x < bounds[0]]
    return delays, extra + len(pre)
