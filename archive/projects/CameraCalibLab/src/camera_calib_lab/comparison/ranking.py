from __future__ import annotations


def rank_by_score(rows: list[dict[str, float]]) -> list[dict[str, float]]:
    return sorted(rows, key=lambda row: row.get("score", float("inf")))
