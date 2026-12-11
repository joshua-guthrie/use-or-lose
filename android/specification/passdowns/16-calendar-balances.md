# Calendar layout and balance card checkpoint

November 21, 2026. The owner chose the Calendar layout with daily leave in the grid, a tappable balance card, and a month selector. I05 uses this design.

- The main card shows the four configured summary categories in one row at the reference size, ordered by the saved configuration and always showing all four (0.00 h when a value is missing); at large text or narrow width the four wrap to two rows of two. When more than four balances report, the card reads **View all {N} balances · {M} more**, and one tap shows every actual balance in **Balances & date**, with a scrollable list and date control. [Mockups](../chapters/01-calendar/01-01-main-screen.md) · [Ordering and overflow](../chapters/01-calendar/01-02-balances.md#preview-and-full-list)
- Issue #75 (December 2026) changed the card from the earlier eight-amounts-in-two-rows shape to this four-category summary, and added the **Settings → Calendar summary categories** sub-screen: drag-only reorder over all 19 categories, top-4 highlight, no divider line, and a muted caption below row 4. [Calendar summary categories](../chapters/03-reports-data/03-03-data-and-settings-screens.md#calendar-summary-categories)
- Verified 25 reproducible mockup boards, 50 parity and acceptance pairs, and 437 local links at this checkpoint. Inspected the balance card, full list and picker at the reference phone size. Five-hour usage showed 71% remaining during validation.
- The January calculation fixture and desktop PDF reference still use the original values. The extra balance amounts are illustrative. [Acceptance cases](../verification/acceptance-tests.md#calendar-acceptance-cases)
- The following checkpoint defines four [Calendar date markers](17-calendar-date-markers.md).
