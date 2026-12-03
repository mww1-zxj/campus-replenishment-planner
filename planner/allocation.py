from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    quantity: int = 0
    cents: int = 0
    score: int = 0


def allocate(groups: dict[str, list[Option]], budget: int) -> dict[str, Option]:
    """Exact multiple-choice knapsack via a Pareto frontier of integer costs."""
    frontier: dict[int, tuple[int, tuple[Option, ...]]] = {0: (0, ())}
    for options in groups.values():
        candidates = {}
        for spent, (score, chosen) in frontier.items():
            for option in options:
                new_cost = spent + option.cents
                new_score = score + option.score
                if new_cost <= budget and (new_cost not in candidates or
                                           new_score > candidates[new_cost][0]):
                    candidates[new_cost] = (new_score, (*chosen, option))
        frontier = {}
        best_score = -1
        for cents, entry in sorted(candidates.items()):
            if entry[0] > best_score:
                frontier[cents] = entry
                best_score = entry[0]
    best = next(reversed(frontier))
    return dict(zip(groups, frontier[best][1], strict=True))
