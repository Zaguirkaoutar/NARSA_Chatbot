"""Extract PDF text and page-aware JSON blocks."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .pipeline import inspect_pdf

RAW = Path("data/raw")
OUT = Path("data/interim")


def main(*, raw: Path = RAW, out: Path = OUT) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="*", type=Path, help="PDF à extraire")
    parser.add_argument("--output-dir", type=Path, default=out, help="Output directory")
    parser.add_argument("--generic", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    pdfs = args.pdf or sorted(raw.rglob("*.pdf"))
    if not pdfs:
        parser.error(f"Aucun PDF trouvé dans {raw}.")
    incomplete = False
    for pdf in pdfs:
        try:
            result = inspect_pdf(pdf)
        except ValueError as exc:
            print(f"{pdf.name} : {exc}", file=sys.stderr)
            incomplete = True
            continue
        out_file = output_dir / (pdf.stem + ".txt")
        out_file.write_text("\n".join(result.pages), encoding="utf-8")
        blocks_file = output_dir / (pdf.stem + ".json")
        payload = json.dumps(
            [dict(asdict(block), document_source=block.document_source)
             for block in result.blocks], ensure_ascii=False, indent=2
        )
        blocks_file.write_text(payload + "\n", encoding="utf-8")
        for issue in result.issues:
            print(f"{pdf.name} : {issue}", file=sys.stderr)
        incomplete |= bool(result.issues)
        status = "à vérifier" if result.issues else "extrait"
        print(f"{pdf.name} -> {len(result.blocks)} blocs paginés ({status})")
    if incomplete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
