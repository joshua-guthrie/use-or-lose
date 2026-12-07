package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.nio.file.Files

class StoreRecoveryFlowTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val root = Files.createTempDirectory(context.cacheDir.toPath(), "store-recovery-test-").toFile()
    private val store = StoreCoordinator(root)

    @After
    fun cleanFixture() {
        root.deleteRecursively()
    }

    @Test
    fun startupRecoversTheVerifiedCopyBeforeOpeningCalendar() {
        val first = seedCalendar()
        val second = runBlocking {
            val candidate = StoreCandidate((store.open() as OpenResult.Ready).snapshot.files)
            candidate.put("leave_years/2027.json", readAsset("history-2027/leave_years/2027.json"))
            store.publish(candidate, first, "second") as PublishResult.Published
        }
        val damaged = StorePaths.generationDir(root, second.generationId)
        Files.delete(File(damaged, "leave_years/2027.json").toPath())

        openApp()
        waitFor("store_recovery")
        composeRule.onNodeWithTag("calendar_screen").assertDoesNotExist()
        composeRule.onNodeWithTag("welcome_setup").assertDoesNotExist()
        composeRule.onNodeWithTag("tab_settings").assertDoesNotExist()
        composeRule.onNodeWithText("Leave years 2026", useUnmergedTree = true).assertIsDisplayed()
        composeRule.onNodeWithTag("recovery_confirm").performClick()

        waitFor("calendar_screen")
        composeRule.onNodeWithTag("store_recovery").assertDoesNotExist()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(androidx.compose.ui.test.hasText("90.00 h")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
        assertEquals(first, (runBlocking { store.open() } as OpenResult.Ready).snapshot.generationId)
        assertEquals(true, damaged.isDirectory)
    }

    @Test
    fun startupWithoutACompleteCopyKeepsRecoveryAndHelpAvailable() {
        val first = seedCalendar()
        Files.delete(File(StorePaths.generationDir(root, first), "leave_years/2026.json").toPath())
        val pointer = StorePaths.pointerFile(root).readText()
        openApp()
        waitFor("recovery_no_copy")
        composeRule.onNodeWithTag("recovery_confirm").assertDoesNotExist()
        composeRule.onNodeWithTag("recovery_help").performClick()
        composeRule.onNodeWithTag("help_back").performClick()
        composeRule.onNodeWithTag("recovery_no_copy").assertIsDisplayed()
        composeRule.onNodeWithTag("recovery_retry").performClick()
        composeRule.onNodeWithTag("recovery_no_copy").assertIsDisplayed()
        assertEquals(pointer, StorePaths.pointerFile(root).readText())
    }

    private fun seedCalendar(): String = runBlocking {
        val files = CalendarDeveloperConfig.calendarFixtureAssets.associateWith(::readAsset)
        (store.publish(StoreCandidate(files), null, "fixture") as PublishResult.Published).generationId
    }

    private fun readAsset(path: String): String =
        instrumentation.context.assets.open(path).bufferedReader().use { it.readText() }

    private fun openApp() {
        lateinit var dependencies: AppDependencies
        instrumentation.runOnMainSync {
            val production = AppDependencies.create(context)
            dependencies = AppDependencies(
                bridge = production.bridge,
                store = store,
                timeSource = TimeSource.fixed("2026-01-16"),
                displaySettings = CalendarDisplaySettings(),
                appContext = context,
            )
        }
        composeRule.setContent { UseOrLoseTheme { UseOrLoseApp(dependencies) } }
    }

    private fun waitFor(tag: String) {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag(tag).fetchSemanticsNodes().isNotEmpty()
        }
    }
}
