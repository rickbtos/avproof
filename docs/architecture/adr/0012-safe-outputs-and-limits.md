# ADR-0012: Safe outputs, atomic writes and resource limits

Status: Accepted · Date: 2026-12-15 (0.1.1) · Amended: 2026-12-17 (0.1.2)

## Context
The independent audit of 0.1.0 (defect 02) showed that `check --receipt`
could name the media itself: avproof reported a pass and replaced the video
with the receipt. A verification tool must never destroy what it verifies.
The same audit asked for explicit limits on memory, report size and
subprocesses.

## Decision
**Outputs.** Before measuring anything, every command that writes a file
(`check --receipt`, `gate --decision-out`) compares each output with each
input of that command (media, spec, waivers, imported reports, receipt,
accepted-waivers file) and refuses with `OUTPUT_COLLIDES` (exit 2) when they
are the same file. "Same" means equal after resolving `..` and symbolic
links, or `os.path.samefile` when the output exists, which also catches
hard links and, on Windows, another letter case. An output that is a folder
(`OUTPUT_IS_DIRECTORY`) or sits in a missing folder (`OUTPUT_FOLDER_MISSING`)
is refused too. A refused command changes nothing.

**Atomic writes.** Outputs are written to a temporary file in the same
folder, flushed and synced, then moved over the destination with
`os.replace`. A crash leaves the old file or the new one, never a mix, and
no temporary file is left behind. A symbolic link at the destination is
replaced, never written through.

**Limits.**

| What | Limit | When exceeded |
|---|---|---|
| Spec, waivers file | 1 MiB, read at most limit + 1 bytes | `SPEC_UNREADABLE` / `WAIVERS_UNREADABLE` |
| Receipt | 10 MiB, bounded read | `RECEIPT_TOO_LARGE` (exit 4) |
| Imported checker report | 10 MiB, bounded read | nothing measured (error) |
| External checker stdout/stderr | 10 MiB each, through temporary files | `TOOL_OUTPUT_TOO_LARGE` |
| FFmpeg/ffprobe stdout/stderr | 64 MiB each, through temporary files | `TOOL_OUTPUT_TOO_LARGE` |
| One tool run | 3600 s by default; `AVPROOF_TIMEOUT_S` (1 s to 7 days) | `TOOL_TIMEOUT` |
| Media | never loaded: hashed in 1 MiB blocks, decoded by FFmpeg | n/a |

All subprocesses run without a shell, with list arguments, and with
standard input closed unless avproof sends a request on it.

### Amendment 0.1.2 (2026-12-17, review defect DEF-04)
- **Destinations are checked by name first, on every system.** A name with
  NUL, a reserved device name (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`,
  `LPT1`-`LPT9`, the superscript `¹²³` forms, `CONIN$`, `CONOUT$`, any case, with or without an
  extension), and on Windows a device or long-path prefix (`\\.\`, `\\?\`),
  an alternate data stream (`file:stream`) or a trailing dot or space are
  refused with `OUTPUT_PATH_INVALID` before anything else is looked at.
  Reserved names are refused on Linux and macOS too, so a receipt that is
  safe on one system is safe on all.
- An existing destination that cannot be written (read-only, no permission)
  is refused with `OUTPUT_NOT_WRITABLE` before measuring; a write that fails
  later is `OUTPUT_WRITE_FAILED`. Neither leaves a temporary file, and the
  existing file keeps its content.
- **The JSON contract holds on every path.** With `--json`, a usage error,
  an I/O error (`IO_ERROR`) or an unexpected exception (`INTERNAL_ERROR`)
  prints one JSON document `{"error": {"code", "message"}, "exitCode": 2}`
  and no traceback. `AVPROOF_DEBUG=1` re-raises for debugging. `gate` writes
  its decision record before printing, so a failed write gives one error
  document, not a decision followed by an error.
- **Specs.** A YAML key that is not text, invalid YAML, an alias or a date
  that does not exist is `SPEC_UNREADABLE`; nesting deeper than 32 levels is
  `SPEC_UNREADABLE`; a value that is not a finite number (`.inf`, `.nan`,
  JSON `NaN`/`Infinity`) is `SPEC_INVALID`. Waivers files go through the
  same reader and get the same refusals as `WAIVERS_UNREADABLE` /
  `WAIVERS_INVALID`; an expiry date must be a real date in `YYYY-MM-DD`.

## Consequences
Every limit fails safe (exit 2 or 4) and is covered by tests (T-OUT-*,
T-LIM-*, and `Def04*` in `tests/test_corrective_0_1_2.py`). Peak memory no longer grows with what a tool prints. Long media
may need `AVPROOF_TIMEOUT_S`; the measured speed is in the 0.1.1 report.
