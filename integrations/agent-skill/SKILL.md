---
name: avproof
description: Verify a rendered video or audio file against a deliverable spec before calling the work done, and keep a receipt that proves which file was checked. Use after any render or export (HyperFrames, Remotion, FFmpeg, editors), before handing a file to a person, uploading it or merging a change that produced it.
---

# avproof: prove the file you deliver is the file that passed

Renderers can exit 0 and still produce a wrong file (frozen frames, black
frames, missing audio, wrong size, silence). Do not report a render as done
because the renderer succeeded. Check the file itself.

## Steps

1. Find the deliverable spec. Look for `avproof.yaml`, `*.avproof.yaml` or a
   spec named in the project's docs. If there is none, ask the user which
   spec to use rather than inventing thresholds; `examples/specs/` in the
   avproof repository has starting points.
2. Run the check on the exact file you will deliver:

   ```bash
   avproof check OUTPUT.mp4 --spec avproof.yaml
   ```

   This writes `OUTPUT.mp4.avproof.json` next to the file.
3. Read the exit code:
   - `0` pass: report it, and give the receipt path.
   - `1` fail: report each failing check with its time range. Fix the cause
     and render again. Never edit the spec or the receipt to make it pass.
   - `2` error: something could not be measured (missing FFmpeg, unreadable
     file, a checker said "unknown"). This is not a pass.
   - `3` waived: failures were accepted as exceptions by a person. Say so
     plainly; it is not a pass.
4. Before you hand over or upload a file that someone else checked, verify it:

   ```bash
   avproof gate OUTPUT.mp4 --spec avproof.yaml --receipt OUTPUT.mp4.avproof.json
   ```

   Exit `4` means the receipt does not belong to this file or was altered.

## Rules

- A waiver is a human decision. Never create or edit a waivers file unless
  the user asks for that exact exception in their own words.
- Intended black, silent or frozen moments belong in the spec's `allow`
  ranges with a reason, decided by the user, not added by you to get a pass.
- An unsigned receipt proves integrity, not who produced it. When the result
  must be trusted, use `verify --recheck` (re-measures the file) or an
  external signature (for example cosign on the receipt).
