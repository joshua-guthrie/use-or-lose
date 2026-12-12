package com.westmouthbay.useorlose

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.lifecycleScope
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // Best-effort, off the main thread: age out stale shared report files
        // (7 days old, or beyond 64 files) before any Share happens.
        lifecycleScope.launch(Dispatchers.IO) {
            runCatching { com.westmouthbay.useorlose.share.ReportShareCache(applicationContext).evict() }
        }
        // Python.start runs on the main thread inside create(); I05-02 owns the wiring.
        val dependencies = AppDependencies.create(applicationContext)
        setContent {
            UseOrLoseTheme {
                // Issue #103: the brief launch splash shows on a fresh
                // launch and dismisses into the app's startup destination.
                UseOrLoseApp(dependencies, showSplash = true)
            }
        }
    }
}
