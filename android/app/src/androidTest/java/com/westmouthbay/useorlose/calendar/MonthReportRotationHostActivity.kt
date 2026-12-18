package com.westmouthbay.useorlose.calendar

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme

/**
 * The I145 rotation-recreation host: a test activity that attaches the real
 * app content in `onCreate`. When the device rotates, the system recreates
 * the activity and `onCreate` re-attaches the content, so the month report
 * reloads through the normal recreation path (retained ViewModels, restored
 * navigation state) without the compose rule's one-shot `setContent`.
 */
class MonthReportRotationHostActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val dependencies = checkNotNull(MonthReportRotationHostActivity.dependencies) {
            "Set MonthReportRotationHostActivity.dependencies before launching."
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
