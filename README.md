# Adjustments Agent — AI Agentic Engineer Take-Home

> Prototype of one slice from the wider agentic financial-reporting system designed in [`ARCHITECTURE.md`](ARCHITECTURE.md).
> Reflection: [`REFLECTION.md`](REFLECTION.md).

This prototype takes a batch of manual journal entries plus a chart of accounts, runs each entry through a deterministic validator, and uses an LLM to explain rejections and suggest fixes for a finance reviewer. Every LLM-suggested fix is mechanically re-validated before being surfaced.

## Layout

```
src/                   agent modules (one file per concern)
data/                  the provided messy inputs
output/                generated reports + run logs (created on first run)
run.py                 CLI entry point
ARCHITECTURE.md        main design document
REFLECTION.md          1-page reflection
```

## Setup

Tested on Python 3.10.

```bash
pip install -r requirements.txt
cp .env.example .env       # edit .env and add your OPENAI_API_KEY
```

`.env` is gitignored. Keys:

- `OPENAI_API_KEY` — your OpenAI key.
- `OPENAI_MODEL` — defaults to `o4-mini` (a reasoning model). Override on the CLI with `--model`.

## Run

```bash
# Full run (calls the LLM for non-accepted entries)
python run.py

# Deterministic-only run (no API key required, no LLM calls)
python run.py --offline

# Override paths or model
python run.py --coa data/chart_of_accounts.csv --adj data/manual_adjustments.json --out output --model o4-mini
```

Outputs land in `output/`:

- `adjustments_report.json` — full audit trail, machine-readable.
- `adjustments_report.md` — human-readable report for a finance reviewer.
- `run_<timestamp>.log` — per-run log, including the LLM call IDs.

## What the agent does

For each journal entry:

1. **Validate (deterministic).** Nine rules: debits balance credits, accounts exist in the COA, accounts are postable (not Headers), no circular intercompany, line shape sane, dates in period, and so on.
2. **Triage (deterministic).** Per the [policy table](ARCHITECTURE.md#34-triage-policy): rejectable error → REJECTED; quarantinable error → QUARANTINED; warning only → ACCEPTED_WITH_WARNINGS; clean → ACCEPTED.
3. **Explain (LLM).** Only for non-accepted entries. OpenAI o4-mini produces a plain-English explanation for the finance reviewer plus a structured fix suggestion (`REMAP_ACCOUNT`, `ADJUST_AMOUNT`, `SPLIT_ENTRY`, `REJECT_NO_FIX`, `OTHER`).
4. **Verify (deterministic).** For fix types that can be mechanically checked, apply the proposed fix to a copy of the entry and re-run the validator. Pass means the fix resolves the findings; fail means the reviewer should look at it.
5. **Report.** JSON and Markdown go to `output/`.

The LLM suggests; the deterministic verifier re-checks; the human approves. The LLM is never the final decision on a number.

## Expected results on the provided data

Running on `data/manual_adjustments.json`:

- `JE-001`, `JE-003`, `JE-004`, `JE-006`, `JE-007`, `JE-009`, `JE-010` → ACCEPTED. Some carry INFO findings for posting against normal balance, all legitimate (DTA reduction, FX gain, LT-debt reclass).
- `JE-005` → QUARANTINED. Account `6315` is not in the COA. The LLM proposes remapping to `6310 Travel and Entertainment` based on the "Conf travel" memo. The mechanical verifier rejects this proposed fix because it would make both lines hit `6310`, netting to zero. Surfaced to the human reviewer.
- `JE-002` → REJECTED. Debits $28,500 ≠ credits $25,000, off by $3,500.
- `JE-008` → REJECTED. Account `2170` on both debit and credit, net zero. No economic effect; needs a real offsetting line.

## Where this fits in the larger system

This prototype is one slice of the wider agent topology designed in [`ARCHITECTURE.md`](ARCHITECTURE.md). The full system would also include: ingestion + COA mapping for the trial balance, FX translation (with explicit handling for missing rates), statement assembly for the four primary statements (BS, P&L, Cash Flow, SOCIE), and a verification pass that reconciles each output cell back to its source.

## License

Submitted as a take-home assignment. No license; not for redistribution.
