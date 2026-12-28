<#
.SYNOPSIS
Isolated preflight and failure-path tests for I228-recovery.ps1.

.DESCRIPTION
Runs without any Windows product paths: it parses
tests/installer_windows/I228-recovery.ps1, loads only its function
definitions, and exercises them against fake directories under a unique
temporary root, with the Windows-only pieces (elevation, the 64-bit HKLM
record, the Common Programs/desktop folders) replaced by stubs.

Proves, per the independent review findings:
- IR-02: every preflight refusal path throws before any write, the
  hosted-runner marker (RUNNER_ENVIRONMENT == 'github-hosted') is enforced,
  the Program Files stage inventory fails closed on an unreadable directory,
  and any UseOrLose-stage* entry (regular file included) is refused. After
  every refusal: no scratch creation, no side effects, and the harness's
  teardown gate stays closed (structural proof).
- IR-01: a failed unarmed attempt records its exit code, its refusal-log
  lines, the full log state (resolved path, existence, size, mtime, digest,
  complete content, touched scratch files), and the capture diagnostics even
  when the optional capture callback throws.
- IR-04: Run-Setup records leftover stages in a failure-safe path even when
  the attempt times out or an assertion fails (simulated), a failed stage
  inventory is recorded as a visible cleanup failure (defect A), and
  Invoke-Teardown continues past a process-termination failure and reports
  deletion failures visibly instead of suppressing them; a scratch child
  that does not stop promptly is reported as a stop failure.
- IR-06: scratch process selection matches exact run-owned path roots with a
  directory boundary, never a character prefix, so a sibling folder that
  shares the scratch name prefix is never selected (defect B).

The intentional timeout/assertion-failure retests use only exact paths
created under the temporary test root, which is removed in a finally block.

.EXAMPLE
pwsh -NoProfile -File tests/installer_windows/I228-recovery.preflight-tests.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$script:Failures = New-Object System.Collections.Generic.List[string]

function Test-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) {
        $script:Failures.Add("ASSERTION FAILED: $Message")
    }
}

$harnessPath = Join-Path $PSScriptRoot "I228-recovery.ps1"
Test-True (Test-Path -LiteralPath $harnessPath) "harness file missing: $harnessPath"

$harnessText = [System.IO.File]::ReadAllText($harnessPath)
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($harnessPath, [ref]$tokens, [ref]$parseErrors)
Test-True ($parseErrors.Count -eq 0) "harness has parse errors: $($parseErrors.Message -join '; ')"

# Load only the harness function definitions (the top-level body is never
# executed, so no product path is ever touched by this test).
$functions = $ast.FindAll({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)
foreach ($definition in $functions) {
    . ([scriptblock]::Create($definition.Extent.Text))
}

function Get-HarnessFunctionScript {
    # Return one harness function definition as a scriptblock for
    # re-dot-sourcing at the call site. A mock defined in this scope
    # REPLACES the loaded definition, so restoring means re-dot-sourcing the
    # original text at script scope (dot-sourcing inside a helper would
    # define the function in the helper's scope instead).
    param([string]$Name)
    $definition = $functions | Where-Object { $_.Name -eq $Name } | Select-Object -First 1
    if ($null -eq $definition) { return $null }
    return [scriptblock]::Create($definition.Extent.Text)
}

# ---- Fake environment -------------------------------------------------
$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("i228-preflight-tests-" + [guid]::NewGuid().ToString("N"))
$testRunnerTemp = Join-Path $testRoot "runner-temp"
$testProgramFiles = Join-Path $testRoot "ProgramFiles"
$testLocalAppData = Join-Path $testRoot "LocalAppData"
$testCommonPrograms = Join-Path $testRoot "CommonPrograms"
$testDesktop = Join-Path $testRoot "Desktop"
$testScratch = Join-Path $testRunnerTemp "i228-test-scratch"
$testMakeNsis = Join-Path $testRoot "makensis.exe"
$unremovableStage = Join-Path $testRoot "UseOrLose-stageUNREMOVABLE"
$script:InstallDir = Join-Path $testProgramFiles "UseOrLose"
$script:ScratchDir = $testScratch
$script:ProductRegSubKey = "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
$script:FakeRegistration = $null
$script:MakeNsisFull = $null
$script:TestChildProcess = $null

New-Item -ItemType Directory -Path $testRunnerTemp, $testProgramFiles, $testLocalAppData, $testCommonPrograms, $testDesktop -Force | Out-Null
Set-Content -LiteralPath $testMakeNsis -Value "not a real compiler" -NoNewline

$env:GITHUB_ACTIONS = "true"
$env:RUNNER_ENVIRONMENT = "github-hosted"
$env:RUNNER_TEMP = $testRunnerTemp
$env:ProgramFiles = $testProgramFiles
$env:LOCALAPPDATA = $testLocalAppData
$env:TEMP = "/tmp/opencode/i228-pt-temp-sentinel"   # sentinel: must be unchanged by any refusal

# Windows-only pieces replaced by stubs for the isolated run.
function Test-Elevated { return $true }
function Get-ProductRegistration { return $script:FakeRegistration }
function Get-CommonProgramsProductDir { return (Join-Path $testCommonPrograms "Use or Lose") }
function Get-DesktopShortcut { return (Join-Path $testDesktop "Use or Lose Calendar.lnk") }

function Get-TestTree {
    # Full names of everything under the test root (the side-effect proof).
    $names = @()
    if (Test-Path -LiteralPath $testRoot) {
        $names = @(Get-ChildItem -LiteralPath $testRoot -Force -Recurse | ForEach-Object { $_.FullName })
    }
    return ($names | Sort-Object) -join "`n"
}

$envSnapshot = $env:TEMP
# ---- IR-02: structural gates (prove the order, not just the functions) ----
$preflightLine = ($harnessText.IndexOf("Assert-Preflight -DisposableConfirmed"))
$scratchCreateLine = ($harnessText.IndexOf("New-Item -ItemType Directory -Path `$script:ScratchDir"))
$preflightPassedLine = ($harnessText.IndexOf("`$script:PreflightPassed = `$true"))
$teardownGate = [regex]::Match($harnessText, "if \(\`$script:PreflightPassed\) \{\s*Invoke-Teardown")
Test-True ($preflightLine -ge 0) "preflight invocation not found in the harness body"
Test-True ($scratchCreateLine -ge 0) "scratch creation not found in the harness body"
Test-True ($preflightLine -lt $scratchCreateLine) "scratch creation is not ordered after the preflight check"
Test-True ($preflightLine -lt $preflightPassedLine) "PreflightPassed is not set after the preflight check"
Test-True $teardownGate.Success "teardown is not gated on PreflightPassed"
Test-True (([regex]::Matches($harnessText, "Register-StageLeftovers ")).Count -ge 5) `
    "stage recording is not present in every launch path (Run-Setup plus the four fault cases)"

function Assert-NoSideEffects {
    # The refusal must add nothing beyond what the case seeding created and
    # must not delete any of it either.
    param([string]$Case, [string]$ExpectedTree, [switch]$ScratchMayExist)
    Test-True (($env:TEMP -eq $envSnapshot)) "$($Case): TEMP was changed by a refusal"
    Test-True ((Get-TestTree) -eq $ExpectedTree) "$($Case): files or directories were changed by a refusal"
    if (-not $ScratchMayExist) {
        Test-True (-not (Test-Path -LiteralPath $testScratch)) "$($Case): the scratch root was created by a refusal"
    }
}

function Assert-Refusal {
    param([string]$Case, [string]$Match, [scriptblock]$Prepare, [string]$RequestedScratchRoot = $testScratch,
        [scriptblock]$Cleanup = $null, [switch]$ScratchMayExist)
    & $Prepare
    $expectedTree = Get-TestTree
    $threw = $null
    try {
        Assert-Preflight -DisposableConfirmed $true -RequestedScratchRoot $RequestedScratchRoot -RequestedMakeNsis $testMakeNsis
        Test-True $false "$($Case): preflight accepted an invalid machine and did not refuse"
    } catch {
        $threw = $_.Exception.Message
        Test-True ($threw -match $Match) "$($Case): refusal message '$threw' does not match '$Match'"
    }
    Test-True ($null -ne $threw) "$($Case): preflight did not throw"
    Assert-NoSideEffects $Case $expectedTree -ScratchMayExist:$ScratchMayExist
    if ($null -ne $Cleanup) { & $Cleanup }
}

try {
    # ---- IR-02: refusal paths, each proven write-free ---------------------
    Assert-Refusal "github actions off" "Refusing to run outside" -Prepare { $env:GITHUB_ACTIONS = "false" }
    $env:GITHUB_ACTIONS = "true"

    Assert-Refusal "self-hosted runner marker" "not a GitHub-hosted runner" -Prepare { $env:RUNNER_ENVIRONMENT = "self-hosted" }
    $env:RUNNER_ENVIRONMENT = "github-hosted"

    Assert-Refusal "runner temp unset" "RUNNER_TEMP is not set" -Prepare { $env:RUNNER_TEMP = "" }
    $env:RUNNER_TEMP = $testRunnerTemp

    Assert-Refusal "relative scratch root" "absolute path" -Prepare { } -RequestedScratchRoot "relative/child"

    Assert-Refusal "scratch outside runner temp" "direct child" -Prepare { } -RequestedScratchRoot (Join-Path $testRoot "elsewhere")

    Assert-Refusal "existing scratch root" "fresh path" -Prepare {
        New-Item -ItemType Directory -Path $testScratch -Force | Out-Null
    } -ScratchMayExist -Cleanup {
        # The refusal itself must not delete the pre-existing path; the test
        # removes it after proving that.
        Test-True (Test-Path -LiteralPath $testScratch) "existing-scratch case: the refusal removed a pre-existing path"
        Remove-Item -LiteralPath $testScratch -Recurse -Force
    }

    $platformIsLinux = $env:OS -eq "" -or -not [System.IO.Path]::GetPathRoot($testRoot).Contains(":\")
    if ($platformIsLinux) {
        Assert-Refusal "reparse ancestry" "reparse point" -Prepare {
            New-Item -ItemType Directory -Path (Join-Path $testRoot "real-runner\r-t") -Force | Out-Null
            New-Item -ItemType SymbolicLink -Path (Join-Path $testRoot "link-runner") -Target (Join-Path $testRoot "real-runner") | Out-Null
            $env:RUNNER_TEMP = Join-Path $testRoot "link-runner\r-t"
        } -RequestedScratchRoot (Join-Path $testRoot "link-runner\r-t\scratch") -Cleanup {
            $env:RUNNER_TEMP = $testRunnerTemp
        }
    }

    if ($platformIsLinux) {
        # Unreadable Program Files must fail closed: the product-path check
        # refuses cleanly and the stage inventory itself throws.
        $expectedTree = Get-TestTree
        chmod 000 $testProgramFiles
        $threw = $null
        try {
            Assert-Preflight -DisposableConfirmed $true -RequestedScratchRoot $testScratch -RequestedMakeNsis $testMakeNsis
        } catch {
            $threw = $_.Exception.Message
        }
        $inventoryThrew = $null
        try {
            Get-StageEntries | Out-Null
        } catch {
            $inventoryThrew = $_.Exception.Message
        }
        chmod 755 $testProgramFiles
        Test-True ($null -ne $threw -and $threw -match "cannot inspect the product destination") `
            "unreadable Program Files did not fail closed cleanly (message: $threw)"
        Test-True ($null -ne $inventoryThrew) "unreadable Program Files: the stage inventory did not fail closed"
        Assert-NoSideEffects "unreadable Program Files" $expectedTree
    } else {
        Write-Host "  (skipping the Linux-only reparse/unreadable subtests on this platform)"
    }

    Assert-Refusal "stage-prefixed regular file" "UseOrLose-stage" -Prepare {
        Set-Content -LiteralPath (Join-Path $testProgramFiles "UseOrLose-stageFILE") -Value "x" -NoNewline
    } -Cleanup {
        Remove-Item -LiteralPath (Join-Path $testProgramFiles "UseOrLose-stageFILE") -Force
    }

    Assert-Refusal "stage-prefixed directory" "UseOrLose-stage" -Prepare {
        New-Item -ItemType Directory -Path (Join-Path $testProgramFiles "UseOrLose-stageDIR") -Force | Out-Null
    } -Cleanup {
        Remove-Item -LiteralPath (Join-Path $testProgramFiles "UseOrLose-stageDIR") -Recurse -Force
    }

    Assert-Refusal "product destination exists" "product destination already exists" -Prepare {
        New-Item -ItemType Directory -Path $script:InstallDir -Force | Out-Null
    } -Cleanup {
        Remove-Item -LiteralPath $script:InstallDir -Recurse -Force
    }

    Assert-Refusal "registry record exists" "product record already exists" -Prepare {
        $script:FakeRegistration = @{ Ownership = "UseOrLose-exact-payload-v4"; InstallLocation = $script:InstallDir }
    } -Cleanup {
        $script:FakeRegistration = $null
    }

    Assert-Refusal "common programs folder exists" "Common Programs product folder" -Prepare {
        New-Item -ItemType Directory -Path (Get-CommonProgramsProductDir) -Force | Out-Null
    } -Cleanup {
        Remove-Item -LiteralPath (Get-CommonProgramsProductDir) -Recurse -Force
    }

    Assert-Refusal "desktop shortcut exists" "product desktop shortcut" -Prepare {
        Set-Content -LiteralPath (Get-DesktopShortcut) -Value "x" -NoNewline
    } -Cleanup {
        Remove-Item -LiteralPath (Get-DesktopShortcut) -Force
    }

    Assert-Refusal "user data exists" "use-or-lose already exists" -Prepare {
        New-Item -ItemType Directory -Path (Join-Path $testLocalAppData "use-or-lose") -Force | Out-Null
    } -Cleanup {
        Remove-Item -LiteralPath (Join-Path $testLocalAppData "use-or-lose") -Recurse -Force
    }

    # Positive control: reset the fake machine (the refusals themselves must
    # not clean up, so the test resets here), then a clean machine passes
    # preflight and still creates nothing.
    foreach ($path in @(
            (Join-Path $testProgramFiles "UseOrLose-stageFILE"),
            (Join-Path $testProgramFiles "UseOrLose-stageDIR"),
            $script:InstallDir,
            (Get-CommonProgramsProductDir),
            (Get-DesktopShortcut),
            (Join-Path $testLocalAppData "use-or-lose"),
            $testScratch,
            (Join-Path $testRoot "link-runner"),
            (Join-Path $testRoot "real-runner")
        )) {
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Recurse -Force
        }
    }
    $positiveTree = Get-TestTree
    Assert-Preflight -DisposableConfirmed $true -RequestedScratchRoot $testScratch -RequestedMakeNsis $testMakeNsis
    Test-True ($script:MakeNsisFull -eq $testMakeNsis) "positive control: compiler path was not recorded"
    Assert-NoSideEffects "positive control" $positiveTree
    Write-Host "  IR-02: all refusal paths refused with no writes; positive control passed"

    # ---- IR-04: failure-safe stage recording (timeout + assertion) --------
    $script:FakeStagePath = Join-Path $testProgramFiles "UseOrLose-stageSIMULATED"
    $script:MockStageCalls = 0
    function Get-StageDirs {
        $script:MockStageCalls++
        if ($script:MockStageCalls -eq 1) { return @() }
        return @($script:FakeStagePath)
    }
    function Get-NewStageDirs {
        param([string[]]$Before)
        return @($script:FakeStagePath | Where-Object { $Before -notcontains $_ })
    }
    function Start-Setup { return $null }
    function Wait-ProcessExit {
        param([System.Diagnostics.Process]$Process, [int]$TimeoutMs, [string]$What)
        throw "TIMEOUT: $What did not exit within $TimeoutMs ms (terminated)."
    }

    $script:CreatedStages = New-Object System.Collections.Generic.List[string]
    $script:OwnedProcess = $null
    $timeoutThrew = $null
    try {
        Run-Setup "simulated retry timeout" | Out-Null
    } catch {
        $timeoutThrew = $_.Exception.Message
    }
    Test-True ($timeoutThrew -match "TIMEOUT") "timeout simulation did not throw the timeout"
    Test-True ($script:CreatedStages.Contains($script:FakeStagePath)) `
        "timeout simulation: the leftover stage was not recorded in the failure-safe path"
    Write-Host "  IR-04: timeout retest recorded the leftover stage for teardown"

    function Wait-ProcessExit {
        param([System.Diagnostics.Process]$Process, [int]$TimeoutMs, [string]$What)
        throw "ASSERTION FAILED: simulated intentional assertion failure"
    }
    $script:MockStageCalls = 0
    $script:CreatedStages = New-Object System.Collections.Generic.List[string]
    $assertThrew = $null
    try {
        Run-Setup "simulated retry assertion" | Out-Null
    } catch {
        $assertThrew = $_.Exception.Message
    }
    Test-True ($assertThrew -match "ASSERTION FAILED") "assertion simulation did not throw the assertion"
    Test-True ($script:CreatedStages.Contains($script:FakeStagePath)) `
        "assertion simulation: the leftover stage was not recorded in the failure-safe path"
    Write-Host "  IR-04: intentional assertion failure retest recorded the leftover stage for teardown"

    # ---- IR-04: teardown continues past termination failure --------------
    function Stop-OwnedProcess {
        param([System.Diagnostics.Process]$Process)
        throw "simulated owned-process termination failure"
    }
    function Close-EventPair { param($Pair) }
    function Stop-ScratchProcesses { return @{ Stopped = @(); Failed = @() } }
    function Remove-ProductRegistration { }
    function Get-ProductRegistration { return $null }
    function Get-UserDataDir { return (Join-Path $testRoot "no-user-data") }
    function Get-CommonProgramsProductDir { return (Join-Path $testRoot "no-common-programs") }
    function Get-DesktopShortcut { return (Join-Path $testRoot "no-desktop-shortcut") }

    # A recorded stage whose removal genuinely fails (unreadable directory),
    # so a suppressed deletion error would be observable.
    New-Item -ItemType Directory -Path $unremovableStage -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $unremovableStage "file.txt") -Value "x" -NoNewline
    chmod 000 $unremovableStage
    $script:CreatedStages = New-Object System.Collections.Generic.List[string]
    $script:CreatedStages.Add($unremovableStage)
    $script:OwnedProcess = New-Object psobject
    $script:CurrentPair = $null
    $script:ScratchDir = Join-Path $testRoot "no-scratch"

    $errorBefore = $Error.Count
    Invoke-Teardown
    $newErrors = @($Error | Select-Object -First ($Error.Count - $errorBefore) | ForEach-Object { $_.ToString() })
    chmod 755 $unremovableStage

    Test-True (-not $script:TeardownClean) "teardown reported clean despite the unremovable stage"
    $terminationVisible = $false
    $stageVisible = $false
    foreach ($message in $newErrors) {
        if ($message -match "owned process termination failed") { $terminationVisible = $true }
        if ($message -match "stage cleanup failed") { $stageVisible = $true }
    }
    Test-True $terminationVisible "teardown: the termination failure was not reported visibly"
    Test-True $stageVisible "teardown: cleanup did not continue to the stage removal after the termination failure (or its failure was suppressed)"
    Write-Host "  IR-04: teardown continued past the termination failure and reported the deletion failure visibly"

    # ---- IR-01: the failed-attempt capture channel ------------------------
    # Prove that a nonzero unarmed attempt records its exit code, its
    # refusal-log lines, the full log state, and the failure-capture
    # diagnostics in the thrown assertion, before any teardown could remove
    # the evidence; and that a THROWING capture callback never replaces the
    # exit and log record.
    $fakeTemp = Join-Path $testRoot "attempt-temp"
    New-Item -ItemType Directory -Path $fakeTemp -Force | Out-Null
    $env:TEMP = $fakeTemp
    $fakeLogPath = Join-Path $fakeTemp "UseOrLose-setup-refusal.txt"
    if (Test-Path -LiteralPath $fakeLogPath) { Remove-Item -LiteralPath $fakeLogPath -Force }
    $script:ScratchDir = Join-Path $testRoot "attempt-scratch"
    New-Item -ItemType Directory -Path $script:ScratchDir -Force | Out-Null
    function Run-Setup {
        param([string]$What = "setup")
        Add-Content -LiteralPath (Join-Path $env:TEMP "UseOrLose-setup-refusal.txt") `
            -Value "Setup cannot verify the files already in the installation folder."
        return 2
    }
    function Get-StageDirs { return @() }
    $script:FakeLeftoverStage = Join-Path $testRoot "UseOrLose-stageDIAG"
    New-Item -ItemType Directory -Path $script:FakeLeftoverStage -Force | Out-Null
    Write-ExactBytes (Join-Path $script:FakeLeftoverStage "Uninstall.exe") "staged uninstaller bytes"
    function Get-NewStageDirs {
        param([string[]]$Before)
        return @($script:FakeLeftoverStage | Where-Object { $Before -notcontains $_ })
    }
    Write-ExactBytes (Join-Path $script:InstallDir "Uninstall.exe") "retained uninstaller bytes"
    $diagMessage = $null
    try {
        Invoke-UnarmedSetupAttempt "before-ownership retry" -FailureCapture {
            param($Attempt)
            $retainedDigest = (Get-FileHash -LiteralPath (Join-Path $script:InstallDir "Uninstall.exe") -Algorithm SHA256).Hash.ToLowerInvariant()
            $stagedDigest = "<none>"
            foreach ($candidate in $Attempt.LeftoverStages) {
                $candidateUninstaller = Join-Path $candidate "Uninstall.exe"
                if (Test-Path -LiteralPath $candidateUninstaller) {
                    $stagedDigest = (Get-FileHash -LiteralPath $candidateUninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
                    break
                }
            }
            return ("retainedUninstallerDigest={0}; stagedUninstallerDigest={1}" -f $retainedDigest, $stagedDigest)
        }
    } catch {
        $diagMessage = $_.Exception.Message
    }
    Test-True ($diagMessage -match "exit=2") "IR-01: the failed attempt's exit code was not recorded"
    Test-True ($diagMessage -match "Setup cannot verify the files already in the installation folder") `
        "IR-01: the failed attempt's refusal-log lines were not recorded"
    Test-True ($diagMessage -match "retainedUninstallerDigest=") "IR-01: the retained digest was not recorded"
    Test-True ($diagMessage -match "stagedUninstallerDigest=") "IR-01: the staged digest was not recorded"
    Test-True ($diagMessage -match "logPath=.*UseOrLose-setup-refusal.txt") "IR-01: the resolved log path was not recorded"
    Test-True ($diagMessage -match "logExists=\w+->\w+") "IR-01: the log existence state was not recorded"
    Test-True ($diagMessage -match "logSize=\d+->\d+") "IR-01: the log size state was not recorded"
    Test-True ($diagMessage -match "logMtime=") "IR-01: the log mtime state was not recorded"
    Test-True ($diagMessage -match "logDigestAfter=[0-9a-f]{64}") "IR-01: the log digest was not recorded"
    Test-True ($diagMessage -match "logFullContentAfter=") "IR-01: the full log content was not recorded"
    Test-True ($diagMessage -match "scratchFilesTouched=") "IR-01: the touched-scratch-files scan was not recorded"
    Write-Host "  IR-01: failed-attempt capture recorded exit, refusal log, full log state and digests"

    # A throwing capture callback must not replace the exit/log record.
    $throwingCaptureMessage = $null
    try {
        Invoke-UnarmedSetupAttempt "before-ownership retry (throwing capture)" -FailureCapture {
            param($Attempt)
            throw "simulated digest read failure"
        }
    } catch {
        $throwingCaptureMessage = $_.Exception.Message
    }
    Test-True ($throwingCaptureMessage -match "exit=2") `
        "IR-01: a throwing capture callback replaced the exit record"
    Test-True ($throwingCaptureMessage -match "Setup cannot verify the files already in the installation folder") `
        "IR-01: a throwing capture callback replaced the refusal-log record"
    Test-True ($throwingCaptureMessage -match "failureCaptureFailed: simulated digest read failure") `
        "IR-01: the capture failure itself was not recorded"
    Write-Host "  IR-01: a throwing capture callback never replaces the exit and log record"

    # ---- IR-04 defect A: a failed stage inventory is a visible failure ----
    # Restore the real Run-Setup (the IR-01 section shadowed it).
    . (Get-HarnessFunctionScript "Run-Setup")
    function Wait-ProcessExit { param($Process, $TimeoutMs, $What); return 0 }
    function Start-Setup { return $null }
    function Get-StageDirs { return @() }
    function Get-NewStageDirs { param([string[]]$Before); throw "simulated unreadable Program Files inventory" }
    $script:CleanupUncertain = $false
    $script:CreatedStages = New-Object System.Collections.Generic.List[string]
    $errorBeforeA = $Error.Count
    $runExitA = Run-Setup "defect A simulated launch"
    $newErrorsA = @($Error | Select-Object -First ($Error.Count - $errorBeforeA) | ForEach-Object { $_.ToString() })
    Test-True ($runExitA -eq 0) "defect A: Run-Setup should still return the setup exit"
    Test-True $script:CleanupUncertain "defect A: the inventory failure was ignored instead of recorded"
    $inventoryVisibleA = $false
    foreach ($message in $newErrorsA) {
        if ($message -match "leftover-stage inventory failed") { $inventoryVisibleA = $true }
    }
    Test-True $inventoryVisibleA "defect A: the inventory failure was not reported visibly"
    Write-Host "  IR-04 defect A: a failed stage inventory is recorded as a visible cleanup failure"

    # ---- IR-06 defect B: exact run-owned path roots, never a prefix -------
    $script:ScratchDir = Join-Path $testRoot "i228-scratch"
    Test-True (Test-ScratchOwnedPath (Join-Path $script:ScratchDir "out\setup.exe")) `
        "defect B: an image inside scratch was not recognized"
    Test-True (-not (Test-ScratchOwnedPath (Join-Path ($script:ScratchDir + "-10") "out\setup.exe"))) `
        "defect B: a sibling-prefix path was selected"
    Test-True (-not (Test-ScratchOwnedPath $script:ScratchDir)) "defect B: the scratch root itself was treated as an owned image"
    Test-True (-not (Test-ScratchOwnedPath "")) "defect B: an empty image path was treated as owned"

    # Full inventory selection with a mocked process table.
    function Get-Process {
        [System.Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidOverwritingBuiltInCmdlets', '', Justification = 'Intentional isolated-test mock of the process table; no real process is touched.')]
        param()
        return @(
            [pscustomobject]@{ Id = 101; MainModule = [pscustomobject]@{ FileName = (Join-Path $script:ScratchDir "out\setup.exe") } },
            [pscustomobject]@{ Id = 102; MainModule = [pscustomobject]@{ FileName = (Join-Path ($script:ScratchDir + "-10") "out\setup.exe") } }
        )
    }
    $selected = @(Get-ScratchProcesses)
    Test-True (($selected.Count -eq 1) -and ($selected[0].Id -eq 101)) "defect B: process selection did not use exact directory containment"
    Write-Host "  IR-06 defect B: sibling-prefix executables are never selected"

    # ---- IR-04: a scratch child that does not stop promptly --------------
    # Restore the real Stop-ScratchProcesses (the teardown section shadowed
    # it with an empty-result mock).
    . (Get-HarnessFunctionScript "Stop-ScratchProcesses")
    $script:PwshPath = [System.Diagnostics.Process]::GetCurrentProcess().MainModule.FileName
    $child = Start-Process -FilePath $script:PwshPath -ArgumentList "-NoProfile -Command Start-Sleep -Seconds 30" -PassThru
    $script:TestChildProcess = $child
    function Get-ScratchProcesses { return @($script:TestChildProcess) }
    function Stop-Process {
        [System.Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidOverwritingBuiltInCmdlets', '', Justification = 'Intentional isolated-test mock of the stop request; the test child is stopped with the real cmdlet afterwards.')]
        param([int]$Id, [switch]$Force, [string]$ErrorAction)
        # simulated: the stop request is accepted, the child keeps running
    }
    $stopResult = Stop-ScratchProcesses
    Test-True (($stopResult.Stopped.Count -eq 0) -and ($stopResult.Failed.Count -eq 1) -and `
            ($stopResult.Failed[0] -match "did not exit after Stop-Process")) `
        "non-stopping child: the stop result did not record the failure"
    Remove-Item function:Stop-Process
    Remove-Item function:Get-ScratchProcesses
    Stop-Process -Id $child.Id -Force
    $null = $child.WaitForExit(5000)
    Write-Host "  IR-04: a scratch child that does not stop promptly is reported as a failure"

    Write-Host "I228 preflight and failure-path tests PASSED"
} finally {
    # Exact test-owned paths only.
    if (Test-Path -LiteralPath $testProgramFiles) { chmod 755 $testProgramFiles 2>$null }
    if (Test-Path -LiteralPath $unremovableStage) { chmod 755 $unremovableStage 2>$null }
    if ($script:TestChildProcess -and -not $script:TestChildProcess.HasExited) {
        Stop-Process -Id $script:TestChildProcess.Id -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $testRoot) {
        Remove-Item -LiteralPath $testRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($script:Failures.Count -gt 0) {
    Write-Host "I228 preflight and failure-path tests FAILED:"
    foreach ($failure in $script:Failures) {
        Write-Error $failure -ErrorAction Continue
    }
    exit 1
}
exit 0
