"""Is a page part of the task? Word overlap and site lists (the old ways) vs. the text model.
The cut-off is chosen on even-numbered tasks and scored on odd-numbered tasks only.
python tests/eval_task_match.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from task_pairs import TASKS
import task_match

STOP = {"a", "an", "the", "and", "or", "of", "to", "in", "for", "on", "with", "my", "i", "is", "are", "be", "do", "its"}
OLD_GOOD = {"github.com", "gitlab.com", "stackoverflow.com", "docs.google.com", "notion.so", "linear.app", "figma.com",
            "developer.mozilla.org", "arxiv.org", "scholar.google.com", "medium.com", "substack.com"}
OLD_BAD = {"youtube.com", "twitter.com", "x.com", "reddit.com", "instagram.com", "tiktok.com", "facebook.com", "netflix.com",
           "twitch.tv", "discord.com", "9gag.com", "buzzfeed.com", "dailymail.co.uk"}


def rows(part):
    for i, (task, on, off) in enumerate(TASKS):
        if (i % 2 == 0) == (part == "tune"):
            yield from ((task, p, 1) for p in on)
            yield from ((task, p, 0) for p in off)


def bal_acc(y, p):
    y, p = np.array(y), np.array(p)
    return (np.mean(p[y == 1] == 1) + np.mean(p[y == 0] == 0)) / 2


def words(task, page):
    tw = set(task.lower().split()) - STOP
    return int(bool(tw & set(page.lower().replace("-", " ").replace(".", " ").split())))


def sites(task, page):
    site = page.rsplit("· ", 1)[-1].strip()
    return 0 if site in OLD_BAD else 1     # unknown sites count as on task, as the old rules did


tune, test = list(rows("tune")), list(rows("test"))
sim_tune = task_match.similarities([t for t, _, _ in tune], [p for _, p, _ in tune])
cut = task_match.choose_cut(sim_tune, [y for *_, y in tune])
sim_test = task_match.similarities([t for t, _, _ in test], [p for _, p, _ in test])
y = [r[2] for r in test]
print(f"cut-off chosen on {len(tune)} tuning pairs: {cut:.3f}\n")
print(f"| Method (scored on {len(test)} pairs from 6 tasks never used for tuning) | Balanced accuracy |\n|---|---|")
print(f"| Shared words with the task (old) | {bal_acc(y, [words(t, p) for t, p, _ in test]):.2f} |")
print(f"| Built-in site lists (old) | {bal_acc(y, [sites(t, p) for t, p, _ in test]):.2f} |")
print(f"| Text model, similarity to the task | {bal_acc(y, [int(s >= cut) for s in sim_test]):.2f} |")
for (t, p, lab), s in zip(test, sim_test):
    if int(s >= cut) != lab:
        print(f"  wrong ({'on' if lab else 'off'} task, {s:.2f}): {t} | {p}")
