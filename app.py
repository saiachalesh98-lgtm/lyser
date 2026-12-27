from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.advice import build_investment_plan
from src.live import get_market_snapshot
from src.service import analyze_ticker
from src.substitutes import find_substitutes

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"

app = FastAPI(title="lyser", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=15)
    amount: float = Field(..., ge=0, le=1_000_000_000)
    horizon: str = Field(default="5d")
    confidence: float = Field(default=0.8, ge=0.5, le=0.99)


class SubstituteRequest(BaseModel):
    amount: float = Field(..., ge=0, le=1_000_000_000)
    horizon: str = Field(default="5d")
    confidence: float = Field(default=0.8, ge=0.5, le=0.99)
    compare_ticker: str | None = Field(default=None, max_length=15)


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest) -> dict[str, Any]:
    try:
        result = analyze_ticker(req.ticker, horizon=req.horizon, confidence=req.confidence)
        plan = build_investment_plan(result, amount=req.amount)
        return {"ok": True, "result": result, "plan": plan}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Include a compact message; full traceback stays server-side.
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Analysis failed: {e}")


@app.get("/api/market")
def market(force: bool = False) -> dict[str, Any]:
    try:
        return get_market_snapshot(force=force)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Market snapshot failed: {e}")


@app.post("/api/substitutes")
def substitutes(req: SubstituteRequest) -> dict[str, Any]:
    try:
        return find_substitutes(
            amount=req.amount,
            horizon=req.horizon,
            confidence=req.confidence,
            compare_ticker=req.compare_ticker,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Substitute screening failed: {e}")


# Serve static assets (tailwind.local.js etc.)
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
