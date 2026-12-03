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


# D9: the value must appear as written -----------------------------------------

def test_scale_conversion_of_the_value_is_unverified():
    pages = _pages("Revenue for FY2025 was $12.5 billion.")
    v = validate_figures([_fig("revenue", "12,500,000,000", 1, "Revenue for FY2025 was $12.5 billion.")], pages)
    assert v[0].status == "UNVERIFIED"


# D8 (lower-case continuation rule, 2026-12-03): a line break inside a quote is
# accepted only when the next line starts with a lower-case letter.

def test_break_before_a_dollar_amount_is_unverified_because_a_row_may_start_that_way():
    pages = _pages("Diluted EPS for FY2025 was\n$2.21 for the quarter.")
    v = validate_figures([_fig("diluted EPS", "$2.21", 1, "Diluted EPS for FY2025 was $2.21 for the quarter.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_break_before_a_capital_letter_is_unverified_because_it_may_be_a_new_row():
    pages = _pages("Diluted EPS for FY2025 was $2.21\nAs reported in the quarter.")
    v = validate_figures([_fig("diluted EPS", "$2.21", 1, "Diluted EPS for FY2025 was $2.21 As reported in the quarter.")], pages)
    assert v[0].status == "UNVERIFIED"


def test_quote_running_from_one_table_row_into_the_next_is_unverified_by_the_pipe_rule():
    # The value check passes here (the first amount after "revenue" is $2,465.8), so only the table rule rejects it.
    pages = _pages("Revenue | FY2025 | $2,465.8\nNet income | FY2025 | $212.7")
    v = validate_figures([_fig("revenue", "$2,465.8", 1, "Revenue | FY2025 | $2,465.8 Net income | FY2025 | $212.7")], pages)
    assert v[0].status == "UNVERIFIED"


def test_break_at_a_sentence_end_makes_a_two_sentence_quote_unverified():
    pages = _pages("Revenue was up.\nNet income for FY2025 was $212.7 million.")
    v = validate_figures(
        [_fig("net income", "$212.7", 1, "Revenue was up. Net income for FY2025 was $212.7 million.")], pages
    )
    assert v[0].status == "UNVERIFIED"


def test_word_split_by_a_hyphen_at_the_break_is_unverified():
    pages = _pages("Diluted EPS was $2.21 for the quar-\nter.")
    v = validate_figures([_fig("diluted EPS", "$2.21", 1, "Diluted EPS was $2.21 for the quar- ter.")], pages)
    assert v[0].status == "UNVERIFIED"


# R6 / D7: discrepancies ----------------------------------------------------------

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


def test_difference_of_0_2_percent_is_a_discrepancy():
    pages = _pages("Revenue for FY2025 was $1000.0 million.", "Revenue | FY2025 | $1002.0")
    v = validate_figures(
        [
            _fig("revenue", "$1000.0", 1, "Revenue for FY2025 was $1000.0 million."),
            _fig("revenue", "$1002.0", 2, "Revenue | FY2025 | $1002.0"),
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


def test_a_difference_of_0_1_percent_or_less_is_not_flagged_even_with_an_unverified_mention():
    pages = _pages("Revenue for FY2025 was $1000.0 million.", "Revenue | FY2025 | about $1000.9")
    v = validate_figures(
        [
            _fig("revenue", "$1000.0", 1, "Revenue for FY2025 was $1000.0 million."),
            _fig("revenue", "$1000.9", 2, "Revenue | FY2025 | about $1000.9"),
        ],
        pages,
    )
    assert [x.status for x in v] == ["VERIFIED", "UNVERIFIED"]


def test_an_unverified_mention_on_its_page_causes_a_discrepancy():
    # D7: the comparison covers every proposal whose quote is on its stated page.
    pages = _pages("Revenue for FY2025 was $2,456.8 million.", "Revenue | FY2025 | about $9,999.0")
    v = validate_figures(
        [
            _fig("revenue", "$2,456.8", 1, "Revenue for FY2025 was $2,456.8 million."),
            _fig("revenue", "$9,999.0", 2, "Revenue | FY2025 | about $9,999.0"),
        ],
        pages,
    )
    assert [x.status for x in v] == ["DISCREPANCY", "DISCREPANCY"]


def test_a_mention_whose_quote_is_not_on_its_page_takes_no_part_in_the_comparison():
    pages = _pages("Revenue for FY2025 was $2,456.8 million.", "Other text.")
    v = validate_figures(
        [
            _fig("revenue", "$2,456.8", 1, "Revenue for FY2025 was $2,456.8 million."),
            _fig("revenue", "$9,999.0", 2, "Revenue for FY2025 was $9,999.0 million."),
        ],
        pages,
    )
    assert [x.status for x in v] == ["VERIFIED", "UNVERIFIED"]


def test_a_percentage_mention_is_not_compared_with_a_dollar_amount():
    pages = _pages("Revenue for FY2025 was $2,456.8 million.", "Revenue growth for FY2025 was low-to-mid 40s.")
    v = validate_figures(
        [
            _fig("revenue", "$2,456.8", 1, "Revenue for FY2025 was $2,456.8 million."),
            _fig("revenue", "40", 2, "Revenue growth for FY2025 was low-to-mid 40s."),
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
