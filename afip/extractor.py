"""AG-02 Extractor: asks the model for proposals and parses the reply (R2-R6).

Proposals only. This stage never sets a status and never confirms anything.
"""
import json

from afip.errors import ClaudeError
from afip.models import METRICS, RISK_CATEGORIES, FigureProposal, RiskProposal

_PROMPT = """You extract figures and risk signals from a financial filing.
Propose figures only for these metric names, spelled exactly: {metrics}.
Propose risk signals only for these categories: {categories}.
Each proposal needs the page number and the exact sentence or table row it came from.
Reply with JSON only, in this shape:
{{"figures": [{{"metric": "...", "period": "...", "value": "...", "page": 1, "quote": "..."}}],
  "risks": [{{"category": "...", "page": 1, "quote": "..."}}]}}

Pages:
{pages}
"""


def _prompt(pages) -> str:
    body = "\n\n".join(f"Page {p.number}:\n{p.text}" for p in pages)
    return _PROMPT.format(
        metrics=", ".join(METRICS), categories=", ".join(RISK_CATEGORIES), pages=body
    )


def _is_page(value) -> bool:
    # bool is a subclass of int, so exclude it explicitly (KTD5).
    return type(value) is int and value >= 1


def _require(item, keys):
    for k in keys:
        if k not in item:
            raise ClaudeError("malformed")
    if not _is_page(item["page"]):
        raise ClaudeError("malformed")


def _strip_fence(text: str) -> str:
    """Live replies are often wrapped in a Markdown code fence. Remove the fence."""
    t = text.strip()
    if t.startswith("```"):
        lines = t.split("\n")[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        t = "\n".join(lines)
    return t


def extract(pages, client):
    raw = client.propose(_prompt(pages))
    try:
        data = json.loads(_strip_fence(raw))
    except (json.JSONDecodeError, TypeError):
        raise ClaudeError("malformed") from None
    if not isinstance(data, dict) or not isinstance(data.get("figures"), list) or not isinstance(data.get("risks"), list):
        raise ClaudeError("malformed")

    figures = []
    for item in data["figures"]:
        if not isinstance(item, dict):
            raise ClaudeError("malformed")
        if item.get("metric") not in METRICS:  # closed list: unknown names are dropped (KTD4)
            continue
        _require(item, ("metric", "period", "value", "page", "quote"))
        if not isinstance(item["period"], str) or not item["period"].strip():
            raise ClaudeError("malformed")  # the period is required (R4)
        figures.append(FigureProposal(
            metric=item["metric"], period=item["period"].strip(), value=str(item["value"]),
            page=item["page"], quote=str(item["quote"]),
        ))

    risks = []
    for item in data["risks"]:
        if not isinstance(item, dict):
            raise ClaudeError("malformed")
        if item.get("category") not in RISK_CATEGORIES:
            continue
        _require(item, ("category", "page", "quote"))
        risks.append(RiskProposal(category=item["category"], page=item["page"], quote=str(item["quote"])))
    return figures, risks
