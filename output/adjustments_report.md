# Adjustments Validation Report

- **Run ID:** `a49140df-739d-44c0-8587-4ce744a05422`
- **Period:** 2024-Q4
- **Functional currency:** USD
- **Timestamp (UTC):** 2026-05-19T17:16:21
- **COA source:** `data/chart_of_accounts.csv`
- **Adjustments source:** `data/manual_adjustments.json`

## Summary

| Status | Count |
|---|---:|
| ACCEPTED | 7 |
| ACCEPTED_WITH_WARNINGS | 0 |
| QUARANTINED | 1 |
| REJECTED | 2 |
| **Total** | **10** |

## Per-entry results

### JE-001 — [ACCEPTED]
- Processing ID: `72b2af36-65bd-4d37-8e7a-27e1a30cff29`
- Input hash: `efdc422b158a5187…`
- Timestamp: 2026-05-19T17:15:49

**Findings:** none

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-002 — [REJECTED]
- Processing ID: `bf30d5c9-506b-4a29-9dc2-0bf3bae6ead8`
- Input hash: `d5e5a353a04bbccb…`
- Timestamp: 2026-05-19T17:16:00
- LLM call(s): `chatcmpl-DhIKn13aky9oYYjJLzVgiedzR3TMk`

**Findings**
- `[ERROR] BALANCE` — Debits ($28,500.00) ≠ Credits ($25,000.00); out of balance by $3,500.00.
- `[INFO] NORMAL_BALANCE_DIRECTION` — Crediting '6310' (Travel and Entertainment) — a Debit-normal account.

**Explanation (for finance reviewer)**

> In JE-002, the debit to Marketing and Advertising (6300) is $28,500, but the credit to Travel and Entertainment (6310) is only $25,000, leaving the entry $3,500 out of balance. It appears you meant to reverse the entire $28,500 from Travel into Marketing.

**Suggested fix**
- Type: `ADJUST_AMOUNT`
- Confidence: `HIGH`
- Details: `{"field": "credit", "line_index": 1, "to_amount": 28500.0}`
- Reasoning: The memo indicates you wanted to move $28,500 from Travel (6310), so the credit line should match the $28,500 debit to Marketing (6300).

**Verifier**
- Mechanical check: `pass`
- Evidence: `{"details": {"field": "credit", "line_index": 1, "to_amount": 28500.0}, "fix_type": "ADJUST_AMOUNT", "post_fix_errors": 0, "post_fix_findings_count": 1}`

---

### JE-003 — [ACCEPTED]
- Processing ID: `509ff05e-8960-4681-9306-a02c60e93698`
- Input hash: `00d3368332c245d0…`
- Timestamp: 2026-05-19T17:16:00

**Findings**
- `[INFO] NORMAL_BALANCE_DIRECTION` — Crediting '7310' (FX Gain/Loss - Unrealized) — a Debit-normal account.

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-004 — [ACCEPTED]
- Processing ID: `331a7a18-7908-48a0-99e6-2ab0e0f51895`
- Input hash: `b7bb99e2d5774f37…`
- Timestamp: 2026-05-19T17:16:00

**Findings:** none

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-005 — [QUARANTINED]
- Processing ID: `94035057-74d4-47ca-a6c9-1fbc510a248a`
- Input hash: `cb485ffb1b8b74bc…`
- Timestamp: 2026-05-19T17:16:11
- LLM call(s): `chatcmpl-DhIKvGkFdErOxOwpHciybcY8ihvsX`

**Findings**
- `[ERROR] ACCOUNT_EXISTS` — Account '6315' does not exist in the COA.
- `[INFO] NORMAL_BALANCE_DIRECTION` — Crediting '6310' (Travel and Entertainment) — a Debit-normal account.

**Explanation (for finance reviewer)**

> Journal Entry JE-005 is trying to move conference travel expense to account 6315, but that account code isn’t in the chart of accounts. Because the entry net to zero once the two lines hit the same real account, this reclassification can’t post until we know the correct code. Please confirm or add the proper account for “Conference Travel” so we can complete the reclass.

**Suggested fix**
- Type: `OTHER`
- Confidence: `LOW`
- Details: `{"notes": "Account 6315 (\u2018Conference Travel\u2019) does not exist in the COA. Please provide the valid account code or add this new account so we can map line 0 correctly."}`
- Reasoning: Line 0 references a non-existent account 6315; we need the intended account code for conference travel to complete the reclassification.

**Verifier**
- Mechanical check: `skipped`
- Evidence: `{"reason": "fix_type OTHER not mechanically verifiable or details malformed"}`

---

### JE-006 — [ACCEPTED]
- Processing ID: `fe328352-fb69-43d5-90de-a7cec82c0903`
- Input hash: `850afe170f1d50d5…`
- Timestamp: 2026-05-19T17:16:11

**Findings:** none

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-007 — [ACCEPTED]
- Processing ID: `661fca5a-ab87-499c-b255-3ec1f58c0220`
- Input hash: `08fc41e67fa56f7b…`
- Timestamp: 2026-05-19T17:16:11

**Findings**
- `[INFO] NORMAL_BALANCE_DIRECTION` — Crediting '1250' (Deferred Tax Asset) — a Debit-normal account.

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-008 — [REJECTED]
- Processing ID: `57e71613-7078-4521-8ef2-6a123d555be6`
- Input hash: `a00338b482a76bcb…`
- Timestamp: 2026-05-19T17:16:21
- LLM call(s): `chatcmpl-DhIL6fNmnKQGkm6W2WogYCW1MxxSJ`

**Findings**
- `[ERROR] NO_CIRCULAR_IC` — Account '2170' appears as both debit and credit on this entry, netting to $0.00. The entry has no economic effect on this account.
- `[INFO] NORMAL_BALANCE_DIRECTION` — Debiting '2170' (Intercompany Payable) — a Credit-normal account.

**Explanation (for finance reviewer)**

> In JE-008, the entry debits and credits Intercompany Payable (account 2170) for the same $320,000, resulting in a zero net effect. Since this is a credit-normal account, the debit and credit cancel out and no balances change. To record a true intercompany settlement, you need to specify the actual offset account and amounts.

**Suggested fix**
- Type: `REJECT_NO_FIX`
- Confidence: `HIGH`
- Details: `{"notes": "This entry nets to zero by using the same account on both sides. Please provide the correct offset account and amounts to reflect the actual intercompany settlement."}`
- Reasoning: Because debiting and crediting account 2170 in the same entry cancels out, the journal has no economic effect. We recommend rejecting it until the proper offset is supplied.

**Verifier**
- Mechanical check: `skipped`
- Evidence: `{"reason": "fix_type REJECT_NO_FIX not mechanically verifiable or details malformed"}`

---

### JE-009 — [ACCEPTED]
- Processing ID: `7a98b6e0-7eb7-4850-9159-cbcd2ad699bf`
- Input hash: `7cc3d5ecf552e00d…`
- Timestamp: 2026-05-19T17:16:21

**Findings:** none

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---

### JE-010 — [ACCEPTED]
- Processing ID: `74505aa0-a343-405d-8422-4dd0178f2a87`
- Input hash: `fc22db76feedd370…`
- Timestamp: 2026-05-19T17:16:21

**Findings**
- `[INFO] NORMAL_BALANCE_DIRECTION` — Debiting '2210' (Long-term Debt) — a Credit-normal account.

**Verifier**
- Mechanical check: `skipped`
- Notes: JE accepted with no findings; no fix to verify.

---
