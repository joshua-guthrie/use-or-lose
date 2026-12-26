package com.westmouthbay.useorlose.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * Parser tests for the typed facade models. The JSON snippets replicate the
 * field shapes of the pinned goldens under `android/qa/golden/calendar-2026/`;
 * the device CoreBridgeTest compares the real goldens end to end.
 */
class CoreModelsTest {

    @Test
    fun datedBalanceParsesBalancesWarningsAndNullParental() {
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-01-16", "projected": false, "project_to": null,
              "balances": {"annual": 90.0, "sick": 20.0, "admin": 0.0},
              "parental": null, "warnings": []
            }
            """.trimIndent(),
        )
        val result = DatedBalanceResult.fromJson(json)
        assertEquals(2026, result.year)
        assertEquals(LocalDate.parse("2026-01-16"), result.asOf)
        assertFalse(result.projected)
        assertNull(result.projectTo)
        assertEquals(90.0, result.balances["annual"]!!, 0.0)
        assertEquals(20.0, result.balances["sick"]!!, 0.0)
        assertNull(result.parental)
        assertTrue(result.warnings.isEmpty())
    }

    @Test
    fun datedBalanceMapsParentalSummary() {
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-01-16", "projected": true, "project_to": "2027-01-09",
              "balances": {"annual": 90.0},
              "parental": {
                "as_of": "2026-01-16",
                "ppl_available_hours": 60.0,
                "ppl_usable_hours": 60.0,
                "ppl_windows": [],
                "warnings": [],
                "fmla": {"remaining_hours": 120.0, "known_remaining_hours": 120.0}
              },
              "warnings": ["warning-a"]
            }
            """.trimIndent(),
        )
        val result = DatedBalanceResult.fromJson(json)
        assertTrue(result.projected)
        assertEquals("2027-01-09", result.projectTo)
        assertEquals(60.0, result.parental?.pplAvailableHours!!, 0.0)
        assertEquals(120.0, result.parental?.fmlaRemainingHours!!, 0.0)
        assertEquals(listOf(CoreWarning(code = "", message = "warning-a")), result.warnings)
    }

    @Test
    fun datedBalanceParsesStructuredCreditCapWarnings() {
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-01-25", "projected": false, "project_to": null,
              "balances": {"credit": 24.0},
              "parental": null,
              "warnings": [
                {
                  "code": "CREDIT_CAP_REDUCED", "category": "credit",
                  "boundary": "2026-01-24", "effective_date": "2026-01-25",
                  "reduced_hours": 6.0, "cap": 24.0,
                  "message": "6 credit hours did not carry past the pay period ending 2026-01-24; the balance is capped at 24 h from 2026-01-25."
                }
              ]
            }
            """.trimIndent(),
        )
        val result = DatedBalanceResult.fromJson(json)
        assertEquals(24.0, result.balances["credit"]!!, 0.0)
        val warning = result.warnings.single()
        assertEquals("CREDIT_CAP_REDUCED", warning.code)
        assertTrue(warning.message.contains("did not carry"))
    }

    @Test
    fun monthViewParsesDaysEntriesAndPeriodRows() {
        val json = JSONObject(
            """
            {
              "year": 2026, "month": 1, "today": "2026-01-16",
              "month_start": "2026-01-01", "month_end": "2026-01-31",
              "calendar_start": "2025-12-28", "calendar_end": "2026-01-31",
              "days": [
                {
                  "date": "2025-12-28", "in_display_month": false, "holiday_name": null,
                  "is_today": false, "is_payday": false, "is_pay_period_end": false,
                  "entries": [], "display_lines": []
                },
                {
                  "date": "2026-01-16", "in_display_month": true, "holiday_name": null,
                  "is_today": true, "is_payday": false, "is_pay_period_end": false,
                  "entries": [
                    {
                      "id": "20260116-001", "category": "annual", "direction": "used",
                      "hours": 2.0, "status": "approved", "source": "manual", "description": ""
                    },
                    {
                      "id": null, "category": "sick", "direction": null, "hours": 1.0,
                      "status": null, "source": null, "description": "odd row"
                    }
                  ],
                  "display_lines": ["A -2.0"]
                }
              ],
              "pay_periods": [
                {
                  "number": 1, "start": "2026-01-11", "end": "2026-01-24",
                  "pay_date": "2026-01-30", "touches_display_month": true,
                  "totals": {
                    "annual": {"earned": 6.0, "used": 14.0, "worked": 0.0, "net": -8.0}
                  },
                  "ending_balances": {"annual": 92.0, "sick": 24.0}
                }
              ],
              "pay_dates": ["2026-01-30"], "pay_period_end_dates": ["2026-01-24"],
              "warnings": []
            }
            """.trimIndent(),
        )
        val result = MonthViewResult.fromJson(json)
        assertEquals(2, result.days.size)
        val day16 = result.days[1]
        assertTrue(day16.isToday)
        assertTrue(day16.inDisplayMonth)
        assertEquals("A -2.0", day16.displayLines.single())
        assertEquals(2, day16.entries.size)
        assertEquals("20260116-001", day16.entries[0].id)
        assertNull(day16.entries[1].id)
        assertEquals(1.0, day16.entries[1].hours, 0.0)
        val period = result.payPeriods.single()
        assertEquals(1, period.number)
        assertEquals(LocalDate.parse("2026-01-30"), period.payDate)
        assertEquals(6.0, period.totals.getValue("annual").earned, 0.0)
        assertEquals(14.0, period.totals.getValue("annual").used, 0.0)
        assertEquals(92.0, period.endingBalances.getValue("annual")!!, 0.0)
        assertEquals(setOf(LocalDate.parse("2026-01-30")), result.payDates)
        assertEquals(setOf(LocalDate.parse("2026-01-24")), result.payPeriodEndDates)
    }

    @Test
    fun payPeriodDetailIgnoresNestedPayPeriodKeyInActivity() {
        val json = JSONObject(
            """
            {
              "year": 2026, "date": "2026-01-24",
              "pay_period": {
                "pay_period_number": 1, "start_date": "2026-01-11",
                "end_date": "2026-01-24", "pay_date": "2026-01-30",
                "accrual_date": "2026-01-24"
              },
              "activity": {
                "earned": {"annual": 6.0, "sick": 4.0},
                "used": {"annual": 14.0, "sick": 0.0},
                "worked": {"annual": 0.0, "sick": 0.0},
                "net": {"annual": -8.0, "sick": 4.0},
                "pay_period": {
                  "pay_period_number": 1, "start_date": "2026-01-11",
                  "end_date": "2026-01-24", "pay_date": "2026-01-30",
                  "accrual_date": "2026-01-24"
                }
              },
              "ending_balances": {"annual": 92.0, "sick": 24.0},
              "warnings": []
            }
            """.trimIndent(),
        )
        val result = PayPeriodDetailResult.fromJson(json)
        assertEquals(1, result.period?.number)
        assertEquals(LocalDate.parse("2026-01-11"), result.period?.startDate)
        assertEquals(LocalDate.parse("2026-01-30"), result.period?.payDate)
        assertEquals(setOf("annual", "sick"), result.activity.keys)
        assertEquals(6.0, result.activity.getValue("annual").earned, 0.0)
        assertEquals(14.0, result.activity.getValue("annual").used, 0.0)
        assertEquals(0.0, result.activity.getValue("sick").used, 0.0)
        assertEquals(92.0, result.endingBalances.getValue("annual")!!, 0.0)
    }

    @Test
    fun dayActivityParsesWithoutWorkedSection() {
        val json = JSONObject(
            """
            {
              "year": 2026, "date": "2026-01-16", "has_activity": true,
              "activity": {
                "earned": {"annual": 0.0},
                "used": {"annual": 2.0},
                "net": {"annual": -2.0}
              }
            }
            """.trimIndent(),
        )
        val result = DayActivityResult.fromJson(json)
        assertTrue(result.hasActivity)
        assertEquals(2.0, result.activity.getValue("annual").used, 0.0)
        assertEquals(0.0, result.activity.getValue("annual").worked, 0.0)
    }

    @Test
    fun parentalResultParsesWarningCodesAndMessages() {
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-01-16",
              "ppl_available_hours": null, "ppl_usable_hours": null,
              "windows": [],
              "fmla": {"remaining_hours": null},
              "warnings": [
                {"code": "INCOMPLETE_FMLA_HISTORY",
                 "message": "History incomplete: PPL/FMLA availability cannot be verified."},
                {"code": "PROVISIONAL_FMLA_USAGE", "transaction_id": "t1",
                 "message": "Scheduled or unresolved usage is a planning assumption."}
              ]
            }
            """.trimIndent(),
        )
        val result = ParentalResult.fromJson(json)
        assertEquals(2, result.warnings.size)
        assertEquals("INCOMPLETE_FMLA_HISTORY", result.warnings[0].code)
        assertEquals(
            "History incomplete: PPL/FMLA availability cannot be verified.",
            result.warnings[0].message,
        )
        assertEquals("PROVISIONAL_FMLA_USAGE", result.warnings[1].code)
        assertEquals(
            "Scheduled or unresolved usage is a planning assumption.",
            result.warnings[1].message,
        )
    }

    @Test
    fun parentalResultTreatsMissingWarningFieldsAsBlank() {
        val json = JSONObject(
            """
            {"year": 2026, "windows": [], "warnings": [{}]}
            """.trimIndent(),
        )
        val warning = ParentalResult.fromJson(json).warnings.single()
        assertEquals("", warning.code)
        assertEquals("", warning.message)
    }

    @Test
    fun errorEnvelopeMapsStructuredCode() {
        val error = CoreError.fromErrorObject(
            JSONObject(
                """
                {"code": "LEAVE_YEAR_NOT_FOUND", "field": "as_of",
                 "message": "No leave year covers 2019-01-01."}
                """.trimIndent(),
            ),
        )
        assertTrue(error is CoreError.Read)
        assertEquals(CoreError.LEAVE_YEAR_NOT_FOUND, error.code)
        assertEquals("as_of", error.field)
        assertEquals("No leave year covers 2019-01-01.", error.message)
    }

    @Test
    fun missingErrorObjectStillProducesAReadError() {
        val error = CoreError.fromErrorObject(JSONObject())
        assertTrue(error is CoreError.Read)
        assertEquals("UNKNOWN", error.code)
        assertNull(error.field)
    }
    @Test
    fun reportsResultParsesTheLabeledSummaryRows() {
        val json = JSONObject(
            """
            {
              "year": 2026, "start": "2026-01-11", "end": "2027-01-09",
              "categories": {}, "months": {}, "days": {},
              "totals": {"physical_absence_hours": 10.0, "overtime_hours": 0.0,
                         "comp_hours": 0.0, "credit_hours": 0.0},
              "warnings": [],
              "summary_rows": [
                {
                  "key": "taken_through_today", "label": "Leave taken through today",
                  "hours": 10.0, "start_date": "2026-01-11", "end_date": "2026-01-16",
                  "basis": "Leave-year start through today, clipped at leave-year end"
                },
                {
                  "key": "future_scheduled", "label": "Scheduled after today",
                  "hours": 0.0, "start_date": null, "end_date": null,
                  "basis": "Day after today through leave-year end, clipped to the selected year"
                }
              ]
            }
            """.trimIndent(),
        )
        val result = ReportsResult.fromJson(json)
        assertEquals(2, result.summaryRows.size)
        val taken = result.summaryRows[0]
        assertEquals("taken_through_today", taken.key)
        assertEquals("Leave taken through today", taken.label)
        assertEquals(10.0, taken.hours, 0.0)
        assertEquals(LocalDate.parse("2026-01-11"), taken.startDate)
        assertEquals(LocalDate.parse("2026-01-16"), taken.endDate)
        assertEquals("Leave-year start through today, clipped at leave-year end", taken.basis)
        // An empty counting window (a closed year's scheduled row) parses
        // with null dates, never a guessed range.
        val scheduled = result.summaryRows[1]
        assertNull(scheduled.startDate)
        assertNull(scheduled.endDate)
    }

    @Test
    fun reportsResultWithoutSummaryRowsParsesEmptyForUnavailable() {
        val json = JSONObject(
            """
            {
              "year": 2026, "start": "2026-01-11", "end": "2027-01-09",
              "categories": {}, "months": {}, "days": {},
              "totals": {"physical_absence_hours": 10.0, "overtime_hours": 0.0,
                         "comp_hours": 0.0, "credit_hours": 0.0},
              "warnings": []
            }
            """.trimIndent(),
        )
        val result = ReportsResult.fromJson(json)
        // An older response carries no Summary rows: the screen shows
        // Unavailable, never a derived fallback with different semantics.
        assertTrue(result.summaryRows.isEmpty())
        assertEquals(10.0, result.totals.physicalAbsenceHours, 0.0)
    }

    @Test
    fun reportsResultParsesExplicitJsonNullWindowDatesAsNull() {
        // P01: the shared core emits JSON null (not the string "null") for
        // an empty counting window — a future year's taken row and a closed
        // year's scheduled row. Native parsing must keep null and never
        // throw, so the Summary screen renders the basis without dates.
        val taken = JSONObject()
            .put("key", "taken_through_today")
            .put("label", "Leave taken through today")
            .put("hours", 0.0)
            .put("start_date", JSONObject.NULL)
            .put("end_date", JSONObject.NULL)
            .put("basis", "Leave-year start through today, clipped at leave-year end")
        val scheduled = JSONObject()
            .put("key", "future_scheduled")
            .put("label", "Scheduled after today")
            .put("hours", 0.0)
            .put("start_date", JSONObject.NULL)
            .put("end_date", JSONObject.NULL)
            .put("basis", "Day after today through leave-year end, clipped to the selected year")
        val json = JSONObject()
            .put("year", 2027)
            .put("start", "2027-01-10")
            .put("end", "2028-01-08")
            .put("categories", JSONObject())
            .put("months", JSONObject())
            .put("days", JSONObject())
            .put("totals", JSONObject())
            .put("summary_rows", org.json.JSONArray().put(taken).put(scheduled))
            .put("warnings", org.json.JSONArray())

        val result = ReportsResult.fromJson(json)
        assertEquals(2, result.summaryRows.size)
        val takenRow = result.summaryRows[0]
        assertNull(takenRow.startDate)
        assertNull(takenRow.endDate)
        assertEquals(0.0, takenRow.hours, 0.0)
        val scheduledRow = result.summaryRows[1]
        assertNull(scheduledRow.startDate)
        assertNull(scheduledRow.endDate)
        assertEquals(
            "Day after today through leave-year end, clipped to the selected year",
            scheduledRow.basis,
        )
    }

    @Test
    fun reportsResultParsesMixedNullAndDatedWindows() {
        // A store where the taken window is empty (future year) but the
        // full-year and metric windows always carry dates.
        val json = JSONObject(
            """
            {
              "year": 2027, "start": "2027-01-10", "end": "2028-01-08",
              "categories": {}, "months": {}, "days": {},
              "totals": {"physical_absence_hours": 0.0},
              "warnings": [],
              "summary_rows": [
                {"key": "taken_through_today", "label": "Leave taken through today",
                 "hours": 0.0, "start_date": null, "end_date": null,
                 "basis": "Leave-year start through today, clipped at leave-year end"},
                {"key": "full_leave_year", "label": "Full leave year (includes scheduled leave)",
                 "hours": 0.0, "start_date": "2027-01-10", "end_date": "2028-01-08",
                 "basis": "Taken plus scheduled, summed before display rounding"}
              ]
            }
            """.trimIndent(),
        )
        val result = ReportsResult.fromJson(json)
        assertEquals(2, result.summaryRows.size)
        assertNull(result.summaryRows[0].startDate)
        assertNull(result.summaryRows[0].endDate)
        assertEquals(LocalDate.parse("2027-01-10"), result.summaryRows[1].startDate)
        assertEquals(LocalDate.parse("2028-01-08"), result.summaryRows[1].endDate)
    }

    @Test
    fun reportResultEnvelopeParsesFamilyProfileAndRawResult() {
        val envelope = ReportResultEnvelope.fromJson(
            JSONObject(
                """
                {
                  "family": "balance",
                  "profile": "balance-1610",
                  "renderer_version": "1",
                  "assets_version": "1",
                  "result": {"title": "Annual Leave", "points": [["2026-01-24", "92.00"]]},
                  "request": {"family": "balance", "year": 2026, "category": "annual"}
                }
                """.trimIndent(),
            ),
        )
        assertEquals("balance", envelope.family)
        assertEquals("balance-1610", envelope.profile)
        assertEquals("1", envelope.rendererVersion)
        assertEquals("1", envelope.assetsVersion)
        assertEquals("Annual Leave", envelope.result.getString("title"))
        assertEquals(2026, envelope.request.getInt("year"))
    }

    @Test
    fun renderedArtifactDecodesBase64BytesAndLengths() {
        val payload = byteArrayOf(1, 2, 3, -1, 0, 42)
        val envelope = JSONObject(
            """
            {
              "bytes": "AQID/wAq",
              "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
              "size": 6
            }
            """.trimIndent(),
        )
        val artifact = RenderedArtifact.fromJson(envelope)
        assertTrue(payload.contentEquals(artifact.bytes))
        assertEquals(6L, artifact.size)
        assertEquals(
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            artifact.sha256,
        )
        // Formats without a named standard leave the name null.
        assertNull(artifact.name)
    }

    @Test
    fun renderedArtifactParsesTheStandardAttachmentName() {
        // Issue #16: the Calendar PDF artifact carries the dated
        // `[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf` name from
        // the shared library.
        val envelope = JSONObject(
            """
            {
              "bytes": "AQID/wAq",
              "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
              "size": 6,
              "name": "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf"
            }
            """.trimIndent(),
        )
        assertEquals(
            "[2026-01-16] Use or Lose Monthly Leave Calendar.pdf",
            RenderedArtifact.fromJson(envelope).name,
        )
    }

    @Test
    fun renderedHitRegionsParsesKeyedRectList() {
        val regions = RenderedHitRegions.fromJson(
            JSONObject(
                """
                {
                  "regions": [
                    {"key": "period_end=2026-01-24", "x0": 121, "y0": 695, "x1": 139, "y1": 713},
                    {"key": "date=2026-01-13", "x0": 144, "y0": 149, "x1": 166, "y1": 171}
                  ]
                }
                """.trimIndent(),
            ),
        )
        assertEquals(2, regions.regions.size)
        assertEquals("period_end=2026-01-24", regions.regions[0].key)
        assertEquals(121, regions.regions[0].x0)
        assertEquals(695, regions.regions[0].y0)
        assertEquals(139, regions.regions[0].x1)
        assertEquals(713, regions.regions[0].y1)
        assertEquals("date=2026-01-13", regions.regions[1].key)
    }

    @Test
    fun renderedHitRegionsMissingListIsEmpty() {
        val regions = RenderedHitRegions.fromJson(JSONObject())
        assertTrue(regions.regions.isEmpty())
    }

    @Test
    fun monthReportParsesYearPayPeriodNumbers() {
        // Issue #58: each period carries the ledger's pay-period-of-year
        // number so the report heading shows it instead of the position
        // inside the month. A store without a number parses as null.
        val json = JSONObject(
            """
            {
              "year": 2026, "month": 2, "today": {"annual": 90.0},
              "periods": [
                {
                  "number": 3, "start": "2026-02-08", "end": "2026-02-21",
                  "payday": "2026-02-27",
                  "earned": {"annual": 6.0}, "used": {"annual": 0.0},
                  "close": {"annual": 98.0}
                },
                {
                  "number": null, "start": "2026-02-22", "end": "2026-03-07",
                  "payday": "2026-03-13",
                  "earned": {}, "used": {}, "close": {}
                }
              ]
            }
            """.trimIndent(),
        )
        val result = MonthReportResult.fromJson(json)
        assertEquals(2, result.periods.size)
        assertEquals(3, result.periods[0].number)
        assertEquals(LocalDate.parse("2026-02-08"), result.periods[0].start)
        assertNull(result.periods[1].number)
        assertEquals(90.0, result.today["annual"]!!, 0.0)
    }

    @Test
    fun datedBalanceParsesTheProjectedScenarioMarker() {
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-12-20", "projected": true, "project_to": "2027-01-09",
              "scenario": "scheduled_year_end",
              "balances": {"annual": 276.0},
              "parental": null, "warnings": [],
              "use_or_lose": {
                "carryover_limit": 240.0, "annual_carryover": 240.0, "use_or_lose": 36.0,
                "loss_state": "projected_risk"
              }
            }
            """.trimIndent(),
        )
        val result = DatedBalanceResult.fromJson(json)
        assertEquals("scheduled_year_end", result.scenario)
        assertEquals("projected_risk", result.useOrLose?.lossState)
        assertEquals(36.0, result.useOrLose?.useOrLose!!, 0.0)
    }

    @Test
    fun datedBalanceWithoutAScenarioMarkerIsUnknownNeverAGuessedScenario() {
        // An older response carries no scenario marker: the scenario is
        // unknown (null), so callers must never show it as the scheduled tile.
        val json = JSONObject(
            """
            {
              "year": 2026, "as_of": "2026-12-20", "projected": true, "project_to": "2027-01-09",
              "balances": {"annual": 246.0},
              "parental": null, "warnings": [],
              "use_or_lose": {
                "carryover_limit": 240.0, "annual_carryover": 240.0, "use_or_lose": 6.0
              }
            }
            """.trimIndent(),
        )
        val result = DatedBalanceResult.fromJson(json)
        assertNull(result.scenario)
        assertNull(result.useOrLose?.lossState)
    }

    @Test
    fun monthViewParsesTheScheduledYearEndBlockAndLeavesItNullWhenAbsent() {
        val withBlock = JSONObject(
            """
            {
              "year": 2026, "month": 1, "today": "2026-01-16",
              "month_start": "2026-01-01", "month_end": "2026-01-31",
              "calendar_start": "2025-12-28", "calendar_end": "2026-01-31",
              "days": [], "pay_periods": [], "pay_dates": [], "pay_period_end_dates": [],
              "warnings": [],
              "scheduled_year_end": {
                "scenario": "scheduled_year_end", "project_to": "2027-01-09",
                "balances": {"annual": 239.0, "sick": 124.0},
                "use_or_lose": {
                  "carryover_limit": 240.0, "annual_carryover": 239.0, "use_or_lose": 0.0,
                  "loss_state": "projected_risk"
                },
                "parental": null, "warnings": []
              }
            }
            """.trimIndent(),
        )
        val parsed = MonthViewResult.fromJson(withBlock)
        val scheduled = parsed.scheduledYearEnd
        assertEquals("scheduled_year_end", scheduled?.scenario)
        assertEquals(LocalDate.parse("2027-01-09"), scheduled?.projectTo)
        assertEquals(239.0, scheduled?.balances?.get("annual")!!, 0.0)
        assertEquals("projected_risk", scheduled?.useOrLose?.lossState)

        val withoutBlock = JSONObject(
            """
            {
              "year": 2026, "month": 1, "today": "2026-01-16",
              "month_start": "2026-01-01", "month_end": "2026-01-31",
              "calendar_start": "2025-12-28", "calendar_end": "2026-01-31",
              "days": [], "pay_periods": [], "pay_dates": [], "pay_period_end_dates": [],
              "warnings": []
            }
            """.trimIndent(),
        )
        // Missing block in an older response means unknown, never a default.
        assertNull(MonthViewResult.fromJson(withoutBlock).scheduledYearEnd)
    }

    @Test
    fun payPeriodDetailParsesTheMovementBreakdown() {
        val json = JSONObject(
            """
            {
              "year": 2026, "date": "2026-02-07",
              "pay_period": {
                "pay_period_number": 2, "start_date": "2026-01-25",
                "end_date": "2026-02-07", "pay_date": "2026-02-13"
              },
              "activity": {
                "earned": {}, "used": {}, "worked": {}, "net": {},
                "movements": {
                  "travel_comp": {
                    "opening": 8.0, "earned": 0.0, "used": 0.0, "expired": 0.0,
                    "forfeited": 8.0, "paid_out": 0.0, "adjustment": 0.0,
                    "availability_only": 0.0, "closing": 0.0, "available_closing": 0.0,
                    "rows": [
                      {
                        "date": "2026-02-07", "kind": "forfeited", "hours": -8.0,
                        "origin": "expiration-engine", "transaction_id": "20260207-003",
                        "source_leave_year": 2026, "status": "reconciled",
                        "scheduled": false, "basis": null
                      }
                    ]
                  }
                }
              },
              "ending_balances": {"travel_comp": 0.0},
              "opening_balances": {"travel_comp": 8.0},
              "warnings": []
            }
            """.trimIndent(),
        )
        val result = PayPeriodDetailResult.fromJson(json)
        assertEquals(8.0, result.openingBalances?.get("travel_comp")!!, 0.0)
        val travel = result.movements?.get("travel_comp")
        assertEquals(8.0, travel?.opening!!, 0.0)
        assertEquals(8.0, travel.forfeited!!, 0.0)
        assertEquals(0.0, travel.used!!, 0.0)
        assertEquals(0.0, travel.closing!!, 0.0)
        assertEquals(0.0, travel.availableClosing!!, 0.0)
        assertEquals(1, travel.rows.size)
        assertEquals("forfeited", travel.rows[0].kind)
        assertEquals(-8.0, travel.rows[0].hours!!, 0.0)
        assertEquals("expiration-engine", travel.rows[0].origin)
    }

    @Test
    fun payPeriodDetailParsesAnUnknownPplBalanceAsNull() {
        val json = JSONObject(
            """
            {
              "year": 2027, "date": "2027-01-11",
              "pay_period": {
                "pay_period_number": 1, "start_date": "2027-01-10",
                "end_date": "2027-01-23", "pay_date": "2027-01-29"
              },
              "activity": {"earned": {}, "used": {}, "worked": {}, "net": {}},
              "ending_balances": {"ppl": null, "annual": 92.0},
              "opening_balances": {"ppl": null, "annual": 92.0},
              "warnings": []
            }
            """.trimIndent(),
        )
        // H-8 round 5: a null PPL capacity parses as unknown, never a crash
        // and never a guessed zero.
        val result = PayPeriodDetailResult.fromJson(json)
        assertNull(result.endingBalances.getValue("ppl"))
        assertEquals(92.0, result.endingBalances.getValue("annual")!!, 0.0)
        assertNull(result.openingBalances?.getValue("ppl"))
    }

    @Test
    fun monthPeriodRowParsesAnUnknownPplBalanceAsNull() {
        val json = JSONObject(
            """
            {
              "number": 1, "start": "2027-01-10", "end": "2027-01-23",
              "pay_date": "2027-01-29", "touches_display_month": true,
              "totals": {"annual": {"earned": 0.0, "used": 0.0, "worked": 0.0, "net": 0.0}},
              "ending_balances": {"ppl": null, "annual": 92.0}
            }
            """.trimIndent(),
        )
        val row = PeriodRow.fromJson(json)
        assertNull(row.endingBalances.getValue("ppl"))
        assertEquals(92.0, row.endingBalances.getValue("annual")!!, 0.0)
    }

    @Test
    fun absentMovementBreakdownMeansUnknownNeverAGuessedZero() {        val json = JSONObject(
            """
            {
              "year": 2026, "date": "2026-01-24",
              "pay_period": {
                "pay_period_number": 1, "start_date": "2026-01-11",
                "end_date": "2026-01-24", "pay_date": "2026-01-30"
              },
              "activity": {
                "earned": {"annual": 6.0}, "used": {"annual": 14.0},
                "worked": {}, "net": {"annual": -8.0}
              },
              "ending_balances": {"annual": 92.0},
              "warnings": []
            }
            """.trimIndent(),
        )
        val result = PayPeriodDetailResult.fromJson(json)
        // An old response carries no breakdown: null, never an empty map
        // that the UI could mistake for a verified no-movement period.
        assertNull(result.movements)
        assertNull(result.openingBalances)
    }

    @Test
    fun dayActivityParsesTheMovementBreakdownAndKeepsItNullWhenAbsent() {
        val withMovements = JSONObject(
            """
            {
              "year": 2026, "date": "2026-02-07", "has_activity": true,
              "activity": {
                "earned": {}, "used": {}, "net": {},
                "movements": {
                  "travel_comp": {
                    "opening": 8.0, "earned": 0.0, "used": 0.0, "expired": 0.0,
                    "forfeited": 8.0, "paid_out": 0.0, "adjustment": 0.0,
                    "availability_only": 0.0, "closing": 0.0, "available_closing": 0.0,
                    "rows": []
                  }
                }
              }
            }
            """.trimIndent(),
        )
        val parsed = DayActivityResult.fromJson(withMovements)
        assertEquals(8.0, parsed.movements?.get("travel_comp")?.forfeited!!, 0.0)
        assertTrue(parsed.hasActivity)

        val without = JSONObject(
            """
            {
              "year": 2026, "date": "2026-01-16", "has_activity": true,
              "activity": {"earned": {"annual": 0.0}, "used": {"annual": 2.0}, "net": {"annual": -2.0}}
            }
            """.trimIndent(),
        )
        assertNull(DayActivityResult.fromJson(without).movements)
    }

    @Test
    fun expirationsParseStatusActionFirstIneligibleDayAndTotals() {
        val json = JSONObject(
            """
            {
              "year": 2026,
              "rows": [
                {
                  "year": 2026, "id": "20260120-001", "category": "travel_comp",
                  "earned_date": "2026-01-20", "earned_hours": 8.0,
                  "remaining_hours": 0.0, "available_hours": 0.0,
                  "expiration_date": "2026-02-06", "last_eligible_usage_date": "2026-02-06",
                  "first_ineligible_day": "2026-02-07", "pay_periods_remaining": 0,
                  "status": "forfeited", "action": "forfeit",
                  "origin_leave_year": 2026, "original_lot_id": "20260120-001",
                  "allow_extension": true
                }
              ],
              "warnings": [],
              "totals": {
                "hours_expiring_within_pay_periods": {"1": 0, "3": 0, "6": 0, "12": 0},
                "expired_or_forfeited_this_leave_year": 8.0,
                "earliest_expiration_date": null
              }
            }
            """.trimIndent(),
        )
        val result = ExpirationsResult.fromJson(json)
        val lot = result.rows.single()
        assertEquals("forfeited", lot.status)
        assertEquals("forfeit", lot.action)
        assertEquals("2026-02-07", lot.firstIneligibleDay)
        assertEquals(0.0, lot.availableHours!!, 0.0)
        assertEquals("20260120-001", lot.originalLotId)
        assertEquals(2026, lot.originLeaveYear)
        assertEquals(8.0, result.totals?.expiredOrForfeitedThisLeaveYear!!, 0.0)
        assertNull(result.totals?.earliestExpirationDate)
        // H-8 round 4: the disposition split totals (absent on old responses).
        assertNull(result.totals?.paidOutThisLeaveYear)
        assertNull(result.totals?.unavailableResidueHours)

        // Old responses keep the new fields null, never guessed values.
        val old = JSONObject(
            """
            {
              "year": 2026,
              "rows": [
                {
                  "year": 2026, "id": "20260120-001", "category": "travel_comp",
                  "earned_date": "2026-01-20", "earned_hours": 8.0,
                  "remaining_hours": 8.0, "expiration_date": "2026-02-06",
                  "pay_periods_remaining": 0, "allow_extension": true
                }
              ],
              "warnings": []
            }
            """.trimIndent(),
        )
        val oldResult = ExpirationsResult.fromJson(old)
        assertNull(oldResult.rows.single().status)
        assertNull(oldResult.rows.single().firstIneligibleDay)
        assertNull(oldResult.rows.single().availableHours)
        assertNull(oldResult.totals)
    }
}
