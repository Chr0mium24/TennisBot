from __future__ import annotations


def bullet_summary(title: str, rows: list[str]) -> str:
    return "\n".join([f"# {title}", "", *[f"- {row}" for row in rows], ""])
