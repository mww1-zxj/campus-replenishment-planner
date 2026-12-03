from __future__ import annotations

import math
from statistics import mean

METHODS = ("七日移动平均", "同星期移动平均")


def normalize(actual: list[int], factors: list[float]) -> list[float]:
    return [units / factor for units, factor in zip(actual, factors, strict=True)]


def predict_at(values: list[float], origin: int, target: int, method: str) -> float:
    """Use observations strictly before origin; indices are consecutive days."""
    if method == METHODS[0]:
        sample = values[max(0, origin - 7):origin]
    else:
        previous = target - 7 * ((target - origin) // 7 + 1)
        sample = [values[i] for i in range(previous, max(-1, previous - 28), -7)]
    return mean(sample) if sample else mean(values[max(0, origin - 7):origin])


def choose_model(values: list[float]) -> str:
    end = len(values)
    start = max(14, end - 28)
    return min(
        METHODS,
        key=lambda method: sum(
            abs(values[t] - predict_at(values, t, t, method)) for t in range(start, end)
        ),
    )


def profile(values: list[float], future_factors: list[float], method: str) -> tuple[float, ...]:
    origin = len(values)
    return tuple(predict_at(values, origin, origin + offset, method) * factor
                 for offset, factor in enumerate(future_factors))


def positive_error_buffer(values: list[float], lead: int, method: str, quantile: float) -> float:
    end = len(values) - lead + 1
    errors = sorted(
        max(0.0, sum(values[t:t + lead]) -
            sum(predict_at(values, t, k, method) for k in range(t, t + lead)))
        for t in range(max(14, end - 28), end)
    )
    return errors[math.ceil(quantile * len(errors)) - 1] if errors else 0.0
