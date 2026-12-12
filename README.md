# Use or Lose

**Track your federal leave like an accountant — because "use it or lose it" is a real number.**

Use or Lose is an offline, open-source leave ledger for U.S. federal employees. It computes your annual, sick, credit, compensatory, travel-comp and other balances from the pay-period schedule, accrual rates, expiration rules and carryover caps — and it never sends your data anywhere.

<p align="center">
  <img src="assets/useorlose-logo.png" alt="Use or Lose wordmark beside a calendar and two flip-flops" width="640">
</p>

**Official project website:** [westmouthbay.com/UseOrLose-application](https://www.westmouthbay.com/UseOrLose-application/)

---

## About this project

This started as a personal project: I wanted an AI to manage my leave for me, so I wrote a command-line application to do the leave math — because AIs aren't that good at math — and let the AI interact with the CLI to keep up with my leave. A few friends found it useful, so I kept developing it. At its heart it's a personal project that I'm sharing in the hope it may be useful to others — and because I've enjoyed developing it.

---

## What you get

| Surface | What it is |
| --- | --- |
| **The CLI** (`use-or-lose`) | The command-line leave ledger — the source of truth for every balance, entry, report and carryover. Scriptable, JSON-friendly, fully offline. |
| **Calendar** (`UseOrLoseCalendar`) | A desktop GUI: month view, day editing, balance card, setup and carryover review, PDF month reports. |
| **Analytics** (`UseOrLoseAnalytics`) | A desktop GUI: seasonality, heatmaps, cumulative usage, and yearly comparisons. |
| **Android (in development)** | A Kotlin/Compose phone app sharing the exact same accounting core, tracked in the `android/` directory. Not yet published. |
| **MCP server** (`use-or-lose-mcp`) | A typed, discoverable interface to the full CLI for AI assistants and automation. |

The CLI, both GUIs and the Android app all run the same accounting engine, so every surface always agrees.

## Releases

| Version | Date | Highlights |
| --- | --- | --- |
| **1.2.0** | December 10, 2026 | Desktop release: one shared drawing engine, so the Calendar and Analytics save and print byte-identical to the command line; two decimal places everywhere; rounding now rounds up; Help opens the online manual. Charts save as images — save-chart-as-PDF is removed. |
| **1.1.1** | November 28, 2026 | The accounting core is now pure standard-library Python: no pydantic, fully portable across Linux, Windows and Android; the CLI and the Android app share one write implementation. |
| **1.1.0** | November 26, 2026 | The product is renamed **Use or Lose** end-to-end; all internal identifiers follow. |
| **1.0.0** | November 26, 2026 | First stable desktop release: CLI, Calendar, Analytics, chart companions, MCP server. |

Installers are published on the [Releases](https://github.com/joshua-guthrie/use-or-lose/releases) page. Desktop builds are made on demand and never contain Android artifacts.

The Android app is in development and not yet published. Since the 1.2.0 desktop release it gained real report tables, a stepped add-leave direction flow, a hamburger Settings menu, tab re-tap-to-home, an expirations-read fix, the pay-period month report, a monthly calendar heatmap, and the final-day accrual rule.

## Install in one line

**Linux (Ubuntu 22.04+, Debian 12+):**

```bash
curl -fsSL https://raw.githubusercontent.com/joshua-guthrie/use-or-lose/master/installer/linux/install.sh | bash
```

**Windows:** download `UseOrLose-Setup-1.1.1-Windows-x64.exe` from the [latest release](https://github.com/joshua-guthrie/use-or-lose/releases/latest) and run the wizard.

Then launch the calendar with `UseOrLoseCalendar`, the analytics with `UseOrLoseAnalytics`, or the ledger directly with `use-or-lose --help`.

## Documentation

- **[Wiki — Operator Manuals](https://github.com/joshua-guthrie/use-or-lose/wiki)** — four operator manuals: CLI (with the complete man-page-level command reference), Windows and Linux desktop applications, Android (in development), and MCP for AI assistants.
- **[Wiki — Software Administrator Manual](https://github.com/joshua-guthrie/use-or-lose/wiki)** — installation and upgrade details, file locations, project organization, the architecture, the JSON file definitions, and MCP administration.
- **[Android development](android/README.md)** — the phone app's status, architecture and roadmap.
- **[Wiki — How to contribute](https://github.com/joshua-guthrie/use-or-lose/wiki/Contributing)** — the approve-to-merge contributor workflow: issue, branch, pull request, CI checks, and owner approval and merge.
