# Stock Analyser (Stage 1 — Quantitative)

Stage 1 is a quantitative analyser/predictor operating on a **fixed snapshot of the top 20 S&P 500 performers** (latest trading session **2026-12-24**, snapshot fetched 2026-12-26). No universe rotation.

## Locked scope
- **Universe:** fixed top 20 S&P 500 stocks by 1-day % change (frozen in `data/universe_top20.json`).
- **Horizon:** customizable from **2 hours to 20 days** (`--horizon 2h` … `--horizon 20d`).
  - `2h`–`480h`: intraday, 1h market bars (horizon is counted in 1h trading bars; 7 bars ≈ 1 full session).
  - `1d`–`20d`: daily bars (1 bar = 1 trading day).
- **Analysis:** quantitative only (qualitative/news/geopolitical analysis deferred to a later stage).
- **Strategy:** universal 10-metric framework, **calibrated per stock** (per-stock Ridge coefficients, walk-forward confidence bands, per-stock driver attribution).

## Frozen top-20 universe (as of 2026-12-24)
| # | Ticker | Company | Day change |
|---|--------|---------|-----------:|
| 1 | GNRC | Generac Holdings Inc. | +6.41% |
| 2 | TPR | Tapestry, Inc. | +5.79% |
| 3 | LVS | Las Vegas Sands Corp. | +3.98% |
| 4 | AXON | Axon Enterprise, Inc. | +3.92% |
| 5 | COIN | Coinbase Global, Inc. | +3.55% |
| 6 | SKYD | Skydance Corporation | +3.42% |
| 7 | TRMB | Trimble Inc. | +3.31% |
| 8 | TSCO | Tractor Supply Company | +3.31% |
| 9 | CHTR | Charter Communications, Inc. | +2.95% |
| 10 | HPQ | HP Inc. | +2.87% |
| 11 | KHC | The Kraft Heinz Company | +2.80% |
| 12 | NOW | ServiceNow, Inc. | +2.79% |
| 13 | WDAY | Workday, Inc. | +2.62% |
| 14 | AZO | AutoZone, Inc. | +2.56% |
| 15 | CSGP | CoStar Group, Inc. | +2.55% |
| 16 | WYNN | Wynn Resorts, Limited | +2.51% |
| 17 | DELL | Dell Technologies Inc. | +2.48% |
| 18 | FDS | FactSet Research Systems Inc. | +2.41% |
| 19 | IT | Gartner, Inc. | +2.33% |
| 20 | GIS | General Mills, Inc. | +2.25% |

Source: stockanalysis.com S&P 500 list snapshot (fetched 2026-12-26).

## The 10 metrics (beyond typical portal views)
1. `m1_trend_efficiency` — Adaptive Trend Efficiency (Kaufman ER)
2. `m2_vol_norm_momentum` — Volatility-Normalized Momentum (Z-Momentum)
3. `m3_momentum_deceleration` — Momentum Deceleration (trend exhaustion)
4. `m4_mean_reversion_stretch` — Mean-Reversion Stretch (adaptive half-life)
5. `m5_volume_price_divergence` — Volume–Price Conviction Divergence (price vs OBV slope)
6. `m6_liquidity_stress` — Liquidity Stress (Amihud illiquidity, normalized)
7. `m7_downside_upside_asym` — Downside vs. Upside Volatility Asymmetry
8. `m8_drawdown_recovery_pressure` — Drawdown Recovery Pressure
9. `m9_vol_shock_gap` — Volatility Shock Gap (EWMA expected vs. realized vol)
10. `m10_range_close_pressure` — Range/Close Pressure (CLV + gap behavior)

## Setup
```bash
pip install -r requirements.txt
```

## Usage
Show the frozen universe:
```bash
python -m src.universe --show
```

Run predictions for any horizon between 2h and 20d:
```bash
python -m src.main --horizon 2h
python -m src.main --horizon 5d
python -m src.main --horizon 20d --confidence 0.9
```

Reports are written to `data/reports/report_<horizon>.csv` with predicted price, predicted return, confidence price band, latest values of all 10 metrics, and the top-5 per-stock metric drivers. Any per-ticker failures are logged to `data/reports/errors_<horizon>.json`.

Build or refresh the interactive dashboard:
```bash
python -m src.dashboard
```
This reads every `data/reports/report_*.csv` and generates `dashboard.html` (self-contained, with bundled `tailwind.local.js`, so it works offline). Open `dashboard.html` in a browser or via the Live Preview extension in VS Code. The dashboard includes horizon switching (`2h`, `5d`, …), focus presets, an interactive canvas chart of predicted returns and confidence bands, a per-ticker inspector with all 10 metrics and driver attribution, a 10×10 Pearson correlation matrix, driver summary, and a sortable full dataset table.

## Per-stock customization
For each ticker and each horizon, the pipeline:
1. Fetches up to 5 years of daily bars or 730 days of 1h bars.
2. Computes the same 10 universal metrics.
3. Builds the forward return target over the requested horizon.
4. Estimates out-of-sample residual quantiles via walk-forward validation (step ≥ horizon length) to form the confidence band.
5. Fits a standardized, L2-regularized linear model (`PerStockRidge`) on that stock's own history, giving every stock its own coefficients and driver attribution.

## Data notes
- Primary source: direct Yahoo Finance chart API (`query1.finance.yahoo.com`) for daily and 1h bars, split/dividend-adjusted.
- Fallbacks: `yfinance`, then `stockanalysis.com` history API (5Y daily only).
- Stage 1's top-20 snapshot is deliberately fixed. Re-freezing requires an explicit `python -m src.universe --freeze --confirm`; plain `--freeze` is refused to protect the frozen universe.

## Disclaimer
Analytical tool only — not financial advice.
