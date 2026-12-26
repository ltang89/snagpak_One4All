# Shared screenshot library, similar screens, learning objectives

Qt-free APIs live in `elearn/`. The editor UI can call them; this package does not draw Qt widgets.

## Data model (schema version 2)

- `Course.assets`: `Asset(id, file, dhash, capture, source, edits)`.
  `capture` holds the recorder sidecar fields: window title, process, window rect, monitor, DPI scale.
- `Course.rejected_matches`: sorted pairs of asset ids.
- Sim steps and image blocks may store `asset`. The path field is filled from the asset on load, so existing readers of `step.screenshot` keep working. Version 1 files still load: paths stay until `adopt_screenshot_paths` creates assets.
- `Lesson.objectives`: `Objective(id, text)`. Quiz questions and sim steps store `objectives` ids.

## Edits and links

An asset with a `source` was derived from that asset by `edits`: crop, cut-out, resize, or a retouch that cannot be replayed.

- Matching compares original captures, so a crop or Cut Out matches through its original.
- Accepting a same-size match points both steps at one asset.
- Accepting a crop records the inferred crop on the imported asset.
- Reject stores the pair and the suggestion is not offered again.
- Unlink copies the picture for that step and remembers the pair as rejected.
- Replace writes a new file, replays derived edits, and reports steps whose hotspot pixels changed.

## Modules

| Module | Role |
| --- | --- |
| `elearn/fingerprint.py` | dHash; the recorder re-exports it |
| `elearn/edits.py` | crop, cut-out, resize |
| `elearn/diff.py` | content-tile change and hotspot change |
| `elearn/features.py` | locate a crop, resize, or removed strip |
| `elearn/library.py` | adopt paths, add edits, replace |
| `elearn/similar.py` | suggest, accept, reject, unlink |
| `elearn/objectives.py` | warnings that do not block save |
| `elearn/migrate.py` | version 1 to version 2 |

Learner exports resolve assets to paths and drop asset records, so window titles and process names stay out of the package. Tagged objective ids are kept. cmi5 `answered` statements list those ids as objective activities.

## Thresholds

dHash alone is not enough. A changed clock can leave the hash unchanged, and two different forms in the same window can sit only a few bits apart. A second measure is the share of 32 px tiles with content that changed, after masks from both assets are blanked. Matching caches each asset's dHash and tile signature once, shortlists pairs with a BK-tree on dHash, and runs tile or feature checks only on that shortlist. Sim-level masks and step masks are both blanked.

| Pair | dHash distance | Changed content tiles |
| --- | --- | --- |
| Same screen, clock changed | 0 | about 2-5% |
| Same form, more fields filled | 1-3 | 4-11% |
| Different screen, same window | 4-14 | 44-57% |

- Near-certain: same non-empty process and window title, distance <= 4, changed tiles <= 8%.
- Maybe: distance <= 10 and changed tiles <= 20%. Process and title are not required.
- Feature search runs only when a capture has no metadata or the pictures differ in size. Masked areas are blanked before the search. A candidate must rebuild the imported picture with mean pixel error <= 4.
- At most one suggestion is returned for a screenshot in one pass.
- A hotspot is flagged when at least 8% of its pixels changed. A pixel counts as changed when any RGB channel differs by more than 24, or by more than 56 after the replacement is scaled to the old size. The pictures are not blurred before that count, so a scatter of changed pixels is not inflated into neighbors. The hotspot is clamped to the image.
- Asset and step ids used in writes must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$`. Derived files use generated names and are confined to the course directory before anything is written.

## Exports

A course that uses no version 2 fields is exported with `schema_version` 1 and without asset records. `player.js` and `tracker.js` still include objective reporting, so those two files differ from a version 1 player even when the course has no objectives. That script change is required for courses that do tag objectives; the player files are shared by every export.

## Editor wiring

Call `adopt_screenshot_paths`, `suggest_matches`, `accept_match`, `reject_match`, `unlink_step`, `replace_asset`, and `objective_warnings`. Recorded courses written by `write_sim_course` already adopt sidecar metadata into assets.
