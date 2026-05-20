"""I/O boundary: parse the COA CSV and the adjustments JSON into typed models.

Kept deliberately dumb: this layer parses, it does not validate semantics.
That's the validator's job. Doing both here would mix concerns.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import AdjustmentsBatch, COAAccount


def load_coa(path: str | Path) -> dict[str, COAAccount]:
    """Return COA keyed by account_code. Raises if the file is malformed."""
    p = Path(path)
    accounts: dict[str, COAAccount] = {}
    with p.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            acct = COAAccount(
                account_code=str(row["account_code"]).strip(),
                account_name=row["account_name"].strip(),
                account_type=row["account_type"].strip(),
                parent_code=str(row.get("parent_code", "")).strip(),
                statement=row.get("statement", "").strip(),
                cf_category=row.get("cf_category", "").strip(),
                normal_balance=row.get("normal_balance", "").strip(),
            )
            accounts[acct.account_code] = acct
    return accounts


def load_adjustments(path: str | Path) -> AdjustmentsBatch:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    return AdjustmentsBatch.model_validate(raw)
