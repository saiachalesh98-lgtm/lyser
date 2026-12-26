from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .metrics import METRIC_COLUMNS
from .universe import load_universe

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / 'data' / 'reports'
TEMPLATE_PATH = ROOT / 'dashboard_template.html'
OUTPUT_PATH = ROOT / 'dashboard.html'

METRIC_LABELS = {
    'm1_trend_efficiency': 'Trend Efficiency',
    'm2_vol_norm_momentum': 'Vol-Norm Momentum',
    'm3_momentum_deceleration': 'Momentum Deceleration',
    'm4_mean_reversion_stretch': 'Mean-Reversion Stretch',
    'm5_volume_price_divergence': 'Volume–Price Divergence',
    'm6_liquidity_stress': 'Liquidity Stress',
    'm7_downside_upside_asym': 'Down/Up Vol Asymmetry',
    'm8_drawdown_recovery_pressure': 'Drawdown Recovery',
    'm9_vol_shock_gap': 'Volatility Shock Gap',
    'm10_range_close_pressure': 'Range/Close Pressure',
}

METRIC_SHORT = {
    'm1_trend_efficiency': 'M1',
    'm2_vol_norm_momentum': 'M2',
    'm3_momentum_deceleration': 'M3',
    'm4_mean_reversion_stretch': 'M4',
    'm5_volume_price_divergence': 'M5',
    'm6_liquidity_stress': 'M6',
    'm7_downside_upside_asym': 'M7',
    'm8_drawdown_recovery_pressure': 'M8',
    'm9_vol_shock_gap': 'M9',
    'm10_range_close_pressure': 'M10',
}


def _parse_drivers(text: str) -> list[dict]:
    drivers = []
    if not isinstance(text, str) or not text.strip():
        return drivers
    for chunk in text.split(';'):
        chunk = chunk.strip()
        if not chunk or '(' not in chunk:
            continue
        name, rest = chunk.rsplit('(', 1)
        try:
            value = float(rest.rstrip(')'))
        except ValueError:
            continue
        drivers.append({'metric': name.strip(), 'contribution': value})
    return drivers


def build_payload() -> dict:
    universe = load_universe()
    meta_by_ticker = {r['ticker']: r for r in universe['rows']}

    horizons = {}
    for path in sorted(REPORTS_DIR.glob('report_*.csv')):
        label = path.stem.replace('report_', '')
        df = pd.read_csv(path)
        if df.empty:
            continue
        by_ticker = {}
        for row in df.to_dict(orient='records'):
            t = row['ticker']
            last = float(row['last_price'])
            by_ticker[t] = {
                'as_of': str(row['as_of'])[:10],
                'last_price': last,
                'predicted_price': float(row['predicted_price']),
                'predicted_return_pct': float(row['predicted_return_%']),
                'lower_price': float(row['lower_price']),
                'upper_price': float(row['upper_price']),
                'lower_pct': (float(row['lower_price']) / last - 1.0) * 100.0,
                'upper_pct': (float(row['upper_price']) / last - 1.0) * 100.0,
                'confidence': float(row['confidence']),
                'n_train_rows': int(row['n_train_rows']),
                'drivers': _parse_drivers(row.get('top_drivers', '')),
                'metrics': {c: float(row[c]) for c in METRIC_COLUMNS},
            }
        horizons[label] = by_ticker

    if not horizons:
        raise RuntimeError(f'No prediction reports found in {REPORTS_DIR}. Run python -m src.main --horizon 5d first.')

    default_horizon = '5d' if '5d' in horizons else sorted(horizons)[0]
    stocks = []
    for i, r in enumerate(universe['rows'], 1):
        t = r['ticker']
        stocks.append({
            'rank': i,
            'ticker': t,
            'name': r.get('name', ''),
            'day_change_pct': float(r['pct_change_today']),
            'horizons': {h: data[t] for h, data in horizons.items() if t in data},
        })

    return {
        'meta': {
            'title': 'Stock Analyser',
            'as_of_trading_date': universe.get('as_of_trading_date', ''),
            'snapshot_fetched_date': universe.get('snapshot_fetched_date', ''),
            'frozen_at_utc': universe.get('frozen_at_utc', ''),
            'default_horizon': default_horizon,
            'horizons': sorted(horizons.keys()),
            'generated_at_utc': datetime.now(timezone.utc).isoformat(),
            'metric_columns': METRIC_COLUMNS,
            'metric_labels': METRIC_LABELS,
            'metric_short': METRIC_SHORT,
        },
        'stocks': stocks,
    }


def build_dashboard() -> Path:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f'Dashboard template not found: {TEMPLATE_PATH}')
    payload = build_payload()
    # Escape closing script tags so injected JSON can never break out of <script>.
    blob = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    html = TEMPLATE_PATH.read_text(encoding='utf-8').replace('__DASHBOARD_DATA__', blob)
    OUTPUT_PATH.write_text(html, encoding='utf-8')
    return OUTPUT_PATH


def main() -> None:
    out = build_dashboard()
    print(f'Dashboard written: {out.name} ({out.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
