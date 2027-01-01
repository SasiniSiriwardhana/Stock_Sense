"""Integration tests covering purchase orders, CSV import, customers, returns, warehouses, and audits."""

import io

from fastapi.testclient import TestClient


def _create_catalog(client: TestClient, headers: dict) -> tuple[int, int, int]:
    """Create a category, supplier, and product for advanced workflow tests."""
    cat = client.post("/api/v1/categories", json={"name": "Hardware"}, headers=headers)
    assert cat.status_code == 201
    sup = client.post(
        "/api/v1/suppliers",
        json={"name": "Global Parts", "email": "orders@globalparts.com", "lead_time_days": 4},
        headers=headers,
    )
    assert sup.status_code == 201
    prod = client.post(
        "/api/v1/products",
        json={
            "name": "Ethernet Switch",
            "sku": "ES-24",
            "category_id": cat.json()["id"],
            "supplier_id": sup.json()["id"],
            "purchase_price": "40.00",
            "selling_price": "79.00",
            "min_stock_level": 5,
            "initial_quantity": 10,
        },
        headers=headers,
    )
    assert prod.status_code == 201
    return cat.json()["id"], sup.json()["id"], prod.json()["id"]


def test_purchase_order_lifecycle_and_auto_stock_in(client: TestClient, admin_headers: dict) -> None:
    """Draft -> Ordered -> Received transitions atomically add stock via the ledger."""
    _cat_id, sup_id, prod_id = _create_catalog(client, admin_headers)

    po = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": sup_id,
            "items": [{"product_id": prod_id, "quantity_ordered": 15}],
        },
        headers=admin_headers,
    )
    assert po.status_code == 201
    po_id = po.json()["id"]
    assert po.json()["status"] == "draft"
    assert po.json()["total_amount"] == "600.00"

    # Cannot skip directly from draft to received
    assert client.post(f"/api/v1/purchase-orders/{po_id}/status/received", headers=admin_headers).status_code == 422

    # Valid transitions: draft -> ordered -> received
    assert client.post(f"/api/v1/purchase-orders/{po_id}/status/ordered", headers=admin_headers).status_code == 200
    rec = client.post(f"/api/v1/purchase-orders/{po_id}/status/received", headers=admin_headers)
    assert rec.status_code == 200
    assert rec.json()["status"] == "received"

    updated_prod = client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()
    assert updated_prod["quantity_on_hand"] == 25  # 10 opening + 15 received

    # Audit log captures PO lifecycle events
    logs = client.get("/api/v1/audit-logs?entity_type=purchase_order", headers=admin_headers).json()
    assert len(logs) >= 3


def test_bulk_csv_product_import_preview_and_commit(client: TestClient, admin_headers: dict) -> None:
    """CSV import previews valid/invalid rows on dry_run and commits valid SKUs with ledger rows."""
    _create_catalog(client, admin_headers)
    csv_body = (
        "name,sku,category,supplier,purchase_price,selling_price,min_stock_level,initial_quantity\n"
        "Patch Cable 1m,PC-1M,Hardware,Global Parts,2.50,6.00,10,50\n"
        "Duplicate Switch,ES-24,Hardware,Global Parts,40.00,79.00,5,1\n"
        "Bad Category Item,BC-01,MissingCat,,5.00,10.00,2,3\n"
    )

    preview = client.post(
        "/api/v1/products/import-csv?dry_run=true",
        files={"file": ("products.csv", io.BytesIO(csv_body.encode("utf-8")), "text/csv")},
        headers=admin_headers,
    )
    assert preview.status_code == 200
    assert preview.json()["valid_count"] == 1
    assert preview.json()["imported_count"] == 0
    assert preview.json()["error_count"] == 2

    real_import = client.post(
        "/api/v1/products/import-csv?dry_run=false",
        files={"file": ("products.csv", io.BytesIO(csv_body.encode("utf-8")), "text/csv")},
        headers=admin_headers,
    )
    assert real_import.status_code == 200
    assert real_import.json()["imported_count"] == 1


def test_customers_and_sales_return_restocking(client: TestClient, admin_headers: dict) -> None:
    """Customers link order counts and returns safely restore units without over-refunding."""
    _cat_id, _sup_id, prod_id = _create_catalog(client, admin_headers)

    cust = client.post(
        "/api/v1/customers",
        json={"full_name": "Nadia Perera", "email": "nadia@customer.org", "phone": "0771234567"},
        headers=admin_headers,
    )
    assert cust.status_code == 201

    sale = client.post(
        "/api/v1/sales",
        json={"customer_name": "Nadia Perera", "items": [{"product_id": prod_id, "quantity": 4}]},
        headers=admin_headers,
    )
    assert sale.status_code == 201
    sale_id = sale.json()["id"]
    assert client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()["quantity_on_hand"] == 6

    # Order count matches customer name
    listed = client.get("/api/v1/customers?search=Nadia", headers=admin_headers).json()
    assert listed[0]["order_count"] == 1

    # Cannot return more than sold
    bad_ret = client.post(
        "/api/v1/sale-returns",
        json={"sale_id": sale_id, "items": [{"product_id": prod_id, "quantity_returned": 9}]},
        headers=admin_headers,
    )
    assert bad_ret.status_code == 422

    # Valid partial return restores stock back from 6 -> 8
    ok_ret = client.post(
        "/api/v1/sale-returns",
        json={"sale_id": sale_id, "reason": "Defective ports", "items": [{"product_id": prod_id, "quantity_returned": 2}]},
        headers=admin_headers,
    )
    assert ok_ret.status_code == 201
    assert ok_ret.json()["refund_amount"] == "158.00"
    assert client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()["quantity_on_hand"] == 8


def test_multi_warehouse_allocation_and_transfer(client: TestClient, admin_headers: dict) -> None:
    """Inter-warehouse transfers move stock atomically and reject insufficient source stock."""
    _cat_id, _sup_id, prod_id = _create_catalog(client, admin_headers)

    w1 = client.post("/api/v1/warehouses", json={"name": "Colombo Hub", "code": "CMB"}, headers=admin_headers).json()
    w2 = client.post("/api/v1/warehouses", json={"name": "Kandy Store", "code": "KDY"}, headers=admin_headers).json()

    alloc = client.post(
        "/api/v1/warehouses/allocate",
        json={"warehouse_id": w1["id"], "product_id": prod_id, "quantity": 10},
        headers=admin_headers,
    )
    assert alloc.status_code == 200

    # Reject transfer larger than available
    too_big = client.post(
        "/api/v1/warehouses/transfer",
        json={"from_warehouse_id": w1["id"], "to_warehouse_id": w2["id"], "product_id": prod_id, "quantity": 25},
        headers=admin_headers,
    )
    assert too_big.status_code == 400

    moved = client.post(
        "/api/v1/warehouses/transfer",
        json={"from_warehouse_id": w1["id"], "to_warehouse_id": w2["id"], "product_id": prod_id, "quantity": 4},
        headers=admin_headers,
    )
    assert moved.status_code == 200
    assert moved.json()["quantity"] == 4


def test_forecast_model_comparison_benchmark(client: TestClient, admin_headers: dict) -> None:
    """Model comparison endpoint ranks MovingAverage, RandomForest, and GradientBoosting."""
    client.post("/api/v1/forecasts/seed-demo", headers=admin_headers)
    products = client.get("/api/v1/products", headers=admin_headers).json()
    prod_id = products[0]["id"]

    cmp_resp = client.get(f"/api/v1/forecasts/compare/{prod_id}?include_demo_data=true", headers=admin_headers)
    assert cmp_resp.status_code == 200
    body = cmp_resp.json()
    assert body["status"] == "completed"
    assert len(body["models"]) == 3
    assert body["best_model"] in {"MovingAverage7d", "RandomForestRegressor", "GradientBoostingRegressor"}


def test_advanced_ssr_routes_require_auth(client: TestClient) -> None:
    """Protected advanced HTML views redirect unauthenticated visitors to /login."""
    for path in ("/purchase-orders", "/customers", "/warehouses", "/audit-logs", "/suppliers/1"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 303
        assert resp.headers["location"] == "/login"
