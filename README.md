# Stock Analyser

Quantitative stock analyser/predictor with a local web app UI (matching the aesthetic of the Stage 1 dashboard). Enter **any stock ticker** and an **investment amount**; the engine runs the full 10-metric, per-stock calibrated model and turns the forecast into a concrete investment plan — how much to deploy, when to enter, and where (entry / target / stop).

> Model-based analytics only — **not financial advice**. It does not account for breaking news, earnings surprises, macro shocks, or liquidity gaps.

## Run the app (recommended)

```bash
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

In VS Code: run task **“Stock Analyser: run app (web)”** or launch config **“Run Stock Analyser app”**.

## What the app gives you

For any ticker + amount + horizon (2h–20d) + confidence level:

- **Action:** BUY / WAIT–SCALE-IN / AVOID / NO NEW BUY (based on expected edge, reward/risk, band width, calibration history, and driver agreement)
- **How much:** amount to deploy now, % of your input, reserve cash, suggested whole shares, leftover cash
- **When:** entry timing guidance (limit order / staggered tranches / re-check later)
- **Where:** limit entry price, target exit, protective stop, forecast band
- **Outcome range:** expected / best / worst case profit on the deployed amount
- **Why:** model rationale, top metric drivers, and the full 10-metric snapshot with chart

## API

`POST /api/analyze`

```json
{"ticker": "AAPL", "amount": 1000, "horizon": "5d", "confidence": 0.8}
```

Returns `{"ok": true, "result": {...}, "plan": {...}}` where `result` holds the forecast + 10 metrics + drivers, and `plan` holds the allocation and execution guidance.

## Project layout

- `app.py` — FastAPI app (`POST /api/analyze`, serves `web/index.html`)
- `web/index.html` — interactive front end (Tailwind + Inter, offline bundled `web/tailwind.local.js`)
- `src/service.py` — single-ticker analysis entry point (calls the same data/metrics/model engine)
- `src/advice.py` — investment plan builder (how much / when / where / risk)
- `src/metrics.py` — 10 custom market-derived metrics
- `src/model.py` — per-stock Ridge model + walk-forward confidence bands + driver attribution
- `src/data.py` — market data fetch (Yahoo chart API primary; yfinance / stockanalysis fallbacks)
- `src/main.py`, `src/dashboard.py`, `src/universe.py`, `src/config.py` — Stage 1 batch pipeline

## The 10 metrics

1. `m1_trend_efficiency` — Adaptive Trend Efficiency (Kaufman ER)
2. `m2_vol_norm_momentum` — Volatility-Normalized Momentum (Z-Momentum)
3. `m3_momentum_deceleration` — Momentum Deceleration (trend exhaustion)
4. `m4_mean_reversion_stretch` — Mean-Reversion Stretch (adaptive half-life)
5. `m5_volume_price_divergence` — Volume–Price Conviction Divergence (price vs OBV slope)
6. `m6_liquidity_stress` — Liquidity Stress (Amihud illiquidity, normalized)
7. `m7_downside_upside_asym` — Downside vs Upside Volatility Asymmetry
8. `m8_drawdown_recovery_pressure` — Drawdown Recovery Pressure
9. `m9_vol_shock_gap` — Volatility Shock Gap (EWMA expected vs realized vol)
10. `m10_range_close_pressure` — Range/Close Pressure (CLV + gap behavior)

## Horizon

`2h`, `4h` (intraday 1h bars) or `1d`–`20d` (daily bars). Example: `5d` = next 5 trading days.

## Stage 1 batch mode (frozen top-20 S&P 500 snapshot)

Fixed universe of top 20 S&P 500 performers (session **2026-12-24**, frozen 2026-12-26), no universe rotation. Authoritative file: `data/universe_top20.json` (re-freeze only with `python -m src.universe --freeze --confirm`).

```bash
python -m src.universe --show
python -m src.main --horizon 5d
python -m src.dashboard
```

This writes `data/reports/report_<horizon>.csv` and embeds available horizon reports into `dashboard.html` (static, offline dashboard).
