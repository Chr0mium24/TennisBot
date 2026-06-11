from __future__ import annotations

from collections.abc import Sequence
import math

import numpy as np


def rms(values: Sequence[float] | np.ndarray) -> float | None:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return None
    return float(math.sqrt(float(np.mean(array * array))))


def percentile(values: Sequence[float] | np.ndarray, q: float) -> float | None:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return None
    return float(np.percentile(array, q))
