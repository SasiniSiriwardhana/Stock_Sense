"""Central export point for every SQLAlchemy ORM model.

Importing this module ensures ``Base.metadata`` contains the full relational
schema before Alembic autogenerates migrations or tests initialize tables.
"""

from app.models.audit_log import AuditLog
from app.models.category import Category
from app.models.customer import Customer
from app.models.forecast import Forecast
from app.models.notification import Notification, NotificationSeverity, NotificationType
from app.models.product import Product
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem, PurchaseOrderStatus
from app.models.sale import Sale, SaleItem
from app.models.sale_return import SaleReturn, SaleReturnItem
from app.models.stock_transaction import StockTransaction, TransactionType
from app.models.supplier import Supplier
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse, WarehouseStock

__all__ = [
    "User",
    "UserRole",
    "Category",
    "Supplier",
    "Customer",
    "Product",
    "StockTransaction",
    "TransactionType",
    "Sale",
    "SaleItem",
    "SaleReturn",
    "SaleReturnItem",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "PurchaseOrderStatus",
    "Forecast",
    "Notification",
    "NotificationType",
    "NotificationSeverity",
    "AuditLog",
    "Warehouse",
    "WarehouseStock",
]
