"""Define persisted configuration schemas and initialize a Use or Lose data store.

Shared schema models describe the JSON shape while initialization coordinates the
configuration, leave-year ledger, pay periods, accruals, and holiday cache.
"""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import Console

from .accounting_settings import accounting_settings_view as accounting_settings_view
from .accounting_settings import plan_accounting_settings as plan_accounting_settings
from .config_models import Config as Config
from .config_models import DefaultsConfig as DefaultsConfig
from .config_models import HolidaysConfig as HolidaysConfig
from .config_models import UserConfig as UserConfig
from .holidays import DEFAULT_OPM_ICS_URL, generate_federal_holidays
from .pure_models import PureModel
from .rule_defaults import DEFAULT_RULES as DEFAULT_RULES
from .storage import atomic_write_json, ensure_data_dir
from .validation import sanitize_url

console = Console()


@dataclass(init=False)
class AnnualRules(PureModel):
    """Annual-leave carryover and use-or-lose policy."""

    carryover_limit_hours: float = 240.0
    track_use_or_lose: bool = True
    allow_restored_leave: bool = True
    # H-3 / ACCT-001 (D1): the first leave year covered by the standard
    # schedule profile. A positive leave-year number credits 10 annual hours
    # in the covered year's final full pay period; absent or null keeps the
    # legacy flat recurring rate.
    standard_schedule_from_leave_year: int | None = None


@dataclass(init=False)
class SickRules(PureModel):
    """Sick-leave carryover and expiration policy."""

    carryover_limit_hours: float | None = None
    expires: bool = False


@dataclass(init=False)
class CompRules(PureModel):
    """Compensatory-time expiration and reminder policy."""

    expires: bool = True
    expiration_pay_periods_after_earned: int = 26
    expiration_action: str = "warn"
    allow_payout_tracking: bool = True
    allow_forfeiture_tracking: bool = True
    allow_extension: bool = True
    reminder_pay_periods: list[int] = field(default_factory=lambda: [1, 3, 6, 12])


@dataclass(init=False)
class TravelCompRules(PureModel):
    """Travel-comp expiration, extension, and reminder policy."""

    expires: bool = True
    expiration_pay_periods_after_earned: int = 26
    expiration_action: str = "forfeit"
    allow_extension: bool = True
    extension_pay_periods: int = 26
    reminder_pay_periods: list[int] = field(default_factory=lambda: [1, 3, 6, 12])


@dataclass(init=False)
class CreditRules(PureModel):
    """Credit-hour earning, use, balance, and carryover limits."""

    enabled: bool = True
    max_carryover_hours: float = 24.0
    max_earn_per_day_hours: float | None = None
    max_earn_per_pay_period_hours: float | None = None
    max_balance_hours: float = 24.0
    usable_when: str = "next_day"
    same_day_use_allowed: bool = False
    same_pay_period_use_allowed: bool = True
    expires: bool = False
    forfeit_excess_at_pay_period_rollover: bool = True
    requires_flexible_work_schedule: bool = True


@dataclass(init=False)
class TimeOffAwardRules(PureModel):
    """Time-off-award expiration and extension policy."""

    expires: bool = False
    expiration_days_after_earned: int | None = None
    agency_policy_required: bool = True
    expiration_action: str = "forfeit"
    allow_extension: bool = True
    reminder_pay_periods: list[int] = field(default_factory=lambda: [1, 3, 6, 12])


@dataclass(init=False)
class RestoredAnnualRules(PureModel):
    """Restored annual-leave expiration and extension policy."""

    expires: bool = True
    expiration_leave_years_after_restored: int = 2
    expiration_action: str = "forfeit"
    allow_extension: bool = True
    reminder_pay_periods: list[int] = field(default_factory=lambda: [1, 3, 6, 12])


@dataclass(init=False)
class ReligiousCompRules(PureModel):
    """Religious compensatory-time policy flags."""

    expires: bool = False
    agency_policy_required: bool = True


@dataclass(init=False)
class LeaveYear(PureModel):
    """Persisted ledger metadata and transactions for one federal leave year."""

    schema_version: int = 1
    leave_year: int
    leave_year_start: str
    leave_year_end: str
    pay_period_count: int
    annual_leave_accrual_hours: float
    sick_leave_accrual_hours: float
    starting_balances: dict[str, float]
    carryover_from_previous_year: dict[str, float]
    transactions: list[dict] = field(default_factory=list)
    pay_periods: list[dict] = field(default_factory=list)
    holidays: list[dict] = field(default_factory=list)
    rollover_status: dict[str, object] = field(
        default_factory=lambda: {
            "rolled_from_previous_year": False,
            "rolled_to_next_year": False,
            "rollover_completed_at": None,
        }
    )


def get_default_data_dir(data_dir: Path | None = None) -> Path:
    """Return an explicit data directory or the platform-appropriate default."""
    if data_dir is not None:
        return data_dir

    # Only the trusted MCP launcher sets this in its CLI child environment.
    # This is a path selection for the CLI child.
    mcp_data_dir = os.environ.get("USE_OR_LOSE_MCP_DATA_DIR")
    if mcp_data_dir:
        return Path(mcp_data_dir)

    return default_data_parent() / "use-or-lose"


def default_data_parent() -> Path:
    """Resolve the parent of the platform default data directory."""
    if sys.platform.startswith("win"):
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            return Path(local_appdata)
        xdg_data_home = os.getenv("XDG_DATA_HOME")
        if xdg_data_home:
            return Path(xdg_data_home)
        return Path.home() / "AppData" / "Local"

    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home)

    home = os.getenv("HOME")
    if home:
        return Path(home) / ".local" / "share"
    return Path.home() / ".local" / "share"


def load_config(data_dir: Path | None = None) -> dict[str, Any]:
    """Load ``config.json`` from the selected data store."""
    config_path = get_default_data_dir(data_dir) / "config.json"
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    return json.loads(config_path.read_text())


def init_config(
    year: int,
    leave_year_start: str,
    annual_accrual: float,
    starting_balances: dict[str, float],
    data_dir: Path | None = None,
    holiday_source: str = "python_holidays",
    holiday_ics_url: str = DEFAULT_OPM_ICS_URL,
    pay_period_count: int | None = None,
    *,
    standard_schedule: bool = False,
) -> None:
    """Create any missing configuration, leave-year, and holiday files.

    Existing files remain authoritative, so rerunning initialization repairs an
    incomplete store without replacing user data. ``standard_schedule`` records
    this year as the first covered by the standard schedule profile (D1) and
    seeds the final period's ten-hour credit; the profile rule is written only
    for a fresh config — existing stores activate through the reviewed
    ``accrual-profile`` flow, never implicitly here.
    """
    data_dir = get_default_data_dir(data_dir)
    config = Config()
    config.user.display_name = "User"
    config.defaults.annual_leave_accrual_hours = annual_accrual
    config.holidays.source_preference = holiday_source
    # Store only a safe HTTP(S) source; an invalid optional override should not
    # prevent initialization when the known OPM default remains available.
    try:
        config.holidays.ics_url = sanitize_url(holiday_ics_url)
    except ValueError:
        if holiday_source == "opm_ics":
            raise
        config.holidays.ics_url = DEFAULT_OPM_ICS_URL

    config_path = data_dir / "config.json"

    from .cross_year import AccountingError, manual_ledger

    existing_config = load_config(data_dir) if config_path.exists() else {}
    ledger_config = deepcopy(existing_config)
    if standard_schedule:
        # The first covered year rides the same additive key the activation
        # plan writes; older builds ignore unknown policy keys on re-save.
        config.rules["annual"]["standard_schedule_from_leave_year"] = year
        ledger_config.setdefault("rules", {}).setdefault("annual", {})["standard_schedule_from_leave_year"] = year
    leave_year_data = manual_ledger(
        year, leave_year_start, annual_accrual, starting_balances, pay_periods=pay_period_count, config=ledger_config
    )
    year_file = data_dir / "leave_years" / f"{year}.json"
    holiday_cache_path = data_dir / "holiday_cache" / f"federal_holidays_{year}.json"
    if year_file.exists() or year_file.is_symlink():
        raise AccountingError("DESTINATION_EXISTS", str(year_file))
    if year_file.parent.is_symlink() or holiday_cache_path.parent.is_symlink():
        raise AccountingError("INVALID_PATH", "Datastore subdirectories must not be symbolic links")
    holiday_cache = (
        None
        if holiday_cache_path.exists()
        else generate_federal_holidays(year, data_dir, source=holiday_source, ics_url=config.holidays.ics_url)
    )
    ensure_data_dir(data_dir)

    created_any = False

    if config_path.exists():
        console.print(f"[yellow]INFO:[/yellow] Preserving existing config file: {config_path}")
    else:
        atomic_write_json(config_path, config.model_dump(), overwrite=False)
        created_any = True
        console.print(f"[green]Created[/green] config file: {config_path}")

    atomic_write_json(year_file, leave_year_data, overwrite=False)
    created_any = True
    console.print(f"[green]Created[/green] leave year file: {year_file}")

    if holiday_cache_path.exists():
        console.print(f"[yellow]INFO:[/yellow] Preserving existing holiday cache: {holiday_cache_path}")
    else:
        atomic_write_json(holiday_cache_path, holiday_cache, overwrite=False)
        created_any = True
        console.print(f"[green]Created[/green] holiday cache: {holiday_cache_path}")

    if created_any:
        console.print(f"Initialized Use or Lose data in [bold]{data_dir}[/bold]")
    else:
        console.print(f"Use or Lose data already initialized in [bold]{data_dir}[/bold]")
