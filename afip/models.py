"""Closed names and record types shared by every stage."""
from dataclasses import dataclass

METRICS = (
    "revenue",
    "net income",
    "diluted EPS",
    "operating income",
    "EBITDA",
    "gross margin",
    "adjusted EBITDA",
    "adjusted diluted EPS",
    "cloud revenue",
    "enterprise services revenue",
)

RISK_CATEGORIES = (
    "safe_harbor",
    "guidance",
    "guidance_revision",
    "acquisition",
    "regulatory_investigation",
    "qualified_projection",
)

# Words that must appear in a quote for it to name the metric (R7 step 4).
METRIC_KEYWORDS = {
    "revenue": ("revenue",),
    "net income": ("net income",),
    "diluted EPS": ("diluted earnings per share", "diluted eps"),
    "operating income": ("operating income",),
    "EBITDA": ("ebitda",),
    "gross margin": ("gross margin",),
    "adjusted EBITDA": ("adjusted ebitda",),
    "adjusted diluted EPS": ("adjusted diluted earnings per share", "adjusted diluted eps"),
    "cloud revenue": ("cloud revenue",),
    "enterprise services revenue": ("enterprise services revenue",),
}


def is_known_metric(name: str) -> bool:
    return name in METRICS


def is_known_category(name: str) -> bool:
    return name in RISK_CATEGORIES


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class FigureProposal:
    metric: str
    period: str
    value: str
    page: int
    quote: str


@dataclass(frozen=True)
class RiskProposal:
    category: str
    page: int
    quote: str


@dataclass(frozen=True)
class ValidatedFigure:
    proposal: FigureProposal
    status: str  # VERIFIED, UNVERIFIED or DISCREPANCY


@dataclass(frozen=True)
class ValidatedRisk:
    proposal: RiskProposal
    status: str  # VERIFIED or UNVERIFIED
