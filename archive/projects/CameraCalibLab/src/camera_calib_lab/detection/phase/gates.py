from __future__ import annotations


def gate_passed(metric: float, maximum: float) -> bool:
    return float(metric) <= float(maximum)
