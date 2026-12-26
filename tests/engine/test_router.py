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

def test_router_tier_dependent_responses():
    router = LLMRouter()
    fast = router.route("Hello", tier="fast")
    balanced = router.route("Hello", tier="balanced")
    powerful = router.route("Hello", tier="powerful")
    assert "fast tier" in fast
    assert "balanced tier" in balanced
    assert "powerful tier" in powerful
    assert fast != balanced != powerful

def test_router_invalid_tier_raises():
    router = LLMRouter()
    with pytest.raises(ValueError, match="Invalid tier"):
        router.route("Hello", tier="invalid")

def test_router_per_tier_cost_rates():
    router = LLMRouter(budget_cap=1000)
    router.track_cost(tokens=100, tier="fast")
    remaining_fast = router.get_remaining_budget()
    router2 = LLMRouter(budget_cap=1000)
    router2.track_cost(tokens=100, tier="balanced")
    remaining_balanced = router2.get_remaining_budget()
    assert remaining_fast == 900
    assert remaining_balanced == 800


def test_router_remaining_budget_never_negative():
    router = LLMRouter(budget_cap=1000)
    with pytest.raises(Exception):
        router.track_cost(tokens=2000, tier="fast")
    assert router.get_remaining_budget() == 0

def test_router_route_with_fallback():
    router = LLMRouter()
    response = router.route_with_fallback("Hello", tier="fast")
    assert "fast tier" in response
    assert router.current_tier == "fast"

    # invalid starting tier raises via route_with_fallback before attempting real tiers
    router2 = LLMRouter()
    try:
        router2.route_with_fallback("Hello", tier="nonexistent")
    except ValueError:
        pass
    else:
        pytest.fail("Expected ValueError for nonexistent tier")
