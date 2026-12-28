#!/usr/bin/env python3
"""Sick Leave Chart for the Year - Generates PNG leave balance charts using useorlose data."""

from __future__ import annotations

import json
import shutil  # noqa: F401  (kept: discovery tests patch the module's shutil.which)
import subprocess  # noqa: F401  (kept: discovery tests patch the module's subprocess.run)
import sys  # noqa: F401  (kept: discovery tests patch the module's sys attributes)
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont  # noqa: F401  (ImageFont: font tests patch the module attribute)

from useorlose.chart_style import draw_historical_and_future_line
from useorlose.exporting import export_file
from useorlose.report_format import round_up_to_hundred
from useorlose.standalone_balance_chart import (
    _parse_chart_args,
    decimal_hours,
    draw_diamond,
    format_hours,
    get_default_data_dir,
    pay_period_end_date,  # noqa: F401  (kept as the companion's historical public name)
    rotated_label,
)
from useorlose.standalone_balance_chart import find_useorlose_app as find_useorlose_app_common
from useorlose.standalone_balance_chart import get_leave_year_data as get_leave_year_data_common
from useorlose.standalone_balance_chart import infer_leave_year as infer_leave_year_common
from useorlose.standalone_balance_chart import load_font as load_font_common
from useorlose.standalone_balance_chart import run_useorlose as run_useorlose_common
from useorlose.standalone_balance_chart import x_positions as x_positions_common

# Chart rendering constants (base dimensions)
BASE_WIDTH = 1610
BASE_HEIGHT = 1180
BASE_ASPECT_RATIO = BASE_HEIGHT / BASE_WIDTH
PLOT_LEFT = 78
PLOT_TOP = 122
PLOT_RIGHT = 1580
PLOT_BOTTOM = 912
Y_MIN = Decimal("0")

BLUE = "#4F81BD"
GRID_MAJOR = "#8F8F8F"
GRID_MINOR = "#A9A9A9"
BORDER = "#808080"
TEXT = "#000000"
BACKGROUND = "#FFFFFF"


class ChartDimensions:
    """Chart dimensions scaled to specific pixel width."""

    def __init__(self, width_pixels: int = BASE_WIDTH):
        """
        Initialize chart dimensions based on target width in pixels.
        Height is calculated maintaining aspect ratio.

        Args:
            width_pixels: Target image width in pixels (default: 1610)
        """
        self.width = width_pixels
        self.height = int(width_pixels * BASE_ASPECT_RATIO)
        scale = width_pixels / BASE_WIDTH
        self.plot_left = int(PLOT_LEFT * scale)
        self.plot_top = int(PLOT_TOP * scale)
        self.plot_right = int(PLOT_RIGHT * scale)
        self.plot_bottom = int(PLOT_BOTTOM * scale)
        self.y_min = Y_MIN
        self.scale = scale


def find_useorlose_app() -> Path:
    """
    Find the use-or-lose application in the same directory as the chart executable or in PATH.

    Returns:
        Path to use-or-lose executable

    Raises:
        SystemExit: If use-or-lose cannot be found with helpful error message
    """
    return find_useorlose_app_common("SickLeaveChartForTheYear")


def run_useorlose(args: list[str]) -> Any:
    """
    Run useorlose command and return parsed JSON output.

    Args:
        args: Command line arguments to pass to useorlose

    Returns:
        Parsed JSON output from useorlose --json

    Raises:
        SystemExit: If useorlose command fails
    """
    return run_useorlose_common(args, find_useorlose_app)


def load_font(size: int, bold: bool = False, scale: float = 1.0) -> Any:
    """Load TrueType font or fall back to default."""
    return load_font_common(size, bold=bold, scale=scale, image_font=ImageFont)


def infer_leave_year(data_dir: Path) -> int:
    """Infer the current leave year from the data directory."""
    return infer_leave_year_common(data_dir, today=date.today)


def get_leave_year_data(year: int, data_dir: Path | None = None) -> dict[str, Any]:
    """Obtain the CLI-owned read-only cross-year snapshot."""
    return get_leave_year_data_common(year, data_dir, runner=run_useorlose, default_data_dir=get_default_data_dir)


def sick_leave_balance_points(year: int, data_dir: Path | None = None):
    """Use the shared accounting snapshot for each pay-period endpoint."""
    from useorlose.charting import snapshot_balance_points

    snapshot = get_leave_year_data(year, data_dir)
    points = snapshot_balance_points(snapshot, "sick")
    opening = decimal_hours(snapshot.get("starting_balances", {}).get("sick", 0))
    return points, snapshot, max([opening, *(value for _, value in points)])


def y_to_px(value: Decimal, dims: ChartDimensions, y_max: Decimal) -> float:
    """Convert Y-axis value to pixel coordinate."""
    clamped = max(dims.y_min, min(y_max, value))
    return float(
        dims.plot_bottom - ((clamped - dims.y_min) / (y_max - dims.y_min)) * (dims.plot_bottom - dims.plot_top)
    )


def x_positions(count: int, dims: ChartDimensions) -> list[float]:
    """Get X-axis pixel positions for data points."""
    return x_positions_common(count, dims.plot_left, dims.plot_right)


def render(
    points: list[tuple[date, Decimal]],
    output: Path,
    dims: ChartDimensions,
    y_max: Decimal,
    *,
    data_dir: Path | None = None,
) -> None:
    """
    Render sick leave balance chart to PNG file.

    Args:
        points: List of (pay_period_end_date, sick_balance_hours) tuples
        output: Output PNG file path
        dims: Chart dimensions object with scaling
        y_max: Maximum Y-axis value
    """
    image = Image.new("RGB", (dims.width, dims.height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    title_font = load_font(50, scale=dims.scale)
    tick_font = load_font(22, scale=dims.scale)
    x_font = load_font(21, scale=dims.scale)

    # Border
    draw.rectangle((4, 6, dims.width - 5, dims.height - 10), outline=BORDER, width=2)

    # Title
    title = "Sick Leave"
    title_box = draw.textbbox((0, 0), title, font=title_font)
    draw.text(
        ((dims.width - (title_box[2] - title_box[0])) / 2, 39),
        title,
        font=title_font,
        fill=TEXT,
    )

    # Plot area border
    draw.rectangle((dims.plot_left, dims.plot_top, dims.plot_right, dims.plot_bottom), outline=BORDER, width=2)

    # Y-axis grid and labels - dynamic based on y_max
    y_step = max(Decimal("50"), ((y_max - dims.y_min) // 5))  # Target ~5 major grid lines
    y_value = dims.y_min
    while y_value <= y_max:
        y = round(y_to_px(y_value, dims, y_max))
        draw.line((dims.plot_left, y, dims.plot_right, y), fill=GRID_MAJOR, width=2)
        label = str(int(y_value))
        box = draw.textbbox((0, 0), label, font=tick_font)
        draw.text(
            (dims.plot_left - 22 - (box[2] - box[0]), y - (box[3] - box[1]) / 2 - 2),
            label,
            font=tick_font,
            fill=TEXT,
        )
        y_value += y_step

    # X-axis grid
    xs = x_positions(len(points), dims)
    for x in xs:
        draw.line((round(x), dims.plot_top, round(x), dims.plot_bottom), fill=GRID_MINOR, width=2)

    # Plot data line
    raw_line = [(xs[index], y_to_px(value, dims, y_max)) for index, (_, value) in enumerate(points)]
    dated_line = [
        (period_end, raw_line[index][0], raw_line[index][1]) for index, (period_end, _value) in enumerate(points)
    ]
    draw_historical_and_future_line(draw, dated_line, as_of=date.today(), fill=BLUE, width=5)

    # Plot data points
    for x, y in raw_line:
        draw_diamond(draw, x, y, 9)

    # X-axis labels
    for index, (period_end, _) in enumerate(points):
        label = period_end.isoformat()
        rendered = rotated_label(label, x_font)
        x = round(xs[index] - rendered.width / 2)
        y = dims.plot_bottom + 16
        image.paste(rendered, (x, y), rendered)

    # Save
    with export_file(output, data_dir or get_default_data_dir()) as destination:
        image.save(destination, format="PNG")


def main() -> None:
    """Main entry point."""
    year, output_path, resolution, data_dir = _parse_chart_args(
        "Create sick leave balance chart PNG using useorlose data.",
        BASE_WIDTH,
        get_default_data_dir,
        infer_leave_year,
    )

    points, snapshot, max_balance = sick_leave_balance_points(year, data_dir)
    output = output_path.absolute()
    dims = ChartDimensions(width_pixels=resolution)

    # Round up max to next hundred for Y-axis
    y_max = round_up_to_hundred(max_balance)
    render(points, output, dims, y_max, data_dir=data_dir)

    print(
        json.dumps(
            {
                "ok": True,
                "agent": "Sick Leave Chart for the Year",
                "source_of_truth": "useorlose",
                "product": "sick-leave-chart-png",
                "year": year,
                "leave_year_start": snapshot.get("leave_year_start"),
                "leave_year_end": snapshot.get("leave_year_end"),
                "point_count": len(points),
                "warnings": snapshot.get("accounting_warnings", []),
                "resolution_pixels": resolution,
                "image_dimensions": {
                    "width": dims.width,
                    "height": dims.height,
                },
                "y_axis": {"min": int(Y_MIN), "max": int(y_max)},
                "max_sick_leave_balance": format_hours(max_balance),
                "output_png": str(output),
                "points": [
                    {
                        "pay_period_end": day.isoformat(),
                        "sick_balance_hours": format_hours(value),
                    }
                    for day, value in points
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
