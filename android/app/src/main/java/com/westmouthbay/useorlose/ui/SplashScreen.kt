package com.westmouthbay.useorlose.ui

import android.content.Context
import android.os.Build
import android.view.accessibility.AccessibilityManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.PrimaryAction
import java.util.Locale
import kotlinx.coroutines.awaitCancellation

/**
 * Issue #103 splash, approved candidate 01 — Centered mark: the standalone
 * calendar-and-flip-flops mark centered in a tinted circle, the app name and
 * the two-line tagline underneath on a plain background, and the design
 * doc's copy table (author, installed version, useorlose.app link, federal
 * disclaimer) above the pinned OK button. See
 * assets/Splash Screen Designs/splash-design.md for the approved copy,
 * theme roles and launch notes.
 *
 * Behavior follows the doc's launch notes: OK or Back dismisses
 * immediately; otherwise the splash dismisses itself after
 * [SPLASH_AUTO_DISMISS_MILLIS] of foreground display (or the system's
 * recommended accessibility timeout when one is set). With touch
 * exploration enabled, or when the content must scroll to be read,
 * dismissal is left to the user. A successful website handoff dismisses
 * the splash so returning from the browser skips it. The splash is fully
 * offline: nothing is read or written, and only a user tap on the link
 * opens the browser.
 *
 * I103 copy lives in the constants below. strings.xml is coordinator-owned;
 * these are the entries it needs (name + English text):
 *
 *     <string name="splash_tagline">An Interactive Federal Leave Calendar</string>
 *     <string name="splash_author">Joshua Guthrie</string>
 *     <string name="splash_version">Version %1$s</string>
 *     <string name="splash_website">useorlose.app</string>
 *     <string name="splash_disclaimer">This project is not associated with or endorsed by the U.S. federal government.</string>
 *     <string name="splash_ok">OK</string>
 *
 * The tagline is rendered as two centered lines ("An Interactive" /
 * "Federal Leave Calendar") per the approved mockup. The app name reuses
 * the existing <string name="app_name">Use or Lose</string>.
 */

private const val SPLASH_TAGLINE_LINE_1 = "An Interactive"
private const val SPLASH_TAGLINE_LINE_2 = "Federal Leave Calendar"
private const val SPLASH_AUTHOR = "Joshua Guthrie"
private const val SPLASH_VERSION_FORMAT = "Version %s"
private const val SPLASH_WEBSITE_LABEL = "useorlose.app"
internal const val SPLASH_WEBSITE_URL = "https://useorlose.app/"
private const val SPLASH_DISCLAIMER =
    "This project is not associated with or endorsed by the U.S. federal government."
private const val SPLASH_OK = "OK"

/** Default self-dismissal after three seconds of foreground display. */
internal const val SPLASH_AUTO_DISMISS_MILLIS = 3_000L

/** Short exit fade with no entrance animation (design doc, launch note 3). */
internal const val SPLASH_EXIT_FADE_MILLIS = 120

@Composable
fun SplashScreen(
    viewModel: SplashViewModel,
    onWebsiteLaunch: () -> Boolean,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val touchExplorationEnabled = remember(context) { isTouchExplorationEnabled(context) }
    val recommendedTimeoutMillis = remember(context) { recommendedTimeoutMillis(context) }
    val versionName = remember(context) {
        runCatching {
            context.packageManager.getPackageInfo(context.packageName, 0).versionName
        }.getOrNull().orEmpty()
    }

    // The design doc's dismissal rules: OK or Back dismisses; otherwise the
    // splash counts three seconds of foreground display and dismisses
    // itself. Touch exploration or content that needs scrolling leaves the
    // decision to the user.
    BackHandler(onBack = { viewModel.dismiss() })

    var contentFits by remember { mutableStateOf<Boolean?>(null) }

    // Foreground-time accounting: the timer only runs while RESUMED. The
    // finally branch runs when the app backgrounds or the screen leaves
    // composition, so a pause always subtracts the elapsed foreground time.
    LaunchedEffect(viewModel, lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            viewModel.onResumed()
            try {
                awaitCancellation()
            } finally {
                viewModel.onPaused()
            }
        }
    }

    // Start the timer when the first layout has measured the content.
    LaunchedEffect(viewModel, contentFits) {
        val fits = contentFits ?: return@LaunchedEffect
        val timeout = if (recommendedTimeoutMillis > 0L) {
            recommendedTimeoutMillis
        } else {
            SPLASH_AUTO_DISMISS_MILLIS
        }
        viewModel.configureAutoDismiss(
            enabled = !touchExplorationEnabled && fits,
            timeoutMillis = timeout,
        )
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.surface)
            .safeDrawingPadding()
            .testTag("splash_screen"),
    ) {
        Column(modifier = Modifier.fillMaxSize()) {
            // Hero zone: the mark, name and tagline, vertically centered in
            // the space left above the footer. The zone scrolls when a
            // short screen or large text needs the room.
            BoxWithConstraints(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
            ) {
                val viewportHeightPx = constraints.maxHeight
                val minHeroHeight = with(LocalDensity.current) { viewportHeightPx.toDp() }
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState()),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = minHeroHeight)
                            .padding(horizontal = 24.dp)
                            .onGloballyPositioned { contentFits = it.size.height <= viewportHeightPx },
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        // The standalone mark in its tinted circle.
                        Box(
                            modifier = Modifier
                                .size(128.dp)
                                .background(
                                    color = MaterialTheme.colorScheme.primaryContainer,
                                    shape = CircleShape,
                                )
                                .testTag("splash_mark_circle"),
                            contentAlignment = Alignment.Center,
                        ) {
                            Image(
                                painter = painterResource(R.drawable.splash_mark),
                                // Decorative: the name below is live text.
                                contentDescription = null,
                                modifier = Modifier.size(88.dp),
                            )
                        }
                        Spacer(modifier = Modifier.height(28.dp))
                        Text(
                            text = stringResource(R.string.app_name),
                            style = MaterialTheme.typography.headlineLarge,
                            fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.semantics { heading() },
                        )
                        Spacer(modifier = Modifier.height(12.dp))
                        Text(
                            text = "$SPLASH_TAGLINE_LINE_1\n$SPLASH_TAGLINE_LINE_2",
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onSurface,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
            }
            // Footer zone: the copy table just above the pinned OK button.
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = SPLASH_AUTHOR,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(4.dp))
                if (versionName.isNotEmpty()) {
                    Text(
                        text = String.format(Locale.US, SPLASH_VERSION_FORMAT, versionName),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                    )
                }
                Spacer(modifier = Modifier.height(24.dp))
                Text(
                    text = SPLASH_WEBSITE_LABEL,
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.primary,
                    textDecoration = TextDecoration.Underline,
                    textAlign = TextAlign.Center,
                    modifier = Modifier
                        .heightIn(min = 48.dp)
                        .clickable(onClick = {
                            // A successful handoff dismisses the splash so
                            // the browser return skips it.
                            if (onWebsiteLaunch()) {
                                viewModel.dismiss()
                            }
                        })
                        .testTag("splash_website_link"),
                )
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = SPLASH_DISCLAIMER,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(16.dp))
            }
            PrimaryAction(
                text = SPLASH_OK,
                onClick = { viewModel.dismiss() },
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 24.dp)
                    .testTag("splash_ok"),
            )
            Spacer(modifier = Modifier.height(24.dp))
        }
    }
}

private fun isTouchExplorationEnabled(context: Context): Boolean {
    val manager = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
    // API 34 made the framework getter the non-deprecated way to ask.
    return manager.isTouchExplorationEnabled
}

/**
 * The system's recommended timeout for reading text and controls, or 0 when
 * the user has not customized it (the splash then uses its own default).
 * The method is API 29+; earlier versions get the default.
 */
private fun recommendedTimeoutMillis(context: Context): Long {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
        return 0L
    }
    val manager = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
    val flags = AccessibilityManager.FLAG_CONTENT_TEXT or AccessibilityManager.FLAG_CONTENT_CONTROLS
    return runCatching { manager.getRecommendedTimeoutMillis(0, flags).toLong() }.getOrDefault(0L)
}
