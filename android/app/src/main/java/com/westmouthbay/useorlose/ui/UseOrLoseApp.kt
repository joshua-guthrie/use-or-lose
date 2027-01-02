package com.westmouthbay.useorlose.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.LocalActivity
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.core.MutableTransitionState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.AbbreviationsKeyScreen
import com.westmouthbay.useorlose.calendar.BalanceDatePicker
import com.westmouthbay.useorlose.calendar.BalanceScreen
import com.westmouthbay.useorlose.calendar.CalendarUiState
import com.westmouthbay.useorlose.calendar.CalendarViewModel
import com.westmouthbay.useorlose.calendar.DayEditScreen
import com.westmouthbay.useorlose.calendar.HistoryOrigin
import com.westmouthbay.useorlose.calendar.HistoryOriginKind
import com.westmouthbay.useorlose.calendar.HistoryScreen
import com.westmouthbay.useorlose.calendar.HistoryViewModel
import com.westmouthbay.useorlose.calendar.resolveHistoryOrigin
import com.westmouthbay.useorlose.calendar.MaintenanceKind
import com.westmouthbay.useorlose.calendar.MaintenanceScreen
import com.westmouthbay.useorlose.calendar.ExpirationsScreen
import com.westmouthbay.useorlose.calendar.ExpirationsViewModel
import com.westmouthbay.useorlose.calendar.MaintenanceViewModel
import com.westmouthbay.useorlose.calendar.ParentalScreen
import com.westmouthbay.useorlose.calendar.ParentalViewModel
import com.westmouthbay.useorlose.calendar.PreferencesScreen
import com.westmouthbay.useorlose.calendar.PreferencesViewModel
import com.westmouthbay.useorlose.calendar.ReportsScreen
import com.westmouthbay.useorlose.calendar.SummaryReportScreen
import com.westmouthbay.useorlose.calendar.SummaryCategoriesScreen
import com.westmouthbay.useorlose.calendar.ReportChartViewModel
import com.westmouthbay.useorlose.calendar.BalanceReportScreen
import com.westmouthbay.useorlose.calendar.SeasonalityReportScreen
import com.westmouthbay.useorlose.calendar.HeatmapReportScreen
import com.westmouthbay.useorlose.calendar.CumulativeReportScreen
import com.westmouthbay.useorlose.calendar.MonthReportScreen
import com.westmouthbay.useorlose.calendar.MonthReportViewModel
import com.westmouthbay.useorlose.calendar.PayPeriodReportScreen
import com.westmouthbay.useorlose.calendar.RestoreReviewScreen
import com.westmouthbay.useorlose.calendar.RestoreArchive
import com.westmouthbay.useorlose.calendar.DataScreen
import com.westmouthbay.useorlose.calendar.DataViewModel
import com.westmouthbay.useorlose.calendar.RepairScreen
import com.westmouthbay.useorlose.calendar.RepairViewModel
import com.westmouthbay.useorlose.calendar.DownloadHolidaysScreen
import com.westmouthbay.useorlose.calendar.HolidayDownloadViewModel
import com.westmouthbay.useorlose.calendar.RestoreViewModel
import com.westmouthbay.useorlose.calendar.ReportsViewModel
import com.westmouthbay.useorlose.calendar.ShareLeaveYearScreen
import com.westmouthbay.useorlose.calendar.ShareLeaveYearViewModel
import com.westmouthbay.useorlose.share.ReportExporter
import com.westmouthbay.useorlose.calendar.YearOverYearScreen
import com.westmouthbay.useorlose.calendar.YearOverYearViewModel
import com.westmouthbay.useorlose.ui.HelpScreen
import com.westmouthbay.useorlose.ui.MaintenanceSettingsScreen
import com.westmouthbay.useorlose.calendar.DayEditViewModel
import com.westmouthbay.useorlose.calendar.DayScreen
import com.westmouthbay.useorlose.calendar.EditMode
import com.westmouthbay.useorlose.calendar.MonthPicker
import com.westmouthbay.useorlose.calendar.CalendarScreen
import com.westmouthbay.useorlose.calendar.SetupScreen
import com.westmouthbay.useorlose.calendar.SetupViewModel
import com.westmouthbay.useorlose.calendar.WelcomeScreen
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.TodayTicker
import java.io.IOException
import java.time.LocalDate
import java.time.YearMonth

/**
 * The app root: the brief issue #103 launch splash (when [showSplash] is
 * set), the bottom bar with the Calendar and Reports destinations
 * (Settings moved into the Calendar hamburger, issue #80), the navigation
 * host, and the activity-scoped Calendar ViewModel that owns state across
 * rotation and route return.
 *
 * The splash is app content over the first frame of a fresh launch, not a
 * second blocking load step: startup work starts immediately (the
 * [CalendarViewModel.onLaunch] effect above the splash gate) and the
 * existing startup destination reveals when the splash goes away. Only the
 * splash composes while it occupies the screen, so touches and screen
 * readers reach it alone; the exit fade reveals the themed surface beneath.
 * MainActivity passes [showSplash] = true; the UI test harness keeps the
 * default false so existing suites launch straight into the app.
 *
 * Issue #126 Part A: the root also hosts the [TodayTicker] that keeps the
 * captured "today" fresh (an immediate check on resume plus an hourly tick
 * while foregrounded, paused in the background). A date change feeds the
 * existing [CalendarViewModel.onLocalDateAdvance] signal; [tickIntervalMillis]
 * is a test seam over the production hourly cadence.
 */
@Composable
fun UseOrLoseApp(
    dependencies: AppDependencies,
    showSplash: Boolean = false,
    // Issue #126 Part A seam: the production hourly cadence; UI tests can
    // pass a short interval to exercise the tick loop without waiting.
    tickIntervalMillis: Long = TodayTicker.HOURLY_INTERVAL_MILLIS,
) {
    val activity = checkNotNull(LocalActivity.current) as ComponentActivity
    val calendarViewModel: CalendarViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = CalendarViewModel.factory(dependencies),
    )
    val calendarState by calendarViewModel.state.collectAsState()
    LaunchedEffect(calendarViewModel) { calendarViewModel.onLaunch() }

    // Issue #126 Part A: the local-date ticker (option b from the approved
    // plan). It reads the date only through the TimeSource seam, checks
    // immediately on every resume, ticks once per hour while foregrounded
    // and pauses in the background; a real date change feeds the existing
    // onLocalDateAdvance handler, so every screen recomposes from the same
    // refreshed state.today. It lives at the root, above the splash gate
    // and every route, and uses the SplashScreen's repeatOnLifecycle
    // (RESUMED) pattern for its resume/pause wiring.
    val lifecycleOwner = LocalLifecycleOwner.current
    val tickerScope = remember {
        CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    }
    val ticker = remember {
        TodayTicker(
            scope = tickerScope,
            tickIntervalMillis = tickIntervalMillis,
            timeSource = dependencies.timeSource,
            onDateChange = calendarViewModel::onLocalDateAdvance,
        )
    }
    DisposableEffect(ticker, tickerScope) {
        onDispose {
            ticker.cancel()
            tickerScope.cancel()
        }
    }
    LaunchedEffect(ticker, lifecycleOwner) {
        lifecycleOwner.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            ticker.onResumed()
            try {
                awaitCancellation()
            } finally {
                ticker.onPaused()
            }
        }
    }

    if (showSplash) {
        val splashViewModel: SplashViewModel = viewModel(viewModelStoreOwner = activity)
        val splashVisible by splashViewModel.visible.collectAsState()
        // Seeded from the ViewModel so a rotation after dismissal does not
        // replay the splash or its fade.
        val splashTransition = remember {
            MutableTransitionState(initialState = splashViewModel.visible.value)
        }
        LaunchedEffect(splashVisible) { splashTransition.targetState = splashVisible }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.surface),
        ) {
            AnimatedVisibility(
                visibleState = splashTransition,
                enter = EnterTransition.None,
                exit = fadeOut(animationSpec = tween(durationMillis = SPLASH_EXIT_FADE_MILLIS)),
            ) {
                SplashScreen(
                    viewModel = splashViewModel,
                    onWebsiteLaunch = { openWebsite(activity) },
                )
            }
        }
        if (splashTransition.currentState || splashTransition.targetState) {
            return
        }
    }

    AppContent(activity, dependencies, calendarViewModel, calendarState)
}

/**
 * The app content proper: store opening and recovery, the one-time restore
 * acknowledgment, the bottom bar and the navigation host. This composes
 * behind or after the launch splash; the startup effects above start the
 * store work immediately regardless.
 */
@Composable
private fun AppContent(
    activity: ComponentActivity,
    dependencies: AppDependencies,
    calendarViewModel: CalendarViewModel,
    calendarState: CalendarUiState,
) {
    val recovery = calendarState.recovery
    if (calendarState.storeOpening || recovery != null) {
        var helpOpen by rememberSaveable { mutableStateOf(false) }
        BackHandler(enabled = helpOpen) { helpOpen = false }
        Scaffold { padding ->
            Box(modifier = Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
                when {
                    recovery == null -> CircularProgressIndicator(
                        modifier = Modifier.testTag("store_opening"),
                    )
                    helpOpen -> HelpScreen(
                        onBack = { helpOpen = false },
                        onOpenManual = { openUserManual(activity) },
                    )
                    else -> StoreRecoveryScreen(
                        state = recovery,
                        onRecover = calendarViewModel::recoverStore,
                        onRetry = calendarViewModel::retryStoreOpen,
                        onHelp = { helpOpen = true },
                    )
                }
            }
        }
        return
    }

    // The one-time SC3 restore acknowledgment renders above navigation and
    // is not a restorable route; OK dismisses it and reveals the Calendar.
    val appHostViewModel: AppHostViewModel = viewModel(viewModelStoreOwner = activity)
    val appHostState by appHostViewModel.showRestoreDefaultsAcknowledgment.collectAsState()
    if (appHostState) {
        RestoreDefaultsAcknowledgmentScreen(onOk = appHostViewModel::dismissRestoreDefaultsAcknowledgment)
        return
    }

    val navController = key(calendarState.openedAfterRecovery) { rememberNavController() }
    val setupViewModel: SetupViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = SetupViewModel.factory(dependencies),
    )
    val dayEditViewModel: DayEditViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = DayEditViewModel.factory(dependencies),
    )
    val historyViewModel: HistoryViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = HistoryViewModel.factory(dependencies),
    )
    val maintenanceViewModel: MaintenanceViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = MaintenanceViewModel.factory(dependencies),
    )
    val expirationsViewModel: ExpirationsViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = ExpirationsViewModel.factory(dependencies),
    )
    val parentalViewModel: ParentalViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = ParentalViewModel.factory(dependencies),
    )
    val preferencesViewModel: PreferencesViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = PreferencesViewModel.factory(dependencies),
    )
    val reportsViewModel: ReportsViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = ReportsViewModel.factory(dependencies),
    )
    val monthReportViewModel: MonthReportViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = MonthReportViewModel.factory(dependencies),
    )
    val yearOverYearViewModel: YearOverYearViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = YearOverYearViewModel.factory(dependencies),
    )
    val shareLeaveYearViewModel: ShareLeaveYearViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = ShareLeaveYearViewModel.factory(dependencies),
    )
    val restoreViewModel: RestoreViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = RestoreViewModel.factory(dependencies),
    )
    val dataViewModel: DataViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = DataViewModel.factory(dependencies),
    )
    val repairViewModel: RepairViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = RepairViewModel.factory(dependencies),
    )
    val holidayDownloadViewModel: HolidayDownloadViewModel = viewModel(
        viewModelStoreOwner = activity,
        factory = HolidayDownloadViewModel.factory(dependencies),
    )
    val backStackEntry by navController.currentBackStackEntryAsState()

    var pickerOrigin by rememberSaveable { mutableStateOf<String?>(null) }
    fun openRestoreReview() {
        if (navController.currentDestination?.route != AppRoutes.RESTORE_REVIEW) {
            navController.navigate(AppRoutes.RESTORE_REVIEW) { launchSingleTop = true }
        }
    }
    val pickerLauncher = rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.OpenDocument(),
    ) { uri ->
        val origin = pickerOrigin
        pickerOrigin = null
        if (uri != null && origin != null && origin == navController.currentBackStackEntry?.id) {
            restoreViewModel.select {
                withContext(Dispatchers.IO) { readRestoreArchive(activity.applicationContext, uri) }
            }
            openRestoreReview()
        }
    }
    val openRestorePicker: () -> Unit = {
        val origin = navController.currentBackStackEntry?.id
        if (origin != null && pickerOrigin == null) {
            pickerOrigin = origin
            try {
                pickerLauncher.launch(arrayOf("application/json"))
            } catch (_: ActivityNotFoundException) {
                pickerOrigin = null
                restoreViewModel.showInputError(CoreError.Read("PICKER_UNAVAILABLE", "archive", "The file picker could not open."))
                openRestoreReview()
            }
        }
    }
    val openOrigin: (HistoryOrigin) -> Unit = { origin ->
        when (origin.kind) {
            HistoryOriginKind.EXPIRATIONS -> navController.navigate(AppRoutes.expirations(origin.year))
            HistoryOriginKind.FORCE_BALANCE -> navController.navigate(AppRoutes.maintenance("force", origin.year))
            HistoryOriginKind.CARRYOVER -> navController.navigate(AppRoutes.maintenance("reconcile", origin.year))
            HistoryOriginKind.ACCRUAL -> navController.navigate(AppRoutes.maintenance("accrual", origin.year))
        }
    }
    val rootScope = rememberCoroutineScope()
    val restoreSnackbar = remember { SnackbarHostState() }
    val currentRoute = backStackEntry?.destination?.route

    LaunchedEffect(currentRoute, calendarState.setupRequired) {
        if (currentRoute == AppRoutes.CALENDAR && calendarState.setupRequired) {
            navController.navigate(AppRoutes.WELCOME) { launchSingleTop = true }
        }
    }

    // The tapped day stays selected after Back so the Calendar restores its
    // month, scroll context and focus on the tapped date; Menu > Today and
    // the next day tap replace it.

    // First-run setup owns the whole screen: with no leave year on record,
    // the Calendar, Reports and Settings destinations have nothing to show,
    // so the tab bar stays hidden until a year exists.
    val showBottomBar = !calendarState.setupRequired
    Scaffold(
        snackbarHost = { SnackbarHost(restoreSnackbar) },
        bottomBar = {
            if (showBottomBar) {
                UseOrLoseBottomBar(currentRoute) { route ->
                    // Issue #81: a tab tap always lands on that section's
                    // main page; see navigateToTab for the pop/guard
                    // semantics and why restoreState is gone.
                    when (navController.currentDestination?.route) {
                        AppRoutes.RESTORE_REVIEW -> restoreViewModel.cancel()
                        AppRoutes.HISTORY -> historyViewModel.onBackToList()
                    }
                    navController.navigateToTab(route)
                }
            }
        },
    ) { innerPadding ->
        NavHost(
            navController = navController,
            startDestination = AppRoutes.CALENDAR,
            modifier = Modifier.padding(innerPadding),
        ) {
            composable(AppRoutes.CALENDAR) {
                CalendarScreen(
                    viewModel = calendarViewModel,
                    onOpenDay = { date ->
                        calendarViewModel.onOpenDay(date)
                        navController.navigate(AppRoutes.day(date))
                    },
                    onOpenMonthPicker = { navController.navigate(AppRoutes.MONTH_PICKER) },
                    onOpenBalances = { navController.navigate(AppRoutes.BALANCES) },
                    onSetUpForMonth = { month ->
                        // The setup destination loads the proposal once in
                        // its LaunchedEffect; the click callback only routes.
                        navController.navigate(AppRoutes.setup(month.atDay(1).toString()))
                    },
                    onOpenHistory = {
                        val display = calendarViewModel.state.value.displayMonth
                        val firstDay = display?.atDay(1) ?: LocalDate.now().withDayOfMonth(1)
                        val lastDay = display?.atEndOfMonth() ?: firstDay.withDayOfMonth(firstDay.lengthOfMonth())
                        historyViewModel.begin(firstDay, lastDay)
                        navController.navigate(AppRoutes.HISTORY)
                    },
                    onReviewCarryover = { year ->
                        navController.navigate(AppRoutes.maintenance("reconcile", year))
                    },
                    onOpenForceBalance = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.maintenance("force", year))
                    },
                    onOpenSettings = {
                        // Issue #80: Settings is reached from the Calendar
                        // hamburger now. It keeps the old bottom-tab
                        // navigation semantics (pop up to Calendar with
                        // saveState, single top) so the Calendar state
                        // restore and Back behavior stay exactly as they
                        // were when Settings was a tab. (Issue #81 dropped
                        // the restoreState option from tab navigation.)
                        navController.navigateToTab(AppRoutes.SETTINGS)
                    },
                    onOpenAbbreviationsKey = {
                        // Issue #135: a plain push, like the other read-only
                        // hamburger destinations (History, Help): Back pops
                        // straight to the Calendar.
                        navController.navigate(AppRoutes.ABBREVIATIONS_KEY)
                    },
                )
            }
            composable(AppRoutes.ABBREVIATIONS_KEY) {
                // The day-tile codes come from the same frozen
                // report_labels table that writes the tile lines; loading
                // them is one fast bridge read. Null (bridge unavailable)
                // degrades to the card-label columns only.
                val tileCodes by produceState<Map<String, String>?>(initialValue = null) {
                    value = dependencies.bridge.categoryLabels()
                        ?.associate { label -> label.key to label.short }
                }
                AbbreviationsKeyScreen(
                    tileCodes = tileCodes,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.BALANCES) {
                BalanceScreen(
                    viewModel = calendarViewModel,
                    onChooseDate = {
                        calendarViewModel.onChooseDate()
                        navController.navigate(AppRoutes.BALANCE_DATE_PICKER)
                    },
                    onBack = { navController.popBackStack() },
                    onSetUp = { date ->
                        navController.navigate(AppRoutes.setup(date.toString()))
                    },
                )
            }
            composable(AppRoutes.BALANCE_DATE_PICKER) {
                BalanceDatePicker(
                    viewModel = calendarViewModel,
                    onConfirm = { navController.popBackStack() },
                    onCancel = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.WELCOME) {
                WelcomeScreen(
                    onOpenRestore = openRestorePicker,
                    onOpenSetup = {
                        // The setup destination loads the proposal once in
                        // its LaunchedEffect; the click callback only routes.
                        navController.navigate(AppRoutes.setup(AppRoutes.SETUP_FOR_WELCOME))
                    },
                )
            }
            composable(
                route = AppRoutes.SETUP,
                arguments = listOf(navArgument(AppRoutes.SETUP_ARG) { type = NavType.StringType }),
            ) { entry ->
                val forDate = entry.arguments?.getString(AppRoutes.SETUP_ARG)
                val resumeDate = forDate?.takeIf { it != AppRoutes.SETUP_FOR_WELCOME }
                // The single suspending proposal load for this setup entry:
                // the click callbacks only route here, and the defaults come
                // from the creation bridge once, off the main thread. begin
                // resets the session synchronously, binds it to this entry,
                // and only the newest load publishes (I219-REV-01).
                LaunchedEffect(forDate) {
                    val target = runCatching { LocalDate.parse(forDate ?: "") }.getOrNull()
                        ?: calendarViewModel.state.value.today
                        ?: calendarViewModel.today()
                    setupViewModel.begin(
                        { calendarViewModel.setupProposalFor(target) },
                        resumeDate,
                        entryToken = entry.id,
                    )
                }
                SetupScreen(
                    viewModel = setupViewModel,
                    entryId = entry.id,
                    onExit = {
                        setupViewModel.onCancel()
                        navController.popBackStack()
                    },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                        val editorDraft = calendarViewModel.consumeEditorDraft()
                        if (editorDraft != null) {
                            calendarViewModel.stashEditorDraft(editorDraft)
                            navController.navigate(
                                if (editorDraft.mode == EditMode.ADD) {
                                    AppRoutes.dayAdd(editorDraft.date)
                                } else {
                                    AppRoutes.dayEdit(editorDraft.date)
                                },
                            )
                        }
                    },
                )
            }
            composable(
                route = AppRoutes.DAY,
                arguments = listOf(navArgument(AppRoutes.DAY_ARG) { type = NavType.StringType }),
            ) { entry ->
                val date = LocalDate.parse(
                    checkNotNull(entry.arguments?.getString(AppRoutes.DAY_ARG)),
                )
                DayScreen(
                    viewModel = calendarViewModel,
                    date = date,
                    onBack = { navController.popBackStack() },
                    onEditDay = {
                        calendarViewModel.stashEditorDraft(
                            com.westmouthbay.useorlose.calendar.EditorDraft(
                                date = date,
                                mode = EditMode.EDIT,
                                category = "",
                                direction = "",
                                hoursText = "",
                                comment = "",
                            ),
                        )
                        navController.navigate(AppRoutes.dayEdit(date))
                    },
                    onAddEntry = {
                        navController.navigate(AppRoutes.dayAdd(date))
                    },
                )
            }
            composable(
                route = AppRoutes.DAY_EDIT,
                arguments = listOf(navArgument(AppRoutes.DAY_ARG) { type = NavType.StringType }),
            ) { entry ->
                val date = LocalDate.parse(
                    checkNotNull(entry.arguments?.getString(AppRoutes.DAY_ARG)),
                )
                LaunchedEffect(entry.id, date) {
                    dayEditViewModel.begin(date, calendarViewModel.consumeEditorDraft(), entryId = entry.id)
                }
                DayEditScreen(
                    viewModel = dayEditViewModel,
                    onBack = { navController.popBackStack() },
                    onSetUp = { target ->
                        calendarViewModel.stashEditorDraft(
                            checkNotNull(dayEditViewModel.draft()),
                        )
                        navController.navigate(AppRoutes.setup(target.toString()))
                    },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                    onCorrectEntry = { year, row ->
                        row.id?.let { id ->
                            historyViewModel.beginForEntry(year, id, date)
                            navController.navigate(AppRoutes.historyEntry(year, date, id)) { launchSingleTop = true }
                        }
                    },
                    onOpenOrigin = { year, row ->
                        resolveHistoryOrigin(
                            row.source,
                            year,
                            generated = row.carryoverGenerated ||
                                row.source in setOf("auto_accrual", "forced-balance", "expiration-engine", "expiration-rollover"),
                        )?.let { origin -> openOrigin(origin) }
                    },
                )
            }
            composable(
                route = AppRoutes.DAY_ADD,
                arguments = listOf(navArgument(AppRoutes.DAY_ARG) { type = NavType.StringType }),
            ) { entry ->
                val date = LocalDate.parse(
                    checkNotNull(entry.arguments?.getString(AppRoutes.DAY_ARG)),
                )
                LaunchedEffect(entry.id, date) {
                    dayEditViewModel.begin(date, calendarViewModel.consumeEditorDraft(), EditMode.ADD, entryId = entry.id)
                }
                DayEditScreen(
                    viewModel = dayEditViewModel,
                    onBack = { navController.popBackStack() },
                    onSetUp = { target ->
                        calendarViewModel.stashEditorDraft(
                            checkNotNull(dayEditViewModel.draft()),
                        )
                        navController.navigate(AppRoutes.setup(target.toString()))
                    },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                )
            }
            composable(
                route = AppRoutes.MAINTENANCE,
                arguments = listOf(
                    navArgument("kind") { type = NavType.StringType },
                    navArgument("year") { type = NavType.IntType },
                ),
            ) { entry ->
                val kind = entry.arguments?.getString("kind")
                val year = entry.arguments?.getInt("year") ?: 0
                LaunchedEffect(kind, year) {
                    when (kind) {
                        "reconcile" -> maintenanceViewModel.previewReconcile(year)
                        "force" -> maintenanceViewModel.beginForceBalance(year)
                        "accrual" -> maintenanceViewModel.beginAccrualChange(year)
                        "starting" -> maintenanceViewModel.beginStartingBalance(year)
                        else -> Unit
                    }
                }
                MaintenanceScreen(
                    viewModel = maintenanceViewModel,
                    onBack = {
                        if (kind == "force") maintenanceViewModel.backToForm()
                        if (kind == "reconcile") maintenanceViewModel.cancelReconcile()
                        navController.popBackStack()
                    },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                    onRestore = openRestorePicker,
                    onOpenStore = {
                        maintenanceViewModel.cancelReconcile()
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                )
            }
            composable(
                route = AppRoutes.EXPIRATIONS,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                LaunchedEffect(year) {
                    val today = calendarViewModel.state.value.today ?: LocalDate.now()
                    expirationsViewModel.begin(year, today)
                }
                ExpirationsScreen(
                    viewModel = expirationsViewModel,
                    onBack = { navController.popBackStack() },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                )
            }
            composable(
                route = AppRoutes.PARENTAL,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                LaunchedEffect(year) {
                    val today = calendarViewModel.state.value.today ?: LocalDate.now()
                    parentalViewModel.begin(year, today)
                }
                ParentalScreen(
                    viewModel = parentalViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.PREFERENCES) {
                LaunchedEffect(Unit) {
                    preferencesViewModel.begin()
                }
                PreferencesScreen(
                    viewModel = preferencesViewModel,
                    displayPrefs = dependencies.displayPrefs,
                    onDisplaySettingsChanged = calendarViewModel::onDisplaySettingsChanged,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.SUMMARY_CATEGORIES) {
                SummaryCategoriesScreen(
                    displayPrefs = dependencies.displayPrefs,
                    onDisplaySettingsChanged = calendarViewModel::onDisplaySettingsChanged,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.HISTORY) {
                HistoryScreen(
                    viewModel = historyViewModel,
                    onBack = { navController.popBackStack() },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                    onOpenOrigin = { row ->
                        resolveHistoryOrigin(row.source, row.year, generated = row.kind == "system")
                            ?.let { origin -> openOrigin(origin) }
                    },
                )
            }
            composable(
                route = AppRoutes.HISTORY_ENTRY,
                arguments = listOf(
                    navArgument("year") { type = NavType.IntType },
                    navArgument("date") { type = NavType.StringType },
                    navArgument("transaction_id") { type = NavType.StringType },
                ),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val anchorDate = runCatching {
                    LocalDate.parse(entry.arguments?.getString("date").orEmpty())
                }.getOrDefault(LocalDate.now())
                val transactionId = entry.arguments?.getString("transaction_id") ?: ""
                LaunchedEffect(entry.id) {
                    historyViewModel.beginForEntry(year, transactionId, anchorDate, entry.id)
                }
                HistoryScreen(
                    viewModel = historyViewModel,
                    onBack = { navController.popBackStack() },
                    onCreated = {
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack()
                    },
                    onOpenOrigin = { row ->
                        resolveHistoryOrigin(row.source, row.year, generated = row.kind == "system")
                            ?.let { origin -> openOrigin(origin) }
                    },
                )
            }
            composable(AppRoutes.MONTH_PICKER) {
                MonthPicker(
                    viewModel = calendarViewModel,
                    onClose = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.REPORTS) {
                LaunchedEffect(Unit) {
                    val year = calendarViewModel.state.value.displayMonth?.year
                        ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                    val today = calendarViewModel.state.value.today ?: LocalDate.now()
                    reportsViewModel.begin(year, today)
                }
                ReportsScreen(
                    viewModel = reportsViewModel,
                    onOpenSummary = { year -> navController.navigate(AppRoutes.reportSummary(year)) },
                    onOpenSeasonality = { year -> navController.navigate(AppRoutes.reportSeasonality(year)) },
                    onOpenHeatmap = { year -> navController.navigate(AppRoutes.reportHeatmap(year)) },
                    onOpenCumulative = { year -> navController.navigate(AppRoutes.reportCumulative(year)) },
                    onOpenBalance = { year -> navController.navigate(AppRoutes.reportBalance(year)) },
                    onOpenMonthReport = {
                        val month = calendarViewModel.state.value.displayMonth
                            ?: YearMonth.from(calendarViewModel.state.value.today ?: LocalDate.now())
                        navController.navigate(AppRoutes.monthReport(month.year, month.monthValue))
                    },
                    onOpenYearOverYear = { navController.navigate(AppRoutes.YEAR_OVER_YEAR) },
                    onOpenPayPeriod = { year -> navController.navigate(AppRoutes.reportPayPeriod(year)) },
                )
            }
            composable(
                route = AppRoutes.REPORT_SUMMARY,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val summaryViewModel: ReportsViewModel = viewModel(
                    factory = ReportsViewModel.factory(dependencies),
                )
                LaunchedEffect(year) {
                    val today = calendarViewModel.state.value.today ?: LocalDate.now()
                    summaryViewModel.begin(year, today)
                    summaryViewModel.loadSummary(year, today)
                }
                SummaryReportScreen(
                    viewModel = summaryViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(
                route = AppRoutes.REPORT_BALANCE,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val reportChartViewModel: ReportChartViewModel = viewModel(
                    factory = ReportChartViewModel.factory(dependencies),
                )
                BalanceReportScreen(
                    viewModel = reportChartViewModel,
                    year = year,
                    onBack = { navController.popBackStack() },
                    today = calendarViewModel.state.value.today ?: LocalDate.now(),
                )
            }
            composable(
                route = AppRoutes.REPORT_SEASONALITY,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val reportChartViewModel: ReportChartViewModel = viewModel(
                    factory = ReportChartViewModel.factory(dependencies),
                )
                SeasonalityReportScreen(
                    viewModel = reportChartViewModel,
                    year = year,
                    onBack = { navController.popBackStack() },
                    today = calendarViewModel.state.value.today ?: LocalDate.now(),
                )
            }
            composable(
                route = AppRoutes.REPORT_HEATMAP,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val reportChartViewModel: ReportChartViewModel = viewModel(
                    factory = ReportChartViewModel.factory(dependencies),
                )
                HeatmapReportScreen(
                    viewModel = reportChartViewModel,
                    year = year,
                    onBack = { navController.popBackStack() },
                    today = calendarViewModel.state.value.today ?: LocalDate.now(),
                )
            }
            composable(
                route = AppRoutes.REPORT_CUMULATIVE,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val reportChartViewModel: ReportChartViewModel = viewModel(
                    factory = ReportChartViewModel.factory(dependencies),
                )
                CumulativeReportScreen(
                    viewModel = reportChartViewModel,
                    year = year,
                    onBack = { navController.popBackStack() },
                    today = calendarViewModel.state.value.today ?: LocalDate.now(),
                )
            }
            composable(
                route = AppRoutes.REPORT_PAY_PERIOD,
                arguments = listOf(navArgument("year") { type = NavType.IntType }),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val reportChartViewModel: ReportChartViewModel = viewModel(
                    factory = ReportChartViewModel.factory(dependencies),
                )
                PayPeriodReportScreen(
                    viewModel = reportChartViewModel,
                    year = year,
                    onBack = { navController.popBackStack() },
                    today = calendarViewModel.state.value.today ?: LocalDate.now(),
                )
            }
            composable(
                route = AppRoutes.MONTH_REPORT,
                arguments = listOf(
                    navArgument("year") { type = NavType.IntType },
                    navArgument("month") { type = NavType.IntType },
                ),
            ) { entry ->
                val year = entry.arguments?.getInt("year") ?: 0
                val month = entry.arguments?.getInt("month") ?: 1
                LaunchedEffect(year, month) {
                    val today = calendarViewModel.state.value.today ?: LocalDate.now()
                    monthReportViewModel.begin(year, month, today)
                }
                MonthReportScreen(
                    viewModel = monthReportViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.DATA_CHECK) {
                DataScreen(
                    viewModel = dataViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.REPAIR) {
                RepairScreen(
                    viewModel = repairViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.DOWNLOAD_HOLIDAYS) {
                DownloadHolidaysScreen(
                    viewModel = holidayDownloadViewModel,
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.SHARE_LEAVE_YEAR) { entry ->
                LaunchedEffect(entry.id) {
                    shareLeaveYearViewModel.load(entry.id)
                }
                ShareLeaveYearScreen(
                    viewModel = shareLeaveYearViewModel,
                    onBack = {
                        shareLeaveYearViewModel.cancel()
                        navController.popBackStack()
                    },
                    onLaunch = { attachment ->
                        // Only the live, resumed route may launch (SLY-D2-01);
                        // a stale callback discards its artifact instead.
                        if (navController.currentBackStackEntry?.id != entry.id) {
                            shareLeaveYearViewModel.onLaunchFailed(attachment)
                            return@ShareLeaveYearScreen
                        }
                        val launched = runCatching {
                            activity.startActivity(
                                ReportExporter.chooser(activity, attachment.intent, R.string.share_year_chooser),
                            )
                        }.isSuccess
                        if (launched) {
                            shareLeaveYearViewModel.cancel()
                            navController.popBackStack()
                        } else {
                            shareLeaveYearViewModel.onLaunchFailed(attachment)
                        }
                    },
                )
            }
            composable(AppRoutes.HELP) {
                HelpScreen(
                    onBack = { navController.popBackStack() },
                    onOpenManual = { openUserManual(activity) },
                )
            }
            composable(AppRoutes.LICENSE) {
                LicenseScreen(
                    onBack = { navController.popBackStack() },
                )
            }
            composable(AppRoutes.RESTORE_REVIEW) { entry ->
                RestoreReviewScreen(
                    viewModel = restoreViewModel,
                    onBack = {
                        restoreViewModel.cancel()
                        navController.popBackStack()
                    },
                    onReselect = openRestorePicker,
                    onRecoverStore = {
                        restoreViewModel.cancel()
                        calendarViewModel.refreshAfterSetup()
                        navController.popBackStack(AppRoutes.CALENDAR, inclusive = false)
                    },
                    onApplied = completed@{ completion ->
                        if (navController.currentBackStackEntry?.id != entry.id) return@completed
                        // Take the live completion exactly once; a canceled or
                        // superseded request produces nothing.
                        val consumed = restoreViewModel.consumeCompletion(completion.requestId) ?: return@completed
                        restoreViewModel.cancel()
                        calendarViewModel.refreshAfterRestore(consumed.snapshot)
                        if (consumed.defaultsAdded) {
                            appHostViewModel.showRestoreDefaultsAcknowledgment()
                        }
                        navController.navigate(AppRoutes.CALENDAR) {
                            popUpTo(AppRoutes.CALENDAR) { inclusive = false }
                            launchSingleTop = true
                        }
                        // Ordinary success feedback is skipped on the
                        // defaults path; the acknowledgment screen is it.
                        if (!consumed.defaultsAdded) {
                            val count = consumed.changedFiles
                            rootScope.launch {
                                val message = if (count == 0) activity.getString(R.string.restore_no_changes)
                                else activity.resources.getQuantityString(R.plurals.restore_saved, count, count)
                                restoreSnackbar.showSnackbar(message)
                            }
                        }
                    },
                )
            }
            composable(AppRoutes.YEAR_OVER_YEAR) {
                // Issue #126 Part A: the screen's default comparison day
                // follows the live Calendar today (state.today); the screen
                // owns its entry load and re-derives it when today advances
                // while the user has not picked a custom day.
                YearOverYearScreen(
                    viewModel = yearOverYearViewModel,
                    onBack = { navController.popBackStack() },
                    today = calendarState.today,
                )
            }
            composable(AppRoutes.SETTINGS) {
                MaintenanceSettingsScreen(
                    onBack = { navController.popBackStack() },
                    onForceBalance = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.maintenance("force", year))
                    },
                    onAccrualChange = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.maintenance("accrual", year))
                    },
                    onStartingBalance = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.maintenance("starting", year))
                    },
                    onCarryoverReview = {
                        val year = calendarViewModel.state.value.carryoverWarning?.year
                            ?: calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.maintenance("reconcile", year))
                    },
                    onExpirations = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.expirations(year))
                    },
                    onParental = {
                        val year = calendarViewModel.state.value.displayMonth?.year
                            ?: calendarViewModel.state.value.today?.year ?: LocalDate.now().year
                        navController.navigate(AppRoutes.parental(year))
                    },
                    onPreferences = {
                        navController.navigate(AppRoutes.PREFERENCES)
                    },
                    onSummaryCategories = {
                        navController.navigate(AppRoutes.SUMMARY_CATEGORIES)
                    },
                    onDataCheck = { navController.navigate(AppRoutes.DATA_CHECK) },
                    onRepair = { navController.navigate(AppRoutes.REPAIR) },
                    onDownloadHolidays = { navController.navigate(AppRoutes.DOWNLOAD_HOLIDAYS) },
                    onHelp = { navController.navigate(AppRoutes.HELP) },
                    onLicense = { navController.navigate(AppRoutes.LICENSE) },
                    onRestoreBackup = openRestorePicker,
                    onShareLeaveYear = { navController.navigate(AppRoutes.SHARE_LEAVE_YEAR) },
                )
            }
        }
    }
}

/**
 * Opens the issue #103 splash website link in the default browser.
 * Returns true when an activity accepted the intent; the splash then
 * dismisses so the return from the browser skips it.
 */
private fun openWebsite(activity: ComponentActivity): Boolean {
    val intent = android.content.Intent(
        android.content.Intent.ACTION_VIEW,
        android.net.Uri.parse(SPLASH_WEBSITE_URL),
    )
    return runCatching { activity.startActivity(intent) }.isSuccess
}

private fun readRestoreArchive(context: Context, uri: Uri): RestoreArchive {
    val resolver = context.contentResolver
    val name = runCatching {
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        }
    }.getOrNull()
    try {
        val input = resolver.openInputStream(uri) ?: throw IOException("No backup stream.")
        return input.use { RestoreArchive.read(it, name) }
    } catch (_: SecurityException) {
        throw CoreError.Read("BACKUP_ACCESS_DENIED", "archive", "Access to the backup expired. Select it again.")
    } catch (_: IOException) {
        throw CoreError.Read("BACKUP_UNREADABLE", "archive", "The backup could not be read. Select it again.")
    }
}

/**
 * Opens the online user manual (GitHub wiki) in the default browser.
 * Returns false when no activity can handle the intent so the Help screen
 * can show the manual URL (issue #3).
 */
private fun openUserManual(activity: ComponentActivity): Boolean {
    val intent = android.content.Intent(
        android.content.Intent.ACTION_VIEW,
        android.net.Uri.parse(ANDROID_USER_MANUAL_URL),
    )
    return runCatching { activity.startActivity(intent) }.isSuccess
}

private fun NavHostController.navigateToTab(route: String) {
    // Issue #81: a bottom-tab tap always takes the user back to that
    // section's main page. When the main page is already on top the tap
    // is a true no-op (the screen's list and scroll state stay put).
    // Otherwise popUpTo(CALENDAR) clears every sub-screen and the other
    // tab's stack above the Calendar root, and launchSingleTop reuses the
    // Calendar entry when it ends up on top. There is deliberately no
    // restoreState: restoring a previously saved tab stack bounces the
    // tap right back onto the sub-screen it just left, which read as the
    // button "doing nothing" (issue #81).
    if (currentDestination?.route == route) return
    navigate(route) {
        popUpTo(AppRoutes.CALENDAR) { saveState = true }
        launchSingleTop = true
    }
}

@Composable
private fun UseOrLoseBottomBar(
    currentRoute: String?,
    onSelect: (String) -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 2.dp,
        // The tag lets tests measure the bar's top edge and assert that
        // scrolled content clears it (issue #80 capture assertion).
        modifier = Modifier.testTag("bottom_bar"),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .height(56.dp),
        ) {
            // The day, editor, setup and picker routes belong to the
            // Calendar tab: the tab stays selected while they are open.
            // Issue #80 follow-up: Settings opens from the Calendar
            // hamburger, so the Settings screen and its sub-screens
            // (including Preferences) keep the Calendar tab highlighted
            // as their parent — the bar never shows no selection.
            val onCalendar = currentRoute == AppRoutes.CALENDAR ||
                (currentRoute != null && (
                    currentRoute.startsWith(AppRoutes.DAY) ||
                        currentRoute.startsWith("day_edit") ||
                        currentRoute.startsWith("day_add") ||
                        currentRoute.startsWith("setup") ||
                        currentRoute.startsWith("history") ||
                        currentRoute.startsWith("maintenance") ||
                        currentRoute == AppRoutes.WELCOME ||
                        currentRoute == AppRoutes.BALANCES ||
                        currentRoute == AppRoutes.BALANCE_DATE_PICKER ||
                        currentRoute == AppRoutes.MONTH_PICKER ||
                        currentRoute == AppRoutes.ABBREVIATIONS_KEY ||
                        currentRoute.startsWith(AppRoutes.SETTINGS) ||
                        currentRoute == AppRoutes.PREFERENCES
                    ))
            BottomTab(
                label = stringResource(R.string.tab_calendar),
                selected = onCalendar,
                tag = "tab_calendar",
                onClick = { onSelect(AppRoutes.CALENDAR) },
                modifier = Modifier.weight(1f),
            )
            BottomTab(
                label = stringResource(R.string.tab_reports),
                selected = currentRoute == AppRoutes.REPORTS,
                tag = "tab_reports",
                onClick = { onSelect(AppRoutes.REPORTS) },
                modifier = Modifier.weight(1f),
            )
            // Issue #80: the Settings tab is gone. Settings lives in the
            // Calendar hamburger; the Calendar tab stays highlighted on
            // the Settings screen and its sub-screens (see onCalendar
            // above), so the bar always shows the owning tab.
        }
    }
}

@Composable
private fun BottomTab(
    label: String,
    selected: Boolean,
    tag: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier
            .fillMaxHeight()
            .padding(horizontal = 12.dp, vertical = 8.dp)
            .background(
                color = if (selected) {
                    // Issue #80 follow-up: the selected pill uses the
                    // primary color in both themes. The earlier
                    // primaryContainer fill was a pale blue (#EAF1FB)
                    // in the light theme — nearly invisible against the
                    // white bar, so the light capture read as text-only
                    // tint. Solid primary + onPrimary makes the filled
                    // pill consistent in light and dark.
                    MaterialTheme.colorScheme.primary
                } else {
                    androidx.compose.ui.graphics.Color.Transparent
                },
                shape = RoundedCornerShape(20.dp),
            )
            .clickable(onClick = onClick)
            .testTag(tag)
            // The selected state is exposed so TalkBack announces it and
            // tests can assert the parent-highlight selection.
            .semantics { this.selected = selected },
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            textAlign = TextAlign.Center,
            color = if (selected) {
                MaterialTheme.colorScheme.onPrimary
            } else {
                MaterialTheme.colorScheme.onSurfaceVariant
            },
        )
    }
}

@Composable
private fun PlaceholderDestination(title: String) {
    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "$title \u00b7 " +
                stringResource(R.string.placeholder_coming_soon),
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
