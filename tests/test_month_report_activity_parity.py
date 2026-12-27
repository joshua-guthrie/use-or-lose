"""I218: the phone Month table projects the same dated pay-period activity."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from typing import Any

import pytest

import test_accounting_movement_parity as movement_parity
from leave_year_support import tx
from test_accounting_movement_parity import _files, _year
from test_parental_details_parity import e06_config, e06_files
from useorlose import ledger, read_api

ROOT = Path(__file__).resolve().parents[1]
CALENDAR = ROOT / "android/qa/fixtures/calendar-2026"
JANUARY = "2026-01-16"
e08_files = movement_parity.e08_files
warn_files = movement_parity.warn_files


def _month(files: dict, month: int = 1, *, year: int = 2026, today: str = JANUARY) -> dict:
    return read_api.month_report(files, {"year": year, "month": month}, local_date=today)


def _figures(period: dict, category: str) -> tuple[float, ...]:
    return tuple(period[key][category] for key in ("earned", "used", "close"))


def _file_hashes(raw_files: dict[str, str]) -> dict[str, str]:
    return {name: sha256(raw.encode("utf-8")).hexdigest() for name, raw in raw_files.items()}


def _parsed_hashes(files: dict) -> dict[str, str]:
    return _file_hashes({name: json.dumps(document) for name, document in files.items()})


def _fixture_text() -> dict[str, str]:
    manifest = json.loads(CALENDAR.with_suffix(".manifest.json").read_text(encoding="utf-8"))["store"]
    raw = {name: (CALENDAR / name).read_bytes().decode("utf-8") for name in manifest["files"]}
    assert _file_hashes(raw) == manifest["files"]
    digest = sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in sorted(manifest["files"].items())).encode()
    ).hexdigest()
    assert digest == manifest["tree_digest"] == "03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9"
    return raw


def _bridge_call(raw_files: dict[str, str], *, year: int = 2026, month: int = 1, today: str = JANUARY) -> str:
    call = run_path(str(ROOT / "android/bridge/src/useorlose_probe.py"))["call"]
    payload = json.dumps(
        {
            "schema_version": 1,
            "local_date": today,
            "files": raw_files,
            "request": {"operation": "month_report", "year": year, "month": month},
        }
    )
    return call(payload)


def test_seeded_january_bridge_response_is_byte_identical() -> None:
    raw = _fixture_text()
    before = _file_hashes(raw)
    response = _bridge_call(raw)
    assert sha256(response.encode("utf-8")).hexdigest() == (
        "71ca1d459fd649ed528383adfcfb106022c242aa914926b2a9956d5b10fe69d4"
    )
    assert _bridge_call(raw) == response
    assert _file_hashes(raw) == before == _file_hashes(_fixture_text())
    cli = ROOT / "android/qa/golden/calendar-2026/month-2026-01.json"
    # Unlike the store fixture, the committed CLI JSON can be checked out
    # with CRLF on Windows. Hash its Git LF form, not checkout line endings.
    cli_lf = cli.read_text(encoding="utf-8").encode("utf-8")
    assert sha256(cli_lf).hexdigest() == "54687fc80ce995cc7a9d116efc722863e0bc7ece66c93a6680a84dd489fa9842"


def _sparse_january() -> dict:
    files = {path: json.loads(raw) for path, raw in _fixture_text().items()}
    year = files["leave_years/2026.json"]
    year["transactions"] = [
        row
        for row in year["transactions"]
        if not (row.get("source") == "auto_accrual" and row["category"] in {"annual", "sick"})
    ]
    return files


def test_sparse_cross_month_activity_and_today_boundaries() -> None:
    files = _sparse_january()
    clean = _month(files)
    assert clean == _month({path: json.loads(raw) for path, raw in _fixture_text().items()})
    assert [_figures(p, "annual") for p in clean["periods"]] == [(6.0, 14.0, 92.0), (6.0, 3.0, 95.0)]
    assert [_figures(p, "sick") for p in clean["periods"]] == [(4.0, 0.0, 24.0), (4.0, 0.0, 28.0)]

    rows = files["leave_years/2026.json"]["transactions"]
    rows.append(tx("planned", "2026-02-02", "annual", "used", 2, status="planned"))
    planned = _month(files)
    assert planned["periods"][0] == clean["periods"][0]
    assert _figures(planned["periods"][1], "annual") == (6.0, 5.0, 93.0)
    assert planned["today"] == clean["today"]
    assert planned["today"]["annual"] == 90.0
    assert 2 not in {p["number"] for p in _month(files, 2)["periods"]}
    rows.extend(
        [
            tx("denied", "2026-01-25", "annual", "used", 9, status="denied"),
            tx("cancelled", "2026-02-02", "annual", "used", 9, status="cancelled"),
            tx("void", "2026-02-07", "annual", "used", 9, void=True),
        ]
    )
    before = _parsed_hashes(files)
    assert _month(files) == _month(files) == planned
    assert _month(files, today="2026-02-01")["today"]["annual"] == 89.0
    assert _month(files, today="2026-02-02")["today"]["annual"] == 87.0
    assert _month(files, today="2026-02-07")["today"]["annual"] == 93.0
    assert _parsed_hashes(files) == before


@pytest.mark.parametrize("recorded_loss", [0, 3, 8])
def test_first_ineligible_day_and_stored_loss_are_one_period_close(e08_files: dict, recorded_loss: int) -> None:
    files = e08_files
    if recorded_loss:
        files["leave_years/2026.json"]["transactions"].append(
            tx("stored", "2026-02-07", "travel_comp", "forfeited", recorded_loss, earned_transaction_id="20260120-001")
        )
    before = _parsed_hashes(files)
    first, second = _month(files)["periods"]
    assert _figures(first, "travel_comp") == (8.0, 0.0, 8.0)
    assert _figures(second, "travel_comp") == (0.0, 0.0, 0.0)
    canonical = read_api.pay_period(files, {"year": 2026, "date": second["end"]}, local_date=JANUARY)
    assert canonical["activity"]["movements"]["travel_comp"]["forfeited"] == 8.0
    assert second["close"]["travel_comp"] == canonical["ending_balances"]["travel_comp"]
    assert _parsed_hashes(files) == before


def test_warn_only_close_is_available_not_ledger_hours(warn_files: dict) -> None:
    files = warn_files
    second = _month(files)["periods"][1]
    assert _figures(second, "comp") == (0.0, 0.0, 0.0)
    canonical = read_api.pay_period(files, {"year": 2026, "date": second["end"]}, local_date=JANUARY)
    assert canonical["activity"]["movements"]["comp"]["closing"] == 8.0
    assert canonical["ending_balances"]["comp"] == 0.0


def test_bank_credits_use_and_tracking_are_distinct_from_net_movement() -> None:
    files = _files(
        _year(
            starting_balances={"annual": 12.0},
            transactions=[
                tx("mirror", "2026-01-11", "annual", "starting_balance", 12),
                tx("correction", "2026-01-24", "annual", "adjusted", 3),
                tx("restored", "2026-01-12", "restored_annual", "restored", 2),
                tx("comp-earned", "2026-03-10", "comp", "earned", 24),
                tx("comp-payout", "2026-04-05", "comp", "paid_out", 8),
                tx("credit-earned", "2026-01-23", "credit", "earned", 30),
                tx("credit-used", "2026-02-07", "credit", "used", 2),
                tx("admin", "2026-01-25", "admin", "used", 2),
                tx("overtime", "2026-02-07", "overtime", "worked", 4),
            ],
        )
    )
    first, second = _month(files)["periods"]
    assert _figures(first, "annual") == (0.0, 0.0, 15.0)
    assert _figures(first, "restored_annual") == (2.0, 0.0, 2.0)
    assert _figures(first, "credit") == (30.0, 0.0, 30.0)
    assert _figures(second, "credit") == (0.0, 2.0, 22.0)
    assert second["used"]["admin"] == 2.0
    assert second["earned"]["admin"] == 0.0
    assert _figures(second, "overtime") == (0.0, 0.0, 4.0)
    payout = next(p for p in _month(files, 4)["periods"] if p["start"] <= "2026-04-05" <= p["end"])
    assert _figures(payout, "comp") == (0.0, 0.0, 16.0)
    canonical = read_api.pay_period(files, {"year": 2026, "date": payout["end"]}, local_date=JANUARY)
    assert canonical["activity"]["movements"]["comp"]["paid_out"] == 8.0
    assert canonical["ending_balances"]["comp"] == payout["close"]["comp"]


def test_overlapping_parental_windows_and_capacity_at_each_boundary() -> None:
    files = _files(
        _year(
            transactions=[
                tx("g1", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=40.0),
                tx("g2", "2026-10-01", "ppl", "earned", 480, scheduled_weekly_hours=40.0),
                tx("u1", "2026-10-05", "ppl", "used", 8, scheduled_weekly_hours=40.0),
                tx("explicit", "2026-10-06", "fmla", "used", 2, scheduled_weekly_hours=40.0),
                tx("future", "2026-10-20", "ppl", "used", 4, scheduled_weekly_hours=40.0, status="planned"),
            ],
        ),
        e06_config(),
    )
    today = "2026-10-05"
    result = _month(files, 10, today=today)
    # The first October period begins after the grant/use period. Inspect
    # September as well to exercise the full Sep 20–Oct 3 boundary.
    grant = _month(files, 9, today=today)["periods"][-1]
    assert grant["end"] == "2026-10-03"
    assert _figures(grant, "ppl") == (480.0, 0.0, 480.0)
    first, second = result["periods"]
    assert _figures(first, "ppl") == (0.0, 8.0, 472.0)
    assert _figures(first, "fmla") == (0.0, 10.0, 470.0)
    assert _figures(second, "fmla") == (0.0, 4.0, 466.0)
    assert result["today"]["fmla"] == 472.0
    assert result["today"]["ppl"] == 472.0
    for period in (first, second):
        canonical = read_api.pay_period(files, {"year": 2026, "date": period["end"]}, local_date=today)
        assert len(canonical["activity"]["movements"]["ppl"]["windows"]) == 2
        assert period["used"]["ppl"] == canonical["activity"]["movements"]["ppl"]["used"]
        assert period["used"]["fmla"] == canonical["activity"]["used"]["fmla"]
        assert period["close"]["fmla"] == canonical["parental"]["fmla"]["remaining_hours"]
        assert period["close"]["ppl"] == canonical["ending_balances"]["ppl"]


def test_linked_parental_expiry_and_missing_source_do_not_write() -> None:
    files = e06_files()
    before = _parsed_hashes(files)
    result = _month(files, 8, year=2027, today="2027-09-01")
    period = next(p for p in result["periods"] if p["start"] <= "2027-09-01" <= p["end"])
    assert _figures(period, "ppl") == (0.0, 0.0, 0.0)
    assert period["used"]["fmla"] == 0.0
    canonical = read_api.pay_period(files, {"year": 2027, "date": period["end"]}, local_date="2027-09-01")
    assert canonical["activity"]["movements"]["ppl"]["expired"] == 464.0
    assert canonical["activity"]["used"].get("fmla", 0.0) == 0.0
    assert period["close"]["fmla"] == canonical["parental"]["fmla"]["remaining_hours"]
    assert _parsed_hashes(files) == before

    missing = deepcopy(files)
    del missing["leave_years/2026.json"]
    before_error = _parsed_hashes(missing)
    for _ in range(2):
        with pytest.raises(read_api.ReadApiError) as caught:
            _month(missing, 8, year=2027, today="2027-09-01")
        assert (caught.value.code, caught.value.field) == ("MISSING_SOURCE_YEAR", "leave_year")
        assert "2026" in str(caught.value)
    assert _parsed_hashes(missing) == before_error
    raw = {name: json.dumps(payload) for name, payload in missing.items()}
    before_raw = _file_hashes(raw)
    response = _bridge_call(raw, year=2027, month=8, today="2027-09-01")
    assert json.loads(response)["error"]["code"] == "MISSING_SOURCE_YEAR"
    assert _bridge_call(raw, year=2027, month=8, today="2027-09-01") == response
    assert _file_hashes(raw) == before_raw


def test_unknown_parental_capacity_keeps_numeric_zero() -> None:
    files = _files(_year(transactions=[tx("unverified-use", "2026-01-12", "ppl", "used", 8)]))
    result = _month(files)
    canonical = read_api.pay_period(files, {"year": 2026, "date": "2026-01-12"}, local_date=JANUARY)
    assert canonical["ending_balances"]["ppl"] is None
    assert result["today"]["ppl"] == 0.0
    assert all(p["close"]["ppl"] == 0.0 for p in result["periods"])

    incomplete = _files(_year(transactions=[tx("track", "2026-01-12", "fmla", "used", 2)]))
    result = _month(incomplete)
    assert result["periods"][0]["used"]["fmla"] == 2.0
    assert result["periods"][0]["close"]["fmla"] == result["today"]["fmla"] == 0.0


def test_one_replay_covers_today_and_both_periods_without_raw_adapter_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    files = _sparse_january()
    replays: list[tuple[date, date]] = []
    streams: list[dict] = []
    period_reads: list[tuple[str, dict]] = []
    resolve = ledger.resolve_accounting_activity
    calculate = read_api.calculate_pay_period_activity

    def replay(snapshot: dict, **kwargs: Any) -> dict:
        replays.append((kwargs["today"], kwargs["horizon"]))
        stream = resolve(snapshot, **kwargs)
        streams.append(stream)
        return stream

    def period(snapshot: dict, day: str, *, activity: dict) -> dict:
        period_reads.append((day, activity))
        return calculate(snapshot, day, activity=activity)

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Month must not do a second raw eligibility or balance pass")

    monkeypatch.setattr(ledger, "resolve_accounting_activity", replay)
    monkeypatch.setattr(ledger, "calculate_balances", forbidden)
    monkeypatch.setattr(read_api, "calculate_balances", forbidden)
    monkeypatch.setattr(read_api, "transaction_is_effective", forbidden)
    monkeypatch.setattr(read_api, "calculate_pay_period_activity", period)
    assert len(_month(files)["periods"]) == 2
    assert replays == [(date(2026, 1, 16), date(2026, 2, 7))]
    assert [day for day, _ in period_reads] == ["2026-01-11", "2026-01-25"]
    assert all(stream is streams[0] for _, stream in period_reads)

    # A short leave year gives a valid month with no matching period starts.
    empty = _files(_year(count=1, starting_balances={"annual": 11}))
    result = _month(empty, 2)
    assert result["periods"] == []
    assert result["today"]["annual"] == 11.0
    assert replays[-1] == (date(2026, 1, 16), date(2026, 1, 16))
    assert len(period_reads) == 2

    _month(files, today="2026-02-08")
    assert replays[-1] == (date(2026, 2, 8), date(2026, 2, 8))
