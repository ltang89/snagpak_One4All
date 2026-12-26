# Shared screenshot library, similar screens, learning objectives

Status: design draft. Nothing here is implemented yet. The scripts in
`docs/prototypes/screen_matching/` produced the numbers below; delete them once
the real modules and tests exist. Run them from the repo root with
`PYTHONPATH=. python docs/prototypes/screen_matching/tiles.py`.

## Data model (schema version 2)

- `Course.assets`: list of `Asset(id, file, dhash, capture, source, edits)`.
  `capture` comes from the recorder sidecar (window title, process, window rect,
  monitor, DPI scale). `dhash` is computed from the file without masks.
- `Course.rejected_matches`: sorted pairs of asset ids.
- Sim steps and image blocks store either `asset` (id) or a path
  (`screenshot` / `src`) in JSON. In memory the path field is always filled in
  from the asset, so code that reads `step.screenshot` keeps working.
- `Lesson.objectives`: list of `Objective(id, text)`. `SimStep.objectives` and
  `QuizQuestion.objectives` hold objective ids, from any lesson in the course.
- Version 1 is a subset of version 2, so loading upgrades the version number.
  Turning paths into assets is a separate, explicit step because it reads files.

## One idea for edits and links

An asset with a `source` is derived from it by `edits`: crop, cut-out, resize,
or a retouch that cannot be replayed (arrow, torn edge).

- A cropped or Cut Out edit points at its original capture. Matching compares
  originals only, so the edit matches through its original.
- Accepting a match sets `source` on the duplicate. Same-size matches have no
  edits and show the source picture. An imported crop gets the edits that
  feature matching inferred, so its framing, hotspots and masks stay valid.
- Replacing an asset replaces the original at the root, then replays the edits.
  Edits that cannot be replayed are reported, not guessed.
- Unlinking gives the step its own copy and records the pair as rejected.
- Replacement writes a new file. It never overwrites the old one.

## Planned modules

| Module | Contents |
| --- | --- |
| `elearn/fingerprint.py` | dHash, moved from the recorder, which re-exports it |
| `elearn/edits.py` | crop, cut-out, resize, retouch: replay and map coordinates |
| `elearn/library.py` | add, adopt paths, add edit, replace with report, usage lookup |
| `elearn/similar.py` | suggestions, accept, reject, unlink |
| `elearn/features.py` | locate a cropped, resized or cut image inside another |
| `elearn/diff.py` | changed pixels and changed share of content tiles |
| `elearn/objectives.py` | warnings, separate from errors that block saving |

Exporters resolve assets to paths, then drop asset records and rejected pairs.
Window titles and process names must never reach a learner package.

## Matching thresholds (proposed)

dHash alone is not enough. On 1600x900 dummy screens a changed clock gives
distance 0, but two different forms in the same window give only 4. A second
measure separates them: the share of 32 px tiles with content that changed.

| Pair | dHash distance | Changed content tiles |
| --- | --- | --- |
| Same screen, clock changed | 0 | 1.3-1.9% |
| Same form, more fields filled in | 1-3 | 4-11% |
| Different form, same window | 4-6 | 44-49% |
| Different tables, same window | 4-10 | 43-56% |
| Demo course screens (960x600), all pairs | 5-13 | 31-60% |

- Near-certain: same process and title, distance <= 4, changed tiles <= 3%.
- Maybe: distance <= 10, changed tiles <= 20%.
- Masks from both assets are blanked on both images before comparing.
- At most one suggestion per screenshot, so ten captures of one screen do not
  produce 45 questions.

## Feature matching (unproven)

The prototype uses Pillow only, which avoids adding numpy to every package:
corner points, a 256-bit patch descriptor, a 1.2-step scale pyramid, then a
scale-and-offset fit. A removed strip shows up as a second offset at the same
scale. The run was stopped before it printed any result, so accuracy and speed
on crops, resizes and cut-outs are not known. The second-offset fit is not
written. If Pillow is too slow or inaccurate, numpy (BSD) is the fallback.

## Changed hotspots

Align the new picture to the old one, compute a pixel diff, and flag a step when
enough of its hotspot changed. If the picture size changed, also flag moved
hotspots with a suggested position. Thresholds still need calibration.

## cmi5

Report objective ids on `answered` statements as `contextActivities.other`
activities of type `http://adlnet.gov/expapi/activities/objective`. Statements
stay unchanged for untagged items.
