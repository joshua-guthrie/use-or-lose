# Use or Lose

**Track your federal leave like an accountant — because "use it or lose it" is a real number.**

Use or Lose is an offline, open-source leave ledger for U.S. federal employees. It computes your annual, sick, credit, compensatory, travel-comp and other balances from the pay-period schedule, accrual rates, expiration rules and carryover caps — and it never sends your data anywhere.

<p align="center">
  <img src="assets/useorlose-logo.png" alt="Use or Lose logo" width="640">
</p>

**Official project website:** [westmouthbay.com/UseOrLose-application](https://www.westmouthbay.com/UseOrLose-application/)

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
| **1.1.1** | November 28, 2026 | The accounting core is now pure standard-library Python: no pydantic, fully portable across Linux, Windows and Android; the CLI and the Android app share one write implementation. |
| **1.1.0** | November 26, 2026 | The product is renamed **Use or Lose** end-to-end; all internal identifiers follow. |
| **1.0.0** | November 26, 2026 | First stable desktop release: CLI, Calendar, Analytics, chart companions, MCP server. |

Installers are published on the [Releases](https://github.com/joshua-guthrie/use-or-lose/releases) page. Desktop builds are made on demand and never contain Android artifacts.

## Install in one line

**Linux (Ubuntu 22.04+, Debian 12+):**

```bash
curl -fsSL https://raw.githubusercontent.com/joshua-guthrie/use-or-lose/master/installer/linux/install.sh | bash
```

**Windows:** download `UseOrLose-Setup-1.1.1-Windows-x64.exe` from the [latest release](https://github.com/joshua-guthrie/use-or-lose/releases/latest) and run the wizard.

Then launch the calendar with `UseOrLoseCalendar`, the analytics with `UseOrLoseAnalytics`, or the ledger directly with `use-or-lose --help`.

## Documentation

- **[Wiki — User Manual](https://github.com/joshua-guthrie/use-or-lose/wiki)** — end-user guides for the CLI, the Calendar and Analytics GUIs, carryover and reconciliation, backups, and the AI-assistant MCP server.
- **[Wiki — Software Administrator Manual](https://github.com/joshua-guthrie/use-or-lose/wiki)** — installation and upgrade details, file locations, project organization, the architecture, the JSON file definitions, and the complete CLI command reference (man-page level).
- **[Android development](android/README.md)** — the phone app's status, architecture and roadmap.

## Development

`src/useorlose/` is the shared accounting core — pure Python, no compiled dependencies. The desktop suite (`make check`) is the compatibility gate; the Android app imports the same core in-process. See the admin manual's *Project organization* and *Architecture* pages, and `AGENTS.md` for repository policy.

---

*A note from the author: this project was built 100% with AI assistance — an experiment in vibe coding, written on personal time. Every calculation is verified against federal pay-period rules and a large behavioral test suite, but you should still sanity-check your own numbers before acting on them.*
