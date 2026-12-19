# VRF Replay

Offline post-game analysis of a VALORANT replay. This standalone repository contains the viewer, extraction adapters, audits, tests and a 22-round Haven viewer export with account identifiers removed. Raw VRFs are excluded. No game client is needed. Unofficial project, unaffiliated with Riot Games.

## Run the included replay

Open **demo/index.html** in a browser, or run **python -m http.server 8779 --bind 127.0.0.1 --directory demo** and visit http://127.0.0.1:8779/. Use the player selector to open personal trade reviews. The demo is self-contained and does not require the parser. Artwork from [Valorant-API](https://valorant-api.com/). All game assets belong to their respective owners.

## Optional Windows setup for rebuilding

Supply your own compatible 13.11 Haven file at **samples/haven.vrf** locally. The asset helper covers the demo roster. Add missing agent portraits for other compositions. The supplied HTML cannot be converted back into a VRF.


Use Python 3.11+ and PowerShell. Place the Windows [vrfkit v0.9.0](https://github.com/yakisoba0728/vrfkit/releases/tag/v0.9.0) executable at **vendor/vrfkit.exe**. The tool and its Python scripts are separate dependencies. The asset step fetches static artwork and catalogs from [Valorant-API](https://valorant-api.com/). It sends no replay data. Allow several GB for local exports.

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
git clone https://github.com/yakisoba0728/vrfkit.git vendor/vrfkit
git -C vendor/vrfkit checkout 9f6083acc043b5ed110a4385bd2d21b8de20efd4
python -m pytest -q
node tests/check_sight.cjs
.\build-sample.ps1
python -m http.server 8779 --bind 127.0.0.1 --directory data/replays/viewer/haven
~~~

Open http://127.0.0.1:8779/ and choose your agent and current side in **Who are you playing?**. The selection tracks the same player across side changes. Node is only needed for the sight checks. For a UI-only rebuild after export run **python tools/build_round_replay.py data/replays/test0 --match haven**.

## Handoff for T3 Code

Keep the project offline. Do not launch VALORANT or Riot Client. Use the included sample only. Preserve unknowns. Keep additional replays, account identifiers and extracted data out of Git.

* Start with tools/replay_evidence.py and tools/build_round_replay.py for the data joins. Haven is the only supported map in the viewer. Parser compatibility changes with patches.
* tools/round_replay.html and tools/sight.js render playback and vision. tools/replay_vision.py separates reported effects and overrides from approximate 2D sight.
* tools/support_time.py considers both perspectives of weapon damage with living allies, grouping by opponent over 3 seconds. It searches a radar grid for a clear angle, allowing simultaneous walking and turning. The 5 m/s, 360 degrees/s and 2.5 second horizon are assumptions. The target and smokes are frozen. Height, reaction, equipment, team communication and competing threats are missing. Unresolved means no estimate. A short estimate does not guarantee a trade.
* tools/trade_review.py and tools/audit_spacing.py preserve the earlier distance baseline. The [historical audit](docs/replay-audit.md) describes additional private experiments. Its paths and setup refer to the prior workspace. Follow this README for this checkout.
* Next, inspect 50 player perspectives and record whether the estimated angle is credible, whether support was possible and whether the risk was justified. Include wins and losses. Avoid training or automatically grading mistakes until the labels have been checked.

