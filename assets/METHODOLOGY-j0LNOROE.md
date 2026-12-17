# GRSCup comparison methodology

The benchmark uses GRSCup 2026 UI Kit & Rutas (125 pages, 293,330 imported nodes and 2,597 images) on one Fedora Linux host, an AMD Ryzen 9 8945HS. Figma runs in headless Chromium through figma-slimium. Figma edit timings use a dedicated draft containing the exported Cover subtree, not the full document. These results are not a general speed guarantee.

## RAM (MiB PSS)

Proportional set size distributes shared memory across processes. The overview bars reproduce `slimdesign/bench/figma/RAM.md`, phase 9 (Dec 16, 2026): 21.9 MiB idle after opening, 73.9 MiB peak for 100 edits and 10 screenshots across 3 pages, and 106.9 MiB peak walking 125 pages. The original Figma measurements were 1,264.5 MiB with GRSCup open and 3,093.5 MiB with GRSCup plus GrStrength live. The ~17× callout divides the warm one-file Figma result by slimdesign’s three-page edit peak (1,264.5 / 73.9 = 17.1×), not its idle number. These are different workloads, not a matched stress test. The CLI bar is the highest sampled PSS in the separate latency runs below. In those runs, the sampled peaks for MCP, CLI and figma-slimium were 52.1, 48.8 and 2,889.3 MiB, respectively.

## Agent actions (ms)

`results.json` records individual wall-clock observations and the aggregate median, nearest-rank p95, and highest sampled PSS per action. Local modes have nine observations per action, Figma seven; with these small sample counts p95 is the max. Action timings run from invocation through receiving/parsing the result, excluding LLM reasoning, agent turns and file copying. PSS was sampled about every 20 ms while requests ran; very short calls can finish between samples (`null`, not zero). The browser/bridge process tree and each local tool process tree are sampled separately. Runs use the OS/browser caches normally; this is not a cache-purged experiment.

- **Open:** For slimdesign MCP, process creation and MCP initialization + `open_file`; for CLI, a fresh `info`; for Figma, a new editor tab through an initialized MCP bridge. Browser launch and profile copying are separate from editor-tab readiness. `figmaBrowserStartupMs` is one warm-profile browser startup observation, not a median or p95.
- **Read:** Depth 2 on `Sistema · Portada`; read its `Fondo · grano` frame and find nodes whose name contains `Cover` on that page. Equivalent targets, not byte-identical result schemas.
- **PNG:** Export the 1920 × 1080 `Cover` frame at both 1× and 2×. MCP includes the complete stdio payload (including base64), CLI includes writing the PNG. The two renderers are not pixel-identical.
- **Edit:** Set opacity on the copied local frame. Both 20-edit workloads alternate the same opacity values, on the same node. The MCP comparison is 20 sequential stdio calls versus the same 20 ops in one `run_pipeline`; the CLI comparison is 20 sequential processes versus one `pipeline` process. CLI commands open the file afresh and persist changes. Neither system's timing includes an agent planning 20 calls.
- **Figma edits:** The same `Fondo · grano` frame from the 1920 × 1080 GRSCup Cover was imported into a verified empty `slimdesign-scratch-bench` draft with `slimdesign export-figma`. The fixture has 33 layers and two images; unrelated document variables and styles were excluded. Each edit changes `opacity`, using the same two values as the local tests. The separate case sends 20 sequential `execute_code` MCP requests; the batch case performs the same 20 assignments in one `execute_code` request. The script resets opacity outside the timed interval, then restores the original value after the run. The original Figma document was not edited.
- **Callouts:** The two speed chips divide the corresponding figma-slimium median by the slimdesign MCP median. The area line orders the six read-only ratios by size on a log scale; it is not a timeline.

## Reproduce

Run `measure.py` (linked next to this methodology on the landing page) from a checkout with `slimdesign`, `slimium`, Node and Python on the path. The default local fixture is `~/designs/grscup/grscup.sdj` with its neighboring image directory. The script edits only disposable copies. For the Figma run, provide a private logged-in Chromium profile; the script copies it and uses an isolated Slimium session and CDP port.

```sh
free -g
cgrun -- python3 bench/measure.py --output /tmp/grscup-results.json
cgrun -- python3 bench/measure.py --only figma --rounds 7 \
  --figma-profile /path/to/signed-in/chromium/profile --output /tmp/grscup-results.json
# To update only Figma edit timings, prepare the scratch draft first:
slimdesign export-figma ~/designs/grscup/grscup.sdj --node 1:1 --out /tmp/cover.js
# Import into a new empty Design file named slimdesign-scratch-bench, never GRSCup.
# Load the fixture fonts before import. Keep its Cover and Fondo · grano frames intact.
cp bench/results.json /tmp/grscup-edit-results.json
cgrun -- python3 bench/measure.py --only figma-edits --rounds 7 --port 31763 \
  --figma-profile /path/to/signed-in/chromium/profile \
  --figma-scratch-url https://www.figma.com/design/YOUR_SCRATCH_KEY \
  --output /tmp/grscup-edit-results.json
# Inspect the new results before replacing bench/results.json.
make comparison-assets
```

## Video and animation (slimdesign 0.12.0)

`results.json` → `motion` keeps two sets apart. `release` copies the figures published with slimdesign 0.12.0 (README "Video and animation → RAM", CHANGELOG and the release QA): agent-path PSS before → after on GRSCup (idle 26.6 → 27.0, few-edits peak 76.3 → 77.1, all-pages walk 99.5 → 98.6, 100-page stress 107.6 → 107.9), an animation session on the release QA file (3.1 idle, 18.0 for 20 `get_screenshot atTime` at 2×, 29.8 for a 12-frame contact sheet, 16.9 for a 49-frame GIF, 70.8 before frames were streamed) and the web viewer (10.0 after load, 11.7 with 9 layers playing, 60 fps, p95 16.8 ms). The GRSCup agent-path numbers were not re-run for this page.

`landing` was re-measured on 2026-12-17 with slimdesign 0.12.0 on this host, on the page's own demo file `design/motion-demo.sdj` (two cards, 616 and 342 px wide, one 2.6 s animation each); the release QA file is not in either repository, so the workloads are similar, not identical.

- **Animation session** (`bench/motion/measure.py`, 5 runs, medians): one `slimdesign mcp` process on a disposable copy; PSS of the server and its children sampled every 10 ms from `smaps_rollup`. Idle after open 1.6 MiB; 20 `add_keyframes` 3.1; 20 `get_screenshot atTime` at 2× 12.1; a 12-frame `preview_animation` sheet 21.7; a 49-frame GIF (`export_animation` fps 20, 2400 ms) 12.6; 7.8 after. `add_video` of a 2 s H.264 clip peaks at 9.4 MiB for the server alone and 59.6 MiB including the ffmpeg child that extracts the poster.
- **Web viewer** (`bench/motion/viewer.sh`, Slimium headless shell): `slimdesign web` on a copy of the demo, the page loaded, then the motion bar's API (`__sd.motion.api.choose` + `play`) runs the 9-layer animation; PSS of the `slimdesign web` process sampled every ~20 ms. 1440 × 900, 5 runs: 9.0 MiB after load and 10.1 MiB peak while playing (medians), 60 fps, p95 frame time 16.7–16.8 ms. 390 × 844, 3 runs: 9.0 and 9.2 MiB, 60 fps, p95 16.7–16.8 ms. An earlier set of runs on the 640 px version of the demo gave 9.2 / 10.6 MiB (one run at 59.2 fps). Frame times come from the viewer's own `stats()`.

Nothing here is compared with Figma: no matching Figma measurement was taken.

```sh
cgrun -- python3 bench/motion/measure.py --runs 5 --output /tmp/motion-session.json
cgrun -- bench/motion/viewer.sh 5 1440x900 1:2/intro
cgrun -- bench/motion/viewer.sh 3 390x844 1:25/intro
```
