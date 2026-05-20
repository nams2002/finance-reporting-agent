"""CLI entry point for the AdjustmentsAgent prototype.

Usage:
    python run.py                       # default paths under ./data, output to ./output
    python run.py --coa <path> --adj <path> --out <dir>
    python run.py --offline              # skip LLM, deterministic findings only
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from src.agent import AdjustmentsAgent


def _configure_logging(log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(name)s %(message)s"
    logging.basicConfig(
        level=logging.INFO,
        format=fmt,
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument("--coa", default="data/chart_of_accounts.csv")
    parser.add_argument("--adj", default="data/manual_adjustments.json")
    parser.add_argument("--out", default="output")
    parser.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "o4-mini"))
    parser.add_argument("--offline", action="store_true",
                        help="Skip LLM calls; deterministic findings only.")
    args = parser.parse_args()

    out_dir = Path(args.out)
    log_path = out_dir / f"run_{datetime.utcnow().strftime('%Y%m%dT%H%M%S')}.log"
    _configure_logging(log_path)
    log = logging.getLogger("run")

    log.info("AdjustmentsAgent — model=%s coa=%s adj=%s out=%s offline=%s",
             args.model, args.coa, args.adj, args.out, args.offline)

    if args.offline:
        client = None
    else:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            log.error("OPENAI_API_KEY not set. Use --offline to skip LLM calls.")
            return 2
        client = OpenAI(api_key=api_key)

    agent = AdjustmentsAgent(
        client=client,
        model=args.model,
        coa_path=args.coa,
        adjustments_path=args.adj,
    )

    report = agent.run()
    paths = agent.write_outputs(report, out_dir)

    s = report.summary
    log.info("Done. accepted=%d warnings=%d quarantined=%d rejected=%d (total=%d)",
             s.accepted, s.accepted_with_warnings, s.quarantined, s.rejected, s.total)
    log.info("JSON  -> %s", paths["json"])
    log.info("MD    -> %s", paths["markdown"])
    log.info("Log   -> %s", log_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
