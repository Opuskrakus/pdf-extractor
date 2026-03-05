# PDF VAT Extractor

Small Python script that scans all PDFs in `pdf/` and extracts key values into a CSV.

## What it extracts (per PDF)

- Acceptance date (e.g. `2025-10-06`)
- Issue/publication date (e.g. `2025-10-07`)
- Declaration number (e.g. `25CHEI003829646611.1`)
- Tax base in CHF (value following the “tax base” label)
- VAT amount in CHF

The script supports German/French/Italian label variants found in these documents.

## Setup

Create and activate a virtualenv (example):

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

If you already have the provided `venv/`, you can also run with `venv/bin/python`.

## Run

Default (reads `pdf/`, writes `extracted.csv`):

```bash
venv/bin/python extract_pdfs.py
```

Custom input/output:

```bash
venv/bin/python extract_pdfs.py --pdf-dir pdf --out extracted.csv
```

## Output CSV

`extracted.csv` has one row per PDF with these columns:

- `pdf_file`
- `acceptance_date`
- `issue_date`
- `declaration_number`
- `tax_base_chf`
- `vat_chf`
