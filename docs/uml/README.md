# UML class diagrams

Canonical Mermaid class-diagram sources for the classes documented in the
Software Administrator Manual's
[Class Reference](https://github.com/joshua-guthrie/use-or-lose/wiki/Admin-Manual-Class-Reference).

These files are the maintainable source of truth. The wiki page carries an
inline copy of each diagram (GitHub wiki pages cannot transclude files from
this repository), so when a class or relationship changes, update both the
`.mmd` file here and the matching `mermaid` block on the wiki page.

## Reading the diagrams

- Each `.mmd` file is a raw Mermaid `classDiagram` block (no outer
  `` ```mermaid `` fence).
- Boxes with `<<external stdlib>>` or `<<external typer>>` are
  standard-library or third-party base classes, shown only so inheritance is
  explicit. They are not documented here.
- A triangle arrow (`<|--`) means "inherits from". A filled diamond (`*--`)
  means "holds as a field". A plain arrow (`-->`) means "references". A dashed
  arrow (`..>`) means "raises" or "uses".
- Members are not repeated in the diagrams; each class's attribute and method
  tables live on the Class Reference page.

## Files and the wiki sections they cover

| File | Classes covered | Wiki section(s) |
| --- | --- | --- |
| `pure-models.mmd` | `FieldValidationError`, `PureModel`, `Transaction`, `BalanceEffect` | Pure models and effects |
| `configuration.mmd` | `Config`, `UserConfig`, `DefaultsConfig`, `HolidaysConfig`, the eight `*Rules` models, `LeaveYear`, `CategoryPolicy` | Configuration |
| `accounting-settings.mmd` | `SettingsView`, `SettingsPlan`, `AccountingError`, `Snapshot`, `WriteIssue`, `ParentalQuestion`, `ParentalWriteCheck` | Accounting settings; Carryover and cross-year; Parental leave |
| `planning.mmd` | `PlanningWarning`, `PlanningValidationError`, `ScenarioOperation`, `Scenario`, `CategoryProjection`, `CategoryComparison`, `DailyBalance`, `CapacityDay`, `ProjectionEvent`, `LotEffect`, `ProjectionResult` | Planning (what-if) |
| `history-comparison.mmd` | `HistoricalYear`, `CumulativeParameters`, `CumulativeUsage` | History and comparison |
| `storage-editing.mmd` | `UnsafeStore`, `DefaultSession`, `Selection`, `SessionIdentity`, `RestrictedWriteError`, `LockedCommand`, `ImportPlan`, `WmsImportError`, `WmsTransactionSpec`, `WmsImportReport`, `ReadApiError` | Storage and locking; Import and WMS; Read API |
| `adapters-mcp.mmd` | `LeaveChartSpec`, `ComparisonChartSpec`, `ChartDimensions`, `CatalogError`, `Parameter`, `Command`, `PolicyError`, `Policy`, `Executor` | Charting; MCP server |

## Rendering a diagram locally

```bash
npx -y @mermaid-js/mermaid-cli -i docs/uml/planning.mmd -o /tmp/planning.svg
```
