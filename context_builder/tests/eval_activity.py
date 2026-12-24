"""Measures activity naming on the made-up test set (tests/activity_examples.py).

Each method trains only on activity_data.TRAIN. The "not sure" cut-off is chosen by
cross-validation on the training data, never on the test set.
Result per method: right / wrong / not sure (shows the page or app name instead).

python tests/eval_activity.py   (inside the context_builder container, from /app)
"""
import sys
import numpy as np
from fastembed import TextEmbedding

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from activity_data import TRAIN  # noqa: E402
from activity_examples import EXAMPLES  # noqa: E402
import activity  # noqa: E402

# Compared on Dec 21: all-MiniLM-L6-v2 and snowflake-arctic-embed-xs did worse (see README).
MODELS = [activity.MODEL]
MODE = "site" if "--site" in sys.argv else "full"
texts = [t for a in TRAIN for t in TRAIN[a]]
labels = [a for a in TRAIN for _ in TRAIN[a]]
names = sorted(TRAIN)
y = np.array([names.index(a) for a in labels])


def _unit(v):
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def site(t):
    return t.split(" · ")[-1] if " · " in t else t


def embed(m, xs):
    full = _unit(np.stack(list(m.embed(xs))))
    if MODE == "full":
        return full
    part = _unit(np.stack(list(m.embed([site(x) for x in xs]))))
    return _unit(np.hstack([full, part]))


def knn(Xtr, ytr, X, k=7):
    S = X @ Xtr.T
    P = np.zeros((len(X), len(names)))
    for i in range(len(X)):
        idx = np.argsort(-S[i])[:k]
        for j in idx:
            P[i, ytr[j]] += np.exp(S[i, j] * 10)
    return P / P.sum(1, keepdims=True)


def softmax_lr(Xtr, ytr, X, l2=1e-3, steps=400, lr=2.0):
    W = np.zeros((Xtr.shape[1], len(names)))
    b = np.zeros(len(names))
    Y = np.eye(len(names))[ytr]
    for _ in range(steps):
        Z = Xtr @ W + b
        Z -= Z.max(1, keepdims=True)
        P = np.exp(Z); P /= P.sum(1, keepdims=True)
        G = (P - Y) / len(Xtr)
        W -= lr * (Xtr.T @ G + l2 * W)
        b -= lr * G.sum(0)
    Z = X @ W + b
    Z -= Z.max(1, keepdims=True)
    P = np.exp(Z)
    return P / P.sum(1, keepdims=True)


def cutoff(method, X):
    """Lowest confidence where cross-validated guesses are right at least 90% of the time."""
    rng = np.random.default_rng(0)
    folds = rng.permutation(len(X)) % 5
    conf, ok = [], []
    for f in range(5):
        P = method(X[folds != f], y[folds != f], X[folds == f])
        conf += list(P.max(1)); ok += list(P.argmax(1) == y[folds == f])
    conf, ok = np.array(conf), np.array(ok)
    for c in np.arange(0, 1, 0.01):
        keep = conf >= c
        if keep.sum() and ok[keep].mean() >= 0.9:
            return c, ok.mean()
    return 1.0, ok.mean()


test_texts = [t for t, _ in EXAMPLES]
for model in MODELS:
    m = TextEmbedding(model, cache_dir="/root/.cache/fastembed")
    X, Xt = embed(m, texts), embed(m, test_texts)
    for mname, method in (("nearest examples", knn), ("logistic regression", softmax_lr)):
        c, cv = cutoff(method, X)
        P = method(X, y, Xt)
        right = wrong = unsure = 0
        mistakes = []
        for (text, want), p in zip(EXAMPLES, P):
            guess = names[p.argmax()] if p.max() >= c else "?"
            if guess == want: right += 1
            elif guess == "?": unsure += 1
            else: wrong += 1; mistakes.append((text[:50], want, guess, round(float(p.max()), 2)))
        print(f"{model.split('/')[1]:22} {mname:20} cv acc {cv:.2f}, cutoff {c:.2f} -> right {right}, wrong {wrong}, not sure {unsure} (of {len(EXAMPLES)})")
        if "--mistakes" in sys.argv:
            for x in mistakes: print("     ", x)


# What actually ships: activity.classify with the starting list and no corrections.
got = activity.classify(test_texts, {})
right = sum(1 for (t, want), (a, _) in zip(EXAMPLES, got) if (a or "?") == want)
wrong = [(t[:50], want, a) for (t, want), (a, _) in zip(EXAMPLES, got) if a and a != want]
unsure = sum(1 for (t, want), (a, _) in zip(EXAMPLES, got) if a is None and want != "?")
print(f"\nSHIPPED ({activity.MODEL}): right {right}, wrong {len(wrong)}, not sure {unsure} (of {len(EXAMPLES)})")
for x in wrong: print("     ", x)
