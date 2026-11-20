from pathlib import Path

import pytest

from afip.errors import IngestionError
from afip.reader import read_pages

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pdfs"


def test_pages_are_numbered_from_one():
    pages = read_pages(FIX / "positive_01_acme_10k.pdf")
    assert [p.number for p in pages] == [1, 2]


def test_page_text_holds_the_lines_of_that_page():
    pages = read_pages(FIX / "positive_01_acme_10k.pdf")
    assert "Total revenue for FY2025 was $1,876.3 million" in pages[0].text


def test_a_sentence_broken_across_lines_is_kept_on_its_page_with_a_line_break():
    pages = read_pages(FIX / "positive_01_acme_10k.pdf")
    assert "Operating income for FY2025\nwas $402.5 million." in pages[1].text


def test_scanned_page_with_no_text_is_an_ingestion_error_naming_the_file():
    with pytest.raises(IngestionError) as info:
        read_pages(FIX / "negative_05_omega_scanned_no_text.pdf")
    assert "negative_05_omega_scanned_no_text.pdf" in str(info.value)


def test_truncated_file_is_an_ingestion_error():
    with pytest.raises(IngestionError):
        read_pages(FIX / "negative_06_truncated_file.pdf")


def test_missing_file_is_an_ingestion_error(tmp_path):
    with pytest.raises(IngestionError):
        read_pages(tmp_path / "does_not_exist.pdf")
