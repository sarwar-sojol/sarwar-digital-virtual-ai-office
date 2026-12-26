import pytest
from backend.engine.router import LLMRouter

def test_router_budget_tracking():
    router = LLMRouter(budget_cap=1000)
    router.track_cost(tokens=500)
    assert router.get_remaining_budget() == 500
    with pytest.raises(Exception, match="Budget exceeded"):
        router.track_cost(tokens=600)

def test_router_route_mock():
    router = LLMRouter()
    response = router.route("Hello", tier="fast")
    assert isinstance(response, str)
    assert "Mock response" in response
