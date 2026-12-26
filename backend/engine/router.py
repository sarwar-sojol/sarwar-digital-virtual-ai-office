class LLMRouter:
    TIER_RATES = {
        "fast": 1.0,
        "balanced": 2.0,   # 2x cost of fast per token
        "powerful": 5.0    # 5x cost of fast per token
    }

    TIER_RESPONSES = {
        "fast": "Mock response (fast tier) to: {prompt}",
        "balanced": "Mock response (balanced tier) to: {prompt}",
        "powerful": "Mock response (powerful tier) to: {prompt}"
    }

    TIER_ORDER = ["fast", "balanced", "powerful"]

    def __init__(self, budget_cap=1000):
        self.budget_cap = budget_cap
        self.total_spent = 0
        self.current_tier = "fast"

    def _validate_tier(self, tier):
        if tier not in self.TIER_RESPONSES:
            raise ValueError(
                f"Invalid tier: {tier}. "
                f"Valid tiers: {list(self.TIER_ORDER)}"
            )

    def track_cost(self, tokens, tier=None):
        tier = tier or self.current_tier
        self._validate_tier(tier)

        cost = tokens * self.TIER_RATES[tier]
        self.total_spent += cost
        if self.total_spent >= self.budget_cap:
            raise Exception("Budget exceeded")
        self.current_tier = tier
        return cost

    def get_remaining_budget(self):
        return max(0, self.budget_cap - self.total_spent)

    def route(self, prompt, tier="fast"):
        self._validate_tier(tier)
        self.current_tier = tier
        return self.TIER_RESPONSES[tier].format(prompt=prompt)

    def route_with_fallback(self, prompt, tier="fast"):
        """Route with automatic fallback: fast -> balanced -> powerful.

        Tries the requested tier first, then falls back to each more capable
        tier in ``TIER_ORDER`` if the current tier raises an exception.
        """
        self._validate_tier(tier)
        start = self.TIER_ORDER.index(tier)
        last_error = None
        for candidate in self.TIER_ORDER[start:]:
            try:
                return self.route(prompt, tier=candidate)
            except Exception as exc:
                last_error = exc
                continue
        if last_error is not None:
            raise last_error
        raise RuntimeError("No tiers available for fallback")
