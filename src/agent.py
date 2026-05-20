"""AdjustmentsAgent — the single agent that runs the pipeline.

Topology: one agent, one LLM tool. Deliberately not a multi-agent system —
the work is sequential, the LLM has one job (natural-language judgment),
and a swarm would add latency and failure modes for no benefit.

Pipeline per JE:
    load → validate (det) → triage (det) → explain (LLM, if non-accepted)
         → verify (det re-validation of proposed fix) → report

Batch-level concerns (duplicate JE IDs) are handled before the per-JE loop.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime
from pathlib import Path

from openai import OpenAI

from .explainer import Explainer
from .loader import load_adjustments, load_coa
from .models import (
    BatchReport,
    BatchSummary,
    Finding,
    JEResult,
    JournalEntry,
    Severity,
    Status,
)
from .reporter import write_json, write_markdown
from .triage import decide_status
from .validator import detect_duplicate_ids, validate_je
from .verifier import verify_fix

logger = logging.getLogger(__name__)


def _hash_je(je: JournalEntry) -> str:
    # Stable per-JE hash so the same input yields the same audit record.
    payload = je.model_dump_json(by_alias=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _summarize(results: list[JEResult]) -> BatchSummary:
    by = {s: 0 for s in Status}
    for r in results:
        by[r.status] += 1
    return BatchSummary(
        total=len(results),
        accepted=by[Status.ACCEPTED],
        accepted_with_warnings=by[Status.ACCEPTED_WITH_WARNINGS],
        quarantined=by[Status.QUARANTINED],
        rejected=by[Status.REJECTED],
    )


class AdjustmentsAgent:
    def __init__(
        self,
        client: OpenAI | None,
        model: str,
        coa_path: str | Path,
        adjustments_path: str | Path,
    ):
        self.coa = load_coa(coa_path)
        self.batch = load_adjustments(adjustments_path)
        # When client is None we run "offline" (no LLM, deterministic only).
        # Useful for testing and for environments without API access.
        self.explainer = Explainer(client, model, self.coa) if client else None
        self.coa_path = str(coa_path)
        self.adjustments_path = str(adjustments_path)

    def run(self) -> BatchReport:
        period = self.batch.period
        results: list[JEResult] = []

        # Batch-level: duplicate IDs become a finding on every offending JE.
        dupes = detect_duplicate_ids(self.batch.entries)
        if dupes:
            logger.warning("Duplicate JE IDs found: %s", dupes)

        for je in self.batch.entries:
            findings = validate_je(je, self.coa, period)
            if je.id in dupes:
                findings.append(Finding(
                    rule_id="DUPLICATE_JE_ID",
                    severity=Severity.ERROR,
                    message=f"JE id '{je.id}' appears more than once in the batch.",
                    evidence={"je_id": je.id},
                ))

            status = decide_status(findings)
            processing_id = str(uuid.uuid4())
            input_hash = _hash_je(je)

            explanation = ""
            suggested_fix = None
            llm_call_ids: list[str] = []
            verifier_result = None

            from .models import VerifierResult
            if status != Status.ACCEPTED and self.explainer is not None:
                logger.info("LLM call for %s (status=%s)", je.id, status.value)
                explanation, suggested_fix, call_id = self.explainer.explain(
                    je, findings, status,
                )
                if call_id:
                    llm_call_ids.append(call_id)
                verifier_result = verify_fix(je, suggested_fix, self.coa, period)
            elif status != Status.ACCEPTED:
                # Offline mode: deterministic findings only.
                explanation = "[offline mode: LLM disabled — no explanation generated]"
                verifier_result = VerifierResult(
                    mechanical_check="skipped",
                    llm_notes="Offline mode; no fix proposed by LLM to verify.",
                )
            else:
                # Skip LLM for clean entries — they don't need explanation.
                verifier_result = VerifierResult(
                    mechanical_check="skipped",
                    llm_notes="JE accepted with no findings; no fix to verify.",
                )

            results.append(JEResult(
                je_id=je.id,
                processing_id=processing_id,
                input_hash=input_hash,
                status=status,
                findings=findings,
                explanation=explanation,
                suggested_fix=suggested_fix,
                verifier=verifier_result,
                llm_call_ids=llm_call_ids,
            ))

        return BatchReport(
            run_id=str(uuid.uuid4()),
            period=period,
            functional_currency=self.batch.functional_currency,
            timestamp=datetime.utcnow(),
            summary=_summarize(results),
            results=results,
            coa_source=self.coa_path,
            adjustments_source=self.adjustments_path,
        )

    def write_outputs(self, report: BatchReport, output_dir: str | Path) -> dict[str, Path]:
        outdir = Path(output_dir)
        outdir.mkdir(parents=True, exist_ok=True)
        json_path = outdir / "adjustments_report.json"
        md_path = outdir / "adjustments_report.md"
        write_json(report, json_path)
        write_markdown(report, md_path)
        return {"json": json_path, "markdown": md_path}
