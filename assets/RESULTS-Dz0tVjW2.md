# codemode benchmark

Generated 2026-12-16T20:15Z on `fedora` (slimdesign `c6c84ae`) by `bench/codemode/bench.py` (median of 3 runs) and `bench/codemode/agent_test.py`; `make_report.py` renders this file from `results.json`, which holds every number below.

Each task runs three ways on a fresh server: **single** (one MCP `tools/call` per action, as an agent without batching works), **pipeline** (`run_pipeline`, as few calls as its JSON steps allow) and **codemode** (`run_codemode`, one script). The task result is identical in all three modes (last column). GRSCup tasks run on a reflink copy of the live 410 MB / 293k-node file.

- **Round trips** = MCP requests = model turns the agent pays for.
- **Sent / received** = bytes on the wire. Text bytes go into the model's context (a token proxy: ~4 bytes per token); screenshots are counted apart (`img`) since images are billed by pixels, not bytes.
- **Server ms** = sum of request -> response times. **Server PSS** = peak PSS of `slimdesign mcp` (sampled every 2 ms). **Client PSS** = peak PSS of the Python client.

| Task | Mode | Round trips | Sent KiB | Received KiB (text + img) | Server ms | Server peak PSS MB | Client peak PSS MB | Same result |
|---|---|--:|--:|--:|--:|--:|--:|:-:|
| landing | single | 32 | 8.3 | 13.2 + 40.2 img | 51.7 | 10.6 | 13.7 | yes |
|  | pipeline | 2 | 6.6 | 12.6 + 40.2 img | 50.7 | 10.9 | 13.7 | yes |
|  | codemode | 1 | 7.0 | 0.4 + 40.2 img | 51.0 | 11.4 | 13.7 | yes |
| variants | single | 24 | 7.9 | 12.5 + 22.7 img | 38.6 | 7.6 | 13.6 | yes |
|  | pipeline | 2 | 6.3 | 10.5 + 22.7 img | 34.8 | 7.8 | 13.6 | yes |
|  | codemode | 1 | 2.1 | 0.5 + 22.7 img | 35.4 | 8.2 | 13.6 | yes |
| rename200 | single | 202 | 46.2 | 379.9 | 2489.7 | 124.5 | 14.8 | yes |
|  | pipeline | 2 | 2.6 | 245.2 | 2358.6 | 129.5 | 14.7 | yes |
|  | codemode | 1 | 0.7 | 0.3 | 1608.8 | 137.4 | 13.6 | yes |
| lintfix | single | 108 | 14.5 | 84.5 | 88.9 | 31.3 | 13.6 | yes |
|  | pipeline | 2 | 6.3 | 242.3 | 84.5 | 31.9 | 14.2 | yes |
|  | codemode | 1 | 2.6 | 0.3 | 84.5 | 32.5 | 13.6 | yes |
| theme | single | 10 | 4.7 | 3.1 + 32.0 img | 38.0 | 7.5 | 13.6 | yes |
|  | pipeline | 1 | 4.2 | 1.7 + 32.0 img | 32.8 | 7.7 | 13.6 | yes |
|  | codemode | 1 | 2.2 | 0.5 + 32.0 img | 30.8 | 8.2 | 13.6 | yes |
| export5 | single | 17 | 3.6 | 79.4 | 267.7 | 56.3 | 13.6 | yes |
|  | pipeline | 2 | 0.9 | 78.5 | 263.5 | 56.6 | 13.9 | yes |
|  | codemode | 1 | 1.1 | 0.3 | 266.7 | 56.8 | 13.6 | yes |

Codemode against single calls:

| Task | What it does | Round trips | Text bytes (sent + received) | Server time | Result |
|---|---|--:|--:|--:|---|
| landing | Create a landing screen from scratch, lint it, fix the issues, screenshot | 32 -> 1 (32.0x) | 21.5 -> 7.4 KiB (2.9x) | 0.99x | `{"root": "1:2", "issues": 16, "fixed": 15, "failed": 0, "remaining": 1}` |
| variants | Create 10 variants of a Button component + a showcase of labelled instances | 24 -> 1 (24.0x) | 20.5 -> 2.6 KiB (7.8x) | 0.92x | `{"variants": 10, "instances": 10, "labels": ["Buy now", "Add to cart", "Learn more", "Cont` |
| rename200 | Rename and restyle 200 nodes matching a query (GRSCup copy) | 202 -> 1 (202.0x) | 426.1 -> 0.9 KiB (449.8x) | 0.65x | `{"renamed": 200, "first": "1:10", "last": "1:121169"}` |
| lintfix | Fix every fixable lint issue on a page (GRSCup copy, /mi-entrada) | 108 -> 1 (108.0x) | 99.0 -> 2.9 KiB (34.4x) | 0.95x | `{"issues": 70, "fixed": 57, "failed": 0, "remaining": 13}` |
| theme | Import tokens, add a dark theme, build 3 bound cards, switch to Dark, export tokens | 10 -> 1 (10.0x) | 7.7 -> 2.7 KiB (2.8x) | 0.81x | `{"imported": 9, "cards": 3, "darkBlock": true}` |
| export5 | Export 5 frames to tsx and swiftui, import the SwiftUI back (GRSCup copy) | 17 -> 1 (17.0x) | 83.0 -> 1.4 KiB (57.8x) | 1.0x | `{"frames": 5, "files": 771, "imported": 5, "importedNodes": 134}` |

Reading it:

- The server does the same work in every mode, so server time and memory barely move; what codemode removes is agent round trips (each a model turn of seconds) and the intermediate results that would otherwise fill the context: find/lint/get_node lists, exported file lists, ids. A script returns only its summary.
- `run_pipeline` already gets every task to 1-2 round trips, but it cannot compute (filter instance children, round a padding, pick a colour from a lint message, build override keys), so those tasks need a second call and the agent must read the whole intermediate result: on `lintfix` the pipeline receives *more* text than single calls.
- Server peak PSS is set by the document (GRSCup pages load lazily; `rename200` searches every page). Codemode adds the script's own values (refcounted, freed as they go): on `rename200` 137.4 MB against 124.5 MB (single) and 129.5 MB (pipeline), because the script holds the 400-node `get_node` result and builds one 200-op `update_nodes`.
- Server time is equal or lower with codemode: `rename200` takes 1608.8 ms with one 200-op `update_nodes` (one journal fsync) against 2489.7 ms for 200 calls.
- Client PSS is flat (~14 MB, the Python client): the client-side cost of a mode is the context it fills, i.e. the received text column.

## Real agent

Claude Code headless (`claude -p --bare`, model `haiku`), built-in tools off, only this build's slimdesign MCP server. **single**: `run_codemode` and `run_pipeline` disallowed. **codemode**: every tool allowed, the prompt does not mention codemode. **codemode-hint**: the same plus one sentence: "Work in as few tool calls as possible: do the whole job in one run_codemode script where you can." Success is checked on the saved file by a codemode script (`VERIFY` in `agent_test.py`). Medians of the runs.

| Task | Config | API iteration | Success | Turns (each run) | Tool calls | run_codemode calls | Wall s | Input tokens | Output tokens | Cost USD |
|---|---|:-:|:-:|--:|--:|--:|--:|--:|--:|--:|
| landing | single | 1 | 2/2 | 20.5 (20, 21) | 19.5 | 0 | 41.55 | 326,562 | 10,205 | 0.014 |
| landing | codemode | 1 | 2/2 | 13.5 (15, 12) | 12.5 | 0 | 35.3 | 314,146 | 8,717 | 0.013 |
| landing | codemode | 2 | 2/2 | 11.5 (15, 8) | 10.5 | 0 | 33.45 | 293,159 | 8,155 | 0.0097 |
| landing | codemode-hint | 1 | 2/2 | 7 (6, 8) | 6 | 5 | 43.7 | 200,922 | 10,834 | 0.0106 |
| landing | codemode-hint | 2 | 2/2 | 4 (4, 4) | 3 | 4 | 33.5 | 117,969 | 7,898 | 0.0073 |
| rename200 | single | 1 | 1/2 | 15.5 (7, 24) | 14.5 | 0 | 99.35 | 759,485 | 25,381 | 0.0983 |
| rename200 | codemode | 1 | 2/2 | 5.5 (5, 6) | 4.5 | 3 | 15.3 | 133,389 | 1,930 | 0.0039 |
| rename200 | codemode | 2 | 2/2 | 6.5 (7, 6) | 5.5 | 4 | 16.95 | 149,394 | 1,848 | 0.0042 |
| rename200 | codemode-hint | 1 | 2/2 | 3 (3, 3) | 2 | 2 | 10.55 | 83,826 | 1,264 | 0.0027 |
| rename200 | codemode-hint | 2 | 2/2 | 3 (3, 3) | 2 | 2 | 10.75 | 83,943 | 1,344 | 0.0027 |
| variants | single | 1 | 2/2 | 9 (9, 9) | 8 | 0 | 24.95 | 205,381 | 6,128 | 0.007 |
| variants | codemode | 1 | 2/2 | 11 (14, 8) | 10 | 0 | 24.6 | 236,049 | 5,902 | 0.0073 |
| variants | codemode | 2 | 2/2 | 8 (7, 9) | 7 | 0 | 23.6 | 219,365 | 5,935 | 0.0069 |
| variants | codemode-hint | 1 | 2/2 | 4.5 (3, 6) | 3.5 | 4 | 31.05 | 119,305 | 7,238 | 0.0067 |
| variants | codemode-hint | 2 | 2/2 | 4 (4, 4) | 3 | 4 | 30.2 | 100,385 | 7,038 | 0.006 |

API iterations driven by the transcripts. Exploratory runs before iteration 1 (not in the table) showed agents walking parent chains with ~900 `get_node` calls to learn whether a match sits inside an instance, hitting the 1000-call default, and losing a turn on a refused `maxCalls: 20000`. **Iteration 1** therefore already has: `find_nodes` marking matches inside instances, default `maxCalls` 5000, and limits clamped instead of refused. **Iteration 2** adds `log()` and sloppy-mode globals, after both first hinted scripts of iteration 1 died on `log is not defined`. Iteration 2 only touches scripts, so the single-call baseline ran once, with iteration 1's tools.

What the agent runs show:

- Without a hint the model picked `run_codemode` by itself only for the bulk task (`rename200`); for `landing`, `variants` it wrote one big `build_from_spec` and then fixed things call by call, never calling a script, so turn counts there are ordinary run-to-run variation.
- With one sentence of prompt the model does each job in one or two scripts: `landing` 20.5 -> 4 turns, 326,562 -> 117,969 input tokens; `rename200` 15.5 -> 3 turns, 759,485 -> 83,943 input tokens; `variants` 9 -> 4 turns, 205,381 -> 100,385 input tokens. Success: 6/6.
- `rename200` with single calls took 7-24 turns and 1/2 runs succeeded: one run read "the first 200" as find's default `limit` of 200 and changed only 114 frames. codemode-hint took 3 turns, 10.75 s and $0.0027 per run, against 99.35 s and $0.0983 (medians).

