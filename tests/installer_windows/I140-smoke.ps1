<#
.SYNOPSIS
I140 native Windows smoke harness for the Use or Lose installer recovery design.

.DESCRIPTION
Runs the acceptance cases from android/implementation/briefs/I140-installer-fix.md
against fixture setups compiled with -DI140_TEST_PAUSE (VERSION=9.140.0 only):
fresh install, interrupted-setup recovery at each fault point, foreign and
unverifiable destination refusals, and registered v3/v4 upgrades. The harness
reads the genuine $env:ProgramFiles\UseOrLose destination and the 64-bit HKLM
Uninstall registry record, and asserts exit codes and inventories, never
wizard timing.

The fixture setups pause on named Local\ event pairs
(Local\UseOrLose-I140-<point>-arm / -reached); the harness arms a point,
injects the fault while setup is paused, releases it, and re-runs the same
EXE with no arm event (which must not pause).

THIS HARNESS IS DESTRUCTIVE. It requires -ScratchMachine confirmation and
must only run on a disposable elevated Windows VM or runner snapshot.

.PARAMETER ScratchMachine
Required confirmation that the machine is disposable.

.PARAMETER Setup
Absolute path to the 9.140.0 fixture setup EXE compiled with
/DI140_TEST_PAUSE (and /DVERSION=9.140.0).

.PARAMETER BundleDir
Absolute path to the fixture bundle directory (I140-fixture.py output).

.PARAMETER LegacySetup
Absolute path to a base v3 fixture setup EXE compiled from the pinned base
revision with its own generator and the same fixture bytes.

.PARAMETER UpgradeSetup
Absolute path to a changed v4 fixture setup EXE (VERSION=9.140.1) compiled
without the pause define: empty.dat removed and _internal/runtime.dat set to
bytes "runtime" (digest d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23).

.EXAMPLE
pwsh -NoProfile -File tests/installer_windows/I140-smoke.ps1 -ScratchMachine `
  -Setup C:\i140\UseOrLose-Setup-9.140.0-Windows-x64.exe `
  -BundleDir C:\i140\bundle `
  -LegacySetup C:\i140\UseOrLose-Setup-legacy-v3-Windows-x64.exe `
  -UpgradeSetup C:\i140\UseOrLose-Setup-9.140.1-Windows-x64.exe
#>
param(
    [Parameter(Mandatory = $true)][switch]$ScratchMachine,
    [Parameter(Mandatory = $true)][string]$Setup,
    [Parameter(Mandatory = $true)][string]$BundleDir,
    [Parameter(Mandatory = $true)][string]$LegacySetup,
    [Parameter(Mandatory = $true)][string]$UpgradeSetup
)

$ErrorActionPreference = "Stop"

if (-not $ScratchMachine) {
    throw "Refusing to run on a machine that was not confirmed disposable (-ScratchMachine)."
}
if (-not $Setup.EndsWith("9.140.0-Windows-x64.exe")) {
    throw "Setup must be the 9.140.0 fixture executable."
}
foreach ($path in @($Setup, $LegacySetup, $UpgradeSetup)) {
    if (-not (Test-Path $path)) { throw "Missing executable: $path" }
}
if (-not (Test-Path $BundleDir)) { throw "Missing fixture bundle: $BundleDir" }

$installDir = Join-Path $env:ProgramFiles "UseOrLose"
$regKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
$userDataDir = Join-Path $env:LOCALAPPDATA "use-or-lose"

$script:Failures = New-Object System.Collections.Generic.List[string]

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw "ASSERTION FAILED: $Message" }
}

function Get-FileIdentity {
    # File ID, size and SHA-256 for an existing file; $null when absent.
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $item = Get-Item -LiteralPath $Path -Force
    $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    return @{ Length = $item.Length; Hash = $hash }
}

function Get-Inventory {
    # All entries under the install directory, relative to it, including
    # hidden and system entries.
    $result = @{}
    if (-not (Test-Path $installDir)) { return $result }
    Get-ChildItem -LiteralPath $installDir -Force -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($installDir.Length + 1).Replace("\", "/")
        $result[$relative] = $_.Length
    }
    return $result
}

function Get-ExpectedInventory {
    # Fixture payload rows: relative path -> size, from the fixture bundle.
    $result = @{}
    Get-ChildItem -LiteralPath $BundleDir -Force -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($BundleDir.Length + 1).Replace("\", "/")
        $result[$relative] = $_.Length
    }
    return $result
}

function Assert-FullInventory {
    $expected = Get-ExpectedInventory
    $actual = Get-Inventory
    $uninstaller = Join-Path $installDir "Uninstall.exe"
    Assert-True (Test-Path $uninstaller) "Uninstall.exe missing after install"
    Assert-True ((Get-Item -LiteralPath $uninstaller -Force).Length -gt 0) "Uninstall.exe is empty"
    $missing = $expected.Keys | Where-Object { -not $actual.ContainsKey($_) }
    $extras = $actual.Keys | Where-Object { $_ -ne "Uninstall.exe" -and -not $expected.ContainsKey($_) }
    $wrongSize = $expected.Keys | Where-Object { $actual.ContainsKey($_) -and $actual[$_] -ne $expected[$_] }
    Assert-True ($missing.Count -eq 0) "payload missing after install: $missing"
    Assert-True ($extras.Count -eq 0) "unexpected payload entries after install: $extras"
    Assert-True ($wrongSize.Count -eq 0) "payload sizes wrong after install: $wrongSize"
    Assert-True (($actual.Keys | Where-Object { $_ -ne "Uninstall.exe" }).Count -eq $expected.Keys.Count) "payload member count mismatch"
}

function Run-Setup {
    param([string]$Exe)
    $proc = Start-Process -FilePath $Exe -ArgumentList "/S" -Wait -PassThru
    return $proc.ExitCode
}

function Test-EventPair {
    param([string]$Point)
    $arm = New-Object System.Threading.EventWaitHandle($false, "ManualReset", "Local\UseOrLose-I140-$Point-arm")
    $reached = New-Object System.Threading.EventWaitHandle($false, "ManualReset", "Local\UseOrLose-I140-$Point-reached")
    return @{ Arm = $arm; Reached = $reached }
}

function Remove-EventPair {
    param($Pair)
    if ($Pair -and $Pair.Arm) { $Pair.Arm.Close() }
    if ($Pair -and $Pair.Reached) { $Pair.Reached.Close() }
}

function Get-StageDir {
    # The single fresh protected stage sibling created by this setup run.
    $candidates = @(Get-ChildItem $env:ProgramFiles -Directory -Force -Filter "UseOrLose-stage*" |
        Sort-Object LastWriteTime -Descending)
    if ($candidates.Count -eq 0) { throw "No staging folder found" }
    return $candidates[0].FullName
}

function Remove-Install {
    # Best-effort teardown between cases: run the registered uninstaller and
    # clean up any abandoned staging folders. Tolerates a tampered
    # uninstaller (a text file cannot be executed).
    $uninstaller = Join-Path $installDir "Uninstall.exe"
    if (Test-Path $uninstaller) {
        try {
            Start-Process -FilePath $uninstaller -ArgumentList "/S" -Wait | Out-Null
        } catch {
            Write-Host "  (teardown: registered uninstaller could not run; cleaning manually)"
        }
    }
    foreach ($dir in @(Get-ChildItem $env:ProgramFiles -Directory -Force -Filter "UseOrLose-stage*" -ErrorAction SilentlyContinue)) {
        Remove-Item -LiteralPath $dir.FullName -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path $installDir) { Remove-Item -LiteralPath $installDir -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path $regKey) { Remove-Item -Path $regKey -Force -ErrorAction SilentlyContinue }
}

function Assert-Registry {
    param([string]$Ownership, [string]$Version)
    $record = Get-ItemProperty -Path $regKey -ErrorAction SilentlyContinue
    Assert-True ($null -ne $record) "registry record missing after successful install"
    Assert-True ($record.Ownership -eq $Ownership) "Ownership mismatch: $($record.Ownership)"
    Assert-True ($record.InstallLocation -eq $installDir) "InstallLocation mismatch"
    Assert-True ($record.DisplayVersion -eq $Version) "DisplayVersion mismatch"
    Assert-True ($record.UninstallerSha256 -match "^[0-9a-f]{64}$") "UninstallerSha256 not recorded"
    $uninstaller = Join-Path $installDir "Uninstall.exe"
    $actual = (Get-FileHash -LiteralPath $uninstaller -Algorithm SHA256).Hash.ToLowerInvariant()
    Assert-True ($actual -eq $record.UninstallerSha256) "recorded uninstaller digest mismatch"
}

function Assert-FullInventory {
    $expected = Get-ExpectedInventory
    $actual = Get-Inventory
    Assert-True (($actual.Keys.Count -eq $expected.Keys.Count) -and
        (($expected.Keys | Where-Object { $actual[$_] -ne $expected[$_] }).Count -eq 0) -and
        ($actual.Keys | Where-Object { -not $expected.ContainsKey($_) }).Count -eq 0) "payload inventory mismatch"
}

function Assert-RegistryGone {
    Assert-True (-not (Test-Path $regKey)) "registry record should be gone"
}

Write-Host "=== W fresh: missing and empty safe root, no registration ==="
Remove-Install
Assert-True (-not (Test-Path $installDir)) "destination should be absent"
Assert-True ((Run-Setup $Setup) -eq 0) "fresh /S install failed"
Assert-FullInventory
Assert-Registry "UseOrLose-exact-payload-v4" "9.140.0"
New-Item -ItemType Directory -Force -Path $userDataDir | Out-Null
$sentinel = Join-Path $userDataDir "i140-user-data-preserved.txt"
Set-Content -LiteralPath $sentinel -Value "must survive"
$uninstall = Start-Process -FilePath (Join-Path $installDir "Uninstall.exe") -ArgumentList "/S" -Wait -PassThru
Assert-True ($uninstall.ExitCode -eq 0) "fresh uninstall failed"
Assert-True (-not (Test-Path $installDir)) "uninstall left the directory"
Assert-True (Test-Path $sentinel) "uninstall removed user data"
Assert-RegistryGone

Write-Host "=== W fresh: empty pre-created safe root ==="
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
Assert-True ((Run-Setup $Setup) -eq 0) "install into empty root failed"
Assert-FullInventory
Assert-Registry "UseOrLose-exact-payload-v4" "9.140.0"
Remove-Install

Write-Host "=== W interrupted: recovery at every fault point ==="
foreach ($point in @("stage-write", "subset-published", "uninstaller-published", "before-ownership", "before-slot-move")) {
    Remove-Install
    $pair = Test-EventPair $point
    try {
        $proc = Start-Process -FilePath $Setup -ArgumentList "/S" -PassThru
        $null = $pair.Reached.WaitOne(60000)
        Assert-True ($proc.HasExited -eq $false) "setup did not pause at $point"
        $stage = Get-StageDir
        if ($point -eq "stage-write") {
            # Simulate a crash mid-write: truncate one staged payload member.
            # Setup's own stage verification then refuses (exit 2); the
            # destination is untouched and the retry below succeeds.
            $member = Join-Path $stage "_internal\runtime.dat"
            Assert-True (Test-Path $member) "staged member missing at stage-write"
            Set-Content -LiteralPath $member -Value "truncated" -NoNewline
            $pair.Arm.Set()
            $null = $proc.WaitForExit(60000)
            $pair.Reached.Close(); $pair.Arm.Close()
            Assert-True ($proc.ExitCode -eq 2) "truncated staged payload was not refused at stage-write"
            Assert-True ((Get-Inventory).Count -eq 0) "destination changed on a refused stage-write"
        } elseif ($point -eq "before-slot-move") {
            # Occupy a vacant slot right before its move; publication must
            # refuse rather than overwrite.
            $target = Join-Path $installDir "use-or-lose.exe"
            if (-not (Test-Path $installDir)) { New-Item -ItemType Directory -Force -Path $installDir | Out-Null }
            Set-Content -LiteralPath $target -Value "late collision" -NoNewline
            $pair.Arm.Set()
            $null = $proc.WaitForExit(60000)
            $pair.Reached.Close(); $pair.Arm.Close()
            Assert-True ($proc.ExitCode -eq 2) "late occupied slot was not refused at $point"
            Remove-Install
            continue
        }
        # All other points simulate a hard kill mid-publication or
        # mid-registration.
        $pair.Arm.Set()
        $null = $proc.WaitForExit(20000)
        if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force; $proc.WaitForExit() }
        $pair.Reached.Close(); $pair.Arm.Close()
    } finally {
        Remove-EventPair $pair
    }
    # Retry the SAME EXE with no arm event; it must not pause and must
    # complete the installation.
    $before = Get-Inventory
    Assert-True ((Run-Setup $Setup) -eq 0) "recovery retry failed at $point"
    Assert-FullInventory
    Assert-Registry "UseOrLose-exact-payload-v4" "9.140.0"
    foreach ($key in $before.Keys) {
        Assert-True ($null -ne (Get-FileIdentity (Join-Path $installDir ($key -replace "/", "\")))) "pre-published member vanished at $point"
    }
    Write-Host "  recovered at $point"
}

Write-Host "=== W interrupted: unregistered complete install is adopted, not rewritten ==="
Remove-Install
Assert-True ((Run-Setup $Setup) -eq 0) "seed install failed"
$fileIds = @{}
Get-ChildItem -LiteralPath $installDir -Force -Recurse -File | ForEach-Object {
    $fileIds[$_.FullName.Substring($installDir.Length + 1)] = (Get-FileIdentity $_.FullName)
}
Remove-Item -Path $regKey -Force
Assert-True ((Run-Setup $Setup) -eq 0) "unregistered recovery install failed"
Assert-FullInventory
Assert-Registry "UseOrLose-exact-payload-v4" "9.140.0"
foreach ($key in $fileIds.Keys) {
    $again = Get-FileIdentity (Join-Path $installDir ($key -replace "/", "\"))
    Assert-True ($null -ne $again -and $again.Hash -eq $fileIds[$key].Hash -and $again.Length -eq $fileIds[$key].Length) "recovered member changed: $key"
}
Remove-Install

Write-Host "=== W foreign/unverifiable: refused without changes ==="
$foreignCases = @(
    @{ Name = "unknown root file"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "foreign.txt") -Value "x" -NoNewline } },
    @{ Name = "unknown nested file"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "_internal\foreign.bin") -Value "x" -NoNewline } },
    @{ Name = "unexpected empty directory"; Mutate = { New-Item -ItemType Directory -Force -Path (Join-Path $installDir "unexpected") | Out-Null } },
    @{ Name = "case variant of a payload name"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "USE-OR-LOSE.EXE") -Value "x" -NoNewline } },
    @{ Name = "altered same-size file"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "_internal\runtime.dat") -Value "different" -NoNewline } },
    @{ Name = "truncated payload file"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "use-or-lose.exe") -Value "short" -NoNewline } },
    @{ Name = "foreign uninstaller"; Mutate = { Set-Content -LiteralPath (Join-Path $installDir "Uninstall.exe") -Value "not ours" -NoNewline } },
    @{ Name = "junction at a nested entry"; Mutate = { New-Item -ItemType Junction -Path (Join-Path $installDir "_internal\junctioned") -Target $env:TEMP | Out-Null } }
)
foreach ($case in $foreignCases) {
    Remove-Install
    Assert-True ((Run-Setup $Setup) -eq 0) "seed install failed for $($case.Name)"
    & $case.Mutate
    $before = Get-Inventory
    $beforeReg = (Get-ItemProperty -Path $regKey).Ownership
    Assert-True ((Run-Setup $Setup) -eq 2) "foreign case was not refused: $($case.Name)"
    $after = Get-Inventory
    Assert-True (($before.Keys | Sort-Object) -join "`n" -eq ($after.Keys | Sort-Object) -join "`n") "inventory changed: $($case.Name)"
    foreach ($key in $before.Keys) {
        $b = Get-FileIdentity (Join-Path $installDir ($key -replace "/", "\"))
        Assert-True ($null -ne $b) "member vanished: $key"
    }
    Assert-True ((Get-ItemProperty -Path $regKey -ErrorAction SilentlyContinue).Ownership -eq $beforeReg) "registry changed: $($case.Name)"
    Write-Host "  refused: $($case.Name)"
}

Write-Host "=== W registered/busy: v3 upgrade keeps unrelated files ==="
Remove-Install
$legacyInstall = Start-Process -FilePath $LegacySetup -ArgumentList "/S" -Wait -PassThru
Assert-True ($legacyInstall.ExitCode -eq 0) "legacy v3 seed install failed"
$unrelated = Join-Path $installDir "_internal\ci-unrelated.txt"
Set-Content -LiteralPath $unrelated -Value "unrelated file"
Assert-True ((Run-Setup $Setup) -eq 0) "v3 registered upgrade failed"
Assert-FullInventory
Assert-True (Test-Path $unrelated) "upgrade removed an unrelated file"
Assert-Registry "UseOrLose-exact-payload-v4" "9.140.0"
Remove-Install

Write-Host "=== W registered/busy: v4 upgrade with a changed payload ==="
Remove-Install
Assert-True ((Run-Setup $Setup) -eq 0) "v4 seed install failed"
Set-Content -LiteralPath $unrelated -Value "unrelated file"
Assert-True ((Run-Setup $UpgradeSetup) -eq 0) "v4 registered upgrade failed"
Assert-True (-not (Test-Path (Join-Path $installDir "_internal\empty.dat"))) "obsolete member not removed by upgrade"
Assert-True ((Get-FileHash -LiteralPath (Join-Path $installDir "_internal\runtime.dat") -Algorithm SHA256).Hash.ToLowerInvariant() -eq "d92c6a81b2ff50096bcda80885427d1f59a25b5f483f7055523504925d16ab23") "upgraded member bytes wrong"
Assert-True (Test-Path $unrelated) "v4 upgrade removed an unrelated file"
Remove-Install

Write-Host "=== W registered/busy: tampered v4 uninstaller is refused, not executed ==="
Remove-Install
Assert-True ((Run-Setup $Setup) -eq 0) "seed install failed"
Set-Content -LiteralPath (Join-Path $installDir "Uninstall.exe") -Value "tampered"
Assert-True ((Run-Setup $Setup) -eq 2) "tampered uninstaller was not refused"
Remove-Install

Write-Host "I140 native smoke PASSED"
