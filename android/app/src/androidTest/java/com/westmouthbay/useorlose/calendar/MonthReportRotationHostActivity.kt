package com.westmouthbay.useorlose.calendar

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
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

/**
 * The I145 rotation-recreation host: a test activity that prepares the
 * fixture environment on its FIRST creation (the compose rule launches the
 * activity before any @Before method) and attaches the real app content in
 * every `onCreate`. When the device rotates, the system recreates the
 * activity with a non-null `savedInstanceState`: the preparation is skipped
 * and the content is re-attached, so the month report reloads through the
 * normal recreation path (retained ViewModels, restored navigation state)
 * without the compose rule's one-shot `setContent`.
 */
class MonthReportRotationHostActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val context = applicationContext
        if (savedInstanceState == null) {
            // Fresh launch per test: start Python once per process, reset
            // the store, import the calendar fixture, and wire the
            // dependencies the app content reads.
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
            StorePaths.forContext(context).deleteRecursively()
            runBlocking {
                DeveloperFixture.importNamedAssets(
                    InstrumentationRegistry.getInstrumentation().context,
                    StoreCoordinator(StorePaths.forContext(context)),
                    CalendarDeveloperConfig.calendarFixtureAssets,
                    "",
                )
            }
            MonthReportRotationHostActivity.dependencies = AppDependencies(
                bridge = CoreBridge(Python.getInstance()),
                store = StoreCoordinator(StorePaths.forContext(context)),
                timeSource = CalendarDeveloperConfig.fixtureTimeSource,
                displaySettings = CalendarDisplaySettings(),
                appContext = context,
                displayPrefs = DisplayPrefsStore(context),
            )
        }
        val dependencies = checkNotNull(MonthReportRotationHostActivity.dependencies) {
            "dependencies missing after recreation"
        }
        setContent {
            UseOrLoseTheme {
                UseOrLoseApp(dependencies)
            }
        }
    }

    companion object {
        @Volatile
        var dependencies: AppDependencies? = null
    }
}
