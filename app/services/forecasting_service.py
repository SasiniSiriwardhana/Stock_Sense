"""Machine-learning demand forecasting service powered by Pandas, NumPy, and Scikit-learn.

Methodology & leakage prevention:
1. Sales line items are aggregated into a continuous daily demand series covering
   every calendar day from first sale to today (missing days filled with 0 units).
2. Feature columns (lag_1, lag_7, rolling_7, rolling_14, calendar seasonality,
   and trend index) use ONLY past observations via ``shift(1)`` so no future
   target information leaks into model inputs.
3. Evaluation uses a chronological 80/20 holdout split (never random shuffling)
   to report honest out-of-sample MAE and RMSE.
4. When a product has fewer observations than ``forecast_min_history_points``,
   no fabricated ML prediction is generated; status is recorded as
   ``insufficient_data`` with clear user-facing guidance.
"""

from datetime import datetime, timedelta, timezone
import math
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import NotFoundError
from app.models.forecast import Forecast
from app.models.product import Product
from app.models.sale import Sale, SaleItem
from app.schemas.forecast import ForecastBatchResponse, ForecastRead
from app.services import notification_service

FEATURE_COLUMNS = [
    "day_of_week",
    "day_of_month",
    "month",
    "trend_index",
    "lag_1",
    "lag_7",
    "rolling_7",
    "rolling_14",
]


def _to_forecast_read(forecast: Forecast) -> ForecastRead:
    """Serialize a Forecast ORM record enriched with product identifiers."""
    return ForecastRead(
        id=forecast.id,
        product_id=forecast.product_id,
        product_name=forecast.product.name if forecast.product else None,
        product_sku=forecast.product.sku if forecast.product else None,
        forecast_period_days=forecast.forecast_period_days,
        current_stock_snapshot=forecast.current_stock_snapshot,
        historical_demand_total=forecast.historical_demand_total,
        history_days_used=forecast.history_days_used,
        predicted_demand=forecast.predicted_demand,
        recommended_reorder_qty=forecast.recommended_reorder_qty,
        model_name=forecast.model_name,
        mae=forecast.mae,
        rmse=forecast.rmse,
        status=forecast.status,
        notes=forecast.notes,
        generated_at=forecast.generated_at,
    )


def _load_daily_demand_series(
    db: Session,
    product_id: int,
    include_demo_data: bool = True,
) -> pd.DataFrame:
    """Build a contiguous daily demand DataFrame for a single product."""
    stmt = (
        select(Sale.sale_date, SaleItem.quantity)
        .join(SaleItem, SaleItem.sale_id == Sale.id)
        .where(SaleItem.product_id == product_id)
        .order_by(Sale.sale_date.asc())
    )
    if not include_demo_data:
        stmt = stmt.where(Sale.is_demo_data.is_(False))

    rows = db.execute(stmt).all()
    if not rows:
        return pd.DataFrame(columns=["date", "demand"])

    raw_df = pd.DataFrame(
        [{"date": sale_date.date(), "demand": int(qty)} for sale_date, qty in rows]
    )
    grouped = raw_df.groupby("date", as_index=False)["demand"].sum()
    grouped["date"] = pd.to_datetime(grouped["date"])

    # Fill days without sales explicitly with zero so daily averages remain accurate
    start_date = grouped["date"].min()
    end_date = max(grouped["date"].max(), pd.Timestamp(datetime.now(timezone.utc).date()))
    full_range = pd.date_range(start=start_date, end=end_date, freq="D")

    continuous = (
        grouped.set_index("date")
        .reindex(full_range, fill_value=0)
        .rename_axis("date")
        .reset_index()
    )
    continuous["demand"] = continuous["demand"].astype(float)
    return continuous


def _engineer_time_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly backward-looking calendar, lag, and rolling features."""
    feat = df.copy()
    # Calendar features capture weekly shopping cycles and monthly/seasonal shifts
    feat["day_of_week"] = feat["date"].dt.dayofweek
    feat["day_of_month"] = feat["date"].dt.day
    feat["month"] = feat["date"].dt.month
    # Monotonic index lets tree splits approximate long-term upward or downward drift
    feat["trend_index"] = np.arange(len(feat), dtype=float)

    # Shifting demand by 1 day guarantees the target day's sales never enter its own features
    shifted = feat["demand"].shift(1)
    feat["lag_1"] = shifted
    # Same-weekday lag one week prior captures recurring weekday/weekend patterns
    feat["lag_7"] = feat["demand"].shift(7)
    # Short-term and bi-weekly moving averages smooth out noisy single-day spikes
    feat["rolling_7"] = shifted.rolling(window=7, min_periods=1).mean()
    feat["rolling_14"] = shifted.rolling(window=14, min_periods=1).mean()

    # Drop rows without complete lag_7 history so model sees clean numeric vectors
    return feat.dropna(subset=["lag_1", "lag_7"]).reset_index(drop=True)


def _train_and_forecast(
    daily_df: pd.DataFrame,
    horizon_days: int,
) -> Tuple[int, float, float]:
    """Train RandomForestRegressor with chronological split and forecast future days."""
    feature_df = _engineer_time_features(daily_df)

    # Reserve the final 20% chronologically as a leak-free evaluation holdout
    # Random shuffling is intentionally avoided because future sales cannot inform past tests
    split_index = max(1, int(len(feature_df) * 0.8))
    if split_index >= len(feature_df):
        split_index = len(feature_df) - 1

    train_df = feature_df.iloc[:split_index]
    test_df = feature_df.iloc[split_index:]

    # Constrain tree depth and leaf size to reduce overfitting on typical SME sales volumes
    eval_model = RandomForestRegressor(
        n_estimators=120,
        max_depth=8,
        min_samples_leaf=2,
        random_state=42,
    )
    eval_model.fit(train_df[FEATURE_COLUMNS], train_df["demand"])
    # Clip negative predictions to zero because physical unit demand cannot be negative
    test_preds = np.clip(eval_model.predict(test_df[FEATURE_COLUMNS]), 0.0, None)

    # MAE measures average unit error; RMSE penalizes larger miss-forecasts more strongly
    mae = float(mean_absolute_error(test_df["demand"], test_preds))
    rmse = float(math.sqrt(mean_squared_error(test_df["demand"], test_preds)))

    # Refit on the full available series before projecting forward beyond today
    final_model = RandomForestRegressor(
        n_estimators=120,
        max_depth=8,
        min_samples_leaf=2,
        random_state=42,
    )
    final_model.fit(feature_df[FEATURE_COLUMNS], feature_df["demand"])

    # Maintain a rolling list of actual + predicted values for recursive multi-step forecasting
    history = list(daily_df["demand"].astype(float).values)
    last_date = daily_df["date"].max()
    base_trend = float(len(daily_df))
    total_predicted = 0.0

    for step in range(1, horizon_days + 1):
        # Compute each future day's lag and rolling statistics strictly from prior values
        future_date = last_date + timedelta(days=step)
        lag_1 = history[-1]
        lag_7 = history[-7] if len(history) >= 7 else float(np.mean(history))
        rolling_7 = float(np.mean(history[-7:]))
        rolling_14 = float(np.mean(history[-14:]))

        row = pd.DataFrame(
            [
                {
                    "day_of_week": future_date.dayofweek,
                    "day_of_month": future_date.day,
                    "month": future_date.month,
                    "trend_index": base_trend + step - 1,
                    "lag_1": lag_1,
                    "lag_7": lag_7,
                    "rolling_7": rolling_7,
                    "rolling_14": rolling_14,
                }
            ]
        )
        # Feed today's prediction back into history so the next step rolls smoothly forward
        day_pred = float(max(0.0, final_model.predict(row[FEATURE_COLUMNS])[0]))
        history.append(day_pred)
        total_predicted += day_pred

    return int(round(total_predicted)), round(mae, 3), round(rmse, 3)


def generate_forecast_for_product(
    db: Session,
    product: Product,
    forecast_period_days: Optional[int] = None,
    include_demo_data: bool = True,
) -> Forecast:
    """Compute, persist, and return a single product's demand forecast record."""
    settings = get_settings()
    horizon = forecast_period_days or settings.forecast_default_horizon_days
    min_history = settings.forecast_min_history_points

    daily_df = _load_daily_demand_series(db, product.id, include_demo_data=include_demo_data)
    history_days = len(daily_df)
    historical_total = int(round(daily_df["demand"].sum())) if history_days else 0

    if history_days < min_history:
        forecast = Forecast(
            product_id=product.id,
            forecast_period_days=horizon,
            current_stock_snapshot=product.quantity_on_hand,
            historical_demand_total=historical_total,
            history_days_used=history_days,
            predicted_demand=0,
            recommended_reorder_qty=max(0, product.min_stock_level - product.quantity_on_hand),
            model_name="RandomForestRegressor",
            mae=None,
            rmse=None,
            status="insufficient_data",
            notes=(
                f"Need at least {min_history} daily observations to train a reliable model; "
                f"currently have {history_days} day(s)."
            ),
        )
    else:
        predicted, mae, rmse = _train_and_forecast(daily_df, horizon_days=horizon)
        # Apply configurable safety-stock buffer to guard against short-term demand spikes
        buffered_demand = int(math.ceil(predicted * settings.forecast_safety_stock_factor))
        reorder_qty = max(0, buffered_demand - product.quantity_on_hand)

        forecast = Forecast(
            product_id=product.id,
            forecast_period_days=horizon,
            current_stock_snapshot=product.quantity_on_hand,
            historical_demand_total=historical_total,
            history_days_used=history_days,
            predicted_demand=predicted,
            recommended_reorder_qty=reorder_qty,
            model_name="RandomForestRegressor",
            mae=mae,
            rmse=rmse,
            status="completed",
            notes=(
                f"Chronological 80/20 evaluation on {history_days} days; "
                f"safety factor {settings.forecast_safety_stock_factor:.2f}x applied."
            ),
        )

    db.add(forecast)
    if forecast.status == "completed" and forecast.recommended_reorder_qty > 0:
        notification_service.emit_reorder_recommendation(
            db=db,
            product=product,
            reorder_qty=forecast.recommended_reorder_qty,
            horizon_days=horizon,
            commit=False,
        )
    db.commit()
    db.refresh(forecast)
    return forecast


def run_forecasts(
    db: Session,
    product_id: Optional[int] = None,
    forecast_period_days: int = 30,
    include_demo_data: bool = True,
) -> ForecastBatchResponse:
    """Execute forecasting for one selected product or all active catalog SKUs."""
    if product_id is not None:
        product = db.get(Product, product_id)
        if not product:
            raise NotFoundError("Product not found.")
        targets = [product]
    else:
        targets = list(
            db.execute(select(Product).where(Product.is_active.is_(True)).order_by(Product.name.asc()))
            .scalars()
            .all()
        )

    results: List[ForecastRead] = []
    insufficient_count = 0
    for product in targets:
        record = generate_forecast_for_product(
            db=db,
            product=product,
            forecast_period_days=forecast_period_days,
            include_demo_data=include_demo_data,
        )
        if record.status != "completed":
            insufficient_count += 1
        results.append(_to_forecast_read(record))

    return ForecastBatchResponse(
        generated_count=len(results) - insufficient_count,
        insufficient_data_count=insufficient_count,
        forecasts=results,
    )


def list_latest_forecasts(db: Session, limit: int = 100) -> List[ForecastRead]:
    """Return the most recent saved forecast evaluations ordered newest first."""
    stmt = select(Forecast).order_by(Forecast.generated_at.desc(), Forecast.id.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [_to_forecast_read(row) for row in rows]


def compare_models_for_product(
    db: Session,
    product_id: int,
    include_demo_data: bool = True,
) -> dict:
    """Benchmark RandomForest, GradientBoosting, and Moving Average baseline on holdout data."""
    product = db.get(Product, product_id)
    if not product:
        raise NotFoundError("Product not found.")

    settings = get_settings()
    daily_df = _load_daily_demand_series(db, product_id, include_demo_data=include_demo_data)
    if len(daily_df) < settings.forecast_min_history_points:
        return {
            "product_id": product.id,
            "product_sku": product.sku,
            "status": "insufficient_data",
            "models": [],
            "best_model": None,
        }

    feature_df = _engineer_time_features(daily_df)
    split_idx = max(1, min(len(feature_df) - 1, int(len(feature_df) * 0.8)))
    train_df = feature_df.iloc[:split_idx]
    test_df = feature_df.iloc[split_idx:]
    y_test = test_df["demand"]

    candidates = []
    # 1. Moving average baseline (uses strictly backward rolling_7 feature)
    ma_preds = np.clip(test_df["rolling_7"].values, 0.0, None)
    candidates.append(
        {
            "model": "MovingAverage7d",
            "mae": round(float(mean_absolute_error(y_test, ma_preds)), 3),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, ma_preds))), 3),
        }
    )

    # 2. Random Forest Regressor
    rf = RandomForestRegressor(n_estimators=120, max_depth=8, min_samples_leaf=2, random_state=42)
    rf.fit(train_df[FEATURE_COLUMNS], train_df["demand"])
    rf_preds = np.clip(rf.predict(test_df[FEATURE_COLUMNS]), 0.0, None)
    candidates.append(
        {
            "model": "RandomForestRegressor",
            "mae": round(float(mean_absolute_error(y_test, rf_preds)), 3),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, rf_preds))), 3),
        }
    )

    # 3. Gradient Boosting Regressor
    gb = GradientBoostingRegressor(n_estimators=100, max_depth=3, learning_rate=0.08, random_state=42)
    gb.fit(train_df[FEATURE_COLUMNS], train_df["demand"])
    gb_preds = np.clip(gb.predict(test_df[FEATURE_COLUMNS]), 0.0, None)
    candidates.append(
        {
            "model": "GradientBoostingRegressor",
            "mae": round(float(mean_absolute_error(y_test, gb_preds)), 3),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, gb_preds))), 3),
        }
    )

    candidates.sort(key=lambda item: (item["mae"], item["rmse"]))
    return {
        "product_id": product.id,
        "product_sku": product.sku,
        "status": "completed",
        "history_days_used": len(daily_df),
        "best_model": candidates[0]["model"],
        "models": candidates,
    }
