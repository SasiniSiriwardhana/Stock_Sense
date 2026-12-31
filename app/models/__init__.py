"""Central export point for every SQLAlchemy ORM model.

Importing this module ensures ``Base.metadata`` contains the full relational
schema before Alembic autogenerates migrations or tests initialize tables.
"""

from app.models.category import Category
from app.models.forecast import Forecast
from app.models.notification import Notification, NotificationSeverity, NotificationType
from app.models.product import Product
from app.models.sale import Sale, SaleItem
from app.models.stock_transaction import StockTransaction, TransactionType
from app.models.supplier import Supplier
from app.models.user import User, UserRole

__all__ = [
    "User",
    "UserRole",
    "Category",
    "Supplier",
    "Product",
    "StockTransaction",
    "TransactionType",
    "Sale",
    "SaleItem",
    "Forecast",
    "Notification",
    "NotificationType",
    "NotificationSeverity",
]
