"""Integration tests for dashboard metrics, demand forecasting, reports, CSV export, and SSR."""

from fastapi.testclient import TestClient


def test_dashboard_starts_honestly_empty(client: TestClient, admin_headers: dict) -> None:
    """Empty databases report exact zeroes rather than fabricated demo numbers."""
    resp = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["kpis"]["total_products"] == 0
    assert data["kpis"]["total_sales_count"] == 0
    assert data["sales_trend"] == []


def test_forecast_insufficient_data_handling(client: TestClient, admin_headers: dict) -> None:
    """Products without enough daily history return insufficient_data instead of fake AI output."""
    cat = client.post("/api/v1/categories", json={"name": "Accessories"}, headers=admin_headers)
    prod = client.post(
        "/api/v1/products",
        json={
            "name": "Laptop Stand",
            "sku": "LS-900",
            "category_id": cat.json()["id"],
            "purchase_price": "15.00",
            "selling_price": "35.00",
            "min_stock_level": 8,
            "initial_quantity": 5,
        },
        headers=admin_headers,
    )
    prod_id = prod.json()["id"]

    run = client.post(
        "/api/v1/forecasts/run",
        json={"product_id": prod_id, "forecast_period_days": 30, "include_demo_data": False},
        headers=admin_headers,
    )
    assert run.status_code == 200
    body = run.json()
    assert body["generated_count"] == 0
    assert body["insufficient_data_count"] == 1
    assert body["forecasts"][0]["status"] == "insufficient_data"
    assert body["forecasts"][0]["mae"] is None


def test_seeded_demo_enables_ml_forecast_and_reports(client: TestClient, admin_headers: dict) -> None:
    """With 60 days of labeled demo history, RandomForestRegressor produces valid metrics."""
    seed = client.post("/api/v1/forecasts/seed-demo", headers=admin_headers)
    assert seed.status_code == 200
    assert seed.json()["created"]["products"] >= 6

    run = client.post(
        "/api/v1/forecasts/run",
        json={"forecast_period_days": 30, "include_demo_data": True},
        headers=admin_headers,
    )
    assert run.status_code == 200
    body = run.json()
    assert body["generated_count"] >= 1
    completed = [f for f in body["forecasts"] if f["status"] == "completed"]
    assert completed[0]["predicted_demand"] >= 0
    assert completed[0]["mae"] is not None
    assert completed[0]["rmse"] is not None

    # Verify all six report endpoints and CSV streaming download
    for report_type in (
        "inventory",
        "sales",
        "stock_movement",
        "supplier",
        "product_performance",
        "forecasting",
    ):
        r = client.get(f"/api/v1/reports/{report_type}", headers=admin_headers)
        assert r.status_code == 200, report_type
        assert r.json()["row_count"] >= 1

    csv_resp = client.get("/api/v1/reports/inventory/export", headers=admin_headers)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "SKU,Product,Category" in csv_resp.text


def test_ssr_routes_redirect_anonymous_and_render_health(client: TestClient) -> None:
    """Health check returns 200 and protected SSR pages redirect anonymous users to /login."""
    assert client.get("/health").status_code == 200
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200

    dash = client.get("/dashboard", follow_redirects=False)
    assert dash.status_code == 303
    assert dash.headers["location"] == "/login"
