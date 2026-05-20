"""Self-correction loop: mechanically verify the LLM's suggested fix.

For REMAP_ACCOUNT and ADJUST_AMOUNT, we apply the proposed change to a *copy*
of the JE and re-run the deterministic validator. If the rejectable errors
go away, the fix is verified. If not, we surface that transparently — we do
not retry the LLM behind the user's back, because hidden retries hide
instability.

For SPLIT_ENTRY / OTHER / REJECT_NO_FIX, mechanical verification is skipped.
The reviewer relies on the LLM's reasoning text and judgment.
"""

from __future__ import annotations

import copy

from .models import (
    COAAccount,
    FixType,
    JournalEntry,
    Severity,
    SuggestedFix,
    VerifierResult,
)
from .triage import QUARANTINABLE_RULES
from .validator import validate_je


def _apply_remap(je: JournalEntry, details: dict) -> JournalEntry | None:
    try:
        idx = int(details["line_index"])
        to_account = str(details["to_account"]).strip()
    except (KeyError, ValueError, TypeError):
        return None
    if idx < 0 or idx >= len(je.lines):
        return None
    je2 = copy.deepcopy(je)
    je2.lines[idx].account = to_account
    return je2


def _apply_adjust(je: JournalEntry, details: dict) -> JournalEntry | None:
    try:
        idx = int(details["line_index"])
        field = str(details["field"]).lower()
        to_amount = float(details["to_amount"])
    except (KeyError, ValueError, TypeError):
        return None
    if idx < 0 or idx >= len(je.lines) or field not in ("debit", "credit"):
        return None
    je2 = copy.deepcopy(je)
    setattr(je2.lines[idx], field, to_amount)
    other = "credit" if field == "debit" else "debit"
    # Zero the opposite side on that line, since lines are debit XOR credit.
    setattr(je2.lines[idx], other, 0.0)
    return je2


def verify_fix(
    je: JournalEntry,
    fix: SuggestedFix | None,
    coa: dict[str, COAAccount],
    period: str,
) -> VerifierResult:
    if fix is None:
        return VerifierResult(mechanical_check="skipped",
                              llm_notes="No fix proposed.")

    je_fixed: JournalEntry | None = None
    if fix.fix_type == FixType.REMAP_ACCOUNT:
        je_fixed = _apply_remap(je, fix.details)
    elif fix.fix_type == FixType.ADJUST_AMOUNT:
        je_fixed = _apply_adjust(je, fix.details)

    if je_fixed is None:
        return VerifierResult(
            mechanical_check="skipped",
            mechanical_evidence={"reason": f"fix_type {fix.fix_type.value} not "
                                            f"mechanically verifiable or details malformed"},
        )

    new_findings = validate_je(je_fixed, coa, period)
    rejectable = [
        f for f in new_findings
        if f.severity == Severity.ERROR and f.rule_id not in QUARANTINABLE_RULES
    ]
    quarantinable = [
        f for f in new_findings
        if f.severity == Severity.ERROR and f.rule_id in QUARANTINABLE_RULES
    ]

    if not rejectable and not quarantinable:
        return VerifierResult(
            mechanical_check="pass",
            mechanical_evidence={
                "fix_type": fix.fix_type.value,
                "details": fix.details,
                "post_fix_findings_count": len(new_findings),
                "post_fix_errors": 0,
            },
        )

    return VerifierResult(
        mechanical_check="fail",
        mechanical_evidence={
            "fix_type": fix.fix_type.value,
            "details": fix.details,
            "post_fix_findings": [
                {"rule_id": f.rule_id, "severity": f.severity.value, "message": f.message}
                for f in new_findings
            ],
        },
    )
