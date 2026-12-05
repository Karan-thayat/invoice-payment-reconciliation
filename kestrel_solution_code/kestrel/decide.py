"""Match, review or leave: decided by expected rupee value under the price sheet."""


class Policy:
    def __init__(self, prices):
        prices = prices or {}
        self.correct = abs(float(prices.get("correct_match", 500)))
        self.wrong = abs(float(prices.get("wrong_match", -2000)))
        self.review = abs(float(prices.get("review", -100)))
        self.bonus = abs(float(prices.get("review_was_right_bonus", 300)))

    def match_value(self, p):
        return p * self.correct - (1 - p) * self.wrong

    def review_value(self, p):
        return p * self.bonus - self.review

    def choose(self, p):
        """('match' | 'review' | 'leave', expected value)."""
        m, r = self.match_value(p), self.review_value(p)
        if m >= r and m > 0:
            return "match", m
        if r > 0:
            return "review", r
        return "leave", 0.0


def select(candidates, policy):
    """Non-overlapping groups with the highest expected value first."""
    ranked = []
    for c in candidates:
        action, value = policy.choose(c.p)
        if action != "leave":
            ranked.append((value, c.p, c, action))
    ranked.sort(key=lambda t: (-t[0], -t[1], t[2].bank_ids, t[2].invoice_ids))
    used_bank, used_inv, chosen = set(), set(), []
    for value, _, c, action in ranked:
        if used_bank.intersection(c.bank_ids) or used_inv.intersection(c.invoice_ids):
            continue
        used_bank.update(c.bank_ids)
        used_inv.update(c.invoice_ids)
        chosen.append((c, action, value))
    return chosen


def build_output(chosen, bank_ids, invoice_ids):
    """The exact structure the scorer expects, re-checked: real IDs, each used once."""
    out = {"matches": [], "needs_review": []}
    seen_bank, seen_inv = set(), set()
    for c, action, _ in chosen:
        b, i = list(c.bank_ids), list(c.invoice_ids)
        if not b or not i or not set(b) <= bank_ids or not set(i) <= invoice_ids:
            continue
        if seen_bank.intersection(b) or seen_inv.intersection(i):
            continue
        seen_bank.update(b)
        seen_inv.update(i)
        out["matches" if action == "match" else "needs_review"].append(
            {"bank_ids": b, "invoice_ids": i})
    return out
