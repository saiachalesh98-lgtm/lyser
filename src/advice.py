from __future__ import annotations

from dataclasses import dataclass


@dataclass
class InvestmentPlan:
    action: str  # BUY / WAIT / AVOID
    invest_now_pct: float
    invest_now_amount: float
    reserve_pct: float
    reserve_amount: float
    suggested_shares: int
    limit_price: float | None
    expected_profit: float
    best_case_profit: float
    worst_case_profit: float
    stop_loss_price: float
    target_exit_price: float
    horizon_days_equiv: float
    risk_score: float
    rationale: list[str]


def _horizon_to_days(horizon: str) -> float:
    h = horizon.strip().lower()
    if h.endswith('h'):
        return float(h[:-1]) / 6.5  # approx trading hours in a session
    if h.endswith('d'):
        return float(h[:-1])
    return 5.0


def build_investment_plan(result: dict, amount: float) -> dict:
    amount = max(0.0, float(amount))
    last = float(result['last_price'])
    pred = float(result['predicted_price'])
    lower = float(result['lower_price'])
    upper = float(result['upper_price'])
    ret = float(result['predicted_return_pct']) / 100.0
    up = (upper / last - 1.0)
    down = (lower / last - 1.0)
    band_width = max(0.0001, upper - lower)
    uncertainty = band_width / max(0.0001, last)
    n = int(result.get('n_train_rows', 0))
    drivers = result.get('drivers', [])
    pos_strength = sum(d['contribution'] for d in drivers if d.get('contribution', 0) > 0)
    neg_strength = -sum(d['contribution'] for d in drivers if d.get('contribution', 0) < 0)

    # Reward/risk from the model's own band (downside magnitude vs upside magnitude)
    reward = max(0.0, up)
    risk = max(0.0001, -down)
    rr = reward / risk

    # Conviction score 0..1
    score = 0.0
    score += 0.35 * _sigmoid(ret * 40)            # expected return direction/size
    score += 0.20 * _sigmoid((rr - 1.0) * 1.5)     # reward/risk
    score += 0.15 * _sigmoid((0.12 - uncertainty) * 12)  # tighter band = better
    score += 0.15 * _sigmoid((n - 300) / 200)       # more calibration history
    score += 0.15 * _sigmoid((pos_strength - neg_strength) * 15)  # driver agreement
    score = max(0.0, min(1.0, score))

    # Action thresholds
    if ret > 0.005 and rr >= 1.1 and score >= 0.58 and lower >= last * 0.93:
        action = 'BUY'
        invest_pct = 0.25 + 0.60 * (score - 0.58) / 0.42  # 25%..85%
    elif ret > 0 and rr >= 0.9 and score >= 0.45:
        action = 'WAIT / SCALE-IN'
        invest_pct = 0.10 + 0.25 * (score - 0.45) / 0.25  # 10%..35%
    else:
        action = 'AVOID / NO NEW BUY'
        invest_pct = 0.0

    # Extra caution for very uncertain / short-history cases
    if uncertainty > 0.20:
        invest_pct *= 0.6
    if n < 200:
        invest_pct *= 0.7
    invest_pct = float(max(0.0, min(0.90, invest_pct)))

    invest_now = amount * invest_pct
    reserve = max(0.0, amount - invest_now)
    shares = int(invest_now // last) if last > 0 else 0
    deployed = shares * last
    leftover = max(0.0, invest_now - deployed)

    # Execution guidance
    pullback = min(0.01, uncertainty * 0.15)
    limit_price = last * (1.0 - pullback) if action.startswith('BUY') or action.startswith('WAIT') else None
    stop = min(last * 0.97, lower)
    target = pred if action != 'AVOID / NO NEW BUY' else last

    expected_profit = deployed * ret
    best_case_profit = deployed * up
    worst_case_profit = deployed * down

    rationale = _build_rationale(action, ret, rr, uncertainty, n, score, drivers, lower, last)
    plan = InvestmentPlan(
        action=action,
        invest_now_pct=invest_pct * 100.0,
        invest_now_amount=invest_now,
        reserve_pct=(1.0 - invest_pct) * 100.0,
        reserve_amount=reserve + leftover,
        suggested_shares=shares,
        limit_price=limit_price,
        expected_profit=expected_profit,
        best_case_profit=best_case_profit,
        worst_case_profit=worst_case_profit,
        stop_loss_price=stop,
        target_exit_price=target,
        horizon_days_equiv=_horizon_to_days(result.get('horizon', '5d')),
        risk_score=(1.0 - score) * 100.0,
        rationale=rationale,
    )
    d = plan.__dict__.copy()
    d['deployed_amount'] = deployed
    d['leftover_cash'] = reserve + leftover
    d['score'] = score * 100.0
    d['reward_risk'] = rr
    d['uncertainty_pct'] = uncertainty * 100.0
    return d


def _sigmoid(x: float) -> float:
    import math
    x = max(-20, min(20, x))
    return 1.0 / (1.0 + math.exp(-x))


def _build_rationale(action, ret, rr, uncertainty, n, score, drivers, lower, last):
    reasons = []
    reasons.append(f"Model expects {ret*100:+.2f}% over the selected horizon (score {score*100:.0f}/100).")
    reasons.append(f"Reward/risk from predicted band is {rr:.2f} (upside vs downside magnitude).")
    reasons.append(f"Band uncertainty is {uncertainty*100:.2f}% of price with {n} calibration rows.")
    if lower < last:
        reasons.append(f"Downside band reaches {((lower/last)-1)*100:.2f}% below last price; size position accordingly.")
    top = drivers[:3]
    if top:
        reasons.append("Top drivers: " + ", ".join([f"{d['metric']} ({d['contribution']:+.3f})" for d in top]) + ".")
    if action == 'AVOID / NO NEW BUY':
        reasons.append("Edge is weak or downside dominates; keep capital in reserve.")
    elif action.startswith('WAIT'):
        reasons.append("Edge exists but is not strong enough for full size; scale in and keep a reserve.")
    else:
        reasons.append("Positive edge with acceptable band; deploy in tranches, not all at once.")
    reasons.append("This is model-based analytics, not financial advice.")
    return reasons
