# Renderer definition-equivalence differences (Row 8, 8A2)

The shared renderer reproduces each family's content and layout, not its bytes.
These are the only intentional differences versus the pre-migration Pillow/Qt/SVG
characterization references (`tests/goldens/manifest.json`). No math change is
recorded here: the 8A1 values match the pinned acceptance numbers.

1. **No antialiasing.** Text and lines are drawn with the committed DejaVu Sans
   atlas and integer coordinates; the old Pillow/Qt output antialiased. Glyph
   edges are hard, so character boundaries differ at the pixel level.

2. **Font metrics.** The old output used Arial/Liberation/DejaVu fallbacks at
   runtime; the shared renderer always uses the committed DejaVu Sans atlas.
   Advance widths and glyph shapes differ slightly.

3. **Stored-DEFLATE PNG encoding.** PNG bytes are indexed-color with stored
   (uncompressed) DEFLATE blocks, so files are larger (~1.9 MiB at 1920x1080)
   than the Pillow-compressed references (~35-98 KiB). This is a size change,
   not a content change.

4. **Balance annual axis is fixed at 350 h.** The pre-migration characterization
   reference for `balance-annual-2026` used a dynamic `round_up_to_nearest_ten`
   axis (~240 h); the installed annual companion uses a fixed 350 h axis with a
   red 240 h use-or-lose line. The shared renderer matches the installed
   companion (350 h / red 240 line), so its y-axis ticks differ from that one
   reference. The sick chart likewise uses the installed `round_up_to_hundred`
   axis (200 h for the fixture) rather than the capture tool's dynamic axis.

5. **Two-decimal cells.** The month graphic's `_fmt` (strip-trailing / blank
   near-zero) is retired for the new families; the shared renderer shows
   `format_hours`/`format_hours_signed` (two decimals, trailing zeros kept), so
   tiny non-zero values render `0.00`/`+0.00` instead of blank.

6. **Rotated x-axis labels.** Balance/comparison ISO-date and year labels are
   rotated 90 degrees with the atlas; their exact pixels differ from the
   Pillow-rotated labels.

7. **Month graphic generated stamp.** The `generated_at` input is pinned to
   `2026-01-16 00:00` (the frozen local date), never the wall clock.

8. **Calendar PDF.** The PDF is produced by `pdf_writer` with standard base
   fonts (Helvetica/Helvetica-Bold/Courier) and pinned `/Producer` and
   `/CreationDate`; it is byte-reproducible and structurally valid but shares no
   bytes with the retired QPrinter+QSvgRenderer output.

9. **Single label source.** `report_labels.CATEGORY_LABELS` is the merged
   authoritative table (from the month report graphic). `read_api`'s display
   codes now re-export from it, so the holiday short code is `H` (the graphic's
   spelling) where the desktop month view previously showed `Hol`. No other
   code changed.
