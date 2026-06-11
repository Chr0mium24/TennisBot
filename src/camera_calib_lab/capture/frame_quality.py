from __future__ import annotations


def exposure_is_usable(mean_gray: float, minimum: float = 5.0, maximum: float = 250.0) -> bool:
    return minimum <= mean_gray <= maximum
