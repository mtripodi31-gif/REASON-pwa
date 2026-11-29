"""Deterministic portfolio risk analysis independent of AI output."""
from __future__ import annotations

from dataclasses import dataclass

LEVERAGE = {"TQQQ": 3, "SQQQ": -3, "UPRO": 3, "SPXU": -3, "UDOW": 3, "SDOW": -3}
UNDERLYING = {"TQQQ": "NASDAQ100", "SQQQ": "NASDAQ100", "UPRO": "SP500", "SPXU": "SP500", "UDOW": "DOW30", "SDOW": "DOW30"}


@dataclass(frozen=True)
class RiskPolicy:
    max_position_weight: float | None = None
    max_gross_exposure: float | None = None
    max_effective_exposure: float | None = None
    max_order_notional: float | None = None
    max_spread_bps: float | None = None
    max_evidence_age_seconds: float | None = None


def analyze_targets(targets, *, equity, cash_weight=None, quotes=None, policy=RiskPolicy()):
    if equity <= 0:
        raise ValueError("equity must be positive")
    quotes = quotes or {}
    weights = {symbol: float(weight) for symbol, weight in targets.items()}
    if any(weight < 0 for weight in weights.values()):
        raise ValueError("direct short targets are not supported")
    gross = sum(abs(weight) for weight in weights.values())
    net = sum(weights.values())
    effective_by_underlying = {}
    for symbol, weight in weights.items():
        group = UNDERLYING.get(symbol, symbol)
        effective_by_underlying[group] = effective_by_underlying.get(group, 0.0) + weight * LEVERAGE.get(symbol, 1)
    effective_gross = sum(abs(value) for value in effective_by_underlying.values())
    warnings, blocks = [], []
    if gross > 1 + 1e-9:
        blocks.append("cash-only targets exceed 100% gross exposure")
    if cash_weight is not None and abs((net + cash_weight) - 1) > 1e-4:
        warnings.append("declared cash weight does not reconcile with target weights")
    for symbol, weight in weights.items():
        if policy.max_position_weight is not None and weight > policy.max_position_weight:
            blocks.append(f"{symbol} exceeds configured maximum position weight")
        quote = quotes.get(symbol) or {}
        bid, ask = quote.get("bid"), quote.get("ask")
        if bid is not None and ask is not None:
            bid, ask = float(bid), float(ask)
            if bid <= 0 or ask < bid:
                blocks.append(f"{symbol} quote is invalid or crossed")
            elif policy.max_spread_bps is not None:
                spread = (ask - bid) / ((ask + bid) / 2) * 10000
                if spread > policy.max_spread_bps:
                    blocks.append(f"{symbol} spread exceeds configured maximum")
        age = quote.get("age_seconds")
        if age is not None and policy.max_evidence_age_seconds is not None and float(age) > policy.max_evidence_age_seconds:
            blocks.append(f"{symbol} evidence is stale")
        if policy.max_order_notional is not None and weight * equity > policy.max_order_notional:
            blocks.append(f"{symbol} exceeds configured maximum order notional")
    if policy.max_gross_exposure is not None and gross > policy.max_gross_exposure:
        blocks.append("gross exposure exceeds configured maximum")
    if policy.max_effective_exposure is not None and effective_gross > policy.max_effective_exposure:
        blocks.append("leveraged effective exposure exceeds configured maximum")
    return {"gross_exposure": gross, "net_exposure": net, "cash_weight": 1 - net,
            "effective_gross_exposure": effective_gross, "effective_by_underlying": effective_by_underlying,
            "warnings": sorted(set(warnings)), "blocks": sorted(set(blocks)), "policy_configured": policy != RiskPolicy()}
