"""Data contracts shared across the agent pipeline.

Every other module reads or writes these shapes. Pydantic enforces the schema
at boundaries (file load, LLM response, JSON output) so the rest of the code
can trust the inputs.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


# ---------- Inputs ----------

class JELine(BaseModel):
    account: str
    debit: float = 0.0
    credit: float = 0.0
    memo: str = ""

    @field_validator("account", mode="before")
    @classmethod
    def _account_to_str(cls, v: Any) -> str:
        return str(v).strip()


class JournalEntry(BaseModel):
    id: str
    description: str
    date: str
    source: str = ""
    lines: list[JELine]


class AdjustmentsBatch(BaseModel):
    period: str
    functional_currency: str
    entries: list[JournalEntry]


class COAAccount(BaseModel):
    account_code: str
    account_name: str
    account_type: str  # Header, Asset, Liability, Equity, Revenue, Expense
    parent_code: str = ""
    statement: str = ""  # BS, PL, ""
    cf_category: str = ""  # Operating, Investing, Financing, Cash, TBD, ""
    normal_balance: str = ""  # Debit, Credit, ""

    @property
    def is_header(self) -> bool:
        return self.account_type == "Header"

    @property
    def is_postable(self) -> bool:
        return not self.is_header


# ---------- Findings / Outputs ----------

class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class Status(str, Enum):
    ACCEPTED = "ACCEPTED"
    ACCEPTED_WITH_WARNINGS = "ACCEPTED_WITH_WARNINGS"
    QUARANTINED = "QUARANTINED"
    REJECTED = "REJECTED"


class FixType(str, Enum):
    REMAP_ACCOUNT = "REMAP_ACCOUNT"
    ADJUST_AMOUNT = "ADJUST_AMOUNT"
    SPLIT_ENTRY = "SPLIT_ENTRY"
    REJECT_NO_FIX = "REJECT_NO_FIX"
    OTHER = "OTHER"


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class Finding(BaseModel):
    rule_id: str           # BALANCE, ACCOUNT_EXISTS, etc.
    severity: Severity
    message: str           # short, deterministic, machine-friendly
    evidence: dict[str, Any] = Field(default_factory=dict)


class SuggestedFix(BaseModel):
    """LLM-proposed remediation. Verifier may re-run validation on the proposed
    state to confirm the fix actually resolves the findings."""
    fix_type: FixType
    confidence: Confidence
    details: dict[str, Any] = Field(default_factory=dict)
    reasoning: str = ""


class VerifierResult(BaseModel):
    mechanical_check: str = "skipped"   # "pass", "fail", "skipped"
    mechanical_evidence: dict[str, Any] = Field(default_factory=dict)
    llm_self_check: str = "skipped"      # "consistent", "inconsistent", "skipped"
    llm_notes: str = ""


class JEResult(BaseModel):
    je_id: str
    processing_id: str
    input_hash: str
    status: Status
    findings: list[Finding]
    explanation: str = ""            # LLM-generated, finance-user-facing
    suggested_fix: SuggestedFix | None = None
    verifier: VerifierResult = Field(default_factory=VerifierResult)
    llm_call_ids: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class BatchSummary(BaseModel):
    total: int
    accepted: int
    accepted_with_warnings: int
    quarantined: int
    rejected: int


class BatchReport(BaseModel):
    run_id: str
    period: str
    functional_currency: str
    timestamp: datetime
    summary: BatchSummary
    results: list[JEResult]
    coa_source: str = ""
    adjustments_source: str = ""
