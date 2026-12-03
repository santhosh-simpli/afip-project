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


# NF3 (settling test, 2026-12-03): modern PDFs keep the page tree and pages inside
# compressed object streams (/Type /ObjStm), not as top-level "N 0 obj" bodies.
# A real annual report was rejected with "no pages found" because of this.

def _object_stream_pdf(path, page_text):
    import zlib

    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
    }
    header, body, offset = [], [], 0
    for num, data in objs.items():
        header.append(f"{num} {offset}")
        body.append(data)
        offset += len(data) + 1
    head = (" ".join(header) + "\n").encode()
    stream_data = head + b"\n".join(body) + b"\n"
    compressed = zlib.compress(stream_data)

    content = f"BT /F1 12 Tf 72 700 Td ({page_text}) Tj ET".encode()
    out = b"%PDF-1.5\n"
    out += (b"5 0 obj\n<< /Type /ObjStm /N 3 /First " + str(len(head)).encode()
            + b" /Filter /FlateDecode /Length " + str(len(compressed)).encode()
            + b" >>\nstream\n" + compressed + b"\nendstream\nendobj\n")
    out += (b"4 0 obj\n<< /Length " + str(len(content)).encode() + b" >>\nstream\n"
            + content + b"\nendstream\nendobj\n")
    out += b"startxref\n0\n%%EOF\n"
    path.write_bytes(out)
    return path


def test_pages_inside_an_object_stream_are_read(tmp_path):
    pdf = _object_stream_pdf(tmp_path / "objstm.pdf", "Total revenue for FY2025 was $1,876.3 million.")
    pages = read_pages(pdf)
    assert [p.number for p in pages] == [1]
    assert "Total revenue for FY2025 was $1,876.3 million." in pages[0].text


# Step 3 (settling test, 2026-12-03): text must be decoded through its font.
# Type0 (Identity-H) fonts map 2-byte codes through /ToUnicode; simple fonts with
# WinAnsiEncoding are Windows-1252 bytes. Without this the Reader read glyph bytes.

def _write_pdf(path, objs):
    """objs: {num: dict_text_bytes} or {num: (dict_text_bytes, stream_bytes)}, written top-level."""
    out = b"%PDF-1.5\n"
    for num in sorted(objs):
        v = objs[num]
        if isinstance(v, tuple):
            extra, data = v
            out += (f"{num} 0 obj\n<< {extra.decode()} /Length {len(data)} >>\nstream\n".encode()
                    + data + b"\nendstream\nendobj\n")
        else:
            out += f"{num} 0 obj\n".encode() + v + b"\nendobj\n"
    out += b"startxref\n0\n%%EOF\n"
    path.write_bytes(out)
    return path


_TOUNICODE = (b"/CIDInit /ProcSet findresource begin\n"
              b"2 begincmap\n"
              b"1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
              b"2 beginbfchar\n<0011> <0054>\n<0012> <00660069>\nendbfchar\n"
              b"1 beginbfrange\n<0013> <0014> <0061>\nendbfrange\n"
              b"endcmap\n")


def _font_pdf(path, content):
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources 6 0 R /Contents 4 0 R >>",
        4: (b"", content),
        5: b"<< /Type /Font /Subtype /Type0 /BaseFont /Demo /Encoding /Identity-H /ToUnicode 8 0 R >>",
        6: b"<< /Font << /F1 5 0 R /F2 9 0 R >> >>",
        8: (b"", _TOUNICODE),
        9: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    }
    return _write_pdf(path, objs)


def test_cid_font_text_is_decoded_through_to_unicode(tmp_path):
    content = b"BT /F1 12 Tf 72 700 Td <00110012001300140013> Tj ET"
    pdf = _font_pdf(tmp_path / "cid.pdf", content)
    text = read_pages(pdf)[0].text
    assert "Tfiab" in text  # 0011 -> T, 0012 -> "fi" (a ligature), 0013/0014 -> a, b via a range


def test_winansi_simple_font_decodes_windows_1252_quotes(tmp_path):
    content = b"BT /F2 12 Tf 72 700 Td (\x93Revenue\x94 rose) Tj ET"
    pdf = _font_pdf(tmp_path / "winansi.pdf", content)
    assert "\u201cRevenue\u201d rose" in read_pages(pdf)[0].text
