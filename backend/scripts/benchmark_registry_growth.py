"""Bounded CPU-only planner benchmark. Run from backend as a module."""
from math import ceil
from platform import platform, python_version
from statistics import median
from time import perf_counter_ns

from app.planner import Action, plan_with_diagnostics
from app.registry import ACTION_SPECS

WARMUPS = 5
SAMPLES = 40
INITIAL = frozenset()
GOAL = frozenset({'tx_detail_open'})


def main() -> None:
    real_actions = [spec.to_planner_action() for spec in ACTION_SPECS]
    expected = plan_with_diagnostics(INITIAL, GOAL, real_actions, 'operator')
    assert expected[0]
    print(f'{platform()} | Python {python_version()} | {WARMUPS} warmups, {SAMPLES} samples')
    print('case,actions,states,cost,median_ms,p95_ms')
    for case in ('irrelevant', 'relevant-unavailable'):
        for extra in (0, 250, 1000, 4000):
            extensions = [
                Action(
                    name=f'extension_{i}',
                    requires=frozenset() if case == 'irrelevant' else frozenset({f'absent_dependency_{i}'}),
                    adds=frozenset({f'unrelated_fact_{i}'}) if case == 'irrelevant' else GOAL,
                )
                for i in range(extra)
            ]
            actions = [*real_actions, *extensions]
            elapsed_ms = []
            for i in range(WARMUPS + SAMPLES):
                start = perf_counter_ns()
                result = plan_with_diagnostics(INITIAL, GOAL, actions, 'operator')
                elapsed = (perf_counter_ns() - start) / 1_000_000
                assert result == expected
                if i >= WARMUPS:
                    elapsed_ms.append(elapsed)
            p95 = sorted(elapsed_ms)[ceil(SAMPLES * 0.95) - 1]
            print(f'{case},{len(actions)},{expected[2]},{expected[1]},{median(elapsed_ms):.4f},{p95:.4f}')


if __name__ == '__main__':
    main()
