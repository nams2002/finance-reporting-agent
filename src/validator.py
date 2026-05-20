"""Deterministic JE validation.

Every accounting rule that has a binary answer lives here. The LLM never gets
to decide whether an entry is balanced or whether an account exists — those
are facts. The validator's output (a list of Findings) is the structured input
that downstream layers (triage, explainer) reason about.

Design notes:
- Pure functions. No state, no I/O. Easy to test, easy to reproduce.
- Each rule emits a Finding with a stable rule_id and structured evidence,
  so explanations remain attributable.
- BALANCE_TOLERANCE is exposed because finance teams disagree about
  acceptable FX rounding noise.
"""

from __future__ import annotations

from datetime import date

from .models import COAAccount, Finding, JournalEntry, Severity

BALANCE_TOLERANCE = 1.0  # USD; entries off by less than this are treated as
                         # balanced and flagged as INFO (FX rounding).


# ---------- per-JE rules ----------

def _check_line_shape(je: JournalEntry) -> list[Finding]:
    """Each line must have debit XOR credit, and both must be non-negative."""
    findings: list[Finding] = []
    for i, line in enumerate(je.lines):
        if line.debit < 0 or line.credit < 0:
            findings.append(Finding(
                rule_id="POSITIVE_AMOUNTS",
                severity=Severity.ERROR,
                message=f"Line {i} has a negative amount.",
                evidence={"line_index": i, "debit": line.debit, "credit": line.credit},
            ))
        if line.debit > 0 and line.credit > 0:
            findings.append(Finding(
                rule_id="LINE_DR_OR_CR",
                severity=Severity.ERROR,
                message=f"Line {i} has both a debit and a credit; should be one or the other.",
                evidence={"line_index": i, "account": line.account,
                          "debit": line.debit, "credit": line.credit},
            ))
        if line.debit == 0 and line.credit == 0:
            findings.append(Finding(
                rule_id="LINE_DR_OR_CR",
                severity=Severity.ERROR,
                message=f"Line {i} has zero on both sides.",
                evidence={"line_index": i, "account": line.account},
            ))
    return findings


def _check_balance(je: JournalEntry) -> list[Finding]:
    sum_dr = round(sum(l.debit for l in je.lines), 2)
    sum_cr = round(sum(l.credit for l in je.lines), 2)
    delta = round(sum_dr - sum_cr, 2)
    if abs(delta) < BALANCE_TOLERANCE:
        if delta != 0:
            return [Finding(
                rule_id="BALANCE",
                severity=Severity.INFO,
                message=f"Entry balanced within tolerance (delta=${delta:.2f}).",
                evidence={"sum_debit": sum_dr, "sum_credit": sum_cr,
                          "delta": delta, "tolerance": BALANCE_TOLERANCE},
            )]
        return []
    return [Finding(
        rule_id="BALANCE",
        severity=Severity.ERROR,
        message=f"Debits (${sum_dr:,.2f}) ≠ Credits (${sum_cr:,.2f}); out of balance by ${delta:,.2f}.",
        evidence={"sum_debit": sum_dr, "sum_credit": sum_cr,
                  "delta": delta, "tolerance": BALANCE_TOLERANCE},
    )]


def _check_accounts_exist(je: JournalEntry, coa: dict[str, COAAccount]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[str] = set()
    for line in je.lines:
        if line.account in seen:
            continue
        seen.add(line.account)
        if line.account not in coa:
            findings.append(Finding(
                rule_id="ACCOUNT_EXISTS",
                severity=Severity.ERROR,
                message=f"Account '{line.account}' does not exist in the COA.",
                evidence={"account": line.account},
            ))
    return findings


def _check_accounts_postable(je: JournalEntry, coa: dict[str, COAAccount]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[str] = set()
    for line in je.lines:
        if line.account in seen:
            continue
        seen.add(line.account)
        acct = coa.get(line.account)
        if acct is None:
            continue  # ACCOUNT_EXISTS already covers this
        if acct.is_header:
            findings.append(Finding(
                rule_id="ACCOUNT_POSTABLE",
                severity=Severity.ERROR,
                message=f"Account '{line.account}' is a Header and cannot be posted to.",
                evidence={"account": line.account, "account_name": acct.account_name},
            ))
    return findings


def _check_circular_ic(je: JournalEntry) -> list[Finding]:
    """Same account appearing as both debit and credit on one JE, netting to
    (near-)zero, has no economic effect. Almost always a miscoded entry —
    most commonly an intercompany line where the offsetting account was lost."""
    by_account: dict[str, dict[str, float]] = {}
    for line in je.lines:
        slot = by_account.setdefault(line.account, {"debit": 0.0, "credit": 0.0})
        slot["debit"] += line.debit
        slot["credit"] += line.credit

    findings: list[Finding] = []
    for acct, sums in by_account.items():
        if sums["debit"] > 0 and sums["credit"] > 0:
            net = round(sums["debit"] - sums["credit"], 2)
            if abs(net) < BALANCE_TOLERANCE:
                findings.append(Finding(
                    rule_id="NO_CIRCULAR_IC",
                    severity=Severity.ERROR,
                    message=(f"Account '{acct}' appears as both debit and credit on "
                             f"this entry, netting to ${net:.2f}. The entry has no "
                             f"economic effect on this account."),
                    evidence={"account": acct, "debit_sum": sums["debit"],
                              "credit_sum": sums["credit"], "net": net},
                ))
    return findings


def _check_date_in_period(je: JournalEntry, period: str) -> list[Finding]:
    """Period format: YYYY-QN. Soft check: out-of-period is a QUARANTINE
    candidate, not a hard reject — it may be a deliberate prior-period
    adjustment that the controller wants to surface."""
    try:
        year_s, qn = period.split("-Q")
        year, q = int(year_s), int(qn)
    except (ValueError, IndexError):
        return [Finding(rule_id="DATE_IN_PERIOD", severity=Severity.WARNING,
                        message=f"Could not parse period '{period}'.",
                        evidence={"period": period})]
    start_month = (q - 1) * 3 + 1
    end_month = start_month + 2
    start = date(year, start_month, 1)
    if end_month == 12:
        end = date(year, 12, 31)
    else:
        from calendar import monthrange
        end = date(year, end_month, monthrange(year, end_month)[1])

    try:
        je_date = date.fromisoformat(je.date)
    except ValueError:
        return [Finding(rule_id="DATE_IN_PERIOD", severity=Severity.ERROR,
                        message=f"JE date '{je.date}' is not a valid ISO date.",
                        evidence={"date": je.date})]

    if je_date < start or je_date > end:
        return [Finding(rule_id="DATE_IN_PERIOD", severity=Severity.WARNING,
                        message=f"JE date {je.date} falls outside period {period} "
                                f"({start} to {end}).",
                        evidence={"date": je.date, "period_start": start.isoformat(),
                                  "period_end": end.isoformat()})]
    return []


def _check_normal_balance_direction(
    je: JournalEntry, coa: dict[str, COAAccount]
) -> list[Finding]:
    """Posting against an account's normal balance is *informational*, not a
    violation. JE-007 legitimately credits a Debit-normal DTA to reduce it.
    The signal is useful context for a reviewer, but it must not affect triage."""
    findings: list[Finding] = []
    for line in je.lines:
        acct = coa.get(line.account)
        if acct is None or not acct.normal_balance:
            continue
        if acct.normal_balance == "Debit" and line.credit > 0 and line.debit == 0:
            findings.append(Finding(
                rule_id="NORMAL_BALANCE_DIRECTION",
                severity=Severity.INFO,
                message=(f"Crediting '{line.account}' ({acct.account_name}) — a "
                         f"Debit-normal account."),
                evidence={"account": line.account, "normal_balance": "Debit",
                          "posted": "credit", "amount": line.credit},
            ))
        elif acct.normal_balance == "Credit" and line.debit > 0 and line.credit == 0:
            findings.append(Finding(
                rule_id="NORMAL_BALANCE_DIRECTION",
                severity=Severity.INFO,
                message=(f"Debiting '{line.account}' ({acct.account_name}) — a "
                         f"Credit-normal account."),
                evidence={"account": line.account, "normal_balance": "Credit",
                          "posted": "debit", "amount": line.debit},
            ))
    return findings


# ---------- public API ----------

def validate_je(
    je: JournalEntry, coa: dict[str, COAAccount], period: str
) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(_check_line_shape(je))
    findings.extend(_check_balance(je))
    findings.extend(_check_accounts_exist(je, coa))
    findings.extend(_check_accounts_postable(je, coa))
    findings.extend(_check_circular_ic(je))
    findings.extend(_check_date_in_period(je, period))
    findings.extend(_check_normal_balance_direction(je, coa))
    return findings


def detect_duplicate_ids(entries: list[JournalEntry]) -> set[str]:
    seen: set[str] = set()
    dupes: set[str] = set()
    for je in entries:
        if je.id in seen:
            dupes.add(je.id)
        seen.add(je.id)
    return dupes
