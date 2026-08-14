from __future__ import annotations


def px_to_mm(px: float, screen_ppi: float) -> float:
    if screen_ppi <= 0:
        raise ValueError("screen_ppi must be positive")
    return float(px) * 25.4 / float(screen_ppi)
