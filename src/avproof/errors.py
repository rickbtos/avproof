# SPDX-License-Identifier: Apache-2.0
"""Errors carry a stable reason code so tests and pipelines never parse prose."""

from __future__ import annotations


class AvproofError(Exception):
    """avproof could not run (maps to exit code 2)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class InvalidReceipt(Exception):
    """A receipt failed verification (maps to exit code 4)."""

    def __init__(self, reasons: list[tuple[str, str]]) -> None:
        super().__init__("; ".join(f"{c}: {m}" for c, m in reasons))
        self.reasons = reasons

    @property
    def codes(self) -> list[str]:
        return [c for c, _ in self.reasons]
