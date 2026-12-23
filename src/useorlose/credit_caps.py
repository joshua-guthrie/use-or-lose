"""Explicit, read-only planning simulation of future credit rollover caps.

The pay-period cap replay itself lives in ``useorlose.ledger``
(``credit_boundary_movements``): one owner of the boundary arithmetic, shared
by the real balance reads (D2) and this opt-in planning projection. This
module only projects that replay onto a private planning copy and reports the
per-boundary metadata; it appends no synthetic transactions, so a second D2
reduction can never stack on the baseline. No storage capability is accepted.
"""

from __future__ import annotations

from .ledger import (
    _CREDIT_CAP_INVALID_MESSAGE,
    _credit_cap_value,
    credit_boundary_movements,
)


def credit_cap_limitation(config: dict) -> str | None:
    rules = config.get("rules", {}).get("credit", {})
    if not isinstance(rules, dict):
        return "Credit rules must be an object."
    if rules.get("expires") or rules.get("carryover_mode", "balance_carryover") != "balance_carryover":
        return "Credit expiry/custom carryover is not supported by the pay-period cap simulation."
    for flag in (
        "enabled",
        "forfeit_excess_at_pay_period_rollover",
        "same_day_use_allowed",
        "same_pay_period_use_allowed",
    ):
        if flag in rules and not isinstance(rules[flag], bool):
            return f"Credit {flag} must be true or false."
    _, cap_error = _credit_cap_value(rules)
    if cap_error:
        return _CREDIT_CAP_INVALID_MESSAGE
    if rules.get("usable_when", "next_day") not in {"next_day", "same_day", "next_pay_period"}:
        return "Unsupported credit usable_when policy."
    return None


def simulate_credit_caps(work: dict, cutoff: str, horizon: str) -> tuple[dict, ...]:
    """Report future boundary movements without changing the working copy.

    The deadline is period end (inclusive); the simulated loss lands the next
    day. Rows come from the shared boundary replay, so the planner and the
    real balance view agree on every applied assumption. The final year's
    prospective loss is reported without inventing a later period.
    """
    config = work.get("snapshot_rules", {})
    limitation = credit_cap_limitation(config)
    if limitation:
        raise ValueError(limitation)
    rules = config.get("rules", {}).get("credit", {})
    # Strip synthetic rows from any earlier replay so a repeated call reports
    # identical results; the shared replay applies the reduction itself.
    work["transactions"] = [row for row in work.get("transactions", []) if row.get("source") != "credit-cap-engine"]
    if not rules.get("enabled", True) or not rules.get("forfeit_excess_at_pay_period_rollover", True):
        return ()
    cap = float(rules.get("max_carryover_hours", 24))
    movements, status = credit_boundary_movements(work, config=config)
    if status:
        raise ValueError("Credit rollover cap simulation is unavailable: " + status)
    rows = []
    for movement in movements:
        deadline = movement["boundary"]
        if not cutoff <= deadline <= horizon:
            continue
        rows.append(
            {
                "period_id": movement["period_id"],
                "deadline": deadline,
                "effective_date": movement["effective_date"],
                "pre_cap_balance": movement["pre_cap_balance"],
                "cap": cap,
                "prospective_loss": movement["excess_beyond_cap"],
                "known_disposal": movement["known_disposal"],
            }
        )
    return tuple(rows)
