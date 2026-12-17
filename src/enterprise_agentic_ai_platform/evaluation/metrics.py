from collections.abc import Sequence
from math import log2


def dcg(grades: Sequence[int]) -> float:
    return sum(
        ((1 << grade) - 1) / log2(rank + 1) for rank, grade in enumerate(grades, 1)
    )


def score(ids: Sequence[str], labels: dict[str, int], k: int) -> dict[str, float]:
    """Collapse chunks before cutoff. Missing positions count against precision."""
    if type(k) is not int or k < 1:
        raise ValueError("K must be positive")
    grades = [labels.get(d, 0) for d in list(dict.fromkeys(ids))[:k]]
    hits = [i for i, g in enumerate(grades, 1) if g > 0]
    positives = sum(g > 0 for g in labels.values())
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    gain = dcg(grades)
    return dict(
        recall=len(hits) / positives if positives else 0.0,
        precision=len(hits) / k,
        rr=1 / hits[0] if hits else 0.0,
        hit=float(bool(hits)),
        dcg=gain,
        ndcg=gain / ideal if ideal else 0.0,
    )
