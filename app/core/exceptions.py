"""Domain exception hierarchy translated consistently into HTTP API responses.

Raising semantic exceptions from the service layer keeps business logic decoupled
from FastAPI HTTP transport details while producing predictable error payloads.
"""


class StockSenseError(Exception):
    """Base exception carrying an HTTP status code and user-safe detail message."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFoundError(StockSenseError):
    """Raised when a requested entity does not exist in PostgreSQL."""

    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(message, status_code=404)


class ConflictError(StockSenseError):
    """Raised on uniqueness violations or unsafe deletions of referenced records."""

    def __init__(self, message: str = "Resource conflicts with existing data.") -> None:
        super().__init__(message, status_code=409)


class ValidationError(StockSenseError):
    """Raised when domain business rules reject an otherwise well-formed payload."""

    def __init__(self, message: str = "Invalid business operation.") -> None:
        super().__init__(message, status_code=422)


class InsufficientStockError(StockSenseError):
    """Raised when a stock-out or sale attempts to reduce inventory below zero."""

    def __init__(self, message: str = "Insufficient stock available for this operation.") -> None:
        super().__init__(message, status_code=400)


class AuthenticationError(StockSenseError):
    """Raised when credentials or JWT tokens are missing, expired, or invalid."""

    def __init__(self, message: str = "Authentication required or credentials invalid.") -> None:
        super().__init__(message, status_code=401)


class AuthorizationError(StockSenseError):
    """Raised when an authenticated user lacks the required role permission."""

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(message, status_code=403)
