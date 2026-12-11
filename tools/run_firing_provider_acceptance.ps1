# Firing-, grenade-, melee-, primary-attack-, secondary-attack-, block- and
# dodge- and dash-provider acceptance (R3 S5, R4 S6) in a real Unity Editor.
#
# Creates a clean Unity project, installs the Unity Test Framework, emits the
# acceptance sources from canonical Python/templates
# (tools/generate_firing_provider_acceptance.py), compiles them, then runs the
# Play Mode tests in tests/unity_firing_provider/. These proof markers must
# appear: the R3 provider's FIRING_PROVIDER_SHARED_GATE_PASS,
# FIRING_PROVIDER_POOL_PASS and FIRING_PROVIDER_NO_PROVIDER_PASS; the Slice 4
# firearm adapter's FIREARM_FALLBACK_PASS, FIREARM_ANIM_EVENT_PASS and
# FIREARM_INCOMPATIBLE_PASS; R4's RELOAD_PROVIDER_NO_PROVIDER_PASS plus one
# RELOAD_PROVIDER_VARIANT_PASS for every reload shooter the generator names, and
# CYCLE_WEAPON_PROVIDER_NO_PROVIDER_PASS plus one
# CYCLE_WEAPON_PROVIDER_VARIANT_PASS for every cycle shooter it names,
# GRENADE_PROVIDER_NO_PROVIDER_PASS plus one GRENADE_PROVIDER_VARIANT_PASS for
# every grenade thrower it names, MELEE_PROVIDER_NO_PROVIDER_PASS plus one
# MELEE_PROVIDER_VARIANT_PASS for every melee attacker it names,
# PRIMARY_ATTACK_PROVIDER_NO_PROVIDER_PASS plus one
# PRIMARY_ATTACK_PROVIDER_VARIANT_PASS for every puncher it names, and
# SECONDARY_ATTACK_PROVIDER_NO_PROVIDER_PASS plus one
# SECONDARY_ATTACK_PROVIDER_VARIANT_PASS for every kicker it names, and
# BLOCK_PROVIDER_NO_PROVIDER_PASS and BLOCK_PROVIDER_DODGING_PASS plus one
# BLOCK_PROVIDER_VARIANT_PASS for every blocker it names, and
# DODGE_PROVIDER_NO_PROVIDER_PASS plus one DODGE_PROVIDER_VARIANT_PASS for
# every dodger it names, and DASH_PROVIDER_NO_PROVIDER_PASS plus one
# DASH_PROVIDER_VARIANT_PASS for every dasher it names; and
# the entity triggers' ENTITY_TRIGGER_UNTOUCHED_PASS,
# ENTITY_TRIGGER_RIGIDBODY_CONTACT_PASS, ENTITY_TRIGGER_CHARACTER_CONTACT_PASS and
# ENTITY_TRIGGER_UNTAGGED_PASS (a collect sequence runs on Player contact from
# either player body, never at spawn, and Despawn self removes its host).
#
#   pwsh -File tools/run_firing_provider_acceptance.ps1 [-Editor <Unity.exe>]
#
# The Editor defaults to config.yaml component_api.unity_editor, the install
# the Roslyn reference profile already compiles against.
param(
    [string]$Editor = "",
    [string]$AcceptanceRoot = "I:\UnityAcceptance"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-UnityEditor {
    param(
        [Parameter(Mandatory = $true)][string]$EditorPath,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $EditorPath
    $startInfo.UseShellExecute = $false
    foreach ($argument in $Arguments) { $startInfo.ArgumentList.Add($argument) }
    $process = [System.Diagnostics.Process]::Start($startInfo)
    if ($null -eq $process) { throw "Unity Editor process did not start." }
    $process.WaitForExit()
    return $process.ExitCode
}

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { $python = "python" }
Remove-Item Env:SKETCHFAB_API_TOKEN -ErrorAction SilentlyContinue

if (-not $Editor) {
    $hubRoot = & $python -c @"
import yaml, pathlib
cfg = yaml.safe_load(pathlib.Path(r'$repo\config.yaml').read_text(encoding='utf-8')) or {}
print((cfg.get('component_api') or {}).get('unity_editor') or '')
"@
    if (-not $hubRoot) { throw "config.yaml has no component_api.unity_editor; pass -Editor." }
    $Editor = Join-Path $hubRoot.Trim() "Editor\Unity.exe"
}
if (-not (Test-Path -LiteralPath $Editor)) { throw "Unity Editor not found: $Editor" }

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Path $AcceptanceRoot -Force | Out-Null
$name = "FiringProvider_$stamp"
$projectPath = Join-Path $AcceptanceRoot $name
$createLog = Join-Path $AcceptanceRoot "$name-create.log"
$packageLog = Join-Path $AcceptanceRoot "$name-packages.log"
$compileLog = Join-Path $AcceptanceRoot "$name-compile.log"
$playLog = Join-Path $AcceptanceRoot "$name-playmode.log"
$testResults = Join-Path $AcceptanceRoot "$name-playmode.xml"

$createExit = Invoke-UnityEditor -EditorPath $Editor -Arguments @(
    "-batchmode", "-quit", "-createProject", $projectPath, "-logFile", $createLog)
if ($createExit -ne 0) { throw "Unity project creation failed. Exit=$createExit Log=$createLog" }

# The shared slice-2 bootstrap adds com.unity.test-framework through UPM.
$bootstrapDir = Join-Path $projectPath "Assets\Editor\ProjectBootstrap"
New-Item -ItemType Directory -Path $bootstrapDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $repo "tests\unity_projectile_slice2\PackageInstaller.cs") `
    -Destination $bootstrapDir -Force
$packageExit = Invoke-UnityEditor -EditorPath $Editor -Arguments @(
    "-batchmode", "-projectPath", $projectPath, "-executeMethod",
    "ProjectBootstrap.PackageInstaller.Install", "-logFile", $packageLog)
if ($packageExit -ne 0) { throw "Unity Test Framework installation failed. Exit=$packageExit Log=$packageLog" }

Push-Location $repo
try {
    $emission = @(& $python tools/generate_firing_provider_acceptance.py $projectPath)
    if ($LASTEXITCODE -ne 0) { throw "Deterministic firing-provider emission failed." }
}
finally { Pop-Location }
$reloadLine = $emission | Where-Object { $_ -like "reload_shooters=*" } | Select-Object -Last 1
if (-not $reloadLine) { throw "The emission named no reload shooters." }
$reloadShooters = @($reloadLine.Substring("reload_shooters=".Length).Split(",") |
    Where-Object { $_ })
if ($reloadShooters.Count -eq 0) { throw "The emission named no reload shooters." }
$cycleLine = $emission | Where-Object { $_ -like "cycle_shooters=*" } | Select-Object -Last 1
if (-not $cycleLine) { throw "The emission named no cycle shooters." }
$cycleShooters = @($cycleLine.Substring("cycle_shooters=".Length).Split(",") |
    Where-Object { $_ })
if ($cycleShooters.Count -eq 0) { throw "The emission named no cycle shooters." }
$grenadeLine = $emission | Where-Object { $_ -like "grenade_shooters=*" } | Select-Object -Last 1
if (-not $grenadeLine) { throw "The emission named no grenade throwers." }
$grenadeShooters = @($grenadeLine.Substring("grenade_shooters=".Length).Split(",") |
    Where-Object { $_ })
if ($grenadeShooters.Count -eq 0) { throw "The emission named no grenade throwers." }
$meleeLine = $emission | Where-Object { $_ -like "melee_attackers=*" } | Select-Object -Last 1
if (-not $meleeLine) { throw "The emission named no melee attackers." }
$meleeAttackers = @($meleeLine.Substring("melee_attackers=".Length).Split(",") |
    Where-Object { $_ })
if ($meleeAttackers.Count -eq 0) { throw "The emission named no melee attackers." }
$primaryLine = $emission | Where-Object { $_ -like "primary_punchers=*" } | Select-Object -Last 1
if (-not $primaryLine) { throw "The emission named no punchers." }
$primaryPunchers = @($primaryLine.Substring("primary_punchers=".Length).Split(",") |
    Where-Object { $_ })
if ($primaryPunchers.Count -eq 0) { throw "The emission named no punchers." }
$secondaryLine = $emission | Where-Object { $_ -like "secondary_kickers=*" } | Select-Object -Last 1
if (-not $secondaryLine) { throw "The emission named no kickers." }
$secondaryKickers = @($secondaryLine.Substring("secondary_kickers=".Length).Split(",") |
    Where-Object { $_ })
if ($secondaryKickers.Count -eq 0) { throw "The emission named no kickers." }
$blockLine = $emission | Where-Object { $_ -like "block_blockers=*" } | Select-Object -Last 1
if (-not $blockLine) { throw "The emission named no blockers." }
$blockBlockers = @($blockLine.Substring("block_blockers=".Length).Split(",") |
    Where-Object { $_ })
if ($blockBlockers.Count -eq 0) { throw "The emission named no blockers." }
$dodgeLine = $emission | Where-Object { $_ -like "dodge_dodgers=*" } | Select-Object -Last 1
if (-not $dodgeLine) { throw "The emission named no dodgers." }
$dodgeDodgers = @($dodgeLine.Substring("dodge_dodgers=".Length).Split(",") |
    Where-Object { $_ })
if ($dodgeDodgers.Count -eq 0) { throw "The emission named no dodgers." }
$dashLine = $emission | Where-Object { $_ -like "dash_dashers=*" } | Select-Object -Last 1
if (-not $dashLine) { throw "The emission named no dashers." }
$dashDashers = @($dashLine.Substring("dash_dashers=".Length).Split(",") |
    Where-Object { $_ })
if ($dashDashers.Count -eq 0) { throw "The emission named no dashers." }

$runtimeDir = Join-Path $projectPath "Assets\FiringProviderAcceptance"
Copy-Item -LiteralPath (Join-Path $repo "tests\unity_firing_provider\FiringProvider.Runtime.asmdef") `
    -Destination $runtimeDir -Force
$playTestDir = Join-Path $projectPath "Assets\Tests\PlayMode"
New-Item -ItemType Directory -Path $playTestDir -Force | Out-Null
foreach ($file in @("FiringProvider.PlayModeTests.asmdef", "FiringProviderPlayModeTests.cs",
                   "FirearmAdapterPlayModeTests.cs", "ReloadProviderPlayModeTests.cs",
                   "CycleWeaponProviderPlayModeTests.cs", "GrenadeProviderPlayModeTests.cs",
                   "MeleeProviderPlayModeTests.cs", "PrimaryAttackProviderPlayModeTests.cs",
                   "SecondaryAttackProviderPlayModeTests.cs", "BlockProviderPlayModeTests.cs",
                   "DodgeProviderPlayModeTests.cs", "DashProviderPlayModeTests.cs",
                   "EntityTriggerPlayModeTests.cs")) {
    Copy-Item -LiteralPath (Join-Path $repo "tests\unity_firing_provider\$file") `
        -Destination $playTestDir -Force
}

$compileExit = Invoke-UnityEditor -EditorPath $Editor -Arguments @(
    "-batchmode", "-nographics", "-quit", "-projectPath", $projectPath, "-logFile", $compileLog)
if ($compileExit -ne 0) { throw "Generated project compilation failed. Exit=$compileExit Log=$compileLog" }
$compileErrors = Select-String -Path $compileLog -Pattern "error CS\d+|Scripts have compiler errors"
if ($compileErrors) { throw "Generated project contains C# errors. Log=$compileLog" }

$playExit = Invoke-UnityEditor -EditorPath $Editor -Arguments @(
    "-batchmode", "-nographics", "-runTests", "-projectPath", $projectPath,
    "-testPlatform", "PlayMode", "-testFilter",
    "FiringProviderPlayModeTests;FirearmAdapterPlayModeTests;ReloadProviderPlayModeTests;CycleWeaponProviderPlayModeTests;GrenadeProviderPlayModeTests;MeleeProviderPlayModeTests;PrimaryAttackProviderPlayModeTests;SecondaryAttackProviderPlayModeTests;BlockProviderPlayModeTests;DodgeProviderPlayModeTests;DashProviderPlayModeTests;EntityTriggerPlayModeTests",
    "-testResults", $testResults, "-logFile", $playLog)
if (-not (Test-Path -LiteralPath $testResults)) {
    throw "Unity produced no Play Mode results. Exit=$playExit Log=$playLog"
}
[xml]$results = Get-Content -Raw -LiteralPath $testResults
$run = $results."test-run"
# 3 R3 + 3 Slice 4 cases, one R4 case per reload shooter plus no-provider, one
# per cycle shooter plus no-provider, one per grenade thrower plus no-provider,
# one per melee attacker plus no-provider, one per puncher plus no-provider,
# one per kicker plus no-provider, one per blocker plus dodging and
# no-provider, one per dodger plus no-provider, one per dasher plus no-provider,
# then 4 entity-trigger cases.
$expectedPassed = 6 + $reloadShooters.Count + 1 + $cycleShooters.Count + 1 + $grenadeShooters.Count + 1 + $meleeAttackers.Count + 1 + $primaryPunchers.Count + 1 + $secondaryKickers.Count + 1 + $blockBlockers.Count + 2 + $dodgeDodgers.Count + 1 + $dashDashers.Count + 1 + 4
if ($playExit -ne 0 -or [int]$run.failed -ne 0 -or [int]$run.passed -lt $expectedPassed) {
    throw ("Firing-provider Play Mode tests failed. Exit=$playExit Passed=$($run.passed) " +
        "Failed=$($run.failed) Log=$playLog Results=$testResults")
}
$markers = @("FIRING_PROVIDER_SHARED_GATE_PASS", "FIRING_PROVIDER_POOL_PASS",
             "FIRING_PROVIDER_NO_PROVIDER_PASS", "FIREARM_FALLBACK_PASS",
             "FIREARM_ANIM_EVENT_PASS", "FIREARM_INCOMPATIBLE_PASS",
             "RELOAD_PROVIDER_NO_PROVIDER_PASS", "CYCLE_WEAPON_PROVIDER_NO_PROVIDER_PASS",
             "GRENADE_PROVIDER_NO_PROVIDER_PASS", "MELEE_PROVIDER_NO_PROVIDER_PASS",
             "PRIMARY_ATTACK_PROVIDER_NO_PROVIDER_PASS",
             "SECONDARY_ATTACK_PROVIDER_NO_PROVIDER_PASS",
             "BLOCK_PROVIDER_NO_PROVIDER_PASS", "BLOCK_PROVIDER_DODGING_PASS",
             "DODGE_PROVIDER_NO_PROVIDER_PASS", "DASH_PROVIDER_NO_PROVIDER_PASS",
             "ENTITY_TRIGGER_UNTOUCHED_PASS",
             "ENTITY_TRIGGER_RIGIDBODY_CONTACT_PASS", "ENTITY_TRIGGER_CHARACTER_CONTACT_PASS",
             "ENTITY_TRIGGER_UNTAGGED_PASS")
$proof = @(Select-String -Path $testResults -Pattern (($markers + "RELOAD_PROVIDER_VARIANT_PASS" +
        "CYCLE_WEAPON_PROVIDER_VARIANT_PASS" + "GRENADE_PROVIDER_VARIANT_PASS" +
        "MELEE_PROVIDER_VARIANT_PASS" + "PRIMARY_ATTACK_PROVIDER_VARIANT_PASS" +
        "SECONDARY_ATTACK_PROVIDER_VARIANT_PASS" + "BLOCK_PROVIDER_VARIANT_PASS" +
        "DODGE_PROVIDER_VARIANT_PASS" + "DASH_PROVIDER_VARIANT_PASS") -join "|") |
    ForEach-Object { $_.Line.Trim() })
foreach ($marker in $markers) {
    if (-not ($proof | Where-Object { $_ -match $marker })) {
        throw "Missing runtime proof record $marker. Results=$testResults"
    }
}
foreach ($shooter in $reloadShooters) {
    $pattern = "RELOAD_PROVIDER_VARIANT_PASS shooter=$shooter "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for reload shooter $shooter. Results=$testResults"
    }
}
foreach ($shooter in $cycleShooters) {
    $pattern = "CYCLE_WEAPON_PROVIDER_VARIANT_PASS shooter=$shooter "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for cycle shooter $shooter. Results=$testResults"
    }
}
foreach ($thrower in $grenadeShooters) {
    $pattern = "GRENADE_PROVIDER_VARIANT_PASS thrower=$thrower "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for grenade thrower $thrower. Results=$testResults"
    }
}
foreach ($attacker in $meleeAttackers) {
    $pattern = "MELEE_PROVIDER_VARIANT_PASS attacker=$attacker "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for melee attacker $attacker. Results=$testResults"
    }
}
foreach ($puncher in $primaryPunchers) {
    $pattern = "PRIMARY_ATTACK_PROVIDER_VARIANT_PASS puncher=$puncher "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for puncher $puncher. Results=$testResults"
    }
}
foreach ($kicker in $secondaryKickers) {
    $pattern = "SECONDARY_ATTACK_PROVIDER_VARIANT_PASS kicker=$kicker "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for kicker $kicker. Results=$testResults"
    }
}
foreach ($blocker in $blockBlockers) {
    $pattern = "BLOCK_PROVIDER_VARIANT_PASS blocker=$blocker "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for blocker $blocker. Results=$testResults"
    }
}
foreach ($dodger in $dodgeDodgers) {
    $pattern = "DODGE_PROVIDER_VARIANT_PASS dodger=$dodger "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for dodger $dodger. Results=$testResults"
    }
}

foreach ($dasher in $dashDashers) {
    $pattern = "DASH_PROVIDER_VARIANT_PASS dasher=$dasher "
    if (-not ($proof | Where-Object { $_.Contains($pattern) })) {
        throw "Missing runtime proof record for dasher $dasher. Results=$testResults"
    }
}

$global:FiringProviderAcceptance = [pscustomobject]@{
    UnityEditor = $Editor
    GeneratedProject = $projectPath
    UnityCompileErrors = 0
    ReloadShooters = $reloadShooters -join ","
    CycleShooters = $cycleShooters -join ","
    GrenadeShooters = $grenadeShooters -join ","
    MeleeAttackers = $meleeAttackers -join ","
    PrimaryPunchers = $primaryPunchers -join ","
    SecondaryKickers = $secondaryKickers -join ","
    BlockBlockers = $blockBlockers -join ","
    DodgeDodgers = $dodgeDodgers -join ","
    DashDashers = $dashDashers -join ","
    PlayModePassed = [int]$run.passed
    PlayModeFailed = [int]$run.failed
    PlayModeLog = $playLog
    PlayModeResults = $testResults
    Proof = $proof
}
$global:FiringProviderAcceptance | Format-List
