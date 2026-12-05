# Use or Lose Android detailed engineering designs

[Chapter 07.03](../chapters/07-organization/07-03-design-and-implementation-handoffs.md) defines when a design is required. Use the [design template](design-template.md) when the governing chapters need additional detail for an assignment. Name approved designs `DD-<milestone>-<sequence>-<subject>.md`, for example `DD-I05-01-calendar-balance-state.md`. Add each design to this index and link it from the related chapter and [brief](../../implementation/briefs/README.md).

The [offline pilot fixture design](DD-OR01-01-offline-pilot-fixture.md) describes a disposable example.
The [I04 storage compatibility design](DD-I04-01-storage-compatibility.md)
records reviewed-generation invariants, the manual legacy desktop upgrade,
and the historical fixture gate.
The [SC1 cutover exclusion design](DD-SC1-cutover-exclusion.md) specifies the
desktop admission fence, recovery checks, and native proof gates.
It is retained as historical design; automatic cutover is disabled.
