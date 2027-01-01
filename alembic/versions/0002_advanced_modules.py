"""Add purchase orders, customers, sales returns, audit logs, and multi-warehouse tables.

Revision ID: 0002_advanced_modules
Revises: 0001_initial_schema
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_advanced_modules"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create tables supporting purchasing, customers, returns, audits, and warehouses."""
    op.create_table(
        "customers",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_customers_email"),
    )
    op.create_index("ix_customers_full_name", "customers", ["full_name"])

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("po_number", sa.String(length=40), nullable=False),
        sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("draft", "ordered", "received", "cancelled", name="po_status_enum", native_enum=False),
            nullable=False,
        ),
        sa.Column("expected_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("po_number", name="uq_purchase_orders_po_number"),
        sa.CheckConstraint("total_amount >= 0", name="ck_po_total_non_negative"),
    )
    op.create_index("ix_po_status_created", "purchase_orders", ["status", "created_at"])

    op.create_table(
        "purchase_order_items",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("purchase_order_id", sa.Integer(), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity_ordered", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity_ordered > 0", name="ck_po_item_qty_positive"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_po_item_cost_non_negative"),
        sa.CheckConstraint("line_total >= 0", name="ck_po_item_total_non_negative"),
    )

    op.create_table(
        "sale_returns",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("return_number", sa.String(length=40), nullable=False),
        sa.Column("sale_id", sa.Integer(), sa.ForeignKey("sales.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("refund_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("return_number", name="uq_sale_returns_return_number"),
        sa.CheckConstraint("refund_amount >= 0", name="ck_sale_returns_refund_non_negative"),
    )

    op.create_table(
        "sale_return_items",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("sale_return_id", sa.Integer(), sa.ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity_returned", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("line_refund", sa.Numeric(12, 2), nullable=False),
        sa.CheckConstraint("quantity_returned > 0", name="ck_return_item_qty_positive"),
        sa.CheckConstraint("unit_price >= 0", name="ck_return_item_price_non_negative"),
        sa.CheckConstraint("line_refund >= 0", name="ck_return_item_refund_non_negative"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("entity_id", sa.String(length=60), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_entity_created", "audit_logs", ["entity_type", "created_at"])
    op.create_index("ix_audit_user_created", "audit_logs", ["user_id", "created_at"])

    op.create_table(
        "warehouses",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", name="uq_warehouses_name"),
        sa.UniqueConstraint("code", name="uq_warehouses_code"),
    )

    op.create_table(
        "warehouse_stock",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("warehouse_id", "product_id", name="uq_warehouse_product"),
        sa.CheckConstraint("quantity >= 0", name="ck_warehouse_stock_non_negative"),
    )


def downgrade() -> None:
    """Drop advanced module tables in reverse dependency order."""
    op.drop_table("warehouse_stock")
    op.drop_table("warehouses")
    op.drop_table("audit_logs")
    op.drop_table("sale_return_items")
    op.drop_table("sale_returns")
    op.drop_table("purchase_order_items")
    op.drop_table("purchase_orders")
    op.drop_table("customers")
