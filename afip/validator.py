"""AG-03 Validator: deterministic checks only (R4-R8, R10).

The model proposes; this module confirms. Nothing here calls a model.
"""
import re

from afip.models import METRIC_KEYWORDS, ValidatedFigure, ValidatedRisk

_HEDGE = re.compile(
    r"\b(exceeded|approximately|about|roughly|nearly|around|over|under|more than|at least|up to)\b"
)
# A range: "low-to-mid", or two amounts joined by a dash or "to", with or without currency signs.
_RANGE = re.compile(
    r"low-to-mid|mid-to-high|high-to-low|between\b.*\band\b|[\d.,%]+\s*(?:-|–|—|to)\s*\$?\d"
)
_TERMINATOR = re.compile(r"[.!?](?=\s|$)")
_THRESHOLD = 0.001  # 0.1% of the larger magnitude (R10)
_AMOUNT = re.compile(
    r"^\s*(-?)\s*\$?\s*(-?\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand|bn|m|k|%|percent)?\s*$",
    re.IGNORECASE,
)
# The first amount inside a longer value, such as "about $2,457.0" or "12 percent".
_FIRST_AMOUNT = re.compile(
    r"-?\$?\s?\d[\d,]*(?:\.\d+)?\s*(?:million|billion|thousand|bn|m|k|%|percent)?(?![A-Za-z])",
    re.IGNORECASE,
)
# Scale to millions for $ amounts; percentages compare on their own scale.
_SCALE = {None: 1.0, "million": 1.0, "m": 1.0, "billion": 1000.0, "bn": 1000.0,
          "thousand": 0.001, "k": 0.001, "%": 1.0, "percent": 1.0}


def _on_page(quote: str, pages, number: int) -> bool:
    """The quote must appear on the stated page. It may wrap onto a new line only inside a
    sentence: the next line must start with a lower-case letter (D8, 2026-12-03). That
    rule also rejects a quote that runs from one table row into the next when the PDF text
    has no "|" (NF1). Neither line may be a table row, and a line that ends in a hyphen may
    not break, so a word split at the break is UNVERIFIED (D10)."""
    flat_q = " ".join(quote.split())
    if len(flat_q) < 20 or len(flat_q.split()) < 3:
        return False  # an empty or fragment quote proves nothing (R8)
    page = next((p for p in pages if p.number == number), None)
    if page is None:
        return False
    lines = [" ".join(line.split()) for line in page.text.split("\n")]
    lines = [line for line in lines if line]
    flat = " ".join(lines)
    breaks = []  # (position of the joining space, index of the line before it)
    pos = 0
    for k, line in enumerate(lines):
        pos += len(line)
        if k < len(lines) - 1:
            breaks.append((pos, k))
        pos += 1
    start = flat.find(flat_q)
    while start != -1:
        end = start + len(flat_q)
        ok = True
        for b, k in breaks:
            if start <= b < end:
                before, after = lines[k], lines[k + 1]
                if "|" in before or "|" in after or before.endswith("-") or not after[:1].islower():
                    ok = False
                    break
        if ok:
            return True
        start = flat.find(flat_q, start + 1)
    return False


def _one_sentence(quote: str) -> bool:
    stripped = quote.strip()
    ends = list(_TERMINATOR.finditer(stripped))
    return len(ends) == 0 or (len(ends) == 1 and ends[0].end() == len(stripped))


def _no_hedge_or_range(quote: str) -> bool:
    lower = quote.lower()
    return not _HEDGE.search(lower) and not _RANGE.search(lower)


def _exact_amount(quote: str, value: str) -> bool:
    if not value or not value.strip():
        return False
    # Not part of a longer number: no letter or digit after, and no ",5" or ".5" continuing it.
    pattern = (r"(?<![0-9A-Za-z,.])" + re.escape(value.strip())
               + r"(?![0-9A-Za-z])(?![,.]\d)")
    return re.search(pattern, quote) is not None


def _names_metric(quote: str, metric: str) -> bool:
    lower = quote.lower()
    if not any(k in lower for k in METRIC_KEYWORDS.get(metric, ())):
        return False
    if not metric.startswith("adjusted") and "adjusted" in lower:
        return False  # a GAAP figure may not be confirmed by an adjusted quote
    if metric == "revenue" and ("cloud" in lower or "enterprise services" in lower):
        return False
    return True


_AMOUNT_IN_CLAUSE = re.compile(
    r"-?\$\s?\d[\d,]*(?:\.\d+)?|-?\d[\d,]*(?:\.\d+)?\s*(?:%|percent)", re.IGNORECASE
)


def _clause_after(text: str, start: int) -> str:
    """The clause from `start` to the next comma (not inside a number), semicolon,
    colon or full stop."""
    end = len(text)
    for i in range(start, len(text)):
        c = text[i]
        if c == "," and not (i + 1 < len(text) and text[i + 1].isdigit()):
            end = i
            break
        if c in ";:":
            end = i
            break
        if c == "." and not (i + 1 < len(text) and text[i + 1].isdigit()):
            end = i
            break
    return text[start:end]


def _metric_value_ok(quote: str, metric: str, value: str) -> bool:
    """R7 steps 3-4 (KTD12): the value must be the first $ or % amount after the
    metric name in the same clause. Years and bare numbers are not amounts."""
    lower = quote.lower()
    positions = [lower.find(k) for k in METRIC_KEYWORDS.get(metric, ()) if lower.find(k) >= 0]
    if not positions:
        return False
    anchor = min(positions)
    ends = [anchor + len(k) for k in METRIC_KEYWORDS[metric] if lower.startswith(k, anchor)]
    clause = _clause_after(quote, max(ends) if ends else anchor)
    m = _AMOUNT_IN_CLAUSE.search(clause)
    if not m or not value or not value.strip():
        return False
    return _amount_token(m.group(0)) == _amount_token(value)


def _amount_token(text: str) -> str:
    """The amount in a value, without spaces or a trailing unit word (for example '$2,456.8 million')."""
    m = _AMOUNT_IN_CLAUSE.search(text)
    return re.sub(r"\s", "", m.group(0) if m else text)


def _figure_status(f, pages) -> str:
    q = f.quote
    ok = (
        _on_page(q, pages, f.page)
        and _one_sentence(q)
        and _metric_value_ok(q, f.metric, f.value)
        and _names_metric(q, f.metric)
        and _no_hedge_or_range(q)
    )
    return "VERIFIED" if ok else "UNVERIFIED"


def _parse(value: str):
    """Return the amount in millions (or percent), or None if no amount can be read.
    A value that is not a bare amount is read from its first amount (for example 'about $2,457.0')."""
    text = (value or "").strip()
    m = _AMOUNT.match(text)
    if m is None:
        found = _FIRST_AMOUNT.search(text)
        m = _AMOUNT.match(found.group(0).strip()) if found else None
    if m is None:
        return None
    sign = -1.0 if m.group(1) == "-" else 1.0
    number = float(m.group(2).replace(",", ""))
    unit = m.group(3).lower() if m.group(3) else None
    return sign * number * _SCALE[unit]


def _period_key(period: str) -> str:
    """Compare period labels by their meaning: 'fiscal 2025' and 'FY2025' are the same."""
    return re.sub(r"fiscal|fy|\s", "", (period or "").lower())


def _unit_kind(value: str) -> str:
    """'%' for a percentage, '$' for a dollar amount, 'bare' for a number with no unit sign.
    Only values of the same kind are compared, so a percentage is never set against a dollar amount."""
    v = (value or "").lower()
    if "%" in v or "percent" in v:
        return "%"
    if "$" in v:
        return "$"
    return "bare"


def validate_figures(figures, pages):
    statuses = [_figure_status(f, pages) for f in figures]
    # R10 / D7: every proposal whose quote is on its stated page takes part, whether or not it verified.
    groups = {}
    for i, f in enumerate(figures):
        if _on_page(f.quote, pages, f.page):
            groups.setdefault((f.metric, _period_key(f.period), _unit_kind(f.value)), []).append(i)
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        parsed = [_parse(figures[i].value) for i in idxs]
        if any(p is None for p in parsed):
            # A value we cannot read cannot be compared, so differing text is flagged, never skipped.
            if len({figures[i].value.strip().lower() for i in idxs}) > 1:
                for i in idxs:
                    statuses[i] = "DISCREPANCY"
            continue
        hi, lo = max(parsed), min(parsed)
        base = max(abs(hi), abs(lo))
        if base > 0 and (hi - lo) / base > _THRESHOLD:
            for i in idxs:
                statuses[i] = "DISCREPANCY"
    return [ValidatedFigure(proposal=f, status=s) for f, s in zip(figures, statuses)]


def validate_risks(risks, pages):
    out = []
    for r in risks:
        ok = _on_page(r.quote, pages, r.page) and _one_sentence(r.quote)
        out.append(ValidatedRisk(proposal=r, status="VERIFIED" if ok else "UNVERIFIED"))
    return out
