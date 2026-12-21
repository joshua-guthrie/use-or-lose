"""Verify atomic writes and backups preserve data under failure and collision."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest

import useorlose.storage as storage
from useorlose.storage import atomic_write_json, backup_file, dump_store_json, remove_legacy_transaction_history


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            {"z": {"b": 2, "a": 1}, "a": [2, 1]},
            b'{\n  "z": {\n    "b": 2,\n    "a": 1\n  },\n  "a": [\n    2,\n    1\n  ]\n}\n',
        ),
        ({"text": "Café 😀"}, b'{\n  "text": "Caf\\u00e9 \\ud83d\\ude00"\n}\n'),
        (
            {"hours": [2.25, 0.125, 1.0, -0.0, 1]},
            b'{\n  "hours": [\n    2.25,\n    0.125,\n    1.0,\n    -0.0,\n    1\n  ]\n}\n',
        ),
        ({}, b"{}\n"),
    ],
    ids=["order", "ascii-escapes", "number-spellings", "one-lf"],
)
def test_store_codec_and_atomic_file_match_independent_literals(tmp_path: Path, value: dict, expected: bytes) -> None:
    assert dump_store_json(value).encode("utf-8") == expected
    path = tmp_path / "payload.json"
    atomic_write_json(path, value, overwrite=False)
    assert path.read_bytes() == expected


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_values_produce_no_output_or_atomic_replacement(tmp_path: Path, number: float) -> None:
    invalid = {"nested": [number]}
    with pytest.raises(ValueError):
        dump_store_json(invalid)

    path = tmp_path / "payload.json"
    with pytest.raises(ValueError):
        atomic_write_json(path, invalid, overwrite=False)
    assert list(tmp_path.iterdir()) == []

    original = sha256(b'{"keep":true}\r\n').digest()
    path.write_bytes(b'{"keep":true}\r\n')
    with pytest.raises(ValueError):
        atomic_write_json(path, invalid)
    assert sha256(path.read_bytes()).digest() == original
    assert list(tmp_path.iterdir()) == [path]


def test_atomic_write_json_rejects_overwrite_without_creating_temp_file(tmp_path: Path) -> None:
    path = tmp_path / "payload.json"
    path.write_text('{"original": true}\n', encoding="utf-8")

    with pytest.raises(FileExistsError):
        atomic_write_json(path, {"updated": True}, overwrite=False)

    assert path.read_text(encoding="utf-8") == '{"original": true}\n'
    assert sorted(item.name for item in tmp_path.iterdir()) == ["payload.json"]


def test_atomic_write_json_cleans_temp_file_on_serialization_failure(tmp_path: Path) -> None:
    path = tmp_path / "payload.json"

    with pytest.raises(TypeError):
        atomic_write_json(path, {"bad": {1, 2, 3}})

    assert not any(tmp_path.iterdir())


def test_atomic_write_json_cleans_temp_file_on_replace_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "payload.json"

    def fail_replace(self: Path, target: Path) -> Path:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(Path, "replace", fail_replace)

    with pytest.raises(OSError, match="simulated replace failure"):
        atomic_write_json(path, {"updated": True})

    assert not any(tmp_path.iterdir())


def test_backup_file_uses_unique_names_within_same_second(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "data" / "leave_years" / "2026.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"a": 1}\n', encoding="utf-8")

    frozen = datetime(2026, 7, 16, 12, 0, 0, 123456)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return frozen

    monkeypatch.setattr(storage, "datetime", FrozenDateTime)

    first = backup_file(source)
    second = backup_file(source)

    assert first != second
    assert first.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert second.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert len(list(source.parent.parent.joinpath("backups").iterdir())) == 2


def test_config_backup_stays_inside_data_directory(tmp_path: Path) -> None:
    data_dir = tmp_path / "useorlose-data"
    data_dir.mkdir()
    config = data_dir / "config.json"
    config.write_text('{"schema_version": 1}\n', encoding="utf-8")

    backup = backup_file(config)

    assert backup.parent == data_dir / "backups"
    assert backup.read_text(encoding="utf-8") == config.read_text(encoding="utf-8")
    assert not (tmp_path / "backups").exists()


def _legacy_store() -> dict:
    """A mixed ledger exercising every legacy-field removal branch."""
    return {
        "leave_year": 2026,
        "starting_balance_history": [{"annual": 10.0}],
        "transactions": [
            {"id": "a", "date": "2026-01-11", "void": True, "void_reason": "Entered twice"},
            {"id": "b", "date": "2026-01-12", "direction": "voided", "hours": 1.0},
            {
                "id": "c",
                "date": "2026-01-13",
                "void": False,
                "void_reason": "Kept after review",
                "replaces_transaction_id": "old",
                "correction_reason": "Typo",
                "reconcile_history": [{"old": {"hours": 1.0}}],
                "note": "unrelated field survives",
                "hours": 2.0,
            },
            "not-a-dict",
            {"id": "d", "date": "2026-01-14", "hours": 3.0, "note": "plain row"},
        ],
    }


def test_remove_legacy_transaction_history_strips_and_retains_exactly():
    data = _legacy_store()

    changed = remove_legacy_transaction_history(data)

    assert changed is True
    assert "starting_balance_history" not in data
    assert data["transactions"] == [
        # void:true and direction:"voided" rows are removed.
        # The void:false row is kept, minus every audit field.
        {"id": "c", "date": "2026-01-13", "note": "unrelated field survives", "hours": 2.0},
        # Non-dict rows are preserved untouched and in order.
        "not-a-dict",
        # Plain rows keep their unrelated fields.
        {"id": "d", "date": "2026-01-14", "hours": 3.0, "note": "plain row"},
    ]
    for field in ("void", "void_reason", "replaces_transaction_id", "correction_reason", "reconcile_history"):
        assert all(field not in row for row in data["transactions"] if isinstance(row, dict))


def test_remove_legacy_transaction_history_returns_true_once_then_false():
    data = _legacy_store()

    assert remove_legacy_transaction_history(data) is True
    after_first = deepcopy(data)
    assert remove_legacy_transaction_history(data) is False
    # The second pass changed nothing: no migration, no store write.
    assert data == after_first


def test_remove_legacy_transaction_history_without_transactions_or_fields_is_false():
    assert remove_legacy_transaction_history({"leave_year": 2026}) is False
    data = {"transactions": "not-a-list"}
    assert remove_legacy_transaction_history(data) is False
