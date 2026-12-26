from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .config import parse_horizon
from .data import fetch_ohlcv
from .metrics import compute_metrics, METRIC_COLUMNS
from .model import predict_for_stock
from .universe import load_universe


ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / 'data' / 'reports'


def analyze_universe(horizon_str: str, confidence: float = 0.8) -> pd.DataFrame:
    horizon = parse_horizon(horizon_str)
    universe = load_universe()
    tickers = universe['tickers']
    results = []
    errors = []

    for ticker in tickers:
        try:
            df = fetch_ohlcv(ticker, horizon)
            metrics = compute_metrics(df)
            pred = predict_for_stock(ticker, df, metrics, horizon, confidence=confidence)
            row = {
                'ticker': pred.ticker,
                'as_of': pred.as_of,
                'horizon': pred.horizon,
                'last_price': round(pred.last_price, 4),
                'predicted_price': round(pred.predicted_price, 4),
                'predicted_return_%': round(pred.predicted_return * 100, 4),
                'lower_price': round(pred.lower_price, 4),
                'upper_price': round(pred.upper_price, 4),
                'confidence': pred.confidence,
                'n_train_rows': pred.n_train,
                'top_drivers': '; '.join([f"{d['metric']} ({d['contribution']:+.3f})" for d in pred.drivers]),
            }
            # include latest metric snapshot
            latest_metrics = metrics[METRIC_COLUMNS].iloc[-1]
            for c in METRIC_COLUMNS:
                row[c] = round(float(latest_metrics[c]), 6)
            results.append(row)
            print(f'[OK] {ticker:6s} last={pred.last_price:.2f} pred={pred.predicted_price:.2f} ({pred.predicted_return*100:+.2f}%)')
        except Exception as e:
            errors.append({'ticker': ticker, 'error': str(e)})
            print(f'[ERR] {ticker:6s} {e}')

    out = pd.DataFrame(results)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS_DIR / f'report_{horizon.label}.csv'
    out.to_csv(report_path, index=False)
    if errors:
        (REPORTS_DIR / f'errors_{horizon.label}.json').write_text(json.dumps(errors, indent=2), encoding='utf-8')
    print(f'\nSaved report: data/reports/{report_path.name}')
    if errors:
        print(f'Errors: {len(errors)} (see data/reports/errors_{horizon.label}.json)')
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description='Stage 1 quantitative stock analyser/predictor')
    parser.add_argument('--horizon', default='5d', help='Prediction horizon: 2h..24h or 1d..20d (examples: 2h, 4h, 1d, 5d, 20d)')
    parser.add_argument('--confidence', type=float, default=0.8, help='Confidence level for prediction band (default: 0.8)')
    args = parser.parse_args()

    df = analyze_universe(args.horizon, confidence=args.confidence)
    if not df.empty:
        cols = ['ticker','last_price','predicted_price','predicted_return_%','lower_price','upper_price','top_drivers']
        print('\n=== Prediction Summary ===')
        print(df[cols].to_string(index=False))


if __name__ == '__main__':
    main()
