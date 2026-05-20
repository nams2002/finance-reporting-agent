# Reflection

## With 3 months instead of 8 hours

I would build the other five sub-problems from the architecture doc — COA Mapper, FX Translator, Statement Builder, Verifier, and a Reconciliation Agent — to the same standard as the Adjustments Agent. Each is its own deterministic-core + LLM-assist module, and each has subtleties I had to wave at rather than solve in 8 hours.

I would also add three things the prototype is missing:

- A state store. The quarantine → review → post workflow needs persistence across process restarts, not in-memory state.
- Per-cell lineage. Every cell on the output statements should carry the list of source rows, JE IDs, and FX translations that produced it. The Adjustments Agent already carries this information per JE; the full system needs it per cell.
- A test suite of synthetic JEs covering every rule and policy branch. The deterministic validator is the kind of code that pays back tests many times over.

The thing I would also change that is not obvious from the architecture doc: turn the triage policy from code into versioned, signed-off configuration. Different customers will have different materiality thresholds and different positions on questions like "is unrealized FX gain a P&L line or an OCI line?" Right now this lives in `triage.py` as a Python dict, which is fine for a prototype but untenable in production.

## Where it breaks at scale

Two specific places.

First, per-JE LLM calls scale linearly with adjustment count. Fine at 10 JEs. Unacceptable at 10,000, which is a realistic period-end at a mid-sized public company. The fix is to batch by rule family — one LLM call per rule type, with numeric specifics filled in deterministically. The deterministic validator already scales linearly with constant per-JE cost; the LLM side is the one that needs work.

Second, the design is single-entity. Multi-entity consolidation adds an `entity` dimension to every TB row, every JE, and every FX translation, and adds a post-consolidation elimination pass. None of the rules in `validator.py` change at the rule level; the data model and the addition of an elimination engine do. I flagged single-entity as my v1 scope assumption in clarifying question 1 to HR.

## How I used AI tools

Claude (Anthropic) helped me on design and code. Specifically: turning the rough sketch of the triage policy into a working `triage.py`, the structure of the architecture document, and the boilerplate around the deterministic validator.

Where Claude was useful: producing first drafts of the structured output schemas, the ASCII diagrams, and the per-section structure of the architecture doc. It moves faster than I would on this kind of work.

Where Claude was wrong, and I overruled it:

- It pushed for an LLM self-check pass on top of the mechanical verifier. I cut it. Two LLM calls per JE for marginal added safety, when the deterministic re-validation is the stronger signal anyway.
- It proposed a "supervisor LLM orchestrating sub-agents" pattern early on. I rejected this because an LLM at the control layer breaks the reproducibility property the audit trail relies on.

OpenAI o4-mini is the LLM the prototype itself calls. I picked a reasoning model on purpose. The judgment calls the agent makes ("is `6315` a typo for `6310`?") benefit from explicit reasoning chains. The trade-off is latency at ~15s per non-accepted JE, which is acceptable for the workflow.

Rule I followed: AI moved me faster. The decisions are mine.

## One thing I think is underestimated

The cost of being wrong on a number, even occasionally.

"Audit-grade traceability" reads like a feature in the brief. In practice it is the entire reason a finance team would trust this system. A single hallucinated COA mapping that misclassifies a $50K expense — caught later by an auditor — destroys trust in every other number the system has produced, including the ones it got right.

This is asymmetric: the system is judged on its worst case visible to a regulator, not on its average accuracy. That pushes the deterministic/LLM line further toward "deterministic by default" than a typical ML product, and it explains some of the choices in this submission that might otherwise look conservative.

A concrete example from my own run on JE-005: o4-mini saw `account=6315, memo="Conf travel"` and proposed remapping to `6310 Travel and Entertainment` with HIGH confidence. A defensible inference from the memo. The deterministic verifier then re-ran the validator on the proposed JE and found the remap would put `6310` on both sides of the entry, netting to zero, with no economic effect. The system failed verification and surfaced the situation to the human instead of accepting the LLM's HIGH-confidence suggestion. I did not add a silent LLM-retry loop in the verifier precisely because cases like that one — where the model is wrong with high confidence — are the worst failure mode, and the only useful response is to surface the failure rather than hide it.
