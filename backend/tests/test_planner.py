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
