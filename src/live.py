"""Live market snapshot: indices, sectors, breadth, movers and regime."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

from .universe import DATA_DIR

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
YAHOO_CHART_URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}'
CONSTITUENTS_URL = 'https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv'
NY_TZ = ZoneInfo('America/New_York')

MARKET_INDICES = [
    ('^GSPC', 'S&P 500'),
    ('^NDX', 'Nasdaq 100'),
    ('^DJI', 'Dow Jones'),
    ('^RUT', 'Russell 2000'),
    ('^VIX', 'VIX'),
    ('^TNX', '10Y Yield'),
    ('CL=F', 'Crude Oil'),
    ('GC=F', 'Gold'),
    ('BTC-USD', 'Bitcoin'),
]

SECTOR_ETFS = [
    ('XLK', 'Technology'),
    ('XLF', 'Financials'),
    ('XLE', 'Energy'),
    ('XLV', 'Health Care'),
    ('XLY', 'Consumer Disc.'),
    ('XLP', 'Consumer Staples'),
    ('XLI', 'Industrials'),
    ('XLU', 'Utilities'),
    ('XLRE', 'Real Estate'),
    ('XLC', 'Communication'),
    ('XLB', 'Materials'),
]

# Liquid, sector-diverse S&P 500 basket for real-time breadth / movers.
BREADTH_TICKERS = [
    'AAPL', 'MSFT', 'NVDA', 'AMZN', 'GOOGL', 'META', 'AVGO', 'TSLA', 'ORCL', 'CRM',
    'ADBE', 'AMD', 'QCOM', 'INTC', 'MU', 'NOW', 'INTU', 'IBM', 'CSCO', 'TXN',
    'JPM', 'V', 'MA', 'BAC', 'WFC', 'GS', 'MS', 'C', 'BLK', 'SCHW',
    'UNH', 'LLY', 'JNJ', 'ABBV', 'MRK', 'PFE', 'TMO', 'COST', 'WMT', 'HD',
    'PG', 'KO', 'PEP', 'MCD', 'NKE', 'SBUX', 'CAT', 'GE', 'HON', 'BA',
    'XOM', 'CVX', 'COP', 'SLB', 'NEE', 'DUK', 'PLD', 'AMT', 'DIS', 'CMCSA',
]

_QUOTE_CACHE: dict[str, tuple[float, dict]] = {}
_SNAPSHOT_CACHE: tuple[float, dict] | None = None
_CONSTITUENTS_CACHE: tuple[float, dict[str, dict]] | None = None


def fetch_quote(ticker: str, ttl: float = 30.0) -> dict:
    """Fetch latest quote from Yahoo chart API with a short TTL cache."""
    now = time.time()
    cached = _QUOTE_CACHE.get(ticker)
    if cached and now - cached[0] < ttl:
        return cached[1]

    url = YAHOO_CHART_URL.format(ticker=ticker)
    meta: dict = {}
    closes: list = []
    for attempt in range(2):
        try:
            r = requests.get(
                url,
                params={'interval': '1d', 'range': '5d'},
                headers={'User-Agent': USER_AGENT},
                timeout=6,
            )
            r.raise_for_status()
            result = r.json().get('chart', {}).get('result')
            if result:
                meta = result[0].get('meta', {})
                closes = (result[0].get('indicators', {}).get('quote', [{}])[0].get('close') or [])
                break
        except Exception:
            if attempt == 1:
                raise

    price = float(meta.get('regularMarketPrice') or meta.get('fulldayPrice') or 0.0)
    chg_pct = meta.get('regularMarketChangePercent')
    if chg_pct is None:
        chg_pct = meta.get('fulldayChangePercent')
    chg_pct = float(chg_pct or 0.0)
    # Some indices/futures return 0 in meta.changePercent; derive from last two closes.
    valid_closes = [float(c) for c in closes if c is not None and float(c) > 0]
    if chg_pct == 0.0 and len(valid_closes) >= 2:
        derived = (valid_closes[-1] / valid_closes[-2] - 1.0) * 100.0
        if abs(derived) > 1e-4:
            chg_pct = derived
    chg = meta.get('regularMarketChange')
    if chg is None:
        chg = meta.get('fulldayChange')
    if chg is None and price:
        chg = price - price / (1.0 + chg_pct / 100.0)

    mtime = meta.get('regularMarketTime')
    as_of = (
        datetime.fromtimestamp(int(mtime), tz=timezone.utc).isoformat()
        if mtime else datetime.now(timezone.utc).isoformat()
    )
    quote = {
        'ticker': ticker,
        'name': meta.get('longName') or meta.get('shortName') or ticker,
        'price': round(price, 4),
        'change': round(float(chg or 0.0), 4),
        'change_pct': round(chg_pct, 3),
        'day_high': meta.get('regularMarketDayHigh'),
        'day_low': meta.get('regularMarketDayLow'),
        'volume': meta.get('regularMarketVolume'),
        'currency': meta.get('currency', 'USD'),
        'as_of': as_of,
    }
    _QUOTE_CACHE[ticker] = (now, quote)
    return quote


def fetch_quotes(tickers: list[str], workers: int = 24) -> dict[str, dict]:
    tickers = list(dict.fromkeys(tickers))
    out: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(fetch_quote, t): t for t in tickers}
        for fut, t in futures.items():
            try:
                out[t] = fut.result()
            except Exception:
                pass
    return out


def load_constituents() -> dict[str, dict]:
    """Ticker -> {name, sector, sub_industry} from cached S&P 500 constituents list."""
    global _CONSTITUENTS_CACHE
    now = time.time()
    if _CONSTITUENTS_CACHE and now - _CONSTITUENTS_CACHE[0] < 86400:
        return _CONSTITUENTS_CACHE[1]
    import pandas as pd

    path = DATA_DIR / 'sp500_constituents.csv'
    try:
        if not path.exists():
            r = requests.get(CONSTITUENTS_URL, timeout=15)
            r.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(r.text, encoding='utf-8')
        df = pd.read_csv(path)
        col = 'GICS Sector' if 'GICS Sector' in df.columns else ('Sector' if 'Sector' in df.columns else None)
        sub = 'GICS Sub-Industry' if 'GICS Sub-Industry' in df.columns else None
        mapping = {}
        for _, row in df.iterrows():
            sym = str(row.get('Symbol') or row.get('ticker') or '').replace('.', '-')
            if not sym:
                continue
            mapping[sym] = {
                'name': str(row.get('Security') or row.get('name') or sym),
                'sector': str(row[col]) if col else 'Unknown',
                'sub_industry': str(row[sub]) if sub and pd.notna(row[sub]) else '',
            }
        _CONSTITUENTS_CACHE = (now, mapping)
        return mapping
    except Exception:
        return {}


def market_status() -> dict:
    now_ny = datetime.now(NY_TZ)
    weekday = now_ny.weekday() < 5
    minutes = now_ny.hour * 60 + now_ny.minute
    regular = weekday and 9 * 60 + 30 <= minutes < 16 * 60
    pre = weekday and 4 * 60 <= minutes < 9 * 60 + 30
    post = weekday and 16 * 60 <= minutes < 20 * 60
    label = 'MARKET OPEN' if regular else ('PRE-MARKET' if pre else ('AFTER HOURS' if post else 'MARKET CLOSED'))
    return {
        'open': regular,
        'label': label,
        'local_time_ny': now_ny.strftime('%Y-%m-%d %I:%M %p %Z'),
    }


def get_market_snapshot(force: bool = False) -> dict:
    global _SNAPSHOT_CACHE
    now = time.time()
    if not force and _SNAPSHOT_CACHE and now - _SNAPSHOT_CACHE[0] < 20:
        return _SNAPSHOT_CACHE[1]

    all_tickers = [t for t, _ in MARKET_INDICES] + [t for t, _ in SECTOR_ETFS] + BREADTH_TICKERS
    quotes = fetch_quotes(all_tickers)

    indices = []
    for t, label in MARKET_INDICES:
        q = quotes.get(t)
        if q:
            indices.append({**q, 'label': label})

    sectors = []
    for t, label in SECTOR_ETFS:
        q = quotes.get(t)
        if q:
            sectors.append({'ticker': t, 'name': label, 'change_pct': q['change_pct'], 'price': q['price']})

    breadth_quotes = [quotes[t] for t in BREADTH_TICKERS if t in quotes]
    advancers = sum(1 for q in breadth_quotes if q['change_pct'] > 0)
    decliners = sum(1 for q in breadth_quotes if q['change_pct'] < 0)
    unchanged = len(breadth_quotes) - advancers - decliners
    sorted_q = sorted(breadth_quotes, key=lambda q: q['change_pct'], reverse=True)
    by_volume = sorted(
        [q for q in breadth_quotes if q.get('volume')],
        key=lambda q: float(q['volume']),
        reverse=True,
    )

    constituents = load_constituents()
    def with_sector(q: dict) -> dict:
        return {**q, 'sector': constituents.get(q['ticker'], {}).get('sector', '—')}

    sp = next((q for q in indices if q['ticker'] == '^GSPC'), None)
    vix = next((q for q in indices if q['ticker'] == '^VIX'), None)
    sp_chg = sp['change_pct'] if sp else 0.0
    vix_chg = vix['change_pct'] if vix else 0.0
    breadth_ratio = advancers / max(1, len(breadth_quotes))
    best_sector = max(sectors, key=lambda s: s['change_pct'], default=None)
    worst_sector = min(sectors, key=lambda s: s['change_pct'], default=None)

    if sp_chg > 0.3 and breadth_ratio > 0.55:
        regime = 'RISK-ON'
    elif sp_chg < -0.3 and breadth_ratio < 0.45:
        regime = 'RISK-OFF'
    else:
        regime = 'MIXED'

    headline_parts = [f"Regime: {regime}"]
    if sp:
        headline_parts.append(f"S&P 500 {sp_chg:+.2f}%")
    if vix:
        headline_parts.append(f"VIX {vix['change_pct']:+.2f}%")
    headline_parts.append(f"breadth {advancers}/{len(breadth_quotes)} up")
    if best_sector:
        headline_parts.append(f"{best_sector['name']} leads {best_sector['change_pct']:+.2f}%")
    if vix and vix_chg > 10:
        headline_parts.append('volatility spike — size positions smaller')
    headline = ' • '.join(headline_parts)

    snapshot = {
        'ok': True,
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'status': market_status(),
        'regime': regime,
        'headline': headline,
        'indices': indices,
        'sectors': sectors,
        'breadth': {
            'universe_size': len(breadth_quotes),
            'advancers': advancers,
            'decliners': decliners,
            'unchanged': unchanged,
            'advancers_pct': round(breadth_ratio * 100, 1),
            'avg_change_pct': round(
                sum(q['change_pct'] for q in breadth_quotes) / max(1, len(breadth_quotes)), 3
            ),
        },
        'top_gainers': [with_sector(q) for q in sorted_q[:5]],
        'top_losers': [with_sector(q) for q in sorted_q[-5:][::-1]],
        'most_active': [with_sector(q) for q in by_volume[:5]],
        'best_sector': best_sector['name'] if best_sector else None,
        'worst_sector': worst_sector['name'] if worst_sector else None,
    }
    _SNAPSHOT_CACHE = (now, snapshot)
    return snapshot
