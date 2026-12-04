# Checkpoint 35 · Shared report PNGs

December 3, 2026 · Planner (Sol 6.2) · Source walkthrough at `2101dcd`

- The owner requires the phone and desktop to use the same PNG artifacts and generation tool, not the same GUI. Row 8 now requires identical PNG bytes for the same report inputs and renderer version. Calendar PDF parity is still a distinct acceptance case.
- [Row 8](../../implementation/briefs/row-08-reports-charts-and-share.md) records the current taps, the desktop Pillow/Qt paths, the proposed standard-library renderer, the staged cutover and the byte evidence required on both desktops and Android ABIs.
- Owner review is pending on the renderer and I14 retirement timing. Sol owns the prototype, contract and packaging; admitted coder work follows for Compose and tests. No source or tests changed, and no candidate was approved.
