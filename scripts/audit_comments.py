"""Audit utility counting meaningful source-code comments across StockSense files.

Excludes documentation markdown, git metadata, caches, and virtual environments
so the resulting report reflects only genuine engineering commentary inside
Python, JavaScript, CSS, HTML templates, and Alembic configuration.
"""

from collections import defaultdict
from pathlib import Path
import re
from typing import Dict, Tuple

SUPPORTED_EXTENSIONS = {".py", ".js", ".css", ".html", ".ini"}
IGNORED_PARTS = {".git", ".pytest_cache", "__pycache__", ".venv", "venv", "node_modules"}


def count_file_comments(path: Path) -> int:
    """Count meaningful comment lines/blocks inside a single source file."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    suffix = path.suffix.lower()
    count = 0

    if suffix in {".py", ".ini"}:
        # Count single-line comments excluding empty hashes or shebangs
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") and len(stripped) > 2 and not stripped.startswith("#!"):
                count += 1
        if suffix == ".py":
            # Count meaningful non-empty lines inside Python module/class/function docstrings
            for match in re.finditer(r'"""([\s\S]*?)"""', text):
                lines = [ln.strip() for ln in match.group(1).splitlines() if ln.strip()]
                count += len(lines)
    elif suffix in {".js", ".css"}:
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//") and len(stripped) > 3:
                count += 1
        for match in re.finditer(r"/\*([\s\S]*?)\*/", text):
            lines = [ln.strip(" *") for ln in match.group(1).splitlines() if ln.strip(" *")]
            count += len(lines)
    elif suffix == ".html":
        for match in re.finditer(r"<!--([\s\S]*?)-->", text):
            lines = [ln.strip() for ln in match.group(1).splitlines() if ln.strip()]
            count += len(lines)
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("//") and len(stripped) > 3:
                count += 1

    return count


def audit_repository(root: Path = Path(".")) -> Tuple[int, Dict[str, int]]:
    """Scan all source files under root and aggregate counts per module directory."""
    by_module: Dict[str, int] = defaultdict(int)
    total = 0

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if any(part in IGNORED_PARTS for part in path.parts):
            continue
        file_count = count_file_comments(path)
        if file_count == 0:
            continue
        key = path.parts[0] if len(path.parts) == 1 else "/".join(path.parts[:2])
        by_module[key] += file_count
        total += file_count

    return total, dict(by_module)


def main() -> None:
    """Print a sorted comment-count breakdown by module and grand total."""
    total, by_module = audit_repository()
    print(f"{'Module':<30} {'Meaningful Comments':>20}")
    print("-" * 52)
    for module, count in sorted(by_module.items(), key=lambda item: (-item[1], item[0])):
        print(f"{module:<30} {count:>20}")
    print("-" * 52)
    print(f"{'TOTAL':<30} {total:>20}")


if __name__ == "__main__":
    main()
