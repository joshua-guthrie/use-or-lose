"""Host CLI/Android byte-oracle plumbing for SC2."""

import json
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from runpy import run_path

from typer.testing import CliRunner

from useorlose import editing, expirations, transaction_model
from useorlose.cli import app
from useorlose.commands import expirations as expiration_command

ROOT = Path(__file__).resolve().parents[1]
ZONE = "America/New_York"
DAY = "2026-01-16"
LEDGER = "leave_years/2026.json"


def freeze_write_clock(monkeypatch, day=DAY):
    # All fixed dates are in New York standard time (no host tzdata needed).
    local = datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=timezone(timedelta(hours=-5), ZONE))

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return local.replace(tzinfo=None) if tz is None else local.astimezone(tz)

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(local.year, local.month, local.day)

    for module, name in (
        (editing, "datetime"),
        (editing, "_datetime"),
        (transaction_model, "datetime"),
        (expiration_command, "datetime"),
    ):
        monkeypatch.setattr(module, name, FrozenDateTime)
    monkeypatch.setattr(expirations, "date", FrozenDate)
    from useorlose.commands import transactions as transactions_module

    monkeypatch.setattr(transactions_module, "_datetime", FrozenDateTime)
    monkeypatch.setattr(transactions_module, "_date", FrozenDate)


def bridge_call(adapter, operation, **body):
    call = run_path(str(ROOT / f"android/bridge/src/useorlose_{adapter}.py"))[
        {"creation": "create", "editing": "edit", "maintenance": "maintain"}[adapter]
    ]
    return json.loads(call(json.dumps({"schema_version": 1, "operation": operation, **body})))


def cli(base, *arguments, exit_code=0):
    result = CliRunner().invoke(app, [*arguments, "--data-dir", str(base)])
    assert result.exit_code == exit_code, (result.output, result.exception)
    return result


def old_sorted_text(value):
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False).replace("\n", "\r\n") + "\r\n"


def put_files(base, files):
    for name, text in files.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def file_hashes(base, names):
    return {name: sha256((base / name).read_bytes()).hexdigest() for name in names}


def tree_digest(hashes):
    tree = "".join(f"{name}\0{digest}\n" for name, digest in sorted(hashes.items()))
    return sha256(tree.encode("utf-8")).hexdigest()


def restore_request(files, archive, mode, **overrides):
    return {
        "files": files,
        "archive": archive,
        "mode": mode,
        "current_identity": tree_digest({path: sha256(text.encode()).hexdigest() for path, text in files.items()})
        if files
        else "empty",
        "archive_identity": sha256(archive.encode("utf-8", errors="surrogatepass")).hexdigest(),
        **overrides,
    }


def assert_cli_bytes(result, base, *names):
    assert result["ok"], result
    files = result["result"]["files"]
    assert set(files) == set(names)
    for name in names:
        payload = files[name].encode("utf-8")
        assert payload == (base / name).read_bytes(), name
        assert b"\r" not in payload and payload.endswith(b"\n") and not payload.endswith(b"\n\n")
    return {name: json.loads(text) for name, text in files.items()}
