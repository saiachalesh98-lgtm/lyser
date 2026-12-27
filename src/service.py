from __future__ import annotations

from dataclasses import asdict
from typing import Any

import numpy as np
import pandas as pd

from .config import parse_horizon
from .data import _from_yahoo_chart, fetch_ohlcv
from .metrics import METRIC_COLUMNS, compute_metrics
from .model import PredictionResult, predict_for_stock


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def analyze_ticker(
    ticker: str,
    horizon: str = '5d',
    confidence: float = 0.8,
    residual_step: int | None = None,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    t = ticker.strip().upper()
    if not t or not all(ch.isalnum() or ch in '.-^=' for ch in t):
        raise ValueError('Invalid ticker symbol.')
    h = parse_horizon(horizon)
    df = fetch_ohlcv(t, h) if allow_fallback else _from_yahoo_chart(t, h)
    metrics = compute_metrics(df)
    pred = predict_for_stock(t, df, metrics, h, confidence=confidence, residual_step=residual_step)
    latest = metrics[METRIC_COLUMNS].iloc[-1]
    metric_snapshot = {c: float(latest[c]) for c in METRIC_COLUMNS}
    return {
        'ticker': pred.ticker,
        'as_of': pred.as_of,
        'horizon': pred.horizon,
        'last_price': pred.last_price,
        'predicted_price': pred.predicted_price,
        'predicted_return_pct': pred.predicted_return * 100.0,
        'lower_price': pred.lower_price,
        'upper_price': pred.upper_price,
        'confidence': pred.confidence,
        'n_train_rows': pred.n_train,
        'model': pred.model,
        'drivers': pred.drivers,
        'metrics': metric_snapshot,
        'history_rows': int(len(df)),
    }
