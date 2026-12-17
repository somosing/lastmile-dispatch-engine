from datetime import datetime, timedelta, timezone

import pytest

from dispatch_engine.forecast import forecast, predict, synthetic


def test_forecast_is_reproducible_and_evaluated_on_past_only():
    rows = synthetic(42)
    result = forecast(rows)
    assert result == forecast(synthetic(42))
    assert len(result["hours"]) == 24
    assert result["metrics"]["evaluated_hours"] == 168
    assert all(
        0 <= h["lower"] <= h["expected"] <= h["upper"] and h["vans"] >= 0 for h in result["hours"]
    )
    stamp = rows[-1][0]
    assert predict(rows, stamp) == predict(rows[:-1], stamp)


def test_seasonal_forecast_and_zero_demand():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [(start + timedelta(hours=i), 12 if (i % 24) == 10 else 0) for i in range(28 * 24)]
    result = forecast(rows, 24, 3)
    assert result["metrics"]["mae"] == 0
    assert result["hours"][10]["expected"] == 12
    assert result["hours"][10]["vans"] == 4
    empty = forecast([(t, 0) for t, _ in rows])
    assert empty["metrics"]["wape"] is None
    assert all(h["vans"] == 0 for h in empty["hours"])


def test_reject_gaps_and_unaligned_timestamps():
    rows = synthetic()
    with pytest.raises(ValueError, match="consecutive"):
        forecast(rows[:100] + rows[101:])
    with pytest.raises(ValueError, match="align"):
        forecast([(t + timedelta(minutes=1), n) for t, n in rows])
