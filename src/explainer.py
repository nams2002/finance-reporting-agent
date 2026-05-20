"""LLM-driven explanation + fix-suggestion for non-accepted JEs.

This is the only module that calls the LLM. Everything it produces is
verifiable — the suggested_fix is a structured object that the verifier
can mechanically check by re-running validation on the proposed state.

We use OpenAI's structured-output mode (Pydantic schema) so the LLM cannot
return malformed JSON or unexpected fields. If it tries, the SDK raises.

Why o4-mini: the value-add here is *judgment* (is "6315" a typo for "6310"
or a missing account that needs adding to the COA?). Reasoning models
produce more defensible suggestions for ambiguous-intent calls. Trade-off:
~10-30s/call vs <2s for gpt-4o. Acceptable for a 10-JE batch.
"""

from __future__ import annotations

import logging
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field

from .models import (
    COAAccount,
    Confidence,
    Finding,
    FixType,
    JournalEntry,
    Status,
    SuggestedFix,
)

logger = logging.getLogger(__name__)


# Structured-output schema the LLM must conform to.
# OpenAI's strict structured-output mode requires every nested object to
# declare additionalProperties=false — so we flatten the per-fix-type fields
# rather than using a free-form dict[str, Any].
class _LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(
        description="Plain-English explanation for a finance user. 2-4 sentences. "
                    "No technical jargon. Reference the JE id and the specific issue."
    )
    fix_type: FixType
    confidence: Confidence
    # Flattened fix-detail fields. Only the ones relevant to fix_type should be
    # populated; the rest stay null / empty.
    fix_line_index: int | None = Field(
        default=None,
        description="Zero-based index of the JE line the fix targets. "
                    "Required for REMAP_ACCOUNT and ADJUST_AMOUNT.",
    )
    fix_to_account: str | None = Field(
        default=None,
        description="For REMAP_ACCOUNT only: target account_code. MUST be a real "
                    "account_code from the provided COA list.",
    )
    fix_field: str | None = Field(
        default=None,
        description="For ADJUST_AMOUNT only: 'debit' or 'credit' — which side of "
                    "the line to adjust.",
    )
    fix_to_amount: float | None = Field(
        default=None,
        description="For ADJUST_AMOUNT only: the new amount.",
    )
    fix_notes: str = Field(
        default="",
        description="For SPLIT_ENTRY / OTHER: free-form notes describing the "
                    "proposed action or the information the human needs to supply.",
    )
    fix_reasoning: str = Field(
        description="Why this fix? Reference memos, account names, or COA structure."
    )


SYSTEM_PROMPT = """You are a controller's assistant reviewing a batch of unposted journal entries.

Your job:
1. Read the deterministic findings produced by the validator (they are already true).
2. Explain the issue to a finance user in plain English (2-4 sentences, no jargon
   like "GAAP" or "normal balance" unless absolutely necessary — instead say
   "this is an asset, so it usually goes on the debit side").
3. Suggest a single best fix the human can approve. Be conservative:
   - If an account is missing from the COA and the JE memo + description make
     the intent clear, propose REMAP_ACCOUNT to the closest matching real
     account_code from the COA. Never invent an account_code. Populate
     fix_line_index and fix_to_account.
   - If the entry is unbalanced and the memos suggest which side is correct,
     propose ADJUST_AMOUNT. Populate fix_line_index, fix_field ('debit' or
     'credit'), and fix_to_amount.
   - If the entry has no economic effect (e.g., same account on both sides
     netting to zero), recommend REJECT_NO_FIX and use fix_notes to explain
     what offset the human needs to supply.
   - If you cannot tell, set confidence to LOW and use OTHER with fix_notes
     explaining what additional information is required.

Calibration of confidence:
- HIGH: a single account name maps unambiguously to a clear COA entry (e.g.,
  "Conference Travel" → "Travel and Entertainment"), or the memos make the
  correct amount unambiguous.
- MEDIUM: a defensible best guess but a reviewer should confirm.
- LOW: not enough information; the JE needs human input before posting.

Leave fix_* fields not relevant to your chosen fix_type as null / empty string.
Output ONLY the JSON object matching the provided schema."""


class Explainer:
    """One LLM call per non-accepted JE. Idempotent given the same inputs."""

    def __init__(self, client: OpenAI, model: str, coa: dict[str, COAAccount]):
        self.client = client
        self.model = model
        self.coa = coa

    def _coa_brief(self) -> str:
        """A compact text block listing postable accounts, for the LLM's lookup
        when proposing remappings. Excludes Header rows."""
        lines = []
        for code, acct in sorted(self.coa.items()):
            if not acct.is_postable:
                continue
            stmt = acct.statement or "?"
            lines.append(f"  {code} | {acct.account_name} | {stmt} | "
                         f"normal={acct.normal_balance}")
        return "POSTABLE ACCOUNTS IN COA:\n" + "\n".join(lines)

    def _je_brief(self, je: JournalEntry) -> str:
        rows = [
            f"  account={l.account!r:>10}  debit={l.debit:>12,.2f}  "
            f"credit={l.credit:>12,.2f}  memo={l.memo!r}"
            for l in je.lines
        ]
        return (f"JE: {je.id}\nDescription: {je.description}\nDate: {je.date}\n"
                f"Source: {je.source}\nLines:\n" + "\n".join(rows))

    def _findings_brief(self, findings: list[Finding]) -> str:
        rows = [f"  [{f.severity.value}] {f.rule_id}: {f.message}  "
                f"evidence={f.evidence}" for f in findings]
        return "VALIDATOR FINDINGS:\n" + "\n".join(rows)

    def explain(
        self,
        je: JournalEntry,
        findings: list[Finding],
        status: Status,
    ) -> tuple[str, SuggestedFix | None, str | None]:
        """Returns (explanation_text, suggested_fix, llm_call_id).

        For ACCEPTED with no findings, the caller should skip this entirely.
        """
        # Reasoning models (o-series) prefer instructions inline in the user
        # message; non-reasoning models accept a system message. We send both
        # styles by combining the instructions into the user content — works
        # for both families.
        user_msg = "\n\n".join([
            SYSTEM_PROMPT,
            "---",
            f"Triage status (from deterministic policy): {status.value}",
            self._je_brief(je),
            self._findings_brief(findings),
            self._coa_brief(),
            "Produce the JSON response now.",
        ])

        try:
            completion = self.client.beta.chat.completions.parse(
                model=self.model,
                messages=[{"role": "user", "content": user_msg}],
                response_format=_LLMResponse,
            )
        except Exception as e:
            logger.exception("LLM call failed for %s", je.id)
            return (f"[LLM error: {e}]", None, None)

        parsed = completion.choices[0].message.parsed
        call_id = completion.id

        if parsed is None:
            return ("[LLM returned no parsed content]", None, call_id)

        # Recompose the flat fix_* fields into the structured details dict that
        # the verifier expects.
        details: dict[str, Any] = {}
        if parsed.fix_line_index is not None:
            details["line_index"] = parsed.fix_line_index
        if parsed.fix_to_account is not None:
            details["to_account"] = parsed.fix_to_account
        if parsed.fix_field is not None:
            details["field"] = parsed.fix_field
        if parsed.fix_to_amount is not None:
            details["to_amount"] = parsed.fix_to_amount
        if parsed.fix_notes:
            details["notes"] = parsed.fix_notes

        fix: SuggestedFix | None = None
        if parsed.fix_type != FixType.REJECT_NO_FIX or details:
            fix = SuggestedFix(
                fix_type=parsed.fix_type,
                confidence=parsed.confidence,
                details=details,
                reasoning=parsed.fix_reasoning,
            )

        return (parsed.explanation, fix, call_id)
