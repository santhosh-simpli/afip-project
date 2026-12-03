"""BR-007 / R15-R16: audit log holds locations, identifiers and statuses only.

Never write document text, quoted sentences or figure values here.
"""
import json
from pathlib import Path


def proposal_entry(metric, period, status, page, quote_start, quote_end, value_start, value_end,
                   period_start=None, period_end=None) -> dict:
    return {
        "metric": metric,
        "period": period,
        "status": status,
        "page": page,
        "quote_start": quote_start,
        "quote_end": quote_end,
        "value_start": value_start,
        "value_end": value_end,
        "period_start": period_start,
        "period_end": period_end,
    }


def append_run(path, record: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
