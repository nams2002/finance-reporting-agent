"""Write the batch report as JSON (audit trail) and Markdown (human-readable)."""

from __future__ import annotations

import json
from pathlib import Path

from .models import BatchReport, JEResult, Status


_STATUS_GLYPH = {
    Status.ACCEPTED: "[ACCEPTED]",
    Status.ACCEPTED_WITH_WARNINGS: "[ACCEPTED w/ WARNINGS]",
    Status.QUARANTINED: "[QUARANTINED]",
    Status.REJECTED: "[REJECTED]",
}


def write_json(report: BatchReport, path: str | Path) -> None:
    Path(path).write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )


def write_markdown(report: BatchReport, path: str | Path) -> None:
    p = Path(path)
    out: list[str] = []
    out.append(f"# Adjustments Validation Report\n")
    out.append(f"- **Run ID:** `{report.run_id}`")
    out.append(f"- **Period:** {report.period}")
    out.append(f"- **Functional currency:** {report.functional_currency}")
    out.append(f"- **Timestamp (UTC):** {report.timestamp.isoformat(timespec='seconds')}")
    out.append(f"- **COA source:** `{report.coa_source}`")
    out.append(f"- **Adjustments source:** `{report.adjustments_source}`\n")

    s = report.summary
    out.append("## Summary\n")
    out.append(f"| Status | Count |")
    out.append(f"|---|---:|")
    out.append(f"| ACCEPTED | {s.accepted} |")
    out.append(f"| ACCEPTED_WITH_WARNINGS | {s.accepted_with_warnings} |")
    out.append(f"| QUARANTINED | {s.quarantined} |")
    out.append(f"| REJECTED | {s.rejected} |")
    out.append(f"| **Total** | **{s.total}** |\n")

    out.append("## Per-entry results\n")
    for r in report.results:
        out.extend(_render_je(r))

    p.write_text("\n".join(out), encoding="utf-8")


def _render_je(r: JEResult) -> list[str]:
    glyph = _STATUS_GLYPH.get(r.status, r.status.value)
    lines: list[str] = [
        f"### {r.je_id} — {glyph}",
        f"- Processing ID: `{r.processing_id}`",
        f"- Input hash: `{r.input_hash[:16]}…`",
        f"- Timestamp: {r.timestamp.isoformat(timespec='seconds')}",
    ]
    if r.llm_call_ids:
        lines.append(f"- LLM call(s): {', '.join(f'`{x}`' for x in r.llm_call_ids)}")
    lines.append("")

    if r.findings:
        lines.append("**Findings**")
        for f in r.findings:
            lines.append(f"- `[{f.severity.value}] {f.rule_id}` — {f.message}")
        lines.append("")
    else:
        lines.append("**Findings:** none")
        lines.append("")

    if r.explanation:
        lines.append("**Explanation (for finance reviewer)**")
        lines.append("")
        lines.append("> " + r.explanation.replace("\n", "\n> "))
        lines.append("")

    if r.suggested_fix is not None:
        f = r.suggested_fix
        lines.append("**Suggested fix**")
        lines.append(f"- Type: `{f.fix_type.value}`")
        lines.append(f"- Confidence: `{f.confidence.value}`")
        if f.details:
            lines.append(f"- Details: `{json.dumps(f.details, sort_keys=True)}`")
        if f.reasoning:
            lines.append(f"- Reasoning: {f.reasoning}")
        lines.append("")

    v = r.verifier
    lines.append("**Verifier**")
    lines.append(f"- Mechanical check: `{v.mechanical_check}`")
    if v.mechanical_evidence:
        lines.append(f"- Evidence: `{json.dumps(v.mechanical_evidence, sort_keys=True)}`")
    if v.llm_notes:
        lines.append(f"- Notes: {v.llm_notes}")
    lines.append("")
    lines.append("---")
    lines.append("")
    return lines
