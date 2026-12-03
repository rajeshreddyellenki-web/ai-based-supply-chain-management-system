"""AI / analytics part: demand forecasting, reorder advice, supplier ranking."""
import math
from datetime import date, timedelta

import numpy as np
from sklearn.linear_model import LinearRegression

MIN_DAYS = 14


def daily_series(rows, today=None):
    """Turn (date, quantity) rows into one value per day up to yesterday.

    Days without sales count as 0. Today is left out because it is not over.
    """
    today = today or date.today()
    totals = {}
    for sale_date, quantity in rows:
        d = date.fromisoformat(sale_date)
        if d < today:
            totals[d] = totals.get(d, 0) + quantity
    if not totals:
        return [], []
    start = min(totals)
    days = [start + timedelta(days=i) for i in range((today - start).days)]
    return days, [totals.get(d, 0) for d in days]


def _features(days, start):
    """Day number (trend) + one column per weekday (weekly pattern)."""
    return np.array(
        [[(d - start).days] + [int(d.weekday() == w) for w in range(7)] for d in days]
    )


def forecast_demand(days, quantities, horizon=14):
    """Predict daily demand for `horizon` days using Linear Regression.

    Returns None when there is not enough history.
    """
    if len(days) < MIN_DAYS:
        return None
    start = days[0]
    x = _features(days, start)
    y = np.array(quantities, dtype=float)

    # Accuracy check: train on older data, test on the most recent days.
    test = min(14, len(days) // 4)
    check = LinearRegression().fit(x[:-test], y[:-test])
    mae = float(np.mean(np.abs(check.predict(x[-test:]).clip(0) - y[-test:])))

    model = LinearRegression().fit(x, y)
    future = [days[-1] + timedelta(days=i) for i in range(1, horizon + 1)]
    predicted = model.predict(_features(future, start)).clip(0)
    std = float(np.std(y - model.predict(x)))

    return {
        "dates": future,
        "values": [round(float(v), 1) for v in predicted],
        "mae": round(mae, 2),
        "std": std,
    }


def reorder_advice(stock, on_order, lead_time, forecast, review_days=7):
    """Decide whether to order now, and how much.

    safety stock  = 1.65 * error std dev * sqrt(lead time)  (about 95% service)
    reorder point = demand during lead time + safety stock
    """
    demand = forecast["values"]
    # If the lead time is longer than the forecast, extend using the average.
    average = sum(demand) / len(demand)

    def demand_over(n):
        return sum(demand[:n]) + average * max(0, n - len(demand))

    safety = 1.65 * forecast["std"] * math.sqrt(lead_time)
    reorder_point = demand_over(lead_time) + safety
    available = stock + on_order
    needed = available <= reorder_point
    target = demand_over(lead_time + review_days) + safety
    return {
        "safety_stock": math.ceil(safety),
        "reorder_point": math.ceil(reorder_point),
        "reorder_needed": needed,
        "order_quantity": max(0, math.ceil(target - available)) if needed else 0,
    }


def rank_suppliers(suppliers):
    """Weighted score: 60% rating, 40% delivery speed. Best first."""
    if not suppliers:
        return []
    fastest = min(s["lead_time_days"] for s in suppliers)
    ranked = [
        dict(s, score=round(100 * (0.6 * s["rating"] / 5
                                   + 0.4 * fastest / s["lead_time_days"]), 1))
        for s in suppliers
    ]
    return sorted(ranked, key=lambda s: s["score"], reverse=True)
