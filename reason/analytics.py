"""Point-in-time performance and benchmark analytics."""
from __future__ import annotations

import math
from statistics import mean, pstdev


def period_returns(values):
    if len(values) < 2 or any(float(v) <= 0 for v in values):
        return []
    return [float(values[i]) / float(values[i - 1]) - 1 for i in range(1, len(values))]


def maximum_drawdown(values):
    peak = None
    result = 0.0
    for raw in values:
        value = float(raw)
        peak = value if peak is None else max(peak, value)
        if peak > 0:
            result = min(result, value / peak - 1)
    return result


def performance(values, *, periods_per_year=252, risk_free_annual=0.0):
    returns = period_returns(values)
    cumulative = float(values[-1]) / float(values[0]) - 1 if len(values) >= 2 and float(values[0]) > 0 else None
    if not returns:
        return {"periods": 0, "cumulative_return": cumulative, "maximum_drawdown": maximum_drawdown(values),
                "sharpe": None, "sortino": None, "win_rate": None}
    excess = [r - risk_free_annual / periods_per_year for r in returns]
    volatility = pstdev(excess)
    downside = math.sqrt(mean([min(0, r) ** 2 for r in excess]))
    return {"periods": len(returns), "cumulative_return": cumulative, "maximum_drawdown": maximum_drawdown(values),
            "annualized_volatility": pstdev(returns) * math.sqrt(periods_per_year),
            "sharpe": mean(excess) / volatility * math.sqrt(periods_per_year) if volatility else None,
            "sortino": mean(excess) / downside * math.sqrt(periods_per_year) if downside else None,
            "win_rate": sum(r > 0 for r in returns) / len(returns)}


def benchmark_comparison(portfolio, benchmarks):
    base = performance(portfolio)
    comparisons = {}
    for name, values in benchmarks.items():
        metric = performance(values)
        aligned = min(len(portfolio), len(values))
        relative = None
        if aligned >= 2:
            p = float(portfolio[-1]) / float(portfolio[-aligned]) - 1
            b = float(values[-1]) / float(values[-aligned]) - 1
            relative = p - b
        comparisons[name] = {**metric, "relative_return": relative, "aligned_observations": aligned}
    return {"portfolio": base, "benchmarks": comparisons}


def replay_as_of(records, as_of):
    """Hard point-in-time cutoff used by historical replay; never forward-fills future records."""
    return [record for record in records if record["at"] <= as_of]
