"""Only measured usage. Cached and reasoning tokens are already included."""

from dataclasses import dataclass


def _count(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if type(value) is int and value >= 0 else None


@dataclass(frozen=True)
class Usage:
    model: str
    seconds: float
    input: int | None
    output: int | None
    cached: int | None
    reasoning: int | None
    total: int | None


def task_total(usages):
    """Missing measurements remain visible even when some attempts succeeded."""
    values = [u.total for u in usages if u is not None and u.total is not None]
    return (sum(values) if values else None), len(values) < len(usages)


class UsageTracker:
    """One tracker per account. Each request has exactly one terminal transition."""

    def __init__(self):
        self.total = 0
        self.measured = 0
        self.missing = 0

    def record(self, response, seconds):
        response = response or {}
        usage = response.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        model = response.get("model")
        measured = Usage(
            model if isinstance(model, str) else "", seconds,
            _count(usage, "input_tokens"), _count(usage, "output_tokens"),
            _count(usage.get("input_tokens_details"), "cached_tokens"),
            _count(usage.get("output_tokens_details"), "reasoning_tokens"),
            _count(usage, "total_tokens"),
        )
        if measured.total is None:
            self.missing += 1
        else:
            self.measured += 1
            self.total += measured.total
        return measured
