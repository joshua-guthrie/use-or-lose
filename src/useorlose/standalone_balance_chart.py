"""Shared setup, discovery, snapshot and Pillow helpers for the standalone balance charts.

The annual and sick chart companions each delegate their duplicated command-line
parsing, backend discovery, snapshot adapter and Pillow support operations to this
module while keeping their own entry points, layouts and JSON output. The shared
functions preserve the original validation order, diagnostic wording, font candidate
order and numeric operations so the published commands stay compatible.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from useorlose.chart_style import BLUE, TEXT
from useorlose.executable_search import is_executable, iter_executable_candidates
from useorlose.project_info import HELP_EPILOG


def _parse_chart_args(
    description: str,
    base_width: int,
    default_data_dir: Callable[[], Path],
    infer_year: Callable[[Path], int],
) -> tuple[int, Path, int, Path]:
    """Build the shared argument parser and return (year, output_path, resolution, data_dir).

    Keeps the original validation order, `expanduser` behavior and the point at which
    the output path is validated; `main` still makes the output path absolute itself.
    """
    parser = argparse.ArgumentParser(
        description=description,
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--year", type=int, help="Leave year. Defaults to current leave year.")
    parser.add_argument("--outputFile", required=True, help="Output PNG file path")
    parser.add_argument(
        "--resolution",
        type=int,
        default=base_width,
        help=f"Image width in pixels (default: {base_width}). Height is scaled maintaining aspect ratio.",
    )
    parser.add_argument("--data-dir", help="useorlose data directory (default: ~/.local/share/useorlose)")
    args = parser.parse_args()

    # Validate output file is PNG
    output_path = Path(args.outputFile).expanduser()
    if not output_path.suffix.lower() == ".png":
        raise SystemExit(f"Error: Output file must have .png extension. Got: {output_path}")

    # Validate resolution is positive
    if args.resolution <= 0:
        raise SystemExit(f"Error: Resolution must be a positive number of pixels. Got: {args.resolution}")

    data_dir = Path(args.data_dir).expanduser() if args.data_dir else default_data_dir()

    # If year not provided, try to determine current year
    if args.year is None:
        args.year = infer_year(data_dir)

    return args.year, output_path, args.resolution, data_dir


def get_default_data_dir() -> Path:
    """Return the same platform-specific default data directory used by useorlose."""
    if sys.platform.startswith("win"):
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            return Path(local_appdata) / "useorlose"
        return Path.home() / "AppData" / "Local" / "useorlose"

    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / "useorlose"

    home = os.getenv("HOME")
    if home:
        return Path(home) / ".local" / "share" / "useorlose"
    return Path.home() / ".local" / "share" / "useorlose"


def find_useorlose_app(command_name: str) -> Path:
    """
    Find the use-or-lose application in the same directory as the chart executable or in PATH.

    Args:
        command_name: The published companion command name, used in the missing-backend diagnostic.

    Returns:
        Path to use-or-lose executable

    Raises:
        SystemExit: If use-or-lose cannot be found with helpful error message
    """
    searched: list[Path] = []
    for candidate in iter_executable_candidates("use-or-lose"):
        searched.append(candidate)
        if is_executable(candidate):
            return candidate

    useorlose_in_path = shutil.which("use-or-lose")
    if useorlose_in_path:
        return Path(useorlose_in_path)

    details = "\n".join(f"  - {candidate}" for candidate in searched)
    padding = " " * 8
    raise SystemExit(
        f"""
{padding}
Error: use-or-lose application not found.

The {command_name} application requires use-or-lose to be installed.

Install the current Use or Lose suite and keep its companion applications together.

Searched:
{details}

If you downloaded both applications together, the backend should be inside the
useorlose bundle directory next to this application.
{padding}
"""
    )


def run_useorlose(args: list[str], finder: Callable[[], Path]) -> Any:
    """
    Run useorlose command and return parsed JSON output.

    Args:
        args: Command line arguments to pass to useorlose
        finder: Callable returning the use-or-lose executable path

    Returns:
        Parsed JSON output from useorlose --json

    Raises:
        SystemExit: If useorlose command fails
    """
    useorlose = finder()
    result = subprocess.run(
        [str(useorlose), *args],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = "\n".join(part for part in [result.stdout, result.stderr] if part).strip()
        raise SystemExit(f"useorlose command failed with exit code {result.returncode}:\n{detail}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise SystemExit(f"Failed to parse useorlose output as JSON: {e}\nOutput: {result.stdout}")


def infer_leave_year(data_dir: Path, *, today: Callable[[], date]) -> int:
    """Infer the current leave year from the data directory using the supplied `today` callable."""
    leave_year_dir = data_dir / "leave_years"
    year_files = sorted(leave_year_dir.glob("*.json"))
    if not year_files:
        raise SystemExit(
            f"No leave-year files found in {leave_year_dir}. Run `useorlose init` first or specify --data-dir PATH."
        )

    current = today()
    valid_years: list[int] = []
    for year_file in year_files:
        try:
            year = int(year_file.stem)
            leave_year = json.loads(year_file.read_text())
            valid_years.append(year)
        except (OSError, ValueError, json.JSONDecodeError):
            continue

        try:
            start = date.fromisoformat(str(leave_year["leave_year_start"]))
            end = date.fromisoformat(str(leave_year["leave_year_end"]))
        except (KeyError, ValueError):
            continue
        if start <= current <= end:
            return year

    if valid_years:
        return max(valid_years)

    raise SystemExit(
        f"No readable leave-year files found in {leave_year_dir}. Run `useorlose init` first or specify --data-dir PATH."
    )


def get_leave_year_data(
    year: int,
    data_dir: Path | None,
    *,
    runner: Callable[[list[str]], Any],
    default_data_dir: Callable[[], Path],
) -> dict[str, Any]:
    """Obtain the canonical read-only linked snapshot from the selected CLI."""
    data_dir = data_dir or default_data_dir()
    payload = runner(["snapshot", "--year", str(year), "--json", "--data-dir", str(data_dir)])
    if not isinstance(payload, dict) or "leave_year_start" not in payload:
        raise SystemExit("useorlose returned an invalid accounting snapshot")
    return payload


def decimal_hours(value: Any) -> Decimal:
    """Convert value to Decimal hours."""
    return Decimal(str(value or "0"))


def format_hours(value: Decimal) -> str:
    """Format Decimal hours for display."""
    if value == value.to_integral():
        return str(value.quantize(Decimal("1")))
    return format(value.normalize(), "f")


def pay_period_end_date(period_data: Any) -> date:
    """Return a pay period's end date from supported useorlose schemas."""
    if isinstance(period_data, dict):
        end_value = period_data.get("end_date") or period_data.get("end")
        if not end_value:
            raise SystemExit(f"Pay period is missing end_date: {period_data}")
        return date.fromisoformat(str(end_value))
    return period_data


def load_font(
    size: int,
    bold: bool = False,
    scale: float = 1.0,
    *,
    image_font: Any | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load TrueType font or fall back to default.

    The companion binding passes its own ``ImageFont`` module attribute so
    the legacy font-loader tests keep patching the chart module's imports.
    """
    if image_font is None:
        image_font = ImageFont
    scaled_size = int(size * scale)
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        windows_fonts / ("arialbd.ttf" if bold else "arial.ttf"),
        windows_fonts / ("segoeuib.ttf" if bold else "segoeui.ttf"),
        windows_fonts / ("calibrib.ttf" if bold else "calibri.ttf"),
    ]
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            return image_font.truetype(str(path), scaled_size)
    return image_font.load_default()


def rotated_label(text: str, font: ImageFont.ImageFont) -> Image.Image:
    """Create a rotated text label."""
    bbox = font.getbbox(text)
    width = bbox[2] - bbox[0] + 8
    height = bbox[3] - bbox[1] + 8
    label = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(label)
    draw.text((4 - bbox[0], 4 - bbox[1]), text, font=font, fill=TEXT)
    return label.rotate(90, expand=True)


def draw_diamond(draw: ImageDraw.ImageDraw, x: float, y: float, radius: int = 9) -> None:
    """Draw a diamond marker at (x, y)."""
    pts = [(x, y - radius), (x + radius, y), (x, y + radius), (x - radius, y)]
    draw.polygon(pts, fill=BLUE, outline=BLUE)


def x_positions(count: int, plot_left: int, plot_right: int) -> list[float]:
    """Get X-axis pixel positions for data points between the given plot bounds."""
    if count <= 1:
        return [(plot_left + plot_right) / 2]
    return [plot_left + (plot_right - plot_left) * index / (count - 1) for index in range(count)]
