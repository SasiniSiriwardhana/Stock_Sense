"""CLI entry point to populate optional demo inventory and historical sales data.

Usage:
    python -m scripts.seed_demo_data
"""

from app.database import SessionLocal
from app.services.seed_service import seed_demo_dataset


def main() -> None:
    """Open a database session and insert clearly flagged demo records."""
    db = SessionLocal()
    try:
        summary = seed_demo_dataset(db)
        print(f"Demo seed complete: {summary}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
