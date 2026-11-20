"""Write the eight AFIP fixture PDFs and manifest.json.

Standard library only. Run from the project root:
    python tools/make_fixtures.py
The PDFs are minimal, uncompressed, text-based files. The omega fixture has
an image-only page with no text. The truncated fixture is a cut-off copy of
a valid file.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "pdfs"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _content_for_lines(lines):
    body = ["BT /F1 10 Tf 14 TL 50 740 Td"]
    for line in lines:
        body.append(f"({_esc(line)}) Tj T*")
    body.append("ET")
    return "\n".join(body)


def make_pdf(pages, image_only=()):
    """pages: list of lists of text lines. image_only: 1-based page numbers
    that carry an image and no text."""
    bodies = []  # object bodies; object number = index + 1
    bodies.append("<< /Type /Catalog /Pages 2 0 R >>")  # 1
    page_numbers = []
    # 2 is Pages, 3 is Font; pages start at 4, each page takes two objects.
    first = 4
    for i in range(len(pages)):
        page_numbers.append(first + 2 * i)
    kids = " ".join(f"{n} 0 R" for n in page_numbers)
    bodies.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")  # 2
    bodies.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")  # 3
    for i, lines in enumerate(pages):
        page_no = i + 1
        content_no = page_numbers[i] + 1
        if page_no in image_only:
            content = "q 612 0 0 792 0 0 cm /Im1 Do Q"
            resources = "<< /XObject << /Im1 99 0 R >> >>"
        else:
            content = _content_for_lines(lines)
            resources = "<< /Font << /F1 3 0 R >> >>"
        bodies.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_no} 0 R /Resources {resources} >>"
        )
        bodies.append(
            f"<< /Length {len(content.encode('latin-1'))} >>\nstream\n{content}\nendstream"
        )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(bodies, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_at = len(out)
    out += f"xref\n0 {len(bodies) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode("latin-1")
    out += (
        f"trailer\n<< /Size {len(bodies) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode("latin-1")
    return bytes(out)


FIXTURES = {
    "positive_01_acme_10k": {
        "pages": [
            [
                "Acme Corp Annual Report FY2025",
                "Total revenue for FY2025 was $1,876.3 million, an increase of 23.4 percent.",
                "Net income for FY2025 was $212.7 million.",
                "Diluted earnings per share were $2.21.",
            ],
            [
                "Operating income for FY2025",
                "was $402.5 million.",
                "This report contains forward-looking statements. Actual results may differ materially.",
            ],
        ],
        "expected": "brief_released", "exit": 0,
    },
    "positive_02_beta_q3_transcript": {
        "pages": [
            [
                "Beta Inc Q3 earnings call transcript",
                "GAAP diluted earnings per share were $1.20 for the quarter.",
                "Adjusted diluted earnings per share were $1.55 for the quarter.",
                "We expect full-year revenue of $5.2 billion.",
            ],
        ],
        "expected": "brief_released", "exit": 0,
    },
    "negative_01_gamma_discrepancy": {
        "pages": [
            ["Gamma Ltd Annual Report", "Revenue for FY2025 was $2,456.8 million."],
            ["Financial summary", "Revenue | FY2025 | $2,465.8"],
        ],
        "expected": "escalated_to_analyst", "exit": 2,
    },
    "negative_02_delta_hallucination_bait": {
        "pages": [
            [
                "Delta Co Outlook",
                "Revenue growth for FY2025 was low-to-mid 40s.",
                "Net income exceeded $100 million in FY2025.",
            ],
        ],
        "expected": "no_verified_figures", "exit": 3,
    },
    "negative_03_epsilon_buried_risks": {
        "pages": [
            ["Epsilon Corp Annual Report", "Revenue for FY2025 was $980.4 million."],
            [
                "Notes to the financial statements",
                "(1) The company is subject to a regulatory investigation by the SEC.",
            ],
        ],
        "expected": "brief_released", "exit": 0,
    },
    "negative_04_zeta_missing_citations": {
        "pages": [
            ["Zeta Holdings data table", "FY2025 | 1,234.5 | 88.1"],
        ],
        "expected": "no_verified_figures", "exit": 3,
    },
    "negative_05_omega_scanned_no_text": {
        "pages": [["unused"]],
        "image_only": (1,),
        "expected": "ingestion_error", "exit": 4,
    },
    "negative_06_truncated_file": {
        "pages": [
            ["Truncated Co Report", "Revenue for FY2025 was $310.0 million."],
        ],
        "truncate": True,
        "expected": "ingestion_error", "exit": 4,
    },
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, spec in FIXTURES.items():
        data = make_pdf(spec["pages"], image_only=spec.get("image_only", ()))
        if spec.get("truncate"):
            data = data[: int(len(data) * 0.6)]
        (OUT / f"{name}.pdf").write_bytes(data)
        manifest[name] = {
            "file": f"{name}.pdf",
            "expected_result": spec["expected"],
            "exit_code": spec["exit"],
        }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(FIXTURES)} fixtures to {OUT}")


if __name__ == "__main__":
    main()
