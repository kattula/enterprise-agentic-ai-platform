from collections import defaultdict
from collections.abc import Sequence


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]],
    k: int = 60,
) -> list[tuple[str, float]]:
    """Combine ranked document IDs using reciprocal rank fusion."""

    if k <= 0:
        raise ValueError("k must be positive")

    scores: dict[str, float] = defaultdict(float)

    for ranked_list in ranked_lists:
        unique_ids = dict.fromkeys(ranked_list)

        for rank, document_id in enumerate(unique_ids, start=1):
            scores[document_id] += 1.0 / (k + rank)

    return sorted(
        scores.items(),
        key=lambda item: (-item[1], item[0]),
    )
