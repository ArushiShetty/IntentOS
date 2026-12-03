"""Bounded Dijkstra over finite immutable sets of validated facts; no side effects."""
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count


@dataclass(frozen=True)
class Action:
    name: str
    requires: frozenset[str]
    adds: frozenset[str]
    removes: frozenset[str] = frozenset()
    roles: frozenset[str] = frozenset({'operator', 'viewer'})
    cost: int = 1


def plan_with_diagnostics(
    initial: frozenset[str],
    goal: frozenset[str],
    actions: list[Action],
    role: str,
    max_expansions: int = 2000,
) -> tuple[list[str] | None, int, int]:
    """Return (minimum-cost action list or None, total_cost, explored_states_count)."""
    if any(a.cost < 0 for a in actions):
        raise ValueError('Costs must be nonnegative')
    serial = count()
    heap = [(0, next(serial), initial, [])]
    best = {initial: 0}
    expansions = 0
    while heap:
        cost, _, state, path = heappop(heap)
        if cost != best[state]:
            continue
        if goal <= state:
            return path, cost, expansions
        expansions += 1
        if expansions > max_expansions:
            return None, 0, expansions
        for a in actions:
            if role not in a.roles or not a.requires <= state:
                continue
            nxt = (state - a.removes) | a.adds
            nc = cost + a.cost
            if nc < best.get(nxt, float('inf')):
                best[nxt] = nc
                heappush(heap, (nc, next(serial), nxt, path + [a.name]))
    return None, 0, expansions


def plan(
    initial: frozenset[str],
    goal: frozenset[str],
    actions: list[Action],
    role: str,
    max_expansions: int = 2000,
):
    """Return minimum-cost action list or None. Empty list means goal satisfied."""
    path, _, _ = plan_with_diagnostics(initial, goal, actions, role, max_expansions=max_expansions)
    return path
