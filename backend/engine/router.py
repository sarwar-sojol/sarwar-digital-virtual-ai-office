class LLMRouter:
    def __init__(self, budget_cap=1000):
        self.budget_cap = budget_cap
        self.total_spent = 0

    def track_cost(self, tokens):
        self.total_spent += tokens
        if self.total_spent > self.budget_cap:
            raise Exception("Budget exceeded")

    def get_remaining_budget(self):
        return self.budget_cap - self.total_spent

    def route(self, prompt, tier="fast"):
        return "Mock response to: " + prompt
