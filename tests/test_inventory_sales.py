"""Integration tests for categories, suppliers, products, inventory ledger, sales, and alerts."""

from fastapi.testclient import TestClient


def _seed_basic_catalog(client: TestClient, headers: dict) -> tuple[int, int, int]:
    """Helper creating one category, one supplier, and one stocked product."""
    cat = client.post("/api/v1/categories", json={"name": "Electronics", "description": "Tech gear"}, headers=headers)
    assert cat.status_code == 201
    cat_id = cat.json()["id"]

    sup = client.post(
        "/api/v1/suppliers",
        json={"name": "Apex Supply", "contact_person": "Maya", "email": "maya@apexsupply.com", "lead_time_days": 5},
        headers=headers,
    )
    assert sup.status_code == 201
    sup_id = sup.json()["id"]

    prod = client.post(
        "/api/v1/products",
        json={
            "name": "Wireless Mouse",
            "sku": "wm-100",
            "category_id": cat_id,
            "supplier_id": sup_id,
            "purchase_price": "10.00",
            "selling_price": "25.00",
            "min_stock_level": 5,
            "initial_quantity": 20,
        },
        headers=headers,
    )
    assert prod.status_code == 201
    assert prod.json()["sku"] == "WM-100"
    assert prod.json()["quantity_on_hand"] == 20
    return cat_id, sup_id, prod.json()["id"]


def test_category_and_supplier_safe_deletion(client: TestClient, admin_headers: dict) -> None:
    """Referenced categories and suppliers cannot be deleted until products are removed."""
    cat_id, sup_id, prod_id = _seed_basic_catalog(client, admin_headers)

    assert client.delete(f"/api/v1/categories/{cat_id}", headers=admin_headers).status_code == 409
    assert client.delete(f"/api/v1/suppliers/{sup_id}", headers=admin_headers).status_code == 409

    # Deleting unreferenced product succeeds cleanly, unlocking category & supplier removal
    assert client.delete(f"/api/v1/products/{prod_id}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/v1/suppliers/{sup_id}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/v1/categories/{cat_id}", headers=admin_headers).status_code == 200


def test_inventory_ledger_and_negative_stock_protection(
    client: TestClient,
    admin_headers: dict,
    staff_headers: dict,
) -> None:
    """Stock-in, stock-out, and adjustments update quantities atomically with ledger entries."""
    _cat_id, _sup_id, prod_id = _seed_basic_catalog(client, admin_headers)

    stock_in = client.post(
        "/api/v1/inventory/stock-in",
        json={"product_id": prod_id, "quantity": 10, "reference": "PO-101", "reason": "Restock"},
        headers=staff_headers,
    )
    assert stock_in.status_code == 201
    assert stock_in.json()["previous_quantity"] == 20
    assert stock_in.json()["new_quantity"] == 30

    # Attempting to dispatch more than available must fail and preserve stock level
    too_much = client.post(
        "/api/v1/inventory/stock-out",
        json={"product_id": prod_id, "quantity": 999, "reference": "BAD-OUT"},
        headers=staff_headers,
    )
    assert too_much.status_code == 400
    assert client.get(f"/api/v1/products/{prod_id}", headers=staff_headers).json()["quantity_on_hand"] == 30

    # Staff cannot run admin physical count adjustments
    assert client.post(
        "/api/v1/inventory/adjust",
        json={"product_id": prod_id, "new_quantity": 4, "reason": "Unauthorized count"},
        headers=staff_headers,
    ).status_code == 403

    # Admin adjustment brings stock below threshold and triggers a low-stock alert
    adj = client.post(
        "/api/v1/inventory/adjust",
        json={"product_id": prod_id, "new_quantity": 4, "reason": "Annual cycle count"},
        headers=admin_headers,
    )
    assert adj.status_code == 201
    assert adj.json()["new_quantity"] == 4

    txs = client.get(f"/api/v1/inventory/transactions?product_id={prod_id}", headers=admin_headers).json()
    assert len(txs) == 3  # opening + stock_in + adjustment


def test_sale_calculation_rollback_and_deduplicated_alerts(
    client: TestClient,
    admin_headers: dict,
) -> None:
    """Sales deduct stock atomically, reject overselling, and avoid duplicate unread alerts."""
    _cat_id, _sup_id, prod_id = _seed_basic_catalog(client, admin_headers)

    # Oversell attempt must roll back completely
    failed_sale = client.post(
        "/api/v1/sales",
        json={"customer_name": "Too Large", "items": [{"product_id": prod_id, "quantity": 50}]},
        headers=admin_headers,
    )
    assert failed_sale.status_code == 400
    assert client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()["quantity_on_hand"] == 20

    # Valid sale: 16 * $25 = $400 - $20 line discount = $380 subtotal - $10 order discount = $370
    sale = client.post(
        "/api/v1/sales",
        json={
            "customer_name": "Acme Corp",
            "discount_amount": "10.00",
            "items": [{"product_id": prod_id, "quantity": 16, "discount_amount": "20.00"}],
        },
        headers=admin_headers,
    )
    assert sale.status_code == 201
    body = sale.json()
    assert body["subtotal_amount"] == "380.00"
    assert body["total_amount"] == "370.00"
    assert client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()["quantity_on_hand"] == 4

    # Selling 1 more unit while still low_stock must NOT duplicate the unread low_stock alert
    sale_two = client.post(
        "/api/v1/sales",
        json={"items": [{"product_id": prod_id, "quantity": 1}]},
        headers=admin_headers,
    )
    assert sale_two.status_code == 201

    alerts = client.get("/api/v1/notifications?unread_only=true", headers=admin_headers).json()
    low_stock_alerts = [a for a in alerts if a["notification_type"] == "low_stock"]
    assert len(low_stock_alerts) == 1

    # Product with sales history must be archived rather than hard-deleted
    del_resp = client.delete(f"/api/v1/products/{prod_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["outcome"] == "archived"
