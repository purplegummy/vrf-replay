$ErrorActionPreference = "Stop"
$dir = "data/replays/test0"
if (Test-Path $dir) { throw "Use a fresh export directory. See README for rebuilds." }
function Invoke-ReplayStep {
    $program, $parameters = $args
    & $program @parameters
    if ($LASTEXITCODE) { throw "Replay step failed: $program $parameters" }
}
Invoke-ReplayStep python @("tools/sample_assets.py")
Invoke-ReplayStep "./vendor/vrfkit.exe" @("export","samples/haven.vrf","--out",$dir,"--checkpoints")
foreach ($n in 'rounds','economy','ability_stats','damage_events','ability_lifecycle','kill_ledger','active_effects','spike_carrier','player_effects','gunfight_state','section_observations') {
  $ext = if ($n -in 'active_effects','spike_carrier','damage_events','rounds') {'parquet'} else {'json'}
  $name = if ($n -eq 'section_observations') {'sections'} else {$n}
  Invoke-ReplayStep python @("vendor/vrfkit/tools/extract_$n.py","--export",$dir,"--out","$dir/$name.$ext")
}
Invoke-ReplayStep python @("tools/replay_evidence.py",$dir)
Invoke-ReplayStep python @("tools/build_round_replay.py",$dir,"--match","haven")
