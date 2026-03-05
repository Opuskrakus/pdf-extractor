#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import fitz  # PyMuPDF


# These documents can be German/French (and sometimes other languages).
ACCEPTANCE_DATE_RE = re.compile(
    r"(?:Annahmedatum|Date d['’]acceptation|Data di accettazione|Accettato Data)\s*:\s*(\d{4}-\d{2}-\d{2})"
)
ISSUE_DATE_RE = re.compile(
    r"(?:Ausstellungsdatum|Date de publication|Date d['’]émission|Date d['’]emission|Date d['’]établissement|Date d['’]etablissement|Data di pubblicazione|Data di emissione|Data di rilascio)\s*:\s*(\d{4}-\d{2}-\d{2})"
)
DECLARATION_RE = re.compile(
    r"(?:Zollanmeldungsnummer|Numéro de déclaration en douane|Numero di dichiarazione in dogana|Numero di dichiarazione doganale)\s*:\s*([0-9]{2}CHEI[0-9]+\.[0-9]+)"
)
DECLARATION_FALLBACK_RE = re.compile(r"\b\d{2}CHEI\d+\.\d+\b")

# Matches numbers like: 92.00, 8.1, 1'234.50, 1 234,50
NUMBER_TOKEN_RE = re.compile(r"[-+]?\d[\d'’ ]*(?:[.,]\d+)?")


@dataclass(frozen=True)
class ExtractedRow:
    pdf_file: str
    acceptance_date: Optional[str]
    issue_date: Optional[str]
    declaration_number: Optional[str]
    tax_base_chf: Optional[float]
    vat_chf: Optional[float]


def pdf_to_text(pdf_path: Path) -> str:
    doc = fitz.open(pdf_path)
    try:
        return "\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()


def _parse_number_token(token: str) -> float:
    cleaned = token.strip().replace("’", "'").replace("'", "").replace(" ", "")

    # Handle decimal comma / thousands separators.
    if "," in cleaned and "." in cleaned:
        # If the last separator is a comma, treat comma as decimal.
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")

    return float(cleaned)


def _first_match(pattern: re.Pattern[str], text: str) -> Optional[str]:
    match = pattern.search(text)
    return match.group(1) if match else None


def _extract_declaration_number(text: str) -> Optional[str]:
    number = _first_match(DECLARATION_RE, text)
    if number:
        return number

    # Fallback: first occurrence anywhere.
    match = DECLARATION_FALLBACK_RE.search(text)
    return match.group(0) if match else None


def _extract_tax_values(lines: list[str]) -> tuple[Optional[float], Optional[float]]:
    """Extract tax base and VAT amount from lines.

    Expected structure in these PDFs (language varies):
      Bemessungsgrundlage MWST: / Base de calcul TVA:
      <base>
      <rate>
      <vat>

    This function keeps some flexibility by scanning forward for the first
    2-3 numeric tokens after the label.
    """

    tax_base_labels = (
        "Bemessungsgrundlage MWST",
        "Base de calcul TVA",
        "Base de calcul de la TVA",
        "Base di calcolo IVA",
        "Base di calcolo per l'IVA",
        "Base di calcolo per l’IVA",
    )

    stop_prefixes = (
        # German
        "Präferenz",
        "Eigenmasse",
        "Ausbesserung",
        "Zusatzmenge",
        "besondere Vermerke",
        "Packstücke",
        "Hinweis",
        "Zollanmeldungsnummer",
        # French
        "Préférence",
        "Poids Net",
        "Poids",
        "Réparation",
        "Notes spéciales",
        "Forfaits",
        "Indication",
        "Numéro de déclaration",
        # Italian (best-effort)
        "Preferenza",
        "Peso",
        "Riparazione",
        "Note speciali",
        "Numero di dichiarazione",
    )

    for i, line in enumerate(lines):
        if not any(label in line for label in tax_base_labels):
            continue

        numbers: list[float] = []
        for j in range(i + 1, min(len(lines), i + 30)):
            next_line = lines[j].strip()
            if not next_line:
                continue
            if next_line.startswith(stop_prefixes):
                break

            for token in NUMBER_TOKEN_RE.findall(next_line):
                try:
                    numbers.append(_parse_number_token(token))
                except ValueError:
                    continue

            if len(numbers) >= 3:
                break

        if not numbers:
            return None, None

        tax_base = numbers[0]
        vat = (
            numbers[2]
            if len(numbers) >= 3
            else (numbers[1] if len(numbers) >= 2 else None)
        )
        return tax_base, vat

    return None, None


def extract_from_pdf(pdf_path: Path) -> ExtractedRow:
    text = pdf_to_text(pdf_path)
    lines = text.splitlines()

    acceptance_date = _first_match(ACCEPTANCE_DATE_RE, text)
    issue_date = _first_match(ISSUE_DATE_RE, text)
    declaration_number = _extract_declaration_number(text)
    tax_base, vat = _extract_tax_values(lines)

    return ExtractedRow(
        pdf_file=pdf_path.name,
        acceptance_date=acceptance_date,
        issue_date=issue_date,
        declaration_number=declaration_number,
        tax_base_chf=tax_base,
        vat_chf=vat,
    )


def iter_pdfs(pdf_dir: Path) -> Iterable[Path]:
    yield from sorted(p for p in pdf_dir.glob("*.pdf") if p.is_file())


def write_csv(rows: Iterable[ExtractedRow], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "pdf_file",
                "acceptance_date",
                "issue_date",
                "declaration_number",
                "tax_base_chf",
                "vat_chf",
            ],
        )
        writer.writeheader()

        for row in rows:
            writer.writerow(
                {
                    "pdf_file": row.pdf_file,
                    "acceptance_date": row.acceptance_date or "",
                    "issue_date": row.issue_date or "",
                    "declaration_number": row.declaration_number or "",
                    "tax_base_chf": f"{row.tax_base_chf:.2f}"
                    if row.tax_base_chf is not None
                    else "",
                    "vat_chf": f"{row.vat_chf:.2f}" if row.vat_chf is not None else "",
                }
            )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Extract VAT values from PDFs in a folder and output CSV"
    )
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        default=Path("pdf"),
        help="Folder containing PDF files (default: pdf)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("extracted.csv"),
        help="Output CSV path (default: extracted.csv)",
    )
    args = parser.parse_args(argv)

    if not args.pdf_dir.exists() or not args.pdf_dir.is_dir():
        print(f"ERROR: pdf dir not found: {args.pdf_dir}", file=sys.stderr)
        return 2

    pdfs = list(iter_pdfs(args.pdf_dir))
    if not pdfs:
        print(f"No PDFs found in: {args.pdf_dir}", file=sys.stderr)
        return 1

    rows: list[ExtractedRow] = []
    for pdf_path in pdfs:
        try:
            rows.append(extract_from_pdf(pdf_path))
        except Exception as e:  # noqa: BLE001
            print(f"ERROR extracting {pdf_path.name}: {e}", file=sys.stderr)
            rows.append(
                ExtractedRow(
                    pdf_file=pdf_path.name,
                    acceptance_date=None,
                    issue_date=None,
                    declaration_number=None,
                    tax_base_chf=None,
                    vat_chf=None,
                )
            )

    write_csv(rows, args.out)
    print(f"Wrote {len(rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
