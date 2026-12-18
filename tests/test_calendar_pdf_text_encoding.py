"""Issue #150: every federal holiday name renders correctly in the shared
calendar PDF.

The base fonts now declare /WinAnsiEncoding and the canvas writes WinAnsi
(cp1252) literal bytes, so a curly apostrophe (U+2019) is the single 0x92
byte a PDF viewer decodes as an apostrophe - never the three UTF-8 bytes
that previously rendered as mojibake (\"New Year\\xe2\\x80\\x99s\").
"""

from datetime import date, timedelta

from useorlose.render.calendar_pdf import build_calendar_pdf
from useorlose.render.pdf_writer import FONT_HELVETICA, PdfCanvas, _encode_text

FEDERAL_HOLIDAY_NAMES = [
    "New Year's Day",
    "Martin Luther King Jr. Day",
    "Washington's Birthday",
    "Memorial Day",
    "Juneteenth National Independence Day",
    "Independence Day",
    "Labor Day",
    "Columbus Day",
    "Veterans Day",
    "Thanksgiving Day",
    "Christmas Day",
]

# The owner's reports use typographic apostrophes; both Day and Eve matter.
CURLY_APOSTROPHE_NAMES = [
    "New Year\u2019s Day",
    "New Year\u2019s Eve",
    "Washington\u2019s Birthday",
]


def test_every_federal_holiday_name_survives_the_pdf_encoding():
    for name in FEDERAL_HOLIDAY_NAMES + CURLY_APOSTROPHE_NAMES:
        encoded = _encode_text(name)
        # Lossless: no replacement character was needed.
        assert b"?" not in encoded, name
        assert encoded.decode("cp1252") == name


def test_canvas_writes_winansi_apostrophes_not_utf8():
    canvas = PdfCanvas(792, 612)
    canvas.text(10, 10, "New Year\u2019s Eve", 10, FONT_HELVETICA)
    content = canvas.content()
    # The WinAnsi right single quote is the one 0x92 byte...
    assert b"New Year\x92s Eve" in content
    # ...never the UTF-8 sequence viewers decode as mojibake.
    assert b"\xe2\x80\x99" not in content


def _january_2026_result(holiday_name: str) -> dict:
    first = date(2026, 1, 1)
    days = []
    for index in range(42):
        day = first + timedelta(days=index)
        in_month = day.month == 1
        days.append(
            {
                "date": day.isoformat(),
                "in_display_month": in_month,
                "is_today": False,
                "holiday_name": holiday_name if in_month and index == 0 else "",
                "is_payday": False,
                "is_pay_period_end": False,
                "entries": [],
            }
        )
    return {
        "year": 2026,
        "month": 1,
        "generated_at": "2026-01-16T12:00:00",
        "days": days,
        "pay_periods": [],
        "use_or_lose": {},
        "today_balances": [],
        "abbreviations": [],
    }


def test_calendar_pdf_renders_a_curly_apostrophe_holiday_name():
    pdf = build_calendar_pdf(
        _january_2026_result("New Year\u2019s Eve"),
        profile={},
        assets_version="test",
        renderer_version="test",
    )
    assert b"New Year\x92s Eve" in pdf
    assert b"\xe2\x80\x99" not in pdf


def test_calendar_pdf_renders_every_federal_holiday_name():
    # One synthetic month per name; the renderer wraps each name into
    # 16-character lines, so every wrapped line must appear as clean
    # WinAnsi bytes in the produced PDF.
    from useorlose.render.calendar_pdf import _wrap

    for name in FEDERAL_HOLIDAY_NAMES + CURLY_APOSTROPHE_NAMES:
        pdf = build_calendar_pdf(
            _january_2026_result(name),
            profile={},
            assets_version="test",
            renderer_version="test",
        )
        for line in _wrap(name, 16)[:2]:
            assert line.encode("cp1252") in pdf, (name, line)
        assert b"\xe2\x80\x99" not in pdf, name
