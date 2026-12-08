"""Single label source for every report surface (Row 8, 8A1).

``CATEGORY_LABELS`` is the authoritative short-code/full-name mapping, merged
from the month report graphic's table (which is the frozen display spelling).
``read_api`` re-exports the short codes and ``charting`` re-exports the seven
comparison full names, so every surface reads from this one table.
"""

from __future__ import annotations

CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "annual": ("A", "Annual"),
    "sick": ("S", "Sick"),
    "overtime": ("OT", "Overtime"),
    "comp": ("Comp", "Comp Time"),
    "credit": ("Cr", "Credit"),
    "travel_comp": ("TC", "Travel Comp"),
    "admin": ("Admin", "Admin"),
    "lwop": ("LWOP", "LWOP"),
    "military": ("Mil", "Military"),
    "court": ("Court", "Court"),
    "religious_comp": ("RC", "Religious Comp"),
    "time_off_award": ("TOA", "Time-Off Award"),
    "excused": ("Exc", "Excused"),
    "holiday": ("H", "Holiday"),
    "flex": ("Flex", "Flex"),
    "other": ("Other", "Other"),
    "restored_annual": ("RA", "Restored Annual"),
    "ppl": ("PPL", "Paid Parental Leave (PPL)"),
    "fmla": ("FMLA", "Family and Medical Leave Act (FMLA)"),
}

# The seven approved comparison categories and their full display names.
COMPARISON_CATEGORY_LABELS: dict[str, str] = {
    "annual": "Annual Leave",
    "sick": "Sick Leave",
    "overtime": "Overtime Worked",
    "credit": "Credit Hours",
    "comp": "Comp Time",
    "travel_comp": "Travel Comp",
    "time_off_award": "Time-Off Award",
}

DISPLAY_CATEGORY_LABELS: dict[str, str] = {category: short for category, (short, _full) in CATEGORY_LABELS.items()}


def short_label(category: str) -> str:
    """Return the frozen short code for a category, falling back to the key."""
    return DISPLAY_CATEGORY_LABELS.get(category, category)


def full_label(category: str) -> str:
    """Return the frozen full name for a category, falling back to the key."""
    return CATEGORY_LABELS.get(category, (category, category))[1]
