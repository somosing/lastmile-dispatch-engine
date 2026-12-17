"""Hourly demand forecasts with a rolling-origin comparison and staffing estimates."""

from datetime import datetime, timedelta, timezone
from math import ceil, floor
from random import Random
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field

from .depot import require, user

BERLIN = ZoneInfo("Europe/Berlin")
HOUR = timedelta(hours=1)
router = APIRouter()


class Observation(BaseModel):
    timestamp: AwareDatetime
    orders: int = Field(ge=0, le=10000, strict=True)


class ForecastInput(BaseModel):
    history: list[Observation] = Field(min_length=21 * 24, max_length=90 * 24)
    hours: int = Field(default=24, ge=1, le=48)
    rate: float = Field(default=4, ge=0.1, le=1000, allow_inf_nan=False)


def feature(stamp):
    local = stamp.astimezone(BERLIN)
    return local.weekday(), local.hour


def predict(history, stamp):
    """Use up to four previous matching weekdays, giving recent weeks more weight."""
    weekday, hour = feature(stamp)
    recent = [(t, n) for t, n in history if stamp - timedelta(days=29) <= t < stamp]
    matches = [n for t, n in recent if feature(t) == (weekday, hour)][-4:]
    if not matches:
        matches = [n for t, n in recent if feature(t)[1] == hour][-28:]
    if not matches:
        return 0.0
    return sum((i + 1) * n for i, n in enumerate(matches)) / sum(range(1, len(matches) + 1))


def forecast(history, hours=24, rate=4):
    rows = sorted((t.astimezone(timezone.utc), n) for t, n in history)
    if any(t.minute or t.second or t.microsecond for t, _ in rows):
        raise ValueError("Timestamps must align to full UTC hours")
    if any(b[0] - a[0] != HOUR for a, b in zip(rows, rows[1:])):
        raise ValueError("History must contain one observation per consecutive hour")
    if len(rows) < 21 * 24 or not 1 <= hours <= 48 or not 0.1 <= rate <= 1000:
        raise ValueError("Provide 21–90 days of hourly history and valid forecast settings")
    split = len(rows) - 7 * 24
    errors, baseline_errors = [], []
    for i in range(split, len(rows)):
        stamp, actual = rows[i]
        # Only observations available before this hour enter each prediction.
        predicted = predict(rows[max(0, i - 29 * 24) : i], stamp)
        errors.append(abs(actual - predicted))
        baseline_errors.append(abs(actual - rows[i - 24][1]))
    residuals = sorted(errors)
    radius = residuals[min(len(residuals) - 1, ceil(0.9 * len(residuals)) - 1)]
    start = rows[-1][0] + HOUR
    result = []
    working = list(rows)
    for i in range(hours):
        stamp = start + i * HOUR
        value = predict(working, stamp)
        low, high = max(0, floor(value - radius)), ceil(value + radius)
        result.append(
            dict(
                timestamp=stamp.isoformat(),
                expected=round(value, 2),
                lower=low,
                upper=high,
                vans=ceil(high / rate),
            )
        )
        # Recursive forecasts may use prior predictions, never future actuals.
        working.append((stamp, value))
    actual_total = sum(n for _, n in rows[split:])
    return dict(
        hours=result,
        metrics=dict(
            evaluated_hours=len(errors),
            mae=round(sum(errors) / len(errors), 3),
            baseline_mae=round(sum(baseline_errors) / len(baseline_errors), 3),
            wape=round(sum(errors) / actual_total, 4) if actual_total else None,
            interval_radius=round(radius, 2),
        ),
        rate=rate,
    )


def synthetic(seed=42):
    """Reproducible sample, ending before 08:00 Berlin on 1 December 2026."""
    rng = Random(seed)
    end = datetime(2026, 12, 1, 7, tzinfo=timezone.utc)
    rows = []
    for i in range(56 * 24):
        stamp = end - (56 * 24 - i) * HOUR
        local = stamp.astimezone(BERLIN)
        if 8 <= local.hour < 20:
            rate = 5 + (local.hour - 8) * 0.55 + (3 if local.weekday() in (4, 5) else 0)
            rate *= 0.85 + 0.3 * i / (56 * 24)
            # Knuth's Poisson sampler, suitable for these small synthetic rates.
            from math import exp

            limit, product, count = exp(-rate), 1.0, 0
            while product > limit:
                product *= rng.random()
                count += 1
            count -= 1
        else:
            count = 0
        rows.append((stamp, count))
    return rows


@router.get("/v1/depot/forecast-demo")
def demo(seed: int = 42, rate: float = Query(4, ge=0.1, le=1000), a=Depends(user)):
    require(a, "dispatch")
    return forecast(synthetic(seed), 24, rate)


@router.post("/v1/depot/forecast")
def uploaded(body: ForecastInput, a=Depends(user)):
    require(a, "dispatch")
    try:
        return forecast([(r.timestamp, r.orders) for r in body.history], body.hours, body.rate)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
