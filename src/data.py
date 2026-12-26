from __future__ import annotations

import pandas as pd
import requests
import yfinance as yf

from .config import Horizon

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
YAHOO_CHART_URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}'
_OHLCV = ['Open', 'High', 'Low', 'Close', 'Volume']


def _interval_for(h: Horizon) -> str:
    return '1h' if h.kind == 'intraday' else '1d'


def _range_for(h: Horizon) -> str:
    # Enough history for per-stock calibration (windows up to ~120 bars + walk-forward).
    return '730d' if h.kind == 'intraday' else '5y'


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    for col in _OHLCV:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df = df[_OHLCV].dropna()
    df = df[(df['Close'] > 0) & (df['High'] >= df['Low'])]

    zero = df['Volume'] <= 0
    if zero.any():
        dates = df.index.normalize()
        med_vol = df['Volume'].where(df['Volume'] > 0).groupby(dates).transform('median')
        last_of_day = df.groupby(dates).cumcount(ascending=False) == 0
        # On half-days Yahoo's final 1h bar is the closing print with volume=0.
        closing_print = zero & last_of_day & med_vol.notna()
        df.loc[closing_print, 'Volume'] = med_vol[closing_print]
        df = df[df['Volume'] > 0]
    return df


def _from_yahoo_chart(ticker: str, horizon: Horizon) -> pd.DataFrame:
    """Direct Yahoo chart endpoint (avoids yfinance's cookie/crumb dependency)."""
    resp = requests.get(
        YAHOO_CHART_URL.format(ticker=ticker),
        params={'range': _range_for(horizon), 'interval': _interval_for(horizon)},
        headers={'User-Agent': USER_AGENT},
        timeout=30,
    )
    resp.raise_for_status()
    chart = resp.json().get('chart') or {}
    results = chart.get('result') or []
    if not results:
        raise RuntimeError(f'Yahoo chart returned no result for {ticker}')
    res = results[0]
    ts = res.get('timestamp')
    quotes = (res.get('indicators') or {}).get('quote') or []
    if not ts or not quotes:
        raise RuntimeError(f'Yahoo chart returned no bars for {ticker}')

    q = quotes[0]
    df = pd.DataFrame({
        'Open': q.get('open'),
        'High': q.get('high'),
        'Low': q.get('low'),
        'Close': q.get('close'),
        'Volume': q.get('volume'),
    })
    idx = pd.to_datetime(ts, unit='s', utc=True).tz_convert('America/New_York').tz_localize(None)
    df.index = pd.DatetimeIndex(idx, name='Date')

    # Match yfinance auto_adjust=True when adjusted closes are present.
    adj = ((res.get('indicators') or {}).get('adjclose') or [{}])[0].get('adjclose')
    if adj is not None:
        factor = pd.Series(adj, index=df.index, dtype=float) / df['Close']
        factor = factor.where(factor.notna() & (factor > 0))
        for col in ['Open', 'High', 'Low', 'Close']:
            df[col] = df[col] * factor

    df = _clean(df)
    if df.empty:
        raise RuntimeError(f'Yahoo chart returned only empty bars for {ticker}')
    return df


def _from_yfinance(ticker: str, horizon: Horizon) -> pd.DataFrame:
    df = yf.download(
        ticker,
        period=_range_for(horizon),
        interval=_interval_for(horizon),
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    if df is None or df.empty:
        raise RuntimeError(f'yfinance returned no data for {ticker}')
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.rename(columns=str.title)
    return _clean(df)


def _from_stockanalysis(ticker: str) -> pd.DataFrame:
    """Daily OHLCV fallback when Yahoo endpoints are unreachable."""
    sym = ticker.lower().replace('-', '.') if '.' in ticker else ticker.lower()
    url = f'https://stockanalysis.com/api/symbol/s/{sym}/history?range=5Y&period=Daily'
    resp = requests.get(url, headers={'User-Agent': USER_AGENT}, timeout=30)
    resp.raise_for_status()
    rows = (resp.json() or {}).get('data') or []
    if not rows:
        raise RuntimeError(f'stockanalysis returned no data for {ticker}')
    df = pd.DataFrame(rows).rename(columns={
        't': 'Date', 'o': 'Open', 'h': 'High', 'l': 'Low',
        'c': 'Close', 'v': 'Volume',
    })
    df['Date'] = pd.to_datetime(df['Date'])
    df = df.set_index('Date').sort_index()
    return _clean(df)


def fetch_ohlcv(ticker: str, horizon: Horizon) -> pd.DataFrame:
    """Fetch OHLCV for a ticker: Yahoo chart -> yfinance -> stockanalysis (daily only)."""
    errors = []
    for name, fn in [
        ('yahoo-chart', lambda: _from_yahoo_chart(ticker, horizon)),
        ('yfinance', lambda: _from_yfinance(ticker, horizon)),
    ]:
        try:
            df = fn()
            if df is not None and not df.empty:
                return df
            errors.append(f'{name}: empty')
        except Exception as e:
            errors.append(f'{name}: {e}')

    if horizon.kind == 'daily':
        try:
            df = _from_stockanalysis(ticker)
            if df is not None and not df.empty:
                return df
        except Exception as e:
            errors.append(f'stockanalysis: {e}')

    raise RuntimeError(f'No OHLCV data available for {ticker} ({"; ".join(errors)})')
