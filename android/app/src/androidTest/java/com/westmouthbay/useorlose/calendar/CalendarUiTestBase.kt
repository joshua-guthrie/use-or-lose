package com.westmouthbay.useorlose.calendar

import android.graphics.Bitmap
import android.os.Build
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.storage.DeveloperFixture
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.junit.Before
import org.junit.Rule
import java.io.File
import java.io.FileOutputStream

/**
 * Shared harness for the I05-02 Calendar UI suites: a fresh fixture store,
 * the frozen clock, Python started on the main thread, and the app content.
 * The store directory is reset before every test so suites stay
 * order-independent.
 */
abstract class CalendarUiTestBase {

    @get:Rule
    val composeRule = createAndroidComposeRule<ComponentActivity>()

    protected lateinit var dependencies: AppDependencies

    protected open fun fixtureAssets(): List<String> = CalendarDeveloperConfig.calendarFixtureAssets

    protected open fun assetPrefix(): String = ""

    protected open fun displaySettings(): CalendarDisplaySettings = CalendarDisplaySettings()

    /** First-use setup tests run against an empty store. */
    protected open val importFixtureStore: Boolean = true

    /** Subclasses can inject a fake bridge for layout and failure states. */
    protected open fun createDependencies(context: android.content.Context): AppDependencies =
        AppDependencies(
            bridge = CoreBridge(Python.getInstance()),
            store = StoreCoordinator(StorePaths.forContext(context)),
            timeSource = CalendarDeveloperConfig.fixtureTimeSource,
            displaySettings = displaySettings(),
            appContext = context,
            displayPrefs = com.westmouthbay.useorlose.calendar.DisplayPrefsStore(context),
        )

    @Before
    open fun setUp() {
        dismissAnrDialogs()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
        }
        StorePaths.forContext(context).deleteRecursively()
        if (importFixtureStore) {
            val coordinator = StoreCoordinator(StorePaths.forContext(context))
            runBlocking {
                DeveloperFixture.importNamedAssets(
                    InstrumentationRegistry.getInstrumentation().context,
                    coordinator,
                    fixtureAssets(),
                    assetPrefix(),
                )
            }
        }
        dependencies = createDependencies(context)
    }

    protected fun setAppContent() {
        dismissAnrDialogs()
        composeRule.setContent {
            UseOrLoseTheme {
                UseOrLoseApp(dependencies)
            }
        }
    }

    /** The balance-card figure the fixture renders once loaded. */
    protected open fun fixtureBalanceText(): String = "90.00 h"

    /** Wait until the Calendar balance card has loaded the fixture values. */
    protected open fun waitForBalanceCard() {
        // The RAM-constrained emulator intermittently shows modal ANR
        // dialogs; dismiss them before waiting so the tap-through stays
        // unblocked.
        dismissAnrDialogs()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(fixtureBalanceText()).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /**
     * Issue #80: the bottom Settings tab is gone; Settings lives in the
     * Calendar hamburger. This opens the menu and picks Settings by its
     * label — the same text-click pattern HistoryFlowTest uses for menu
     * items, which is reliable where tag/display asserts on popup items
     * race the popup's open animation. "Settings" is unambiguous now that
     * the bottom Settings tab no longer exists. Leaves the test on the
     * Settings screen; callers must be on the Calendar screen first.
     */
    protected fun openSettingsFromMenu() {
        dismissAnrDialogs()
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Settings").performClick()
    }

    /** Wait until the balance date picker's month grid has rendered. */
    protected fun waitForPickerGrid(day: String = "2026-01-01") {
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(
                hasTestTag("balance_picker_day_$day"),
            ).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** The device-side directory evidence captures land in. */
    protected open fun captureDirectory(): String = "qa/I05-02"

    /**
     * Save the full window (all windows, including open popups) as an
     * evidence PNG under the app's files dir; requires
     * `android.injected.androidTest.leaveApksInstalledAfterRun=true` to pull
     * afterward with adb.
     */
    protected fun capture(name: String) {
        dismissAnrDialogs()
        val bitmap: Bitmap? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.JELLY_BEAN_MR2) {
            InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()
        } else {
            null
        }
        checkNotNull(bitmap) { "UiAutomation screenshot unavailable" }
        // The headless emulator hands back a hardware-backed bitmap whose
        // `compress(PNG)` silently returns false (a 0-byte file); copy it to
        // a software ARGB_8888 bitmap first so the evidence PNG is real.
        val software = bitmap.copy(Bitmap.Config.ARGB_8888, false)
        val directory = File(
            InstrumentationRegistry.getInstrumentation().targetContext.filesDir,
            captureDirectory(),
        )
        directory.mkdirs()
        FileOutputStream(File(directory, "$name.png")).use { stream ->
            check(software.compress(Bitmap.CompressFormat.PNG, 100, stream)) {
                "Screenshot PNG compression failed"
            }
        }
    }

    /**
     * Seed one extra manual transaction into the imported fixture store as
     * a test-only generation (the pinned fixture files stay untouched).
     * Used by the issue #56 three-per-day cases: a third entry proves all
     * three tile lines render, a fourth proves the "+N" overflow line.
     */
    protected fun seedExtraTransaction(
        date: String,
        id: String,
        category: String,
        direction: String,
        hours: Double,
    ) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot =
                (coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot
            val ledger = org.json.JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val rows = ledger.getJSONArray("transactions")
            rows.put(
                org.json.JSONObject()
                    .put("id", id).put("date", date).put("category", category)
                    .put("direction", direction).put("hours", hours).put("description", "")
                    .put("status", "approved").put("source", "manual")
                    .put("created_at", "${date}T00:00:00").put("updated_at", "${date}T00:00:00")
                    .put("earned_transaction_id", org.json.JSONObject.NULL)
                    .put("expiration_date", org.json.JSONObject.NULL)
                    .put("expiration_extended_at", org.json.JSONObject.NULL)
                    .put("expiration_extension_reason", org.json.JSONObject.NULL)
                    .put("expiration_pay_period", org.json.JSONObject.NULL),
            )
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "issue-56-seed")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Seeding the issue #56 transaction failed: $published"
            }
        }
    }

    /**
     * A real window-level tap at raw screen coordinates. Injected touches
     * from the compose test framework do not cross into popup windows, so
     * outside-tap dismissal of dropdowns needs UiAutomation input.
     */
    protected fun tapScreenAt(x: Float, y: Float) {
        val now = android.os.SystemClock.uptimeMillis()
        val down = android.view.MotionEvent.obtain(now, now, android.view.MotionEvent.ACTION_DOWN, x, y, 0)
        val up = android.view.MotionEvent.obtain(now, now + 16, android.view.MotionEvent.ACTION_UP, x, y, 0)
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.uiAutomation.injectInputEvent(down, true)
        instrumentation.uiAutomation.injectInputEvent(up, true)
        down.recycle()
        up.recycle()
    }

    /**
     * Wait for a day-tile line text to exist in the unmerged tree and be
     * displayed. The tile's cell merges its descendants, so the unmerged
     * lookup checks the line itself (not the whole cell), and the wait
     * absorbs the slow RAM-constrained emulator's layout churn.
     */
    protected fun assertTileLineDisplayed(text: String) {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText(text, useUnmergedTree = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText(text, useUnmergedTree = true).assertIsDisplayed()
    }

    /** A real KEYCODE_BACK at the window level (dismisses popups first). */
    protected fun pressBack() {        val now = android.os.SystemClock.uptimeMillis()
        val down = android.view.KeyEvent(now, now, android.view.KeyEvent.ACTION_DOWN, android.view.KeyEvent.KEYCODE_BACK, 0)
        val up = android.view.KeyEvent(now, now + 16, android.view.KeyEvent.ACTION_UP, android.view.KeyEvent.KEYCODE_BACK, 0)
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.uiAutomation.injectInputEvent(down, true)
        instrumentation.uiAutomation.injectInputEvent(up, true)
    }

    /**
     * The RAM-constrained emulator intermittently shows "System UI isn't
     * responding" ANR dialogs; they are modal and swallow injected taps and
     * ruin captures. Dismiss them (tap Wait) before any window-level input.
     */
    protected fun dismissAnrDialogs() {
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        val wait = device.findObject(androidx.test.uiautomator.By.text("Wait"))
        if (wait != null) {
            runCatching { wait.click() }
        }
    }
}
