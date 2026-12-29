<#
.SYNOPSIS
I228 native Windows recovery harness for the Use or Lose installer (fixture only).

.DESCRIPTION
Runs the planner-approved I228 acceptance cases against a disposable
9.140.0 fixture setup compiled with -DI140_TEST_PAUSE from the current
generator, using only the existing compile-time-gated hooks:
interrupted-setup recovery at each fault point (stage-write,
subset-published, before-ownership, before-slot-move), the silent refusal
path for an unregistered foreign file, restricted stage cleanup, and the
silent uninstall preservation checks. Installer behavior and the published
binary are unchanged; nothing is uploaded or published. ACL-dependent
acceptance stays parked under issue #156 and is deliberately not exercised
here.

This harness is destructive and refuses to run anywhere except a confirmed
disposable GitHub-hosted Windows runner: it writes to the real
$env:ProgramFiles\UseOrLose destination, the 64-bit HKLM Uninstall record,
and the Common Programs and LOCALAPPDATA product paths, and it asserts
exact exit codes and inventories rather than wizard timing.

The fixture setups pause on named Local\ event pairs
(Local\UseOrLose-I140-<point>-arm / -reached). The harness creates both
events in its own session before each /S launch, injects the fault while
setup is paused, and either signals arm (mutation cases) or hard-kills
without signaling arm (kill cases, inside the 3000 ms pause), then re-runs
the same EXE with no arm event (which must not pause past the fixed
3000 ms and must complete the installation).

.PARAMETER ScratchMachine
Required confirmation that the machine is disposable.

.PARAMETER ScratchRoot
Absolute path to a new scratch root: a direct child of $env:RUNNER_TEMP
that does not exist yet, with no reparse-point components in its ancestry.

.PARAMETER MakeNsis
Absolute path to the released makensis.exe compiler.

.EXAMPLE
pwsh -NoProfile -NonInteractive -File tests/installer_windows/I228-recovery.ps1 `
  -ScratchMachine `
  -ScratchRoot (Join-Path $env:RUNNER_TEMP "i228-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT") `
  -MakeNsis "$env:ProgramFiles(x86)\NSIS\makensis.exe"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][switch]$ScratchMachine,
    [Parameter(Mandatory = $true)][string]$ScratchRoot,
    [Parameter(Mandatory = $true)][string]$MakeNsis
)

$ErrorActionPreference = "Stop"

# Canonical constants from the planner brief (I228).
$script:SetupVersion = "9.140.0"
$script:OwnershipMarker = "UseOrLose-exact-payload-v4"
$script:SetupExeName = "UseOrLose-Setup-9.140.0-Windows-x64.exe"
$script:ProductRegSubKey = "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
$script:ForeignDigest = "656771905e1ef731f65cd0a0d9fb061238380a1a012e6abdf846ecc7d2ea36fd"
$script:UnrelatedDigest = "75743635296f79045e65cbf563f1584c135e0024db57305f290ba1bace118f2e"
$script:MustSurviveDigest = "ec85499e87a7a5ef6fb65d96638c516d655ca90b3cdb779616fc0259e86389bb"
$script:LateCollisionDigest = "2302efe6853851117a3b282fab5cf57bc51ca38994b1068c9aedf9daccb3b77f"
$script:BaseFixtureGeneratorDigest = "6a93e9ccb43196885a647eef49abfc1bb80c5402debe07750deebdce612ed554"

# Mutable state.
$script:RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$script:ScratchDir = [System.IO.Path]::GetFullPath($ScratchRoot)
$script:InstallDir = Join-Path $env:ProgramFiles "UseOrLose"
$script:BundleDir = Join-Path $script:ScratchDir "bundle"
$script:PayloadInclude = Join-Path $script:ScratchDir "payload.nsh"
$script:SetupExe = $null
$script:FirstRow = $null
$script:OwnedProcess = $null
$script:CurrentPair = $null
$script:CreatedStages = New-Object System.Collections.Generic.List[string]
$script:PreflightPassed = $false
$script:TeardownClean = $true
$script:CleanupUncertain = $false

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw "ASSERTION FAILED: $Message" }
}

function Get-InstallDir {
    return $script:InstallDir
}

function Get-UserDataDir {
    return (Join-Path $env:LOCALAPPDATA "use-or-lose")
}

function Get-CommonProgramsProductDir {
    return (Join-Path ([Environment]::GetFolderPath("CommonPrograms")) "Use or Lose")
}

function Get-DesktopShortcut {
    return (Join-Path ([Environment]::GetFolderPath("CommonDesktopDirectory")) "Use or Lose Calendar.lnk")
}

function Test-Elevated {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object System.Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-IsReparsePoint {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $item = Get-Item -LiteralPath $Path -Force
    return (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
}

function Get-StageEntries {
    # Every Program Files child whose name matches UseOrLose-stage*,
    # directories and regular files alike, so the preflight fails closed on
    # ANY existing stage-prefixed entry. The enumeration is unfiltered and
    # its errors are fatal on every platform: an inventory we cannot read
    # means we cannot prove the machine is clean (a filtered enumeration
    # would silently swallow access errors on some PowerShell platforms).
    return @(Get-ChildItem -LiteralPath $env:ProgramFiles -Force -ErrorAction Stop |
        Where-Object { $_.Name -like "UseOrLose-stage*" } |
        ForEach-Object { $_.FullName })
}

function Get-StageDirs {
    # Directory stage entries only, for set-difference tracking. The same
    # fail-closed enumeration rules apply: never guess at which stages exist.
    return @(Get-ChildItem -LiteralPath $env:ProgramFiles -Directory -Force -ErrorAction Stop |
        Where-Object { $_.Name -like "UseOrLose-stage*" } |
        ForEach-Object { $_.FullName })
}

function Get-NewStageDirs {
    param([string[]]$Before)
    $after = Get-StageDirs
    return @($after | Where-Object { $Before -notcontains $_ })
}

function Get-ProductRegistration {
    # 64-bit HKLM view, strict key presence. Returns a hashtable of the
    # product values, or $null when the key itself is absent.
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
        [Microsoft.Win32.RegistryHive]::LocalMachine,
        [Microsoft.Win32.RegistryView]::Registry64)
    $key = $null
    try {
        $key = $base.OpenSubKey($script:ProductRegSubKey)
        if ($null -eq $key) { return $null }
        $values = @{}
        foreach ($name in @("Ownership", "InstallLocation", "DisplayVersion", "UninstallerSha256", "DisplayName")) {
            $values[$name] = $key.GetValue($name, $null)
        }
        return $values
    } finally {
        if ($null -ne $key) { $key.Dispose() }
        $base.Dispose()
    }
}

function Remove-ProductRegistration {
    # Best-effort exact teardown of the product record this run created.
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
        [Microsoft.Win32.RegistryHive]::LocalMachine,
        [Microsoft.Win32.RegistryView]::Registry64)
    $key = $null
    try {
        $key = $base.OpenSubKey($script:ProductRegSubKey)
        if ($null -ne $key) {
            $key.Close()
            $key = $null
            $base.DeleteSubKeyTree($script:ProductRegSubKey, $false)
        }
    } catch {
        # Absent key or in-use key: nothing further to do.
        Write-Verbose ("Product registry key not removable during teardown: {0}" -f $_.Exception.Message)
    } finally {
        if ($null -ne $key) { $key.Close() }
        $base.Dispose()
    }
}

function Write-ExactBytes {
    # A plain file with exact ASCII bytes; creates the parent directory when
    # needed. Used for every harness-seeded file so the bytes are fixed.
    param([string]$Path, [string]$Content)
    $dir = [System.IO.Path]::GetDirectoryName($Path)
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    [System.IO.File]::WriteAllBytes($Path, [System.Text.Encoding]::ASCII.GetBytes($Content))
}

function Get-Inventory {
    # All regular files under the root, relative to it, including hidden and
    # empty files: relative path -> @{ Length; Hash }.
    param([string]$Root)
    $result = @{}
    if (-not (Test-Path -LiteralPath $Root)) { return $result }
    Get-ChildItem -LiteralPath $Root -Force -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($Root.Length + 1).Replace("\", "/")
        $result[$relative] = @{
            Length = $_.Length
            Hash   = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    }
    return $result
}

function Get-FileId {
    # NTFS file ID via fsutil (requires the elevated process this harness
    # already enforces). Returns the normalized lowercase 0x... ID.
    param([string]$Path)
    $output = & fsutil.exe file queryfileid $Path 2>&1
    $text = ($output | Out-String)
    if ($text -match "0x([0-9a-fA-F]+)") {
        return ("0x" + $Matches[1].ToLowerInvariant())
    }
    throw "fsutil did not return a file ID for: $Path"
}

function New-EventPair {
    param([string]$Point)
    $arm = New-Object System.Threading.EventWaitHandle(
        $false,
        [System.Threading.EventResetMode]::ManualReset,
        "Local\UseOrLose-I140-$Point-arm")
    $reached = New-Object System.Threading.EventWaitHandle(
        $false,
        [System.Threading.EventResetMode]::ManualReset,
        "Local\UseOrLose-I140-$Point-reached")
    return @{ Arm = $arm; Reached = $reached; Point = $Point }
}

function Close-EventPair {
    param($Pair)
    if ($null -eq $Pair) { return }
    if ($Pair.Arm) { $Pair.Arm.Close() }
    if ($Pair.Reached) { $Pair.Reached.Close() }
}

function Stop-OwnedProcess {
    param([System.Diagnostics.Process]$Process)
    if ($null -eq $Process) { return }
    if (-not $Process.HasExited) {
        Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
    }
    if (-not $Process.WaitForExit(5000)) {
        & taskkill.exe /PID $Process.Id /T /F 2>&1 | Out-Null
        if (-not $Process.WaitForExit(5000)) {
            throw "Owned process $($Process.Id) could not be terminated."
        }
    }
}

function Wait-ProcessExit {
    # Bounded wait per invocation: terminate an owned timed-out process and
    # fail, never hang.
    param([System.Diagnostics.Process]$Process, [int]$TimeoutMs, [string]$What)
    if (-not $Process.WaitForExit($TimeoutMs)) {
        Stop-OwnedProcess $Process
        throw "TIMEOUT: $What did not exit within $TimeoutMs ms (terminated)."
    }
    return $Process.ExitCode
}

function Start-Setup {
    $proc = Start-Process -FilePath $script:SetupExe -ArgumentList "/S" -PassThru
    $script:OwnedProcess = $proc
    return $proc
}

function Register-StageLeftovers {
    # Failure-safe stage recording. An inventory failure here is itself a
    # cleanup failure: record the uncertainty visibly (it fails the run at
    # exit) instead of ignoring it.
    param([string[]]$Before, [string]$Context)
    try {
        $script:CreatedStages.AddRange([string[]](Get-NewStageDirs $Before))
    } catch {
        $script:CleanupUncertain = $true
        Write-Error ("TEARDOWN CLEANUP FAILURE: leftover-stage inventory failed after {0}: {1}" -f $Context, $_.Exception.Message) `
            -ErrorAction Continue
        Write-Host ("  (leftover-stage inventory failed after {0}; the run will fail visibly at exit): {1}" -f $Context, $_.Exception.Message)
    }
}

function Run-Setup {
    # Every unarmed setup launch gets its own stage snapshot, and leftover
    # stages are recorded in a failure-safe path: even when the wait throws
    # (timeout or a failed assertion later), the exact stages this launch
    # created are registered for teardown, and an unreadable stage
    # inventory is itself a visible cleanup failure.
    param([string]$What = "setup")
    $stagesBefore = Get-StageDirs
    $proc = Start-Setup
    try {
        return (Wait-ProcessExit -Process $proc -TimeoutMs 60000 -What $What)
    } finally {
        $script:OwnedProcess = $null
        Register-StageLeftovers $stagesBefore $What
    }
}

function Get-RefusalLogState {
    # Full state of the shared refusal log: resolved path, existence, size,
    # mtime, digest, and the complete current content. Never throws: an
    # unreadable log is reported through the Error field so the diagnostic
    # still records the exit code.
    $logPath = Join-Path $env:TEMP "UseOrLose-setup-refusal.txt"
    try {
        if (-not (Test-Path -LiteralPath $logPath)) {
            return @{ Path = $logPath; Error = ""; Exists = $false; Size = 0; Mtime = ""; Content = ""; Digest = "" }
        }
        $item = Get-Item -LiteralPath $logPath -Force
        $content = [System.IO.File]::ReadAllText($logPath)
        return @{
            Path    = $logPath
            Error   = ""
            Exists  = $true
            Size    = $item.Length
            Mtime   = $item.LastWriteTimeUtc.ToString("o")
            Content = $content
            Digest  = (Get-FileHash -LiteralPath $logPath -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    } catch {
        return @{ Path = $logPath; Error = $_.Exception.Message; Exists = $false; Size = 0; Mtime = ""; Content = ""; Digest = "" }
    }
}

function Get-ScratchFileState {
    # FullName -> LastWriteTimeUtc for every file under the scratch root.
    # Used to detect ANY file the setup writes during an attempt (a second
    # log, a stray diagnostic) regardless of its path. Never throws: an
    # unreadable scratch tree is reported through the marker key.
    $result = @{}
    try {
        if (Test-Path -LiteralPath $script:ScratchDir) {
            Get-ChildItem -LiteralPath $script:ScratchDir -Force -Recurse -File -ErrorAction Stop | ForEach-Object {
                $result[$_.FullName] = $_.LastWriteTimeUtc
            }
        }
    } catch {
        $result["__SCAN_ERROR__"] = $_.Exception.Message
    }
    return $result
}

function Get-RefusalStateSummary {
    # One flattened line describing the full refusal-log state around an
    # attempt and every scratch file the attempt created or touched.
    param($Before, $After, $ScratchBefore, $ScratchAfter)
    $touched = @()
    foreach ($path in $ScratchAfter.Keys) {
        if (-not $ScratchBefore.ContainsKey($path)) {
            $touched += ("new:" + $path)
        } elseif ($ScratchBefore[$path] -ne $ScratchAfter[$path]) {
            $touched += ("modified:" + $path)
        }
    }
    $fullAfter = ($After.Content -replace "`r?`n", " | ")
    return ("logPath={0}; logErrorBefore='{1}'; logErrorAfter='{2}'; logExists={3}->{4}; logSize={5}->{6}; logMtime={7}->{8}; logDigestAfter={9}; logFullContentAfter='{10}'; tempEnv='{11}'; tmpEnv='{12}'; scratchFilesTouched='{13}'" -f `
            $After.Path, $Before.Error, $After.Error, $Before.Exists, $After.Exists, $Before.Size, $After.Size, `
            $Before.Mtime, $After.Mtime, $After.Digest, $fullAfter, $env:TEMP, $env:TMP, ($touched -join ", "))
}

function Invoke-UnarmedSetupAttempt {
    # Run one unarmed setup attempt and capture its exit code, this attempt's
    # appended refusal-log lines, and the full log state (path, existence,
    # size, mtime, digest, complete content, and every scratch file the
    # attempt touched) before any teardown. The optional FailureCapture
    # block receives one hashtable argument (ExitCode, FlatLog,
    # LeftoverStages) and returns extra diagnostic text when the attempt
    # exits nonzero; a throwing capture never replaces the exit and log
    # record.
    param([string]$Context, [scriptblock]$FailureCapture = $null)
    $logStateBefore = Get-RefusalLogState
    $logBefore = $logStateBefore.Content
    $scratchBefore = Get-ScratchFileState
    $stagesBefore = Get-StageDirs
    $exit = Run-Setup $Context
    $logStateAfter = Get-RefusalLogState
    $scratchAfter = Get-ScratchFileState
    $logNow = $logStateAfter.Content
    if ($logNow.Length -ge $logBefore.Length) {
        $delta = $logNow.Substring($logBefore.Length)
    } else {
        $delta = ""
    }
    $flat = $delta -replace "`r?`n", " | "
    $stateSummary = Get-RefusalStateSummary -Before $logStateBefore -After $logStateAfter -ScratchBefore $scratchBefore -ScratchAfter $scratchAfter
    $extra = ""
    if ($exit -ne 0 -and $null -ne $FailureCapture) {
        try {
            $leftovers = @(Get-NewStageDirs $stagesBefore)
        } catch {
            $leftovers = @()
            $extra = "leftoverStageInventoryFailed: $($_.Exception.Message); "
        }
        try {
            $extra += (& $FailureCapture @{ ExitCode = $exit; FlatLog = $flat; LeftoverStages = $leftovers })
        } catch {
            $extra += "failureCaptureFailed: $($_.Exception.Message)"
        }
    }
    if ($exit -ne 0) {
        Write-Host ("  {0} DIAGNOSTIC (captured before teardown): exit={1}; refusalLog='{2}'; {3}; {4}" -f $Context, $exit, $flat, $stateSummary, $extra)
    }
    Assert-True ($exit -eq 0) ("{0}: setup attempt failed; exit={1}; refusalLog='{2}'; {3}; {4}" -f $Context, $exit, $flat, $stateSummary, $extra)
    return @{ ExitCode = $exit; LogLines = $delta; Flat = $flat; Extra = $extra; StateSummary = $stateSummary }
}

function Get-RefusalLogText {
    $logPath = Join-Path $env:TEMP "UseOrLose-setup-refusal.txt"
    if (-not (Test-Path -LiteralPath $logPath)) { return "" }
    return [System.IO.File]::ReadAllText($logPath)
}

function Assert-ExactInstallInventory {
    # Exact payload vs the fixture bundle; Uninstall.exe is the only
    # permitted extra.
    param([string]$Context)
    $expected = Get-Inventory $script:BundleDir
    $actual = Get-Inventory $script:InstallDir
    $missing = @($expected.Keys | Where-Object { -not $actual.ContainsKey($_) })
    Assert-True ($missing.Count -eq 0) "$($Context): payload rows missing from the install: $missing"
    $extras = @($actual.Keys | Where-Object { $_ -ne "Uninstall.exe" -and -not $expected.ContainsKey($_) })
    Assert-True ($extras.Count -eq 0) "$($Context): unexpected entries in the install: $extras"
    $uninstaller = Join-Path $script:InstallDir "Uninstall.exe"
    Assert-True (Test-Path -LiteralPath $uninstaller) "$($Context): Uninstall.exe missing after install"
    foreach ($key in $expected.Keys) {
        $expectedEntry = $expected[$key]
        $actualEntry = $actual[$key]
        Assert-True ($actualEntry.Length -eq $expectedEntry.Length) "$($Context): length mismatch for $key"
        Assert-True ($actualEntry.Hash -eq $expectedEntry.Hash) "$($Context): digest mismatch for $key"
    }
}

function Assert-V4Registration {
    # Successful-install registration, including the recorded uninstaller
    # digest checked against the installed bytes.
    param([string]$Context)
    $reg = Get-ProductRegistration
    Assert-True ($null -ne $reg) "$($Context): registry record missing after successful install"
    Assert-True ($reg.Ownership -eq $script:OwnershipMarker) "$($Context): Ownership mismatch: '$($reg.Ownership)'"
    Assert-True ($reg.InstallLocation -eq $script:InstallDir) "$($Context): InstallLocation mismatch: '$($reg.InstallLocation)'"
    Assert-True ($reg.DisplayVersion -eq $script:SetupVersion) "$($Context): DisplayVersion mismatch: '$($reg.DisplayVersion)'"
    $uninstaller = Join-Path $script:InstallDir "Uninstall.exe"
    Assert-True (Test-Path -LiteralPath $uninstaller) "$($Context): Uninstall.exe missing"
    $actualDigest = (Get-FileHash -LiteralPath $uninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
    Assert-True ($actualDigest -eq $reg.UninstallerSha256) "$($Context): UninstallerSha256 does not match the installed uninstaller"
}

function Get-FirstPublishRow {
    # The generated first PublishRow is the before-slot-move target; never
    # an assumed executable name.
    $payload = [System.IO.File]::ReadAllText($script:PayloadInclude)
    $match = [regex]::Match(
        $payload,
        '!insertmacro PublishRow "\$\{SCRATCH_ROOT\}\\([^"]+)" "\$INSTDIR\\([^"]+)" (\d+) "([0-9a-f]{64})" (\d+)')
    if (-not $match.Success) {
        throw "Could not parse the first PublishRow from $($script:PayloadInclude)."
    }
    return @{
        DestRelative = $match.Groups[2].Value
        Size         = [int64]$match.Groups[3].Value
        Digest       = $match.Groups[4].Value
    }
}

function Test-ProductPathAbsent {
    # Fail closed: an uninspectable product path is a refusal, never a pass.
    param([string]$Path, [string]$What)
    $present = $false
    try {
        $present = Test-Path -LiteralPath $Path
    } catch {
        throw "Refusing with no cleanup: cannot inspect $What ($Path): $($_.Exception.Message)"
    }
    if ($present) {
        throw "Refusing with no cleanup: $What already exists: $Path"
    }
}

function Assert-Preflight {
    # Refuse before any write unless this is a 64-bit elevated GitHub-hosted
    # disposable runner, the scratch root is fresh, and every product path
    # is absent. A failed preflight performs no cleanup.
    param([bool]$DisposableConfirmed, [string]$RequestedScratchRoot, [string]$RequestedMakeNsis)
    if (-not $DisposableConfirmed) {
        throw "Refusing to run on a machine that was not confirmed disposable (-ScratchMachine)."
    }
    if ($env:GITHUB_ACTIONS -ne "true") {
        throw "Refusing to run outside a GitHub-hosted disposable runner (GITHUB_ACTIONS is not 'true')."
    }
    # GitHub sets GITHUB_ACTIONS and RUNNER_TEMP on self-hosted runners too,
    # so the hosted-runner marker itself must match before any product path
    # is considered. Fail closed otherwise.
    if ($env:RUNNER_ENVIRONMENT -ne "github-hosted") {
        throw "Refusing: not a GitHub-hosted runner (RUNNER_ENVIRONMENT is '$($env:RUNNER_ENVIRONMENT)', expected 'github-hosted')."
    }
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw "Refusing: this harness requires a 64-bit Windows host."
    }
    if (-not [Environment]::Is64BitProcess) {
        throw "Refusing: this harness must run as a 64-bit process."
    }
    if (-not (Test-Elevated)) {
        throw "Refusing: this harness requires an elevated process."
    }

    $runnerTemp = $env:RUNNER_TEMP
    if ([string]::IsNullOrWhiteSpace($runnerTemp)) {
        throw "Refusing: RUNNER_TEMP is not set (not a hosted disposable runner)."
    }
    if (-not (Test-Path -LiteralPath $runnerTemp -PathType Container)) {
        throw "Refusing: RUNNER_TEMP does not exist: $runnerTemp"
    }
    if (-not [System.IO.Path]::IsPathRooted($RequestedScratchRoot)) {
        throw "Refusing: -ScratchRoot must be an absolute path: $RequestedScratchRoot"
    }
    $scratchFull = [System.IO.Path]::GetFullPath($RequestedScratchRoot)
    $parentFull = [System.IO.Path]::GetDirectoryName($scratchFull)
    $runnerFull = [System.IO.Path]::GetFullPath($runnerTemp)
    if (-not [string]::Equals($parentFull, $runnerFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing: -ScratchRoot must be a direct child of RUNNER_TEMP: $scratchFull"
    }
    if (Test-Path -LiteralPath $scratchFull) {
        throw "Refusing: -ScratchRoot must be a fresh path that does not exist yet: $scratchFull"
    }
    # No reparse-point components from the volume root down to RUNNER_TEMP.
    $root = [System.IO.Path]::GetPathRoot($runnerFull)
    $rest = $runnerFull.Substring($root.Length)
    $components = @()
    if ($rest -ne "") {
        $components = @($rest -split '[\\/]' | Where-Object { $_ -ne "" })
    }
    $walk = $root
    if (Test-IsReparsePoint $walk) {
        throw "Refusing: RUNNER_TEMP ancestry contains a reparse point: $walk"
    }
    foreach ($component in $components) {
        $walk = Join-Path $walk $component
        if (Test-IsReparsePoint $walk) {
            throw "Refusing: RUNNER_TEMP ancestry contains a reparse point: $walk"
        }
    }

    $makeNsisFull = [System.IO.Path]::GetFullPath($RequestedMakeNsis)
    if (-not [System.IO.Path]::IsPathRooted($RequestedMakeNsis)) {
        throw "Refusing: -MakeNsis must be an absolute path: $RequestedMakeNsis"
    }
    if (-not (Test-Path -LiteralPath $makeNsisFull -PathType Leaf)) {
        throw "Refusing: -MakeNsis is not an existing file: $makeNsisFull"
    }
    $script:MakeNsisFull = $makeNsisFull

    Test-ProductPathAbsent $script:InstallDir "the product destination"
    if ($null -ne (Get-ProductRegistration)) {
        throw "Refusing with no cleanup: the 64-bit HKLM product record already exists."
    }
    Test-ProductPathAbsent (Get-CommonProgramsProductDir) "the Common Programs product folder"
    Test-ProductPathAbsent (Get-DesktopShortcut) "the product desktop shortcut"
    Test-ProductPathAbsent (Get-UserDataDir) "%LOCALAPPDATA%\use-or-lose"
    try {
        $stageEntries = Get-StageEntries
    } catch {
        throw "Refusing with no cleanup: cannot inventory Program Files for UseOrLose-stage* entries: $($_.Exception.Message)"
    }
    if ($stageEntries.Count -gt 0) {
        throw "Refusing with no cleanup: UseOrLose-stage* entries already exist under Program Files: $($stageEntries -join ', ')"
    }
}

function Reset-ProductState {
    # Exact reset of the product paths a completed case left behind, so the
    # next case starts from the unregistered empty state the brief designs.
    # Leftover private stages are deliberately kept for final teardown.
    param([string]$Context)
    if (Test-Path -LiteralPath $script:InstallDir) {
        Remove-Item -LiteralPath $script:InstallDir -Recurse -Force
    }
    Remove-ProductRegistration
    Assert-True ($null -eq (Get-ProductRegistration)) "$($Context): previous registration could not be cleared"
    $commonProduct = Get-CommonProgramsProductDir
    if (Test-Path -LiteralPath $commonProduct) {
        Remove-Item -LiteralPath $commonProduct -Recurse -Force
    }
    $desktopShortcut = Get-DesktopShortcut
    if (Test-Path -LiteralPath $desktopShortcut) {
        Remove-Item -LiteralPath $desktopShortcut -Force
    }
    Assert-True (-not (Test-Path -LiteralPath $script:InstallDir)) "$($Context): destination reset failed"
}

function Test-ScratchOwnedPath {
    # An image is owned only when it lives under the scratch root with a
    # real directory boundary: a canonical-path prefix match, never a
    # character prefix (a sibling like i228-scratch-other must not match).
    param([string]$ImagePath)
    if ([string]::IsNullOrEmpty($ImagePath)) { return $false }
    $canonicalImage = [System.IO.Path]::GetFullPath($ImagePath)
    $canonicalScratch = [System.IO.Path]::GetFullPath($script:ScratchDir).TrimEnd('\', '/')
    if ($canonicalImage.Length -le $canonicalScratch.Length) { return $false }
    $boundary = $canonicalScratch + [System.IO.Path]::DirectorySeparatorChar
    return $canonicalImage.StartsWith($boundary, [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-ScratchProcesses {
    # Process objects whose executable image lives under the scratch root
    # (the setup runs from scratch\out, the uninstaller's private copy runs
    # from the scratch TEMP). Inaccessible processes are not ours to touch
    # and are skipped; a locked scratch removal reports them visibly.
    $owned = @()
    foreach ($proc in (Get-Process -ErrorAction Stop)) {
        try {
            $image = $proc.MainModule.FileName
            if (Test-ScratchOwnedPath $image) {
                $owned += $proc
            }
        } catch {
            # MainModule access denied (protected/elevated foreign process);
            # not ours to touch.
            Write-Verbose ("scratch process image check skipped for PID {0}: {1}" -f $proc.Id, $_.Exception.Message)
        }
    }
    return $owned
}

function Stop-ScratchProcesses {
    # Stop every scratch-image process and WAIT for each to exit before
    # cleanup proceeds. Returns a hashtable with the stopped process IDs and
    # the list of failures (empty when all stopped and confirmed exited).
    $stopped = @()
    $failed = @()
    foreach ($proc in (Get-ScratchProcesses)) {
        try {
            Stop-Process -Id $proc.Id -Force -ErrorAction Stop
            if ($proc.WaitForExit(5000)) {
                $stopped += $proc.Id
            } else {
                $failed += "scratch process $($proc.Id) did not exit after Stop-Process"
            }
        } catch {
            $failed += "scratch process $($proc.Id) termination failed: $($_.Exception.Message)"
        }
    }
    return @{ Stopped = $stopped; Failed = $failed }
}

function Invoke-Teardown {
    # Bounded, exact-path cleanup. Process termination runs first and its
    # failure never skips file cleanup; every deletion failure is collected
    # and reported visibly at the end (ambiguous cleanup is never silent).
    # Only exact paths created during this run are ever touched.
    $cleanupIssues = New-Object System.Collections.Generic.List[string]

    # 1. Owned processes first; a termination failure is recorded, then
    #    cleanup continues.
    if ($null -ne $script:OwnedProcess) {
        try {
            Stop-OwnedProcess $script:OwnedProcess
        } catch {
            $cleanupIssues.Add("owned process termination failed: $($_.Exception.Message)")
        }
        $script:OwnedProcess = $null
    }
    if ($null -ne $script:CurrentPair) {
        try {
            Close-EventPair $script:CurrentPair
        } catch {
            $cleanupIssues.Add("event pair close failed: $($_.Exception.Message)")
        }
        $script:CurrentPair = $null
    }

    # 2. Any installer-owned process whose image lives under scratch
    #    (e.g. the uninstaller's private copy) is stopped and confirmed
    #    exited before file removal begins.
    try {
        $scratchStop = Stop-ScratchProcesses
        foreach ($message in $scratchStop.Failed) {
            $cleanupIssues.Add($message)
        }
    } catch {
        $cleanupIssues.Add("scratch process inventory failed: $($_.Exception.Message)")
    }

    # 3. Exact-path removals; every failure is recorded, none suppressed.
    foreach ($dir in $script:CreatedStages) {
        try {
            if (Test-Path -LiteralPath $dir) {
                Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction Stop
            }
        } catch {
            $cleanupIssues.Add("stage cleanup failed for $dir : $($_.Exception.Message)")
        }
    }
    foreach ($dir in @($script:InstallDir, (Get-UserDataDir), (Get-CommonProgramsProductDir))) {
        try {
            if (Test-Path -LiteralPath $dir) {
                Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction Stop
            }
        } catch {
            $cleanupIssues.Add("product path cleanup failed for $dir : $($_.Exception.Message)")
        }
    }
    $shortcut = Get-DesktopShortcut
    try {
        if (Test-Path -LiteralPath $shortcut) {
            Remove-Item -LiteralPath $shortcut -Force -ErrorAction Stop
        }
    } catch {
        $cleanupIssues.Add("desktop shortcut cleanup failed: $($_.Exception.Message)")
    }
    try {
        Remove-ProductRegistration
        if ($null -ne (Get-ProductRegistration)) {
            $cleanupIssues.Add("product registry record still present after teardown")
        }
    } catch {
        $cleanupIssues.Add("registry cleanup failed: $($_.Exception.Message)")
    }
    try {
        if (Test-Path -LiteralPath $script:ScratchDir) {
            Remove-Item -LiteralPath $script:ScratchDir -Recurse -Force -ErrorAction Stop
        }
    } catch {
        $cleanupIssues.Add("scratch root cleanup failed: $($_.Exception.Message)")
    }

    # 4. Fail visibly on ambiguous cleanup.
    $script:TeardownClean = ($cleanupIssues.Count -eq 0)
    foreach ($issue in $cleanupIssues) {
        Write-Error ("TEARDOWN CLEANUP FAILURE: " + $issue) -ErrorAction Continue
    }
}

$script:ExitCode = 0
try {
    Assert-Preflight -DisposableConfirmed $ScratchMachine.IsPresent `
        -RequestedScratchRoot $ScratchRoot -RequestedMakeNsis $MakeNsis
    $script:PreflightPassed = $true
    Set-Location $script:RepoRoot

    Write-Host "=== I228: environment receipt ==="
    Write-Host ("  OS: {0}" -f [Environment]::OSVersion.VersionString)
    Write-Host ("  runner: OS={0} ImageOS={1} ImageVersion={2} run={3} attempt={4}" -f `
            $env:RUNNER_OS, $env:ImageOS, $env:ImageVersion, $env:GITHUB_RUN_ID, $env:GITHUB_RUN_ATTEMPT)
    Write-Host ("  scratch: {0}" -f $script:ScratchDir)
    Write-Host ("  install dir: {0}" -f $script:InstallDir)

    # Build under scratch; direct this process (and every child, including
    # setup and its refusal log) TEMP/TMP to the scratch root.
    New-Item -ItemType Directory -Path $script:ScratchDir -Force | Out-Null
    $env:TEMP = $script:ScratchDir
    $env:TMP = $script:ScratchDir

    Write-Host "=== I228: fixture generation receipt ==="
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    Assert-True ($null -ne $pythonCommand) "python is not on PATH (the CI leg installs Python 3.13)."
    $fixtureScript = Join-Path $script:RepoRoot "tests\installer_windows\I140-fixture.py"
    $pythonOutput = & $pythonCommand.Source $fixtureScript --scratch $script:ScratchDir 2>&1
    $pythonExit = $LASTEXITCODE
    Assert-True ($pythonExit -eq 0) "fixture generator exited $($pythonExit): $pythonOutput"
    Assert-True ((($pythonOutput | Out-String) -match "I140 fixture OK")) "fixture generator did not report I140 fixture OK"
    Assert-True (Test-Path -LiteralPath $script:BundleDir) "fixture bundle is missing: $($script:BundleDir)"
    Assert-True (Test-Path -LiteralPath $script:PayloadInclude) "payload.nsh is missing: $($script:PayloadInclude)"
    $payloadAgain = Join-Path $script:ScratchDir "payload-again.nsh"
    Assert-True (Test-Path -LiteralPath $payloadAgain) "payload-again.nsh is missing: $payloadAgain"
    $payloadDigest = (Get-FileHash -LiteralPath $script:PayloadInclude -Algorithm SHA256).Hash.ToLowerInvariant()
    $againDigest = (Get-FileHash -LiteralPath $payloadAgain -Algorithm SHA256).Hash.ToLowerInvariant()
    Assert-True ($payloadDigest -eq $againDigest) "payload.nsh and payload-again.nsh are not byte-identical"
    $generatorDigest = (Get-FileHash -LiteralPath $fixtureScript -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host ("  fixture OK; payload.nsh sha256 {0}" -f $payloadDigest)
    Write-Host ("  generator sha256 {0} (brief base digest {1}, match: {2})" -f `
            $generatorDigest, $script:BaseFixtureGeneratorDigest, ($generatorDigest -eq $script:BaseFixtureGeneratorDigest))

    Write-Host "=== I228: test compile receipt ==="
    $compilerVersion = (& $script:MakeNsisFull /VERSION 2>&1 | Out-String).Trim()
    $outDir = Join-Path $script:ScratchDir "out"
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    $nsisArgs = @(
        "/WX",
        "/DI140_TEST_PAUSE",
        "/DVERSION=9.140.0",
        "/DNUMERIC_VERSION=9.140.0.0",
        "/DSOURCE_DIR=$($script:BundleDir)",
        "/DOUTPUT_DIR=$outDir",
        "/DPAYLOAD_INCLUDE=$($script:PayloadInclude)",
        "installer\windows\UseOrLose.nsi"
    )
    & $script:MakeNsisFull @nsisArgs
    Assert-True ($LASTEXITCODE -eq 0) "makensis compile failed with exit $LASTEXITCODE"
    $script:SetupExe = Join-Path $outDir $script:SetupExeName
    Assert-True (Test-Path -LiteralPath $script:SetupExe) "compiled setup executable is missing: $($script:SetupExe)"
    $setupDigest = (Get-FileHash -LiteralPath $script:SetupExe -Algorithm SHA256).Hash.ToLowerInvariant()
    $setupLength = (Get-Item -LiteralPath $script:SetupExe).Length
    Write-Host ("  compiler: {0}" -f $compilerVersion)
    Write-Host ("  compiled {0}: {1} bytes, sha256 {2} (not uploaded)" -f $script:SetupExeName, $setupLength, $setupDigest)

    $script:FirstRow = Get-FirstPublishRow
    Write-Host ("  first PublishRow target: {0} ({1} bytes, sha256 {2})" -f `
            $script:FirstRow.DestRelative, $script:FirstRow.Size, $script:FirstRow.Digest)

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: stage-write refusal and clean retry ==="
    $before = Get-StageDirs
    $pair = New-EventPair "stage-write"
    $script:CurrentPair = $pair
    try {
        $proc = Start-Setup
        try {
            Assert-True ($pair.Reached.WaitOne(60000)) "stage-write: reached event never fired"
            Assert-True (-not $proc.HasExited) "stage-write: setup exited before the fault was applied (missed fault)"
            $newStages = @(Get-NewStageDirs $before)
            Assert-True ($newStages.Count -eq 1) "stage-write: expected exactly one fresh stage, found $($newStages.Count)"
            $stage = $newStages[0]
            $member = Join-Path $stage "_internal\runtime.dat"
            Assert-True (Test-Path -LiteralPath $member) "stage-write: staged _internal\runtime.dat missing at the pause"
            $logBefore = Get-RefusalLogText
            Write-ExactBytes $member "truncated"
            $pair.Arm.Set()
            $exit = Wait-ProcessExit -Process $proc -TimeoutMs 60000 -What "setup at stage-write"
            $logDelta = (Get-RefusalLogText).Substring($logBefore.Length)
            Assert-True ($exit -eq 2) "stage-write: exit code $exit, expected 2"
            Assert-True ($logDelta -match "Could not verify the prepared Use or Lose application payload") `
                "stage-write: refusal reason missing from the log"
            Assert-True ((Get-Inventory $script:InstallDir).Count -eq 0) "stage-write: destination changed on a refused stage verification"
            Assert-True ($null -eq (Get-ProductRegistration)) "stage-write: ownership record appeared on a refused stage verification"
            Write-Host "  stage-write refusal: exit 2, no destination bytes, no ownership record"
        } finally {
            Stop-OwnedProcess $proc
            $script:OwnedProcess = $null
        }
    } finally {
        # Failure-safe stage recording: leftover stages are captured even
        # when an assertion above threw, so teardown can still remove them;
        # an unreadable inventory is itself a visible cleanup failure.
        Register-StageLeftovers $before "this fault case"
        Close-EventPair $pair
        $script:CurrentPair = $null
    }
    $null = Invoke-UnarmedSetupAttempt "stage-write retry"
    Assert-ExactInstallInventory "stage-write retry"
    Assert-V4Registration "stage-write retry"
    Write-Host "  stage-write retry: exact install and matching v4 record"

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: subset-published kill and recovery retry ==="
    Reset-ProductState "subset-published setup"
    $before = Get-StageDirs
    $pair = New-EventPair "subset-published"
    $script:CurrentPair = $pair
    try {
        $proc = Start-Setup
        try {
            Assert-True ($pair.Reached.WaitOne(60000)) "subset-published: reached event never fired"
            Assert-True (-not $proc.HasExited) "subset-published: setup exited on its own (missed fault, not recovery)"
            # Hard kill within the 3000 ms pause, without signaling arm.
            Stop-OwnedProcess $proc
            Assert-True $proc.HasExited "subset-published: owned setup did not exit after termination"
            # Exact pre-retry footprint: exactly the first payload row.
            $inventory = Get-Inventory $script:InstallDir
            $expectedKeys = @($script:FirstRow.DestRelative.Replace("\", "/"))
            Assert-True (((($inventory.Keys | Sort-Object) -join "`n") -eq (($expectedKeys | Sort-Object) -join "`n"))) `
                "subset-published: pre-retry footprint is '$($inventory.Keys | Sort-Object)', expected exactly '$expectedKeys'"
            $entry = $inventory[$expectedKeys[0]]
            Assert-True ($entry.Length -eq $script:FirstRow.Size) "subset-published: published row length $($entry.Length), expected $($script:FirstRow.Size)"
            Assert-True ($entry.Hash -eq $script:FirstRow.Digest) "subset-published: published row digest mismatch"
            Assert-True ($null -eq (Get-ProductRegistration)) "subset-published: registration appeared before the kill footprint"
            Write-Host "  subset-published kill: exactly the first payload row, no other file or ownership record"
        } finally {
            Stop-OwnedProcess $proc
            $script:OwnedProcess = $null
        }
    } finally {
        # Failure-safe stage recording: leftover stages are captured even
        # when an assertion above threw, so teardown can still remove them;
        # an unreadable inventory is itself a visible cleanup failure.
        Register-StageLeftovers $before "this fault case"
        Close-EventPair $pair
        $script:CurrentPair = $null
    }
    $firstFile = Join-Path $script:InstallDir $script:FirstRow.DestRelative
    $priorFileId = Get-FileId $firstFile
    $null = Invoke-UnarmedSetupAttempt "subset-published retry"
    Assert-ExactInstallInventory "subset-published retry"
    Assert-V4Registration "subset-published retry"
    $afterFileId = Get-FileId $firstFile
    Assert-True ($afterFileId -eq $priorFileId) "subset-published: prior row was rewritten instead of retained (file ID changed)"
    Write-Host "  subset-published retry: exit 0, missing rows added, prior row bytes and identity retained, v4 ownership recorded"

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: before-ownership kill and recovery retry ==="
    Reset-ProductState "before-ownership setup"
    $before = Get-StageDirs
    $pair = New-EventPair "before-ownership"
    $script:CurrentPair = $pair
    try {
        $proc = Start-Setup
        try {
            Assert-True ($pair.Reached.WaitOne(60000)) "before-ownership: reached event never fired"
            Assert-True (-not $proc.HasExited) "before-ownership: setup exited on its own (missed fault, not recovery)"
            Stop-OwnedProcess $proc
            Assert-True $proc.HasExited "before-ownership: owned setup did not exit after termination"
            # Footprint: the exact interrupted payload (every row byte-checked
            # against the fixture, Uninstall.exe the only permitted extra)
            # plus matching registration values and no ownership marker yet.
            $inventory = Get-Inventory $script:InstallDir
            Assert-ExactInstallInventory "before-ownership kill footprint"
            $reg = Get-ProductRegistration
            Assert-True ($null -ne $reg) "before-ownership: registration missing at the kill footprint"
            Assert-True ($null -eq $reg.Ownership) "before-ownership: Ownership already committed at the pause"
            Assert-True ($reg.InstallLocation -eq $script:InstallDir) "before-ownership: InstallLocation mismatch at the kill footprint"
            Assert-True ($reg.DisplayVersion -eq $script:SetupVersion) "before-ownership: DisplayVersion mismatch at the kill footprint"
            $uninstaller = Join-Path $script:InstallDir "Uninstall.exe"
            $installedDigest = (Get-FileHash -LiteralPath $uninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
            Assert-True ($installedDigest -eq $reg.UninstallerSha256) `
                "before-ownership: UninstallerSha256 does not match the uninstaller at the kill footprint"
            $script:PriorFileIds = @{}
            foreach ($key in $inventory.Keys) {
                $script:PriorFileIds[$key] = Get-FileId (Join-Path $script:InstallDir $key.Replace("/", "\"))
            }
            Write-Host "  before-ownership kill: exact interrupted payload, matching registration values, no Ownership"
        } finally {
            Stop-OwnedProcess $proc
            $script:OwnedProcess = $null
        }
    } finally {
        # Failure-safe stage recording: leftover stages are captured even
        # when an assertion above threw, so teardown can still remove them;
        # an unreadable inventory is itself a visible cleanup failure.
        Register-StageLeftovers $before "this fault case"
        Close-EventPair $pair
        $script:CurrentPair = $null
    }
    $null = Invoke-UnarmedSetupAttempt "before-ownership retry" -FailureCapture {
        param($Attempt)
        # IR-01: record the retained (installed) uninstaller digest and the
        # staged one when available, plus the registered digest, before any
        # teardown removes the evidence.
        $retainedUninstaller = Join-Path $script:InstallDir "Uninstall.exe"
        $retainedDigest = if (Test-Path -LiteralPath $retainedUninstaller) {
            (Get-FileHash -LiteralPath $retainedUninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
        } else { "<absent>" }
        $registered = Get-ProductRegistration
        $registeredDigest = if ($null -ne $registered) { [string]$registered.UninstallerSha256 } else { "<no registration>" }
        $stagedDigest = "<no leftover stage with Uninstall.exe>"
        foreach ($candidate in $Attempt.LeftoverStages) {
            $candidateUninstaller = Join-Path $candidate "Uninstall.exe"
            if (Test-Path -LiteralPath $candidateUninstaller) {
                $stagedDigest = (Get-FileHash -LiteralPath $candidateUninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
                break
            }
        }
        return ("registeredUninstallerSha256={0}; retainedUninstallerDigest={1}; stagedUninstallerDigest={2}" -f `
                $registeredDigest, $retainedDigest, $stagedDigest)
    }
    Assert-ExactInstallInventory "before-ownership retry"
    Assert-V4Registration "before-ownership retry"
    foreach ($key in $script:PriorFileIds.Keys) {
        $again = Get-FileId (Join-Path $script:InstallDir $key.Replace("/", "\"))
        Assert-True ($again -eq $script:PriorFileIds[$key]) "before-ownership: file identity changed on retry for $key"
    }
    Write-Host "  before-ownership retry: exit 0, same payload bytes and file identities, valid v4 marker, version 9.140.0"

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: before-slot-move collision refusal and recovery retry ==="
    Reset-ProductState "before-slot-move setup"
    $before = Get-StageDirs
    $pair = New-EventPair "before-slot-move"
    $script:CurrentPair = $pair
    try {
        $proc = Start-Setup
        try {
            Assert-True ($pair.Reached.WaitOne(60000)) "before-slot-move: reached event never fired"
            Assert-True (-not $proc.HasExited) "before-slot-move: setup exited before the collision was applied (missed fault)"
            $target = Join-Path $script:InstallDir $script:FirstRow.DestRelative
            Assert-True (-not (Test-Path -LiteralPath $target)) "before-slot-move: first slot was not vacant at the pause"
            $logBefore = Get-RefusalLogText
            Write-ExactBytes $target "late collision"
            $pair.Arm.Set()
            $exit = Wait-ProcessExit -Process $proc -TimeoutMs 60000 -What "setup at before-slot-move"
            $logDelta = (Get-RefusalLogText).Substring($logBefore.Length)
            $logStateAfter = Get-RefusalLogState
            Write-Host ("  before-slot-move refusal-log delta: '{0}'" -f ($logDelta -replace "[\r\n]+", " / "))
            Write-Host ("  before-slot-move refusal-log full content: '{0}'" -f ($logStateAfter.Content -replace "[\r\n]+", " / "))
            Write-Host ("  before-slot-move refusal-log state: exists={0} size={1} mtime={2} digest={3} error='{4}'" -f `
                $logStateAfter.Exists, $logStateAfter.Size, $logStateAfter.Mtime, $logStateAfter.Digest, $logStateAfter.Error)
            Assert-True ($exit -eq 2) "before-slot-move: exit code $exit, expected 2"
            # The installer's refusal-log writes land at offset 0 and overwrite
            # earlier lines (issue #271), so the delta is diagnostic output
            # only. Assert instead that the reason was absent before the
            # attempt and is present in the full post-run content.
            Assert-True (-not ($logBefore -match "already present")) `
                "before-slot-move: the refusal reason was already in the log before the attempt"
            Assert-True ($logStateAfter.Content -match "already present") `
                ("before-slot-move: refusal reason missing from the log; content='{0}'" -f ($logStateAfter.Content -replace "[\r\n]+", " / "))
            $collision = Get-Item -LiteralPath $target -Force
            $expectedCollisionLength = [System.Text.Encoding]::ASCII.GetByteCount("late collision")
            Assert-True ($collision.Length -eq $expectedCollisionLength) "before-slot-move: collision bytes were changed"
            Assert-True ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -eq $script:LateCollisionDigest) `
                "before-slot-move: collision bytes no longer exact"
            Assert-True ($null -eq (Get-ProductRegistration)) "before-slot-move: ownership committed on a refused slot"
            # The collision must be the ONLY destination file, so the retry
            # cannot mask unexpected writes made during the refusal.
            $inventoryAfter = Get-Inventory $script:InstallDir
            $collisionKey = $script:FirstRow.DestRelative.Replace("\", "/")
            Assert-True (($inventoryAfter.Keys.Count -eq 1) -and $inventoryAfter.ContainsKey($collisionKey)) `
                "before-slot-move: destination must contain only the collision file before removal: '$($inventoryAfter.Keys | Sort-Object)'"
            Write-Host "  before-slot-move refusal: exit 2, collision bytes intact and the only destination file, no ownership committed"
        } finally {
            Stop-OwnedProcess $proc
            $script:OwnedProcess = $null
        }
    } finally {
        # Failure-safe stage recording: leftover stages are captured even
        # when an assertion above threw, so teardown can still remove them;
        # an unreadable inventory is itself a visible cleanup failure.
        Register-StageLeftovers $before "this fault case"
        Close-EventPair $pair
        $script:CurrentPair = $null
    }
    Remove-Item -LiteralPath $target -Force
    Assert-True (-not (Test-Path -LiteralPath $target)) "before-slot-move: collision removal failed"
    $null = Invoke-UnarmedSetupAttempt "before-slot-move retry"
    Assert-ExactInstallInventory "before-slot-move retry"
    Assert-V4Registration "before-slot-move retry"
    Write-Host "  before-slot-move retry: exact install after removing only the harness collision"

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: silent refusal leaves an unregistered foreign file untouched ==="
    Reset-ProductState "silent refusal setup"
    New-Item -ItemType Directory -Path $script:InstallDir -Force | Out-Null
    $foreign = Join-Path $script:InstallDir "foreign.txt"
    Write-ExactBytes $foreign "foreign"
    Assert-True ((Get-FileHash -LiteralPath $foreign -Algorithm SHA256).Hash.ToLowerInvariant() -eq $script:ForeignDigest) `
        "silent refusal: foreign.txt seed digest mismatch"
    $logBefore = Get-RefusalLogText
    $exit = Run-Setup "silent refusal"
    $logStateAfter = Get-RefusalLogState
    $logDelta = (Get-RefusalLogText).Substring($logBefore.Length)
    Write-Host ("  silent refusal-log delta: '{0}'" -f ($logDelta -replace "[\r\n]+", " / "))
    Write-Host ("  silent refusal-log full content: '{0}'" -f ($logStateAfter.Content -replace "[\r\n]+", " / "))
    Assert-True ($exit -eq 2) "silent refusal: exit code $exit, expected 2"
    $inventory = Get-Inventory $script:InstallDir
    Assert-True ($inventory.Keys.Count -eq 1 -and $inventory.ContainsKey("foreign.txt")) `
        "silent refusal: inventory changed: '$($inventory.Keys | Sort-Object)'"
    Assert-True ($inventory["foreign.txt"].Length -eq 7) "silent refusal: foreign.txt length changed"
    Assert-True ($inventory["foreign.txt"].Hash -eq $script:ForeignDigest) "silent refusal: foreign.txt bytes changed"
    Assert-True ($null -eq (Get-ProductRegistration)) "silent refusal: registration changed"
    # The installer's refusal-log writes land at offset 0 and overwrite
    # earlier lines (issue #271), so the delta is diagnostic output only.
    # Both the collect-pass detail and the final refusal reason must be
    # present in the full post-run content; the overwrite may erase the
    # detail, in which case this case stays red until the installer fix
    # lands (planner decision: keep both assertions, never weaken).
    Assert-True (-not ($logBefore -match ("unrecognized: .*foreign\.txt \(size 7, sha256 " + $script:ForeignDigest + "\)"))) `
        "silent refusal: the unrecognized entry was already in the log before the attempt"
    Assert-True ($logStateAfter.Content -match ("unrecognized: .*foreign\.txt \(size 7, sha256 " + $script:ForeignDigest + "\)")) `
        "silent refusal: unrecognized entry missing from the refusal log"
    Assert-True (-not ($logBefore -match "Setup cannot verify the files already in the installation folder")) `
        "silent refusal: the refusal reason was already in the log before the attempt"
    Assert-True ($logStateAfter.Content -match "Setup cannot verify the files already in the installation folder") `
        "silent refusal: refusal reason missing from the log"
    Write-Host "  silent refusal: exit 2, exact inventory, no registration change"
    Reset-ProductState "after silent refusal"

    # ------------------------------------------------------------------
    Write-Host "=== I228 case: restricted stage cleanup, then silent uninstall preservation ==="
    $inert = Join-Path $env:ProgramFiles "UseOrLose-stageINERT-I228"
    New-Item -ItemType Directory -Path $inert -Force | Out-Null
    Write-ExactBytes (Join-Path $inert "decoy.txt") "inert"
    $script:CreatedStages.Add($inert)
    $inertBefore = Get-Inventory $inert
    $before = Get-StageDirs
    Assert-True ((Run-Setup "inert-sibling install") -eq 0) "inert-sibling install failed"
    Assert-ExactInstallInventory "inert-sibling install"
    Assert-V4Registration "inert-sibling install"
    $newStages = Get-NewStageDirs $before
    Assert-True ($newStages.Count -eq 0) "inert-sibling install: this run's own stage was not cleaned: '$newStages'"
    $inertAfter = Get-Inventory $inert
    Assert-True (((($inertBefore.Keys | Sort-Object) -join "`n") -eq (($inertAfter.Keys | Sort-Object) -join "`n"))) `
        "inert-sibling install: inert sibling entries changed"
    foreach ($key in $inertBefore.Keys) {
        Assert-True (($inertBefore[$key].Hash -eq $inertAfter[$key].Hash) -and ($inertBefore[$key].Length -eq $inertAfter[$key].Length)) `
            "inert-sibling install: inert sibling bytes changed for $key"
    }
    Write-Host "  stage cleanup: own stage removed, inert UseOrLose-stage sibling unchanged"

    $unrelated = Join-Path $script:InstallDir "_internal\ci-unrelated.txt"
    Write-ExactBytes $unrelated "unrelated file"
    $userDataDir = Get-UserDataDir
    $userSentinel = Join-Path $userDataDir "i228-user-data-preserved.txt"
    Write-ExactBytes $userSentinel "must survive"
    Assert-True ((Get-FileHash -LiteralPath $unrelated -Algorithm SHA256).Hash.ToLowerInvariant() -eq $script:UnrelatedDigest) `
        "uninstall: unrelated sentinel seed digest mismatch"
    Assert-True ((Get-FileHash -LiteralPath $userSentinel -Algorithm SHA256).Hash.ToLowerInvariant() -eq $script:MustSurviveDigest) `
        "uninstall: user-data sentinel seed digest mismatch"
    $uninstaller = Join-Path $script:InstallDir "Uninstall.exe"
    $unProc = Start-Process -FilePath $uninstaller -ArgumentList "/S" -PassThru
    $script:OwnedProcess = $unProc
    try {
        $unExit = Wait-ProcessExit -Process $unProc -TimeoutMs 60000 -What "uninstaller"
        Assert-True ($unExit -eq 0) "uninstall: uninstaller exit code $unExit, expected 0"
    } finally {
        $script:OwnedProcess = $null
    }
    # The NSIS uninstaller copies itself and the original exits before its
    # child finishes; wait up to 30 s for the expected entries to disappear.
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    $done = $false
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($null -eq (Get-ProductRegistration) -and -not (Test-Path -LiteralPath $uninstaller)) {
            $done = $true
            break
        }
        Start-Sleep -Milliseconds 500
    }
    if (-not $done) {
        # The uninstaller-owned child is still working: account for it
        # (stop every scratch-image process and confirm each exited)
        # before failing, so teardown never races a live installer child.
        $scratchStop = Stop-ScratchProcesses
        Write-Host ("  uninstall poll timed out after 30 s; scratch processes stopped: '{0}'; stop failures: '{1}'" -f `
                ($scratchStop.Stopped -join ', '), ($scratchStop.Failed -join ', '))
    }
    Assert-True $done "uninstall: registration or uninstaller still present after 30 s"
    $inventory = Get-Inventory $script:InstallDir
    Assert-True ($inventory.Keys.Count -eq 1 -and $inventory.ContainsKey("_internal/ci-unrelated.txt")) `
        "uninstall: unexpected entries remain: '$($inventory.Keys | Sort-Object)'"
    Assert-True ($inventory["_internal/ci-unrelated.txt"].Hash -eq $script:UnrelatedDigest) "uninstall: unrelated sentinel changed"
    Assert-True (Test-Path -LiteralPath $userSentinel) "uninstall: user-data sentinel removed"
    Assert-True ((Get-FileHash -LiteralPath $userSentinel -Algorithm SHA256).Hash.ToLowerInvariant() -eq $script:MustSurviveDigest) `
        "uninstall: user-data sentinel bytes changed"
    Assert-True (-not (Test-Path -LiteralPath (Get-CommonProgramsProductDir))) "uninstall: Common Programs product folder remains"
    Write-Host "  uninstall: owned files and registration gone, both sentinels byte-identical"
    Write-Host "  note: native ACL-specific acceptance stays parked under #156; nothing here verifies ACL policy"

    Write-Host "I228 Windows installer recovery PASSED"
} catch {
    Write-Error $_
    Write-Host "I228 Windows installer recovery FAILED"
    $script:ExitCode = 1
} finally {
    if ($script:PreflightPassed) {
        Invoke-Teardown
    }
}
if ($script:PreflightPassed -and $script:ExitCode -eq 0 -and (-not $script:TeardownClean -or $script:CleanupUncertain)) {
    # A successful case run must not end silently dirty or with an unknown
    # stage inventory: ambiguous cleanup fails the harness even when every
    # case assertion passed.
    Write-Host "I228 Windows installer recovery: teardown left owned paths behind or a stage inventory was unreadable; failing"
    $script:ExitCode = 1
}
exit $script:ExitCode
