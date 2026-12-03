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


def _exhaustive_min_cost(initial, goal, actions, role):
    """Independent exhaustive DFS over simple fact-state paths for weighted graph verification."""
    best_cost = None

    def dfs(state, cost, visited):
        nonlocal best_cost
        if best_cost is not None and cost >= best_cost:
            return
        if goal <= state:
            best_cost = cost
            return
        for a in actions:
            if role not in a.roles or not a.requires <= state:
                continue
            nxt = (state - a.removes) | a.adds
            if nxt in visited:
                continue
            visited.add(nxt)
            dfs(nxt, cost + a.cost, visited)
            visited.remove(nxt)

    dfs(initial, 0, {initial})
    return best_cost


def test_dijkstra_matches_exhaustive_weighted_cyclic_graph_with_roles():
    from app.planner import plan_with_diagnostics

    weighted_actions = [
        Action('fast_cheap_a', F(), F({'a'}), cost=2),
        Action('fast_cheap_b', F({'a'}), F({'b'}), cost=2),
        Action('cycle_reset', F({'b'}), F({'a'}), removes=F({'b'}), cost=1),
        Action('shortcut_expensive', F(), F({'b'}), cost=7),
        Action('viewer_finish', F({'b'}), F({'done'}), roles=F({'viewer', 'operator'}), cost=5),
        Action('operator_finish', F({'b'}), F({'done'}), roles=F({'operator'}), cost=1),
    ]

    # Operator takes 2+2+1 = 5 (rejects shortcut_expensive=7 and viewer_finish=5)
    op_steps, op_cost, _ = plan_with_diagnostics(F(), F({'done'}), weighted_actions, 'operator')
    assert op_steps == ['fast_cheap_a', 'fast_cheap_b', 'operator_finish']
    assert op_cost == _exhaustive_min_cost(F(), F({'done'}), weighted_actions, 'operator') == 5

    # Viewer cannot use operator_finish, so optimal is 2+2+5 = 9
    vw_steps, vw_cost, _ = plan_with_diagnostics(F(), F({'done'}), weighted_actions, 'viewer')
    assert vw_steps == ['fast_cheap_a', 'fast_cheap_b', 'viewer_finish']
    assert vw_cost == _exhaustive_min_cost(F(), F({'done'}), weighted_actions, 'viewer') == 9
