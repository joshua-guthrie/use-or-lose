"""Portable schema models for the persisted Use or Lose configuration."""

from __future__ import annotations

import math
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field

from .pure_models import PureModel
from .rule_defaults import DEFAULT_RULES

DEFAULT_OPM_ICS_URL = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/holidays.ics"


@dataclass(init=False)
class UserConfig(PureModel):
    """User-facing identity and time-zone preferences."""

    display_name: str = "User"
    timezone: str = "America/New_York"


@dataclass(init=False)
class DefaultsConfig(PureModel):
    """Default accrual, schedule, and time-entry settings."""

    annual_leave_accrual_hours: float = 6.0
    sick_leave_accrual_hours: float = 4.0
    time_increment_hours: float = 0.25
    workday_start: str = "07:00"
    workday_end: str = "15:30"
    lunch_start: str = "11:30"
    lunch_end: str = "12:00"
    normal_workdays: list[str] = field(default_factory=lambda: ["mon", "tue", "wed", "thu", "fri"])


@dataclass(init=False)
class HolidaysConfig(PureModel):
    """Holiday source, caching, and display policy."""

    enabled: bool = True
    country: str = "US"
    source_preference: str = "opm_ics_then_python_holidays"
    ics_url: str = DEFAULT_OPM_ICS_URL
    cache_enabled: bool = True
    cache_dir: str = "holiday_cache"
    allow_manual_override: bool = True
    include_observed_dates: bool = True
    mark_actual_and_observed: bool = False
    fail_if_holidays_unavailable: bool = False


@dataclass(init=False)
class Config(PureModel):
    """Complete schema for the persisted ``config.json`` file."""

    @classmethod
    def model_validate(cls, value: dict) -> "Config":
        """Validate and construct from a dict (the pydantic classmethod shape)."""
        if not isinstance(value, dict):
            raise ValueError("Input should be a valid dictionary")
        return cls(**value)

    schema_version: int = 1
    user: UserConfig = field(default_factory=UserConfig)
    defaults: DefaultsConfig = field(default_factory=DefaultsConfig)
    holidays: HolidaysConfig = field(default_factory=HolidaysConfig)
    rules: dict[str, object] = field(default_factory=lambda: deepcopy(DEFAULT_RULES))


@dataclass(frozen=True)
class DefaultHoursProjection:
    """The resolved numeric defaults: annual, sick and the time increment."""

    annual_leave_accrual_hours: float
    sick_leave_accrual_hours: float
    time_increment_hours: float


def _usable_number(value: object, fallback: float, *, positive: bool = False) -> float:
    """A finite numeric override (numeric strings included), else the fallback."""
    if isinstance(value, bool) or value is None:
        return fallback
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            # An enormous saved integer must fall back for this field only,
            # never raise out of the shared defaults projection.
            return fallback
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return fallback
    else:
        return fallback
    if not math.isfinite(number) or (positive and number <= 0):
        return fallback
    return number


def project_default_hours(defaults: Mapping[str, object] | None) -> DefaultHoursProjection:
    """Project the three numeric defaults from a saved ``defaults`` object.

    Pure and read-only: valid numeric overrides (including zero accrual and
    numeric strings) win; absent, unreadable or unusable fields fall back
    individually to the ``DefaultsConfig`` values (annual 6 h, sick 4 h,
    increment 0.25 h). A time increment must be finite and positive. The
    saved config is never reserialized.
    """
    fallbacks = DefaultsConfig()
    values = defaults if isinstance(defaults, Mapping) else {}
    return DefaultHoursProjection(
        annual_leave_accrual_hours=_usable_number(
            values.get("annual_leave_accrual_hours"), fallbacks.annual_leave_accrual_hours
        ),
        sick_leave_accrual_hours=_usable_number(
            values.get("sick_leave_accrual_hours"), fallbacks.sick_leave_accrual_hours
        ),
        time_increment_hours=_usable_number(
            values.get("time_increment_hours"), fallbacks.time_increment_hours, positive=True
        ),
    )
