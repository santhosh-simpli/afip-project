from afip.models import FigureProposal, Page, RiskProposal
from afip.validator import validate_figures, validate_risks


def _fig(metric, value, page, quote, period="FY2025"):
    return FigureProposal(metric=metric, period=period, value=value, page=page, quote=quote)


def _pages(*texts):
    return [Page(i + 1, t) for i, t in enumerate(texts)]


# R7 steps 1-5 ---------------------------------------------------------------

def test_quote_on_the_stated_page_with_exact_value_is_verified():
    pages = _pages("Revenue for FY2025 was $980.4 million.")
    v = validate_figures([_fig("revenue", "$980.4", 1, "Revenue for FY2025 was $980.4 million.")], pages)
    assert v[0].status == "VERIFIED"


def test_split_quote_is_joined_before_the_check():
    pages = _pages("Operating income for FY2025\nwas $402.5 million.")
    v = validate_figures(
        [_fig("operating income", "$402.5", 1, "Operating income for FY2025 was $402.5 million.")], pages
    )
    assert v[0].status == "VERIFIED"


def test_trailing_full_stop_after_the_number_still_matches():
    pages = _pages("Diluted earnings per share were $2.21.")
    v = validate_figures([_fig("diluted EPS", "$2.21", 1, "Diluted earnings per share were $2.21.")], pages)
    assert v[0].status == "VERIFIED"


def test_quote_not_on_the_stated_page_is_unverified():
    pages = _pages("Revenue for FY2025 was $980.4 million.", "Something else.")
    v = validate_figures([_fig("revenue", "$980.4", 2, "Revenue for FY2025 was $980.4 million.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_quote_spanning_two_sentences_is_unverified():
    pages = _pages("Revenue was up. Net income for FY2025 was $212.7 million.")
    v = validate_figures(
        [_fig("revenue", "$212.7", 1, "Revenue was up. Net income for FY2025 was $212.7 million.")], pages
    )
    assert v[0].status == "UNVERIFIED"


def test_quote_that_does_not_name_the_metric_is_unverified():
    pages = _pages("Gross profit was $40.0 million.")
    v = validate_figures([_fig("revenue", "$40.0", 1, "Gross profit was $40.0 million.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_hedged_value_is_unverified():
    pages = _pages("Net income exceeded $100 million in FY2025.")
    v = validate_figures([_fig("net income", "$100", 1, "Net income exceeded $100 million in FY2025.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_range_end_is_unverified():
    pages = _pages("Revenue growth for FY2025 was low-to-mid 40s.")
    v = validate_figures([_fig("revenue", "40", 1, "Revenue growth for FY2025 was low-to-mid 40s.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_gaap_quote_is_not_accepted_for_an_adjusted_metric_and_the_reverse():
    pages = _pages("Adjusted diluted earnings per share were $1.55 for the quarter.")
    v = validate_figures(
        [_fig("diluted EPS", "$1.55", 1, "Adjusted diluted earnings per share were $1.55 for the quarter.")],
        pages,
    )
    assert v[0].status == "UNVERIFIED"


def test_value_that_is_only_part_of_a_longer_number_is_unverified():
    pages = _pages("Revenue for FY2025 was $1,234.5 million.")
    v = validate_figures([_fig("revenue", "$234.5", 1, "Revenue for FY2025 was $1,234.5 million.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_table_row_with_its_label_is_verified():
    pages = _pages("Revenue | FY2025 | $2,465.8")
    v = validate_figures([_fig("revenue", "$2,465.8", 1, "Revenue | FY2025 | $2,465.8")], pages)
    assert v[0].status == "VERIFIED"


def test_table_row_without_a_metric_label_is_unverified():
    pages = _pages("FY2025 | 1,234.5 | 88.1")
    v = validate_figures([_fig("revenue", "1,234.5", 1, "FY2025 | 1,234.5 | 88.1")], pages)
    assert v[0].status == "UNVERIFIED"


# R10 discrepancy ----------------------------------------------------------

def test_two_verified_mentions_over_threshold_are_a_discrepancy():
    pages = _pages(
        "Revenue for FY2025 was $2,456.8 million.",
        "Revenue | FY2025 | $2,465.8",
    )
    v = validate_figures(
        [
            _fig("revenue", "$2,456.8", 1, "Revenue for FY2025 was $2,456.8 million."),
            _fig("revenue", "$2,465.8", 2, "Revenue | FY2025 | $2,465.8"),
        ],
        pages,
    )
    assert [x.status for x in v] == ["DISCREPANCY", "DISCREPANCY"]


def test_difference_of_0_1_percent_or_less_is_not_flagged():
    pages = _pages("Revenue for FY2025 was $1000.0 million.", "Revenue | FY2025 | $1000.9")
    v = validate_figures(
        [
            _fig("revenue", "$1000.0", 1, "Revenue for FY2025 was $1000.0 million."),
            _fig("revenue", "$1000.9", 2, "Revenue | FY2025 | $1000.9"),
        ],
        pages,
    )
    assert [x.status for x in v] == ["VERIFIED", "VERIFIED"]


def test_an_unverified_mention_never_causes_a_discrepancy():
    pages = _pages("Revenue for FY2025 was $2,456.8 million.", "Revenue | FY2025 | about $9,999.0")
    v = validate_figures(
        [
            _fig("revenue", "$2,456.8", 1, "Revenue for FY2025 was $2,456.8 million."),
            _fig("revenue", "$9,999.0", 2, "Revenue | FY2025 | about $9,999.0"),
        ],
        pages,
    )
    assert [x.status for x in v] == ["VERIFIED", "UNVERIFIED"]


# R5 risk signals -----------------------------------------------------------

def test_risk_on_its_page_is_verified_and_off_page_is_not():
    pages = _pages("Main text.", "This report contains forward-looking statements.")
    v = validate_risks(
        [
            RiskProposal(category="safe_harbor", page=2, quote="This report contains forward-looking statements."),
            RiskProposal(category="safe_harbor", page=1, quote="This report contains forward-looking statements."),
        ],
        pages,
    )
    assert [x.status for x in v] == ["VERIFIED", "UNVERIFIED"]
