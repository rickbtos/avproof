# SPDX-License-Identifier: Apache-2.0
"""avproof: verifiable quality-control receipts for audio/video deliverables.

Public API is not stable before 1.0. See docs/architecture/adr/0011-exit-codes.md
for the exit codes, which are a stable contract from 0.1.0 on.
"""

__version__ = "0.1.3"

#: Every required check passed (and, for verify/gate, the receipt is valid).
EXIT_PASS = 0
#: A required check failed. The receipt itself is valid.
EXIT_FAIL = 1
#: avproof could not decide: usage error, missing tool, unreadable input,
#: or a result that is unknown, incomplete or nothing was measured.
EXIT_ERROR = 2
#: Failures exist but every one is covered by a recorded waiver, and the
#: acceptance policy did not accept waived results.
EXIT_WAIVED = 3
#: Verification failed: the receipt does not bind to the media/spec given,
#: was altered, is malformed, or is of an unsupported type or version.
EXIT_INVALID = 4
