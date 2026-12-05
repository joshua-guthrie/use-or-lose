"""Read, migrate, back up, and atomically replace Use or Lose JSON data."""

from __future__ import annotations

import json
import os
import shutil
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .storage_guard import check_write

LEGACY_TRANSACTION_AUDIT_FIELDS = {
    "void",
    "void_reason",
    "replaces_transaction_id",
    "correction_reason",
    "reconcile_history",
}


def ensure_data_dir(data_dir: Path) -> None:
    """Create the standard data-store directories when they are missing."""
    check_write(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "leave_years").mkdir(exist_ok=True)
    (data_dir / "holiday_cache").mkdir(exist_ok=True)
    (data_dir / "backups").mkdir(exist_ok=True)


def dump_store_json(value: object) -> str:
    """Encode new store content in insertion order, with ASCII escapes and one LF."""
    return json.dumps(value, indent=2, sort_keys=False, ensure_ascii=True, allow_nan=False) + "\n"


def atomic_write_json(path: Path, data: dict, overwrite: bool = True) -> None:
    """Publish UTF-8 JSON without platform newline translation."""
    atomic_write_bytes(path, dump_store_json(data).encode("utf-8"), overwrite=overwrite)


def atomic_write_bytes(path: Path, data: bytes, overwrite: bool = True) -> None:
    """Write or restore exact bytes through a temporary file on the same filesystem."""
    with _atomic_file(path, overwrite=overwrite) as handle:
        handle.write(data)


@contextmanager
def _atomic_file(path: Path, *, overwrite: bool):
    check_write(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"INVALID_PATH: refusing symbolic-link JSON destination: {path}")
    if path.exists() and not overwrite:
        raise FileExistsError(f"File already exists: {path}")

    temp_path: Path | None = None
    try:
        with NamedTemporaryFile(
            "wb",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            temp_path = Path(f.name)
            yield f
            f.flush()
            os.fsync(f.fileno())
        if overwrite:
            temp_path.replace(path)
        else:
            # Atomic create-if-absent; a racing creator must never be replaced
            # between an existence check and the final filesystem operation.
            os.link(temp_path, path)
            temp_path.unlink()
    except Exception:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
        raise


def backup_file(path: Path) -> Path:
    """Copy a data file into its store's backup directory under a unique name."""
    check_write(path)
    if not path.exists():
        raise FileNotFoundError(path)
    if path.parent.name in {"leave_years", "holiday_cache"}:
        data_dir = path.parent.parent
    else:
        data_dir = path.parent
    backup_dir = data_dir / "backups"
    check_write(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%dT%H%M%S%f")
    counter = 0
    while True:
        suffix = f".{timestamp}" if counter == 0 else f".{timestamp}.{counter}"
        backup_path = backup_dir / f"{path.name}{suffix}.bak"
        if not backup_path.exists():
            break
        counter += 1
    shutil.copy2(path, backup_path)
    return backup_path


def load_json(path: Path) -> dict:
    """Load one UTF-8 JSON object from disk."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def remove_legacy_transaction_history(data: dict) -> bool:
    """Remove superseded transactions and audit-only fields in place."""
    changed = data.pop("starting_balance_history", None) is not None
    transactions = data.get("transactions")
    if not isinstance(transactions, list):
        return changed

    retained = []
    for transaction in transactions:
        if not isinstance(transaction, dict):
            retained.append(transaction)
            continue
        if transaction.get("void") is True or transaction.get("direction") == "voided":
            changed = True
            continue
        for field in LEGACY_TRANSACTION_AUDIT_FIELDS:
            if field in transaction:
                del transaction[field]
                changed = True
        retained.append(transaction)

    if len(retained) != len(transactions):
        changed = True
    if changed:
        data["transactions"] = retained
    return changed


def write_json(
    path: Path,
    data: dict,
    backup: bool = True,
    *,
    today: date | None = None,
    expected_review_id: str | None = None,
    acknowledge_fmla_overlap: bool = False,
) -> None:
    """Optionally back up an existing file, then replace it atomically."""
    from .parental import validate_write

    validate_write(
        path,
        data,
        today=today,
        expected_review_id=expected_review_id,
        acknowledge_fmla_overlap=acknowledge_fmla_overlap,
    )
    if backup and path.exists():
        backup_file(path)
    atomic_write_json(path, data, overwrite=True)


def migrate_leave_year_files(data_dir: Path) -> int:
    """Normalize every leave-year file in a data store and return the change count."""
    year_dir = data_dir / "leave_years"
    if not year_dir.exists():
        return 0

    changed = 0
    for path in sorted(year_dir.glob("*.json")):
        data = load_json(path)
        if remove_legacy_transaction_history(data):
            write_json(path, data)
            changed += 1
    return changed
