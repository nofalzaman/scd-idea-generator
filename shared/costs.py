"""A legacy zero is not a measured charge without explicit observation coverage."""

import math
from typing import Any


def observed_cost(value: dict[str, Any]) -> float | None:
    amount = value.get("cost_usd")
    if (
        value.get("cost_measured") is True
        and isinstance(amount, (int, float))
        and not isinstance(amount, bool)
        and math.isfinite(amount)
        and amount >= 0
    ):
        return float(amount)
    return None
