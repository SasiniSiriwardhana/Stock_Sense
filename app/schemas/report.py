"""Pydantic schemas for tabular business analytics reports and CSV exports."""

from typing import Any, Dict, List

from pydantic import BaseModel


class ReportResponse(BaseModel):
    """Generic tabular report structure consumed by both UI tables and CSV export."""

    report_type: str
    title: str
    columns: List[str]
    rows: List[Dict[str, Any]]
    row_count: int
