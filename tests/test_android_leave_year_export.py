"""Host contract for the Android bridge's bare leave-year attachment."""

import json
from hashlib import sha256

import pytest

from android_bridge_support import LEDGER, ROOT, bridge_call
from useorlose.storage import dump_store_json

BOUNDS = {"leave_year_start": "2026-01-11", "leave_year_end": "2027-01-09"}


def _export(**request):
    return bridge_call("maintenance", "leave_year_export", **request)


def _assert_error(response, code, field):
    assert set(response) == {"schema_version", "ok", "error"}
    assert response["schema_version"] == 1 and response["ok"] is False
    error = response["error"]
    assert set(error) == {"code", "field", "message"}
    assert (error["code"], error["field"]) == (code, field)
    assert isinstance(error["message"], str) and error["message"].strip()


@pytest.mark.parametrize(("year", "schema"), [(1, {}), (9998, {"schema_version": 1}), (2026, {})])
def test_export_only_reencodes_the_selected_stored_object(year, schema):
    stored = {
        "leave_year": year,
        **schema,
        "leave_year_start": f"{year:04d}-01-01",
        "leave_year_end": f"{year:04d}-12-31",
        "transactions": [{"id": "stored-id", "comment": "Café 😀", "hours": 2.25, "void": True}],
        "initialization": {"mode": "carryover", "source_leave_year": year - 1},
        "starting_balance_history": None,
        "unknown_field": [1.0, True, -0.0],
    }
    legacy_text = " \r\n" + json.dumps(stored, ensure_ascii=False) + "\r\n"
    files = {
        f"leave_years/{year}.json": legacy_text,
        "leave_years/2025.json": "not parsed",
        "config.json": "not parsed",
        "holiday_cache/year_2026.json": "not parsed",
    }
    assert _export(year=year, files=files) == {
        "schema_version": 1,
        "ok": True,
        "result": {"text": dump_store_json(json.loads(legacy_text))},
    }


def test_export_preserves_pinned_editable_sc2_ledger_bytes():
    fixture = ROOT / "android/qa/fixtures/editable-fixture"
    manifest = json.loads((fixture / "editable-day-2026.manifest.json").read_bytes())["store"]
    files = {name: (ROOT / manifest["path"] / name).read_bytes() for name in manifest["files"]}
    result = _export(year=2026, files={name: raw.decode("utf-8") for name, raw in files.items()})
    assert result == {"schema_version": 1, "ok": True, "result": {"text": files[LEDGER].decode("utf-8")}}
    assert sha256(result["result"]["text"].encode("utf-8")).hexdigest() == manifest["files"][LEDGER]


@pytest.mark.parametrize("year", [None, True, 2026.0, "2026"])
def test_export_rejects_noninteger_year(year):
    _assert_error(_export(year=year, files={}), "INVALID_REQUEST", "year")


@pytest.mark.parametrize("year", [0, 9999])
def test_export_rejects_out_of_range_year(year):
    _assert_error(_export(year=year, files={}), "INVALID_YEAR", "year")


@pytest.mark.parametrize("files", [None, [], {LEDGER: None}, {"config.json": {}}])
def test_export_rejects_malformed_files_map(files):
    _assert_error(_export(year=2026, files=files), "INVALID_REQUEST", "files")


@pytest.mark.parametrize("schema", [True, 1.0, 2])
def test_export_rejects_unsupported_request_schema(schema):
    _assert_error(_export(schema_version=schema, year=2026, files={}), "INVALID_REQUEST", "schema_version")


def test_export_requires_the_exact_source_path():
    text = json.dumps({"leave_year": 2026, **BOUNDS})
    files = {"leave_years/02026.json": text, "2026.json": text, "leave_years/2025.json": text}
    _assert_error(_export(year=2026, files=files), "MISSING_SOURCE_YEAR", LEDGER)


@pytest.mark.parametrize("text", ["{", "null", "[]", '{"leave_year": 2026}'])
def test_export_rejects_invalid_or_incomplete_ledger_text(text):
    _assert_error(_export(year=2026, files={LEDGER: text}), "INVALID_LEDGER", LEDGER)


@pytest.mark.parametrize(
    ("year", "patch"),
    [
        (2026, {"leave_year": 2027}),
        (2026, {"leave_year": 2026.0}),
        (1, {"leave_year": True}),
        (2026, {"transactions": [None]}),
        (2026, {"schema_version": True}),
        (2026, {"schema_version": 1.0}),
        (2026, {"schema_version": 2}),
        (2026, {"leave_year_start": "2026-02-30"}),
        (2026, {"leave_year_start": "20260111"}),
        (2026, {"leave_year_end": "2026-01-10"}),
        (2026, {"extra": {"nonfinite": float("nan")}}),
    ],
)
def test_export_rejects_invalid_ledger_metadata_or_encoding(year, patch):
    path = f"leave_years/{year}.json"
    text = json.dumps({"leave_year": year, **BOUNDS, **patch})
    _assert_error(_export(year=year, files={path: text}), "INVALID_LEDGER", path)
