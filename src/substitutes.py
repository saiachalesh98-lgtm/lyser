"""Find substitute stocks where the user's money could work better."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .advice import build_investment_plan
from .live import load_constituents
from .service import analyze_ticker
from .universe import load_universe

# Liquid, sector-diverse S&P 500 candidates for substitution screening.
CANDIDATE_POOL = [
    'AAPL', 'MSFT', 'NVDA', 'AVGO', 'AMD', 'ORCL', 'CRM', 'ADBE', 'NOW', 'INTU',
    'QCOM', 'TXN', 'MU', 'IBM', 'CSCO', 'PANW', 'CRWD', 'SNOW', 'DDOG', 'NET',
    'JPM', 'V', 'MA', 'BAC', 'WFC', 'GS', 'MS', 'BLK', 'SCHW', 'AXP',
    'UNH', 'LLY', 'JNJ', 'ABBV', 'MRK', 'TMO', 'ABT', 'ISRG', 'COST', 'WMT',
    'HD', 'MCD', 'NKE', 'SBUX', 'TGT', 'LOW', 'PG', 'KO', 'PEP', 'PM',
    'CAT', 'GE', 'HON', 'BA', 'UNP', 'UPS', 'DE', 'LMT', 'RTX', 'ETN',
    'XOM', 'CVX', 'COP', 'SLB', 'EOG', 'NEE', 'DUK', 'SO', 'PLD', 'AMT',
    'DIS', 'CMCSA', 'NFLX', 'TMUS', 'VZ', 'T', 'LIN', 'APD', 'SHW', 'FCX',
]

# Cache full-engine results (independent of investment amount) for 10 minutes.
_ANALYSIS_CACHE: dict[tuple[str, float], tuple[float, dict[str, dict]]] = {}


def _candidates() -> list[str]:
    pool = set(CANDIDATE_POOL)
    try:
        pool.update(load_universe()['tickers'])
    except Exception:
        pass
    return sorted(pool)


def _screen(horizon: str, confidence: float, workers: int = 20) -> dict[str, dict]:
    key = (horizon, confidence)
    now = time.time()
    cached = _ANALYSIS_CACHE.get(key)
    if cached and now - cached[0] < 600:
        return cached[1]

    tickers = _candidates()
    out: dict[str, dict] = {}

    def work(t: str) -> tuple[str, dict | None]:
        # Coarser walk-forward step for fast screening; top picks get full engine below.
        # Yahoo-only fetch with one short retry avoids slow fallbacks during batch screening.
        for attempt in range(2):
            try:
                return t, analyze_ticker(t, horizon=horizon, confidence=confidence, residual_step=60, allow_fallback=False)
            except Exception:
                if attempt == 0:
                    time.sleep(0.6)
        return t, None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, res in ex.map(work, tickers):
            if res is not None:
                out[t] = res
    _ANALYSIS_CACHE[key] = (now, out)
    return out


def find_substitutes(
    amount: float,
    horizon: str = '5d',
    confidence: float = 0.8,
    compare_ticker: str | None = None,
    limit: int = 6,
) -> dict[str, Any]:
    amount = max(0.0, float(amount))
    compare = (compare_ticker or '').strip().upper() or None
    results = _screen(horizon, confidence)
    constituents = load_constituents()
    compare_info = None

    if compare and compare in results:
        base = results[compare]
        base_plan = build_investment_plan(base, amount)
        compare_info = {
            'ticker': compare,
            'name': constituents.get(compare, {}).get('name', compare),
            'sector': constituents.get(compare, {}).get('sector', '—'),
            'predicted_return_pct': round(base['predicted_return_pct'], 3),
            'action': base_plan['action'],
            'score': round(base_plan['score'], 1),
            'risk_score': round(base_plan['risk_score'], 1),
        }

    base_sector = compare_info['sector'] if compare_info else '—'
    scored = []
    for t, res in results.items():
        if t == compare:
            continue
        plan = build_investment_plan(res, amount)
        if plan['action'].startswith('AVOID'):
            continue
        info = constituents.get(t, {})
        sector = info.get('sector', '—')
        same_sector = base_sector not in ('—', 'Unknown') and sector == base_sector
        # Small preference for same-sector substitutes when conviction is close.
        rank_score = plan['score'] + (2.5 if same_sector else 0.0)
        top = next((d for d in res['drivers'] if d['contribution'] > 0), res['drivers'][0] if res['drivers'] else None)
        scored.append({
            'ticker': t,
            'name': info.get('name') or res['ticker'],
            'sector': sector,
            'price': round(res['last_price'], 4),
            'predicted_price': round(res['predicted_price'], 4),
            'predicted_return_pct': round(res['predicted_return_pct'], 3),
            'lower_price': round(res['lower_price'], 4),
            'upper_price': round(res['upper_price'], 4),
            'action': plan['action'],
            'score': round(plan['score'], 1),
            'rank_score': rank_score,
            'risk_score': round(plan['risk_score'], 1),
            'reward_risk': round(plan['reward_risk'], 2),
            'deploy_amount': round(plan['invest_now_amount'], 2),
            'deploy_pct': round(plan['invest_now_pct'], 1),
            'suggested_shares': plan['suggested_shares'],
            'expected_profit': round(plan['expected_profit'], 2),
            'top_driver': top['metric'] if top else None,
            'top_driver_value': round(top['value'], 4) if top else None,
            'same_sector': same_sector,
            'why': (
                f"Model projects {res['predicted_return_pct']:+.2f}% over {horizon.upper()} "
                f"(score {plan['score']:.0f}/100, R/R {plan['reward_risk']:.2f}); "
                f"deploy {plan['invest_now_pct']:.0f}% of {amount:,.0f} and keep the rest in reserve."
            ),
        })

    scored.sort(key=lambda x: (x['rank_score'], x['reward_risk'], x['predicted_return_pct']), reverse=True)
    picks = scored[:limit]

    # Upgrade final picks to the exact full-engine prediction (same as the main analyzer).
    def refine(item: dict) -> dict:
        try:
            full = analyze_ticker(item['ticker'], horizon=horizon, confidence=confidence)
            plan = build_investment_plan(full, amount)
            item.update({
                'price': round(full['last_price'], 4),
                'predicted_price': round(full['predicted_price'], 4),
                'predicted_return_pct': round(full['predicted_return_pct'], 3),
                'lower_price': round(full['lower_price'], 4),
                'upper_price': round(full['upper_price'], 4),
                'action': plan['action'],
                'score': round(plan['score'], 1),
                'risk_score': round(plan['risk_score'], 1),
                'reward_risk': round(plan['reward_risk'], 2),
                'deploy_amount': round(plan['invest_now_amount'], 2),
                'deploy_pct': round(plan['invest_now_pct'], 1),
                'suggested_shares': plan['suggested_shares'],
                'expected_profit': round(plan['expected_profit'], 2),
                'why': (
                    f"Model projects {full['predicted_return_pct']:+.2f}% over {horizon.upper()} "
                    f"(score {plan['score']:.0f}/100, R/R {plan['reward_risk']:.2f}); "
                    f"deploy {plan['invest_now_pct']:.0f}% of {amount:,.0f} and keep the rest in reserve."
                ),
            })
        except Exception:
            pass
        item.pop('rank_score', None)
        return item

    with ThreadPoolExecutor(max_workers=min(6, max(1, len(picks)))) as ex:
        picks = list(ex.map(refine, picks))

    return {
        'ok': True,
        'amount': amount,
        'horizon': horizon,
        'confidence': confidence,
        'screened': len(results),
        'compare': compare_info,
        'picks': picks,
        'note': 'Model-based screening of liquid S&P 500 stocks; not financial advice.',
    }
