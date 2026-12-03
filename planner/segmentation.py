"""Classify SKUs once per backtest using only the observed warm-up window."""
from dataclasses import dataclass
from statistics import mean, pstdev

from planner.data import Product

XYZ_THRESHOLDS = (0.30, 0.60)
CRITICAL_PRIORITY = 3
CRITICAL_BUFFER_FLOOR = (2, 0.95)
BUFFER_RULES = {
    "AX": (2, 0.90), "AY": (2, 0.95), "AZ": (3, 0.97),
    "BX": (1, 0.85), "BY": (1, 0.90), "BZ": (2, 0.95),
    "CX": (1, 0.80), "CY": (1, 0.85), "CZ": (1, 0.90),
}


@dataclass(frozen=True)
class Segment:
    code: str
    value_cents: int
    share: float
    cumulative_share: float
    cv: float | None

    @property
    def buffer_rule(self) -> tuple[int, float]:
        return BUFFER_RULES[self.code]

    def effective_buffer_rule(self, priority: int) -> tuple[int, float]:
        floor_days, quantile = self.buffer_rule
        if priority >= CRITICAL_PRIORITY:
            return (
                max(floor_days, CRITICAL_BUFFER_FLOOR[0]),
                max(quantile, CRITICAL_BUFFER_FLOOR[1]),
            )
        return floor_days, quantile


def classify(products: tuple[Product, ...], histories: dict[str, list[int]]) -> dict[str, Segment]:
    values = {p.sku: sum(histories[p.sku]) * p.unit_cents for p in products}
    total = sum(values.values())
    before = 0
    result = {}
    for sku in sorted(values, key=lambda code: (-values[code], code)):
        value = values[sku]
        if not value:
            abc = "C"
        elif before * 100 < 70 * total:
            abc = "A"
        elif before * 100 < 90 * total:
            abc = "B"
        else:
            abc = "C"

        history = histories[sku]
        average = mean(history)
        cv = pstdev(history) / average if average else None
        if cv is None or cv > XYZ_THRESHOLDS[1]:
            xyz = "Z"
        elif cv <= XYZ_THRESHOLDS[0]:
            xyz = "X"
        else:
            xyz = "Y"
        before += value
        result[sku] = Segment(
            abc + xyz, value, value / total if total else 0.0,
            before / total if total else 0.0, cv,
        )
    return result
