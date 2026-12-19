# Offline VRF audit · 18 December 2026

**Use movement for exploratory reconstruction. Keep coaching labels and model training on hold.** Three local files, one per map, give internal consistency checks. No synchronized recording or authoritative server trace was used. No game client was launched.

| Measure | A · Triad | B · Duality | C · Bonsai |
|---|---:|---:|---:|
| Replay branch | 13.11 | 13.11 | 12.11 |
| Rounds with a winner / starts | 22/22 | 16/16 | 24/24 |
| Player movement rows | 1,956,817 | 1,711,492 | 2,411,038 |
| Other movement rows excluded | 171,703 | 93,744 | 276,653 |
| Short single-tick rate (Hz) | 127.620 | 127.862 | 127.799 |
| Adjacent samples at same ms | 14,774 | 7,731 | 14,142 |
| Gaps over 100 ms | 262 | 204 | 300 |
| Longest gap (s) | 76.743 | 100.524 | 91.698 |
| Death markers / fatal player hits | 169/169 | 107/107 | 184/184 |
| Max chronological time difference (ms) | 12 | 14 | 19 |
| KillData pairs / deaths | 169/169 | 106/107 | unsupported |
| Both players identified / damage rows | 939/2,033 | 379/814 | 622/1,572 |
| Plants / defuses / explosions | 12/3/0 | 6/2/1 | 14/4/1 |
| Player-round economy snapshots | 210/220 | 150/160 | 230/240 |
| Player-linked cast records | 518 | 330 | 633 |
| Player-linked ability objects / candidates | 933/1,067 | 666/708 | 1,001/1,133 |
| Smoke screen translation fields | 88 | 23 | 0 |

## What the checks establish

- **Identity and movement.** Each file contains ten subjects, ten associated body IDs, ten character class links and finite XYZ, velocity, yaw and pitch values. Public agent names and team assignments still need independent checks. Filter by manifest identity before calculating positions. Preserve body, replay ms and movement tick together. Rate is 1,000 divided by mean elapsed ms for one-tick increments lasting 1–15 ms. Gaps include possible deaths and downtime. Never assume a complete 128 Hz timeline or carry positions across long gaps.
- **Cross-check on A.** All 1,942,043 C# player rows matched unique Rust keys. Every component agreed within 0.01 native units or degrees after angle wrapping. All 14,774 additional Rust rows shared body and millisecond with a match. The implementations share ancestry. Common errors could survive this comparison.
- **Deaths and spike.** Sorted death and fatal-hit times agree closely. This test cannot distinguish simultaneous victims or confirm kill credit. Some damage records can refer to objects. All 32 plants had a planter position within the preceding 100 ms, with horizontal offsets up to 70.005 native units. Plant and player positions have different origins. Spike event counts alone cannot validate interactions.
- **Resources and utility.** All three final rounds lack economy snapshots. A cast record links to a subject, but coverage, slot meaning, phase-relative time and effect attribution need validation. Keep replication timestamps separate from action time. Object counts differ from casts. Smoke field occurrences cannot establish smoke volume or duration. Continuous health, shields, inventory, available charges and actual visibility remain unverified.
- **Information boundary.** Full-replay positions include hidden opponents. Keep them out of player-knowledge features. Separately validate geometry, occlusion, ally vision and cue timing before reasoning about information use. Later outcomes cannot establish what a player knew earlier.

## Parser review

1. [vrfkit](https://github.com/yakisoba0728/vrfkit/tree/9f6083acc043b5ed110a4385bd2d21b8de20efd4) v0.9.0 Windows release plus linked Python tools. All three exports reported zero malformed packets. The kill ledger explicitly refused 12.11. Preserve this as unavailable. Typed field coverage is a decoding metric, independent of correctness.
2. [ValorantReplayParser](https://github.com/michel-giehl/ValorantReplayParser/tree/c125de387c3d54da13f0fe7b6ede5b5877be63bf) built from source with .NET SDK 10.0.301, zero warnings or errors. Exported A. Only movement compared. The two NDJSON files alone use about 4.13 GB.
3. [ValorantWebReplayer](https://github.com/talhakoek/ValorantWebReplayer/blob/e06000065a0f9575e09a0d79d8f0915b53e00747/scripts/build-abilities.mjs) source review only. Its ability builder relies on a modified C# export, ranks actors by movement volume, infers teams from starting positions and uses proximity for ability team assignment. Treat these as heuristics.

## Reproduce in PowerShell from the repo root

The current machine has local exports A, B and C in test0 through test2. The optional replay dependency is already installed here. On a fresh checkout install with `.venv\Scripts\python.exe -m pip install -e ".[dev,replay]"`. Raw files and downloaded tooling are excluded from Git.

~~~powershell
$py = ".venv\Scripts\python.exe"
& $py tools/audit_replay.py data/replays/test0 --csharp data/replays/csharp/movement.ndjson
& $py tools/audit_replay.py data/replays/test1
& $py tools/audit_replay.py data/replays/test2
& $py -m pytest -q -p no:cacheprovider tests/test_replay_audit.py
~~~

For another permitted local file, use the linked source snapshots and v0.9.0 CLI in the paths below. Windows release ZIP SHA256 was `4dd0ca419ed2ee0fcee64abbda78d6cadb61b59dfb7b104543f617422d9e0638`. Use a fresh output directory for each export to prevent stale results.

~~~powershell
$file = Read-Host "Full path to the local VRF"
$dir = "data/replays/" + [guid]::NewGuid().ToString()
$tool = "data/replays/audit/vrfkit/vrfkit-main/tools"
& data/replays/audit/tool/vrfkit.exe export $file --out $dir --checkpoints
if ($LASTEXITCODE) { throw "VRF export failed" }
foreach ($n in 'rounds','economy','ability_stats','damage_events','ability_lifecycle','kill_ledger') {
  $ext = if ($n -in 'damage_events','rounds') {'parquet'} else {'json'}
  & $py "$tool/extract_$n.py" --export $dir --out "$dir/$n.$ext"
  if ($LASTEXITCODE -and $n -ne 'kill_ledger') { throw "Failed $n" }
  if ($LASTEXITCODE) { Write-Warning "Review kill ledger error before using any credit" }
}
& $py tools/audit_replay.py $dir
~~~

Optional second export with the same file and .NET 10 SDK.

~~~powershell
$cli = "data/replays/audit/ValorantReplayParser/ValorantReplayParser-main/src/CliReader"
$dotnet = "data/replays/audit/sdk/dotnet.exe"
& $dotnet build "$cli/CliReader.csproj" -c Release
& $dotnet "$cli/bin/Release/net10.0/CliReader.dll" export $file --output "$dir/csharp"
& $py tools/audit_replay.py $dir --csharp "$dir/csharp/movement.ndjson"
~~~

## Extended parser observations

The table above records the initial pass. The follow-up reads additional vrfkit tables and joins the underlying field references in `tools/replay_evidence.py`. Its local output is `review.json` in each export. Use these commands after the initial export with the same PowerShell variables.

~~~powershell
foreach ($n in 'active_effects','spike_carrier','player_effects','gunfight_state','section_observations') {
  $ext = if ($n -in 'active_effects','spike_carrier') {'parquet'} else {'json'}
  $name = if ($n -eq 'section_observations') {'sections'} else {$n}
  & $py "$tool/extract_$n.py" --export $dir --out "$dir/$name.$ext"
  if ($LASTEXITCODE) { throw "Failed $n" }
}
& $py tools/replay_evidence.py $dir
~~~

| Observation | A | B | C |
|---|---:|---:|---:|
| Player team links | 10 | 10 | unavailable |
| Absolute health section readings | 1,918 | 727 | 1,532 |
| Armor item section readings | 807 | 305 | 539 |
| Zero HP paired by body and ms with fatal damage | 169 | 107 | 184 |
| Equipment reports | 5,488 | 5,081 | 7,751 |
| Player-linked ammo writes | 5,041 | 3,685 | 4,942 |
| Temporary charge updates | 105 | 100 | 138 |
| Player blind updates | 26 | 35 | 0 |
| Player possession intervals | 39 | 31 | 45 |
| Smoke actor candidates excluding projectiles | 84 | 67 | 99 |

All 18 planted rounds in A and B matched the planter's decoded attacking team. AssignedTeamState links player states to BaseTeamState, whose TeamComponent references RedTeam or BlueTeam. Unresolved graphs stay unavailable. The body timeline assumes stable manifest identities as observed here. Reconnects need further work.

Use eligible absolute LifeResult values only. Shield, overheal and armor items remain distinct. HP and fatal damage share replay evidence, so matching is a consistency check. Damage attribution can persist after changing equipment. Among comparable hits, 1,465 used the last reported item and 342 differed, including 326 Hot Hands and 13 Paint Shells entries. Do not infer the currently held item from the damage source. Resource updates do not establish all charges or reloads. Blind updates need independent validation.

Separately ran vrfkit's map targeting, healing, rewards, match observations, input summaries, actor tracks and ground volumes. These exploratory artifacts are outside the viewer. Ground volumes returned 488 and 697 complete changed items on A and B. C rejected 24 records as an unvalidated build. These are dynamic area cells, insufficient for a complete static 3D collision map.

### Haven round 1 viewer

Run `.venv\Scripts\python.exe tools/build_round_replay.py data/replays/test0` from the project root. Open `data/replays/viewer/index.html` directly. Rebuilding uses the local [map](https://valorant-api.com/v1/maps) and [agent](https://valorant-api.com/v1/agents?isPlayableCharacter=true) JSON catalogs and their displayIcon PNGs saved under display names in data/replays. Generated HTML embeds everything and omits account identifiers.

The preview assumes the audited 13.11 Haven opener, one life per player, decoded teams and a planted spike. Chronological positions use the final sample per millisecond and shortest-turn yaw interpolation. For this round the longest observed gap while alive was 30 ms. Aim wedges ignore terrain and occlusion. Dashed lines connect kill participants. Phase 4 casts use seconds from buy end. Slot 3/4/5/9 labels use Grenade/Ability1/Ability2/Ultimate from the catalog, an interpretation still needing footage checks. S marks a smoke actor at its spawn position during its replication lifetime. No projectile trajectories, smoke geometry or player knowledge are implied.

### Full match viewer

After the extended extraction, run the following from the project root. The original preview stays at the root and the full match has its own directory with shared PNGs. Keep that directory together for offline use.

~~~powershell
& .venv\Scripts\python.exe tools/build_round_replay.py data/replays/test3 --match ascendant
& .venv\Scripts\python.exe tools/build_round_replay.py data/replays/test0 --link-match ascendant
~~~

The additional 13.11 Haven replay contains 23 rounds, 166 deaths and 440 phase 4 cast records. All 166 fatal hits paired with zero HP on body and millisecond. Round 8 and round 22 contain two deaths each for Clove. The viewer resumes the track at the positive HP reset between them. That time does not establish when the revived player can fight. Single deaths without a second death still assume elimination through round end. Missing plants are supported. Team scores are shown at the start of each round.

### Trade spacing review

The match builder also runs `tools/trade_review.py`. Open `round5.html?trade=0` or use Trade review in the full match. Compare links to round 17. The pair is highlighted during the four seconds before engagement. Review starts just before the earliest recorded hit in the final 2.5 seconds of the duel, capped at the death marker. This timing proxy cannot recover first visual contact.

The initial filter looks for a pair within 6 horizontal metres at both −4 and −3 seconds. At −3, −1.5 and just before contact the gap must increase, widening at least 5 m overall. The lead moves 7–18 m over three seconds and contributes at least 3 m to the final gap. Reject opposite movement and any living ally closer than 9 m at contact. Assume 100 world units per metre. Skip post-plant, contact after 85 seconds, missing samples, conflicting weapon evidence, recent ability use by either player, earlier damage involving the pair and another fight involving the partner during the duel.

Look for a return elimination on the same opponent within three seconds. Keep successful examples when the paired teammate secured it. Skip other teammates' trades, partial observation windows without a trade, and cases where allies hit the opponent without finishing. The thresholds are exploratory, chosen after inspecting this match. Two examples among 166 deaths are selected cases, not a measured mistake rate. The viewer shows both teams. No visibility, voice comms, intentional timing or blame is inferred. Validate on unseen matches with human reviewers before grading decisions.

### Spacing audit on local replays

Ran the unchanged spacing rule in `tools/audit_spacing.py` over the four original exports plus 51 more local exports. The latter used vrfkit export without checkpoints, then rounds, damage_events and ability_stats as above. Reproduce with `.venv\Scripts\python.exe tools/audit_spacing.py data/replays` on those exports. Audit order is test0–3 then trade-corpus/m3–53 in numeric order, chronological within matches. The batch adapter estimates sides using opening pistol ownership and original buyer team, requiring a 5/5 split and agreement with known planters. It aligns fatal damage and sorted death markers within 30 ms and checks the last reported held item. This adapter broadens coverage to older patches and can misattribute simultaneous kills or reconnects. It is separate from the viewer.

Of 55 files, 15 failed team checks, one failed death alignment and one lacked a complete roster or round timings. 38 matches yielded 751 rounds. The batch adapter dropped 84 rounds with repeat deaths or ambiguous/same-team eliminations, leaving 667 rounds, 4,814 death candidates and nine detections. The first two came from the match used for threshold design. Inspection below used four sampled positions, returns, nearby eliminations and available ability reports. Only the first two were also inspected in the interactive replay. No independent POV or voice communications were available.

| Replay and round | Pair | Gap in metres | Review note |
|---|---|---|---|
| test3 Haven 5 | Reyna / Skye | 2.8 → 12.3 | Skye stayed near the starting area. Cypher reported a reveal on Reyna 4.1 s earlier. Check timing and the second angle. |
| test3 Haven 17 | Reyna / Jett | 2.1 → 12.1 | Sova reveal before the death. Jett returned the kill in 2.36 s. |
| m20 Ascent 9 | Reyna / Miks | 2.9 → 13.8 | Miks changed direction, traded in 2.72 s and died almost immediately. The return alone says little about the cost. |
| m27 Pearl 13 | Brimstone / Fade | 4.4 → 10.0 | Fade reversed course. Jett killed Neon less than a second earlier. Possible response to the first duel. |
| m33 Breeze 7 | Phoenix / Clove | 5.4 → 13.0 | Phoenix kept moving while Clove stayed back. Check entry intent and the corner. |
| m36 Haven 1 | Breach / Neon | 5.0 → 10.6 | Both advanced on offset lines. A crossfire could justify this gap. |
| m39 Ascent 22 | Reyna / Miks | 1.9 → 14.2 | Paths diverged during another elimination. Check whether Miks had a separate task. |
| m41 Haven 1 | Neon / Clove | 3.0 → 12.8 | Early split in different directions, possibly planned. |
| m48 Breeze 20 | Viper / Reyna | 2.5 → 11.0 | Reyna stopped while Viper continued. Check a hold versus a missed follow. |

41 more examples are needed to reach 50. This death-conditioned sample cannot evaluate winners or estimate avoidable isolation. Keep it as the baseline when comparing a future outcome-independent detector and support-time estimator.

### Vision evidence

Select a portrait and open Vision. The optional query `?vision=Sova` on round 17 opens a linked example. The 2D model uses a nominal 103° horizontal fan, opaque boundaries from the Haven radar alpha mask, and approximate 4 m smoke disks during actor lifetimes. Overview cones stop at 18 m for legibility. The selected player's full-range estimate samples opponents every 100 ms. Height, pitch, doors, boxes, scopes, smoke edges, flashes and other impairments can change actual visibility. At death markers for 159 eliminations with six common guns in test3, 159 targets passed the 2D check without smoke and 139 with smoke. This is a geometric sanity check. Blind kills, penetration and false positives prevent interpreting it as accuracy.

Vision also lists target-linked ability statistics and the separate replay override intervals reconstructed from indexed child writes and their parent array length. A stat can summarize multiple targets at one time. Exclude invalid phase-relative times. A reveal link requires the same affected opponent and observer team within one second. It is tentative. Never infer duration from the stat, treat unlinked overrides as a specific ability, or assume a player noticed an enemy. Example in round 17: a Sova report at 17.276 s lists both targets. Sova's override for Reyna runs 17.275–18.290 s and Jett's runs 17.729–18.736 s.

## Next evidence needed

Use a synchronized recording from the same match to verify a preselected sample of positions, view directions, shots, deaths and utility in live rounds, including crowded fights. Separate live gaps from downtime. Check omissions as well as false positives. No model fitting yet.

[Riot's VALORANT policy](https://developer.riotgames.com/docs/valorant) requires registration for player-facing products even without official APIs and describes opt-in through Riot Sign On. [Riot's terms](https://www.riotgames.com/en/terms-of-service) restrict reverse engineering. No express authorization for this parsing or ML use was established. Seek written clarification about offline decoding, other players' data, retention and training before scaling or offering a service.
