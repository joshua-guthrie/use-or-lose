package com.westmouthbay.useorlose.core

import android.content.Context
import androidx.annotation.MainThread
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.calendar.CalendarDisplaySettings
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreMigration
import com.westmouthbay.useorlose.storage.StorePaths

/**
 * The composition root for the app. I05-01 builds the pieces and their
 * injection points; MainActivity consumes them from I05-02 on.
 *
 * [create] must run on the main thread: Chaquopy's [Python.start] requires it.
 */
class AppDependencies(
    val bridge: CoreRead,
    val store: StoreCoordinator,
    val timeSource: TimeSource,
    val displaySettings: CalendarDisplaySettings,
    val appContext: Context? = null,
    val displayPrefs: com.westmouthbay.useorlose.calendar.DisplayPrefsStore? = null,
) {
    companion object {
        private var processStore: StoreCoordinator? = null

        @MainThread
        fun create(context: Context): AppDependencies {
            val applicationContext = context.applicationContext
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(applicationContext))
            }
            val prefs = com.westmouthbay.useorlose.calendar.DisplayPrefsStore(applicationContext)
            // Issue #25: move an existing no-backup store into the
            // backup-eligible files directory before any coordinator opens it.
            StoreMigration.migrate(
                legacyRoot = StorePaths.legacyRoot(applicationContext),
                newRoot = StorePaths.forContext(applicationContext),
            )
            val store = processStore ?: StoreCoordinator(StorePaths.forContext(applicationContext)).also {
                processStore = it
            }
            return AppDependencies(
                bridge = CoreBridge(Python.getInstance()),
                store = store,
                timeSource = TimeSource.system(),
                displaySettings = prefs.load(),
                appContext = applicationContext,
                displayPrefs = prefs,
            )
        }
    }
}
