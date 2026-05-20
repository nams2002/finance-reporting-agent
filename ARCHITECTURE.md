# Architecture — Agentic Financial Statement Generation

**Author:** Naman Nagi
**Submission:** AI Agentic Engineer take-home

---

## 0. Summary

Generating four financial statements from messy ERP inputs is six sub-problems, not one:

1. Ingestion and normalisation (TB, prior TB, COA, FX rates). Deterministic.
2. COA mapping. Deterministic match first, LLM only for unmapped or ambiguous codes.
3. Manual adjustments validation. Deterministic rules; LLM for the user-facing explanation and the fix suggestion.
4. FX translation. Deterministic, with an explicit policy for missing rates.
5. Statement assembly. Pure arithmetic. No LLM.
6. Verification and reconciliation. Deterministic accounting-identity checks (Assets = L+E, NI flows to RE, CF reconciles to ΔCash) with an optional LLM narrative for anomaly explanations.

The LLM is used only in steps 2, 3, and 6. Every monetary number on every statement must be reproducible from inputs without an LLM in the loop. That is the property an audit needs.

My prototype implements slice 3 (Manual Adjustments Agent) end-to-end on the provided messy data.

---

## 1. Scope

I built one slice because the brief asked for one. I picked the Manual Adjustments Agent for three reasons:

- The split between deterministic code and LLM is clean here. Rules vs language.
- The ten seeded journal entries exercise distinct failure modes, so each one becomes a real test case rather than a hypothetical.
- The quarantine → human review → post workflow fits the human-override-from-day-one requirement directly.

I considered the other slices and chose against them:

- Statement Generator (P&L + BS). Would have required building mapping, FX, adjustments, and verification first. Too much surface area for the time budget, and high risk of producing a happy-path demo, which the brief lists as the top failure mode.
- TB→COA Mapper. "Match account names with an LLM" is the obvious approach. The seeded defects (one orphan + two ambiguous categories) are thin for a confidence-scoring story.

---

## 2. The wider system

If I were building the full product, the components would be:

```
┌──────────────────────────────────────────────────────────────────────┐
│                            Orchestrator                                │
│   (deterministic; runs the pipeline, manages state, emits events)     │
└──────────────────────────────────────────────────────────────────────┘
       │             │              │             │            │
       ▼             ▼              ▼             ▼            ▼
 ┌───────────┐ ┌───────────┐ ┌──────────────┐ ┌──────────┐ ┌──────────┐
 │ Ingestion │ │ COA       │ │ Adjustments  │ │ FX       │ │ Statement│
 │ (det.)    │ │ Mapper    │ │ Agent        │ │ Translator│ │ Builder  │
 │           │ │ (LLM ass.)│ │ (LLM ass.)   │ │ (det.)   │ │ (det.)   │
 └───────────┘ └───────────┘ └──────────────┘ └──────────┘ └──────────┘
                                                                  │
                                                                  ▼
                                                          ┌──────────────┐
                                                          │ Verifier     │
                                                          │ (det. + LLM  │
                                                          │  anomaly nar.)│
                                                          └──────────────┘
                                                                  │
                                                                  ▼
                                                            BS / PL / CF
                                                            / SOCIE  + audit
                                                            trail per cell
```

Each component has a single responsibility and a typed contract with the next. The orchestrator is plain code, not an LLM. It runs the pipeline, persists intermediate state, and pauses for human input where the policy requires it.

I considered and rejected a "supervisor LLM orchestrating sub-agents" pattern for two reasons:

1. Reproducibility. A deterministic orchestrator over typed contracts produces the same intermediate state for the same input. An LLM at the control layer makes the control flow itself non-deterministic, which is exactly the property the audit trail needs to preserve.
2. Cost and latency. This pipeline runs once per period close, not per chat turn. Routing every step through a supervisor LLM would add tokens and latency without any judgment value.

Individual steps still call LLMs as tools, and the system still does autonomous self-correction in the verifier loop. The control flow is plain code.

---

## 3. The slice I built: Adjustments Agent

### 3.1 Topology

```
                  ┌────────────────────────────────────────────────┐
                  │                AdjustmentsAgent                  │
                  │                                                  │
   COA + JEs ──▶ │   Loader  ──▶  Validator  ──▶  Triage           │
                  │   (det.)        (det.)         (det.)           │
                  │                                  │              │
                  │                                  ▼              │
                  │                          Explainer (LLM)        │
                  │                          for non-accepted JEs   │
                  │                                  │              │
                  │                                  ▼              │
                  │                          Verifier               │
                  │                  (det. re-validate the          │
                  │                   proposed fix on a JE copy)    │
                  │                                  │              │
                  │                                  ▼              │
                  │                    JSON + Markdown report       │
                  └────────────────────────────────────────────────┘
```

One agent, one LLM tool. The brief specifically warns against multi-agent swarms for what a small script can do. There is no real concurrency or specialised cognition in this workflow. It is a linear pipeline with one LLM call per problematic JE. Splitting it into multiple agents would inflate complexity without helping.

The LLM has one job: given a list of deterministic findings, produce (a) a plain-English explanation for a finance user and (b) a structured fix suggestion the system can mechanically verify.

### 3.2 Deterministic vs LLM

| Step | Owner | Reason |
|---|---|---|
| Parse JSON / CSV | Deterministic | Parsing. |
| Check Σ debits = Σ credits within tolerance | Deterministic | Arithmetic with a policy threshold. |
| Check account exists in COA | Deterministic | Set membership. |
| Check account is postable (not a Header) | Deterministic | Dictionary lookup. |
| Detect circular same-account intercompany | Deterministic | Aggregation + zero check. |
| Date in period | Deterministic | Range check. |
| Posting against normal balance (info only) | Deterministic | Attribute compare. |
| Decide ACCEPT / WARN / QUARANTINE / REJECT | Deterministic | Policy table. |
| Explain a rejection to a finance user | LLM | Output is natural language. |
| Suggest a fix (REMAP / ADJUST / SPLIT) with a confidence label | LLM | Judgment under ambiguous human intent. |
| Verify the suggested fix mechanically | Deterministic | Re-run the validator on the proposed JE. |

The LLM only touches steps where the output is language or a judgment call about ambiguous human intent. Every hard rule is deterministic and unit-testable. The fix suggestion is structured so the verifier can re-prove it.

### 3.3 Pipeline (per JE)

```
load → validate → triage ──┬── ACCEPTED ──────▶ done (no LLM)
                            │
                            └── REJECTED / QUARANTINED / WARN
                                       │
                                       ▼
                                 explain (LLM, structured output)
                                       │
                                       ▼
                                 verify (mechanical re-validation)
                                       │
                                       ▼
                                 emit JE result
```

Each JE result contains: status, structured findings (rule_id, severity, evidence dict), the LLM's plain-English explanation, a typed SuggestedFix, the verifier result, and the LLM call IDs used. The whole record is keyed by a SHA-256 hash of the JE, so the same input produces the same audit record across runs.

### 3.4 Triage policy

Implemented in `src/triage.py`.

| Trigger | Status |
|---|---|
| Any ERROR finding from a rejectable rule (BALANCE, NO_CIRCULAR_IC, ACCOUNT_POSTABLE, LINE_DR_OR_CR, POSITIVE_AMOUNTS, DUPLICATE_JE_ID) | REJECTED |
| ERROR from a quarantinable rule (ACCOUNT_EXISTS), no rejectable error | QUARANTINED |
| WARNING finding (e.g., out-of-period date), no errors | ACCEPTED_WITH_WARNINGS |
| INFO findings only, or none | ACCEPTED |

The split between rejectable and quarantinable matters. Some errors are fixable with one piece of human input (which account does `6315` map to?). Others mean the entry itself is broken (it doesn't balance) and cannot be salvaged.

INFO findings (for example, posting against normal balance on JE-007's legitimate DTA reduction) do not change the status. They are surfaced as context for the reviewer.

### 3.5 Failure modes

The brief listed five failure modes. Each one is handled:

| Failure mode | Handling |
|---|---|
| Hallucinated account mappings | The Explainer is constrained to pick `to_account` from the actual COA. The Verifier then re-runs the deterministic validator on the proposed JE. If the proposed mapping doesn't pass, the fix is surfaced as unverified rather than silently applied. |
| Debits ≠ credits | `_check_balance` in validator.py, with a $1 USD tolerance for FX rounding (configurable). Below tolerance → INFO. Above → REJECTED. |
| Account fits no COA node | `_check_accounts_exist` → ERROR → QUARANTINED. The LLM proposes a remap candidate from the actual COA. The Verifier confirms or rejects. |
| FX gaps (missing rate) | Lives in the FX Translator, not in this slice. Design: missing rate triggers escalation. Period-average is used as a fallback only when configured, with a loud warning flag. No silent substitution. |
| Circular intercompany | `_check_circular_ic` — same account on both sides of an entry netting to (near-)zero → ERROR → REJECTED. |

Two rules I added beyond the brief: `LINE_DR_OR_CR` (a line with both debit and credit, or zero on both sides, is structurally invalid) and `POSITIVE_AMOUNTS` (no negative debits or credits). Cheap to catch, prevents downstream confusion.

### 3.6 Validation and self-correction loop

```
              ┌──────────────────────────────────────┐
              │            Per JE                      │
              │                                        │
              │   1. Deterministic validation          │
              │      → list of findings                │
              │                                        │
              │   2. Triage (deterministic)            │
              │      → status                          │
              │                                        │
              │   3. If non-accepted:                  │
              │      LLM produces explanation +        │
              │      structured SuggestedFix           │
              │                                        │
              │   4. Mechanical verifier               │
              │      - Apply fix to JE copy            │
              │      - Re-run deterministic validator  │
              │      - Pass iff no rejectable errors   │
              │                                        │
              │   5. Record verifier outcome           │
              │      transparently                     │
              │      (pass / fail / skipped)           │
              └──────────────────────────────────────┘
```

The verifier is mechanical. It applies the LLM's suggested fix to a copy of the JE and re-runs the deterministic validator. If no rejectable errors remain, the fix passes. If they do, the suggestion is surfaced as unverified.

I did not add an LLM retry loop. If the verifier fails, the agent does not silently re-prompt the LLM. Silent retries hide instability. The human reviewer should see what the LLM proposed and why it didn't pass, then decide.

This caught a real LLM error on JE-005 in the actual run. The LLM saw `account=6315, memo="Conf travel"` and proposed remapping to `6310 Travel and Entertainment` with HIGH confidence. The verifier applied the proposed remap to a copy of the JE and re-ran the validator. The validator found that both lines would then hit `6310`, netting to zero, which trips `NO_CIRCULAR_IC`. The verifier marked the fix as failed and surfaced the situation to the human. The correct action (which a human needs to take) is to either extend the COA to add `6315` as a new sub-account, or drop the JE entirely as having no economic effect. The deterministic verifier caught what the LLM did not.

I did not implement a separate LLM self-check pass for explanation consistency. It would roughly double latency for marginal added safety; the mechanical re-validation is the stronger signal anyway.

### 3.7 Audit trail

Each JE in the output report carries:

- `je_id`: the source identifier from the manual adjustments JSON.
- `processing_id`: UUID for this run's record of this JE.
- `input_hash`: SHA-256 of the canonical JE JSON. Same input → same record across runs.
- `findings[]`: every triggered rule, with `rule_id`, `severity`, `message`, and a structured `evidence` dict capturing the exact numbers used (sum_debit, sum_credit, delta, tolerance, etc.).
- `llm_call_ids[]`: OpenAI completion IDs for every LLM call this JE used. The provider retains these for 30 days; for stricter compliance, full request/response can be persisted by the agent itself.
- `suggested_fix`: typed and structured. The verifier evidence captures which fields would change so the auditor can reproduce the test.
- `verifier.mechanical_evidence`: the deterministic re-validation outcome.

In the full system, each line on a financial statement would carry a list of `(source_type, source_id, amount, fx_translated_amount, rule_id)` tuples that contributed to it. `source_type` would be one of `TB_ROW`, `JE_LINE`, or `FX_TRANSLATION`. An auditor asking "where did the $850,000 increase in Accrued Expenses come from?" would traverse to JE-001 and see a clean validation record with no LLM in the path.

For decisions that involved an LLM (e.g., a quarantined JE approved on the basis of an LLM-suggested remap), the audit trail records the LLM call as influential context. The human's approval is the authoritative event. The LLM is assistive, not authoritative.

---

## 4. Defects I found in the data

The README warned there were more defects than the PDF listed. Here is what I noticed:

| Defect | Source | Handling |
|---|---|---|
| Trial balance unbalanced after FX | `trial_balance.csv` | Out of scope for this slice. FX Translator + Statement Builder reconciler. |
| Duplicate `6310` row in TB | `trial_balance.csv:48-49` | Out of scope. Ingestion sum + duplicate check. |
| Orphan account `9999` in TB, not in COA | `trial_balance.csv:62` | Out of scope. COA Mapper. |
| Ambiguous `cf_category=TBD` on `1150` and `2170` | `chart_of_accounts.csv` | Out of scope. COA Mapper surfaces for human resolution. |
| Header `1290` with no children | `chart_of_accounts.csv` | Out of scope. Tree validation. |
| Empty `normal_balance` for header `7000` | `chart_of_accounts.csv` | Out of scope. Ingestion check. |
| Prior-period account `6905` renamed to `6900` | `prior_period_tb.csv` vs `chart_of_accounts.csv` | Out of scope. Reconciliation tooling. |
| Missing GBP period-end rate | `fx_rates.csv` | Out of scope. FX Translator policy. |
| JE-002: debits ≠ credits by $3,500 | `manual_adjustments.json` | My agent: BALANCE → REJECTED. |
| JE-005: references missing account `6315` | `manual_adjustments.json` | My agent: ACCOUNT_EXISTS → QUARANTINED. |
| JE-008: same-account circular, net zero | `manual_adjustments.json` | My agent: NO_CIRCULAR_IC → REJECTED. |
| JE-003: unrealized FX gain booked to P&L | `manual_adjustments.json` | Accepted with INFO. Correct under ASC 830 monetary-item treatment, but the policy should be configurable. |
| JE-007: credit to a debit-normal DTA | `manual_adjustments.json` | Accepted with INFO. Legitimate DTA reduction. |
| JE-010: debit to a credit-normal LT debt | `manual_adjustments.json` | Accepted with INFO. Legitimate reclass. |

The three `manual_adjustments.json` defects flow through the agent's deterministic side correctly. The LLM produces the explanation and proposed fix on top.

---

## 5. Where this design breaks at scale

Two cliffs, expanded in the reflection:

1. Per-JE LLM calls scale linearly with adjustment count. Fine at ~10 JEs. Unacceptable at 10,000 (a real period-end at a mid-sized public company). The fix is to batch by rule family: one LLM call for "here are 47 BALANCE rejections — produce one template plus per-entry numeric specifics", not 47 calls. The deterministic side already scales.

2. The design is single-entity. The provided data is single-entity. Multi-entity consolidation adds an `entity` dimension to every TB row, every JE, and every FX translation, plus a post-consolidation elimination pass. The rule functions in `validator.py` don't change at the rule level. The data model and the addition of an elimination engine do. I flagged this as clarifying question 1 to HR.

---

## 6. AI tool usage

- Claude (Anthropic). Used for design, code authoring, and review across this submission. Specifically: the deterministic-vs-LLM split table, the triage policy structure, the verifier-loop design, and the structure of this document. I confirmed every claim against the data and the brief before keeping it.
- OpenAI o4-mini. The LLM the prototype itself calls at runtime. Reasoning-model choice is deliberate. The suggestions the agent makes (e.g., is `6315` a typo for `6310`?) are judgment under ambiguity, where a reasoning model produces more explicit reasoning chains than a non-reasoning model. The latency trade-off (~15s per non-accepted JE) is acceptable for a 10-entry batch in a controller workflow that already has minutes of human time per entry.

AI moved me faster. The architectural decisions are mine.

---

## 7. Appendix — file map

```
Assignment/
├── data/                          # provided inputs (intentionally messy)
│   ├── chart_of_accounts.csv
│   ├── fx_rates.csv
│   ├── manual_adjustments.json
│   ├── prior_period_tb.csv
│   └── trial_balance.csv
├── src/
│   ├── models.py                  # Pydantic data contracts
│   ├── loader.py                  # CSV/JSON → typed models
│   ├── validator.py               # 9 deterministic rules
│   ├── triage.py                  # status policy (det.)
│   ├── explainer.py               # OpenAI o4-mini call (structured output)
│   ├── verifier.py                # mechanical re-validation
│   ├── reporter.py                # JSON + Markdown emit
│   └── agent.py                   # orchestrator
├── output/                        # generated reports + run logs
├── run.py                         # CLI entry point
├── requirements.txt
├── README.md
├── ARCHITECTURE.md                # this document
├── REFLECTION.md                  # 1-page reflection
└── .env.example
```
