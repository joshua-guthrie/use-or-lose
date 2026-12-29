#!/usr/bin/env python3
"""Annual Leave Chart for the Year - Generates PNG leave balance charts using useorlose data."""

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

from useorlose.chart_style import (
    BACKGROUND,
    BASE_ASPECT_RATIO,
    BASE_WIDTH,
    BLUE,
    BORDER,
    GRID_MAJOR,
    GRID_MINOR,
    PLOT_BOTTOM,
    PLOT_LEFT,
    PLOT_RIGHT,
    PLOT_TOP,
    RED,
    TEXT,
    draw_historical_and_future_line,
)
from useorlose.exporting import export_file
from useorlose.standalone_balance_chart import (
    _parse_chart_args,
    decimal_hours,  # noqa: F401  (kept as the companion's historical public name)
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
Y_MIN = Decimal("0")
Y_MAX = Decimal("350")
USE_OR_LOSE_HOURS = Decimal("240")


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
        self.y_max = Y_MAX
        self.use_or_lose_hours = USE_OR_LOSE_HOURS
        self.scale = scale


def find_useorlose_app() -> Path:
    """
    Find the use-or-lose application in the same directory as the chart executable or in PATH.

    Returns:
        Path to use-or-lose executable

    Raises:
        SystemExit: If use-or-lose cannot be found with helpful error message
    """
    return find_useorlose_app_common("AnnualLeaveChartForTheYear")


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
    """Obtain the canonical read-only linked snapshot from the selected CLI."""
    return get_leave_year_data_common(year, data_dir, runner=run_useorlose, default_data_dir=get_default_data_dir)


def annual_balance_points(year: int, data_dir: Path | None = None):
    """Use the shared accounting snapshot for each pay-period endpoint."""
    from useorlose.charting import snapshot_balance_points

    snapshot = get_leave_year_data(year, data_dir)
    points = snapshot_balance_points(snapshot, "annual")
    return points, snapshot


def y_to_px(value: Decimal, dims: ChartDimensions) -> float:
    """Convert Y-axis value to pixel coordinate."""
    clamped = max(dims.y_min, min(dims.y_max, value))
    return float(
        dims.plot_bottom - ((clamped - dims.y_min) / (dims.y_max - dims.y_min)) * (dims.plot_bottom - dims.plot_top)
    )


def x_positions(count: int, dims: ChartDimensions) -> list[float]:
    """Get X-axis pixel positions for data points."""
    return x_positions_common(count, dims.plot_left, dims.plot_right)


def render(
    points: list[tuple[date, Decimal]], output: Path, dims: ChartDimensions, *, data_dir: Path | None = None
) -> None:
    """
    Render leave balance chart to PNG file.

    Args:
        points: List of (pay_period_end_date, annual_balance_hours) tuples
        output: Output PNG file path
        dims: Chart dimensions object with scaling
    """
    image = Image.new("RGB", (dims.width, dims.height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    title_font = load_font(50, scale=dims.scale)
    tick_font = load_font(22, scale=dims.scale)
    x_font = load_font(21, scale=dims.scale)

    # Border
    draw.rectangle((4, 6, dims.width - 5, dims.height - 10), outline=BORDER, width=2)

    # Title
    title = "Annual Leave"
    title_box = draw.textbbox((0, 0), title, font=title_font)
    draw.text(
        ((dims.width - (title_box[2] - title_box[0])) / 2, 39),
        title,
        font=title_font,
        fill=TEXT,
    )

    # Plot area border
    draw.rectangle((dims.plot_left, dims.plot_top, dims.plot_right, dims.plot_bottom), outline=BORDER, width=2)

    # Y-axis grid and labels
    for y_value in range(0, 351, 50):
        y = round(y_to_px(Decimal(y_value), dims))
        draw.line((dims.plot_left, y, dims.plot_right, y), fill=GRID_MAJOR, width=2)
        label = str(y_value)
        box = draw.textbbox((0, 0), label, font=tick_font)
        draw.text(
            (dims.plot_left - 22 - (box[2] - box[0]), y - (box[3] - box[1]) / 2 - 2),
            label,
            font=tick_font,
            fill=TEXT,
        )

    # X-axis grid
    xs = x_positions(len(points), dims)
    for x in xs:
        draw.line((round(x), dims.plot_top, round(x), dims.plot_bottom), fill=GRID_MINOR, width=2)

    # Use-or-lose threshold line
    red_y = round(y_to_px(dims.use_or_lose_hours, dims))
    draw.line((dims.plot_left + 28, red_y, dims.plot_right - 28, red_y), fill=RED, width=4)

    # Plot data line
    raw_line = [(xs[index], y_to_px(value, dims)) for index, (_, value) in enumerate(points)]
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
        "Create annual leave balance chart PNG using useorlose data.",
        BASE_WIDTH,
        get_default_data_dir,
        infer_leave_year,
    )

    points, snapshot = annual_balance_points(year, data_dir)
    output = output_path.absolute()
    dims = ChartDimensions(width_pixels=resolution)
    render(points, output, dims, data_dir=data_dir)

    print(
        json.dumps(
            {
                "ok": True,
                "agent": "Annual Leave Chart for the Year",
                "source_of_truth": "useorlose",
                "product": "annual-leave-chart-png",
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
                "y_axis": {"min": int(Y_MIN), "max": int(Y_MAX)},
                "use_or_lose_hours": int(USE_OR_LOSE_HOURS),
                "output_png": str(output),
                "points": [
                    {
                        "pay_period_end": day.isoformat(),
                        "annual_balance_hours": format_hours(value),
                    }
                    for day, value in points
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
