"""Portable schema models for the persisted Use or Lose configuration."""

from __future__ import annotations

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
