"""How well a page matches what you said you are working on, with the same small text model
as the activity list (no site lists). The cut-off between on and off task was chosen on
made-up pairs (tests/task_pairs.py, even tasks) and checked on the other half."""
import numpy as np

import activity

CUT = 0.554   # chosen on the tuning half of tests/task_pairs.py by tests/eval_task_match.py


def similarities(tasks: list[str], pages: list[str]) -> list[float]:
    t = activity._embed(tasks)
    p = activity._embed(pages)
    return [float(a @ b) for a, b in zip(t, p)]


def choose_cut(sims, labels) -> float:
    """The cut-off with the best balanced accuracy on the given pairs."""
    sims, labels = np.array(sims), np.array(labels)
    best, best_acc = 0.5, -1
    for c in np.unique(sims):
        pred = sims >= c
        acc = (pred[labels == 1].mean() + (~pred[labels == 0]).mean()) / 2
        if acc > best_acc:
            best, best_acc = float(c), acc
    return best
