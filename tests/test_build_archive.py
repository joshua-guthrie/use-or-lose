"""The shared portable-archive envelope (I16 D1) and the export_backup op."""

from __future__ import annotations

import json
from pathlib import Path

from useorlose.import_storage import build_archive
from useorlose.read_api import read

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "android" / "qa" / "fixtures" / "calendar-2026"


def _files() -> dict[str, dict]:
    return {
        "config.json": json.loads((FIXTURE / "config.json").read_text(encoding="utf-8")),
        "leave_years/2026.json": json.loads((FIXTURE / "leave_years" / "2026.json").read_text(encoding="utf-8")),
        "holiday_cache/federal_holidays_2026.json": json.loads(
            (FIXTURE / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8")
        ),
    }


def test_build_archive_matches_the_desktop_envelope() -> None:
    files = _files()
    archive = build_archive(files, source_label="some-dir", exported_at="2026-01-16T12:00:00")
    assert archive["schema_version"] == 1
    assert archive["exported_at"] == "2026-01-16T12:00:00"
    assert archive["source_data_dir"] == "some-dir"
    assert set(archive["leave_years"]) == {"2026"}
    assert set(archive["holiday_cache"]) == {"federal_holidays_2026"}
    assert archive["config"] == files["config.json"]
    # IDs survive verbatim.
    ids = {row["id"] for row in archive["leave_years"]["2026"]["transactions"]}
    assert "20260116-001" in ids


def test_export_backup_read_is_pure() -> None:
    files = _files()
    before = json.dumps(files, sort_keys=True)
    result = read(
        files,
        {"operation": "export_backup", "exported_at": "2026-01-16T00:00:00", "source_label": "android-test"},
        local_date="2026-01-16",
    )["result"]
    assert result["schema_version"] == 1
    assert result["source_data_dir"] == "android-test"
    assert list(result["leave_years"]) == ["2026"]
    assert json.dumps(files, sort_keys=True) == before
