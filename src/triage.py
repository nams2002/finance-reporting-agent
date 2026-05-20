"""Triage: from a list of findings, decide the JE's status.

This is the policy table from the architecture doc, expressed in code. Kept
deterministic on purpose — the LLM never decides whether something is rejected.
That decision must be reproducible and auditable.

Two ERROR-severity rules are "quarantinable" (the entry might be salvageable
with a human-supplied piece of information) vs. the rest which are flat-out
"rejectable":
  - ACCOUNT_EXISTS: missing account; a human-approved mapping fixes it.
  - DATE_IN_PERIOD only fires as WARNING for out-of-period (intentional prior-
    period adjustments happen), and as ERROR only when the date itself is
    malformed — so it triages as rejectable in that case.
"""

from __future__ import annotations

from .models import Finding, Severity, Status

QUARANTINABLE_RULES: set[str] = {"ACCOUNT_EXISTS"}


def decide_status(findings: list[Finding]) -> Status:
    errors = [f for f in findings if f.severity == Severity.ERROR]
    warnings = [f for f in findings if f.severity == Severity.WARNING]

    if errors:
        rejectable = [f for f in errors if f.rule_id not in QUARANTINABLE_RULES]
        if rejectable:
            return Status.REJECTED
        return Status.QUARANTINED

    if warnings:
        return Status.ACCEPTED_WITH_WARNINGS

    return Status.ACCEPTED
