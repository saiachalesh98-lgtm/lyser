from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / 'data'
SNAPSHOT_PATH = DATA_DIR / 'universe_top20.json'
SNAPSHOT_CSV = DATA_DIR / 'universe_top20.csv'
SP500_CSV = DATA_DIR / 'sp500_constituents.csv'


def fetch_sp500_tickers() -> pd.DataFrame:
    # Fallback-friendly: download constituents list and cache locally.
    url = 'https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv'
    df = pd.read_csv(url)
    df = df.rename(columns={'Symbol': 'ticker', 'Security': 'name'})
    df['ticker'] = df['ticker'].str.replace('.', '-', regex=False)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(SP500_CSV, index=False)
    return df[['ticker', 'name']]


def load_sp500_tickers() -> pd.DataFrame:
    if SP500_CSV.exists():
        df = pd.read_csv(SP500_CSV)
        if 'ticker' in df.columns:
            return df
    return fetch_sp500_tickers()


def compute_today_performance(tickers: list[str]) -> pd.DataFrame:
    # Uses last two available daily closes ("today" vs previous trading day).
    rows = []
    chunk = 50
    for i in range(0, len(tickers), chunk):
        batch = tickers[i:i + chunk]
        data = yf.download(
            batch,
            period='7d',
            interval='1d',
            auto_adjust=True,
            progress=False,
            threads=False,
            group_by='column',
        )
        if data is None or data.empty:
            continue
        close = data.get('Close')
        if close is None:
            continue
        if isinstance(close, pd.Series):
            close = close.to_frame(name=batch[0])
        for t in batch:
            if t not in close.columns:
                continue
            s = close[t].dropna()
            if len(s) < 2:
                continue
            last = float(s.iloc[-1])
            prev = float(s.iloc[-2])
            pct = (last / prev - 1.0) * 100.0
            rows.append({
                'ticker': t,
                'pct_change_today': pct,
                'last_close': last,
                'prev_close': prev,
                'as_of_date': str(s.index[-1].date()),
            })
    return pd.DataFrame(rows)


def freeze_top20() -> dict:
    constituents = load_sp500_tickers()
    tickers = constituents['ticker'].dropna().astype(str).tolist()
    perf = compute_today_performance(tickers)
    if perf.empty:
        raise RuntimeError('No performance data retrieved. Check network/data access and try again.')
    perf = perf.merge(constituents, on='ticker', how='left')
    perf = perf.sort_values('pct_change_today', ascending=False).head(20).reset_index(drop=True)
    as_of = perf['as_of_date'].mode().iloc[0]
    payload = {
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'as_of_trading_date': as_of,
        'selection_rule': 'Top 20 S&P 500 stocks by 1-day percent change (last close vs previous close) as of the freeze run',
        'tickers': perf['ticker'].tolist(),
        'rows': perf.to_dict(orient='records'),
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    perf.to_csv(SNAPSHOT_CSV, index=False)
    return payload


def load_universe() -> dict:
    if not SNAPSHOT_PATH.exists():
        raise FileNotFoundError(
            f'Universe snapshot not found at {SNAPSHOT_PATH}. Run: python -m src.universe --freeze'
        )
    return json.loads(SNAPSHOT_PATH.read_text(encoding='utf-8'))


def main() -> None:
    parser = argparse.ArgumentParser(description='Show the fixed top-20 universe (or explicitly re-freeze it).')
    parser.add_argument('--show', action='store_true', help='Show the frozen universe')
    parser.add_argument('--freeze', action='store_true', help='Explicitly re-freeze the snapshot (requires --confirm)')
    parser.add_argument('--confirm', action='store_true', help='Confirm overwriting the frozen Stage 1 snapshot')
    args = parser.parse_args()

    if args.freeze:
        if not args.confirm:
            raise SystemExit(
                'Refusing to overwrite the frozen Stage 1 snapshot. '
                'Pass --freeze --confirm only if you intentionally want a new top-20 snapshot.'
            )
        payload = freeze_top20()
        print(f"Frozen top 20 as of {payload['as_of_trading_date']} -> {SNAPSHOT_PATH}")
        for i, r in enumerate(payload['rows'], 1):
            print(f"{i:2d}. {r['ticker']:6s} {r.get('name','')[:30]:30s} {r['pct_change_today']:+7.2f}%")
        return

    if args.show or not args.freeze:
        payload = load_universe()
        as_of = payload.get('as_of_trading_date') or payload.get('as_of', 'unknown')
        print(f"Fixed universe (as of {as_of}, frozen {payload['frozen_at_utc']}):")
        for i, r in enumerate(payload['rows'], 1):
            print(f"{i:2d}. {r['ticker']:6s} {r.get('name','')[:30]:30s} {r['pct_change_today']:+7.2f}%")
        return


if __name__ == '__main__':
    main()
