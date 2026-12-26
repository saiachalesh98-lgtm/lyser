from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Horizon:
    raw: str
    kind: str  # 'intraday' or 'daily'
    hours: float | None = None
    days: int | None = None

    @property
    def label(self) -> str:
        return self.raw


def parse_horizon(value: str) -> Horizon:
    """Parse horizon strings like '2h', '4h', '1d', '5d', '20d'.

    Supported range: 2 hours to 20 days.
    """
    v = value.strip().lower()
    if v.endswith('h'):
        hours = float(v[:-1])
        if hours < 2 or hours > 24 * 20:
            raise ValueError('Hourly horizon must be between 2h and 480h (20d).')
        # treat <= 24h as intraday prediction target
        return Horizon(raw=v, kind='intraday', hours=hours)
    if v.endswith('d'):
        days = int(v[:-1])
        if days < 1 or days > 20:
            raise ValueError('Daily horizon must be between 1d and 20d.')
        # 1d can be handled as daily bars; intraday users can specify 24h
        return Horizon(raw=v, kind='daily', days=days)
    raise ValueError("Invalid horizon. Use formats like '2h', '4h', '1d', '5d', '20d'.")


def horizon_to_bars(h: Horizon, bar_hours: float = 1.0) -> int:
    """Convert horizon to number of bars ahead for the given bar size."""
    if h.kind == 'intraday':
        assert h.hours is not None
        bars = max(1, int(round(h.hours / bar_hours)))
        return bars
    assert h.days is not None
    return h.days
