from collections import deque
from app.planner import Action, plan
F = frozenset
A = [Action('lookup',F(),F({'payment'})), Action('check',F({'payment'}),F({'checked'})), Action('create',F({'checked'}),F({'ticket'}),roles=F({'operator'})), Action('verify',F({'ticket'}),F({'verified'})), Action('expensive_lookup',F(),F({'checked'}),cost=5)]
def test_shortest():
    assert plan(F(),F({'verified'}),A,'operator') == ['lookup','check','create','verify']
def test_context():
    assert plan(F({'payment'}),F({'verified'}),A,'operator') == ['check','create','verify']
def test_permission():
    assert plan(F(),F({'verified'}),A,'viewer') is None
def test_already_done():
    assert plan(F({'verified'}),F({'verified'}),A,'operator') == []
def test_alternative():
    assert plan(F(),F({'verified'}),A[1:],'operator') == ['expensive_lookup','create','verify']


def _bfs_min_steps(initial, goal, actions, role):
    q = deque([(initial, [])])
    seen = {initial}
    while q:
        state, path = q.popleft()
        if goal <= state:
            return len(path)
        for a in actions:
            if role not in a.roles or not a.requires <= state:
                continue
            nxt = (state - a.removes) | a.adds
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + [a.name]))
    return None


def test_dijkstra_matches_bfs_unit_cost_and_respects_bound():
    from app.registry import ACTION_SPECS
    unit_actions = [s.to_planner_action() for s in ACTION_SPECS]
    for goal in [F({'tx_detail_open'}), F({'comparison_open'}), F({'report_open'}), F({'triage_complete'})]:
        d_path = plan(F(), goal, unit_actions, 'operator')
        b_len = _bfs_min_steps(F(), goal, unit_actions, 'operator')
        assert d_path is not None and len(d_path) == b_len
    # Bounded search terminates cleanly when max_expansions=1 cannot reach 5-step goal
    assert plan(F(), F({'tx_detail_open'}), unit_actions, 'operator', max_expansions=1) is None
