"""Bulk ingest a folder.

    python -m scripts.ingest data/samples
    python -m scripts.ingest data/raw/sc_india --court "Supreme Court of India"
"""
import argparse
import sys
from pathlib import Path

from app.config import settings
from app.ingest.loaders import SUPPORTED
from app.ingest.pipeline import ingest_file
from app.rag import Rag


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--court", default="")
    ap.add_argument("--year", default="")
    ap.add_argument("--doc-type", default="")
    args = ap.parse_args(argv)

    files = sorted(p for p in Path(args.folder).rglob("*") if p.suffix.lower() in SUPPORTED)
    if not files:
        # not an error: `make index` runs this for sc/ even before any judgments are downloaded
        print(f"no supported files under {args.folder}, skipping")
        return 0

    rag = Rag(settings)
    added = skipped = failed = 0
    for i, path in enumerate(files, 1):
        try:
            _, n, was_dup = ingest_file(
                rag, path, {"court": args.court, "year": args.year, "doc_type": args.doc_type}
            )
        except Exception as e:  # one bad PDF shouldn't kill a 5000 file run
            failed += 1
            print(f"[{i}/{len(files)}] FAIL {path.name}: {e}")
            continue
        if was_dup:
            skipped += 1
        else:
            added += 1
            print(f"[{i}/{len(files)}] {path.name}: {n} chunks")

    print(f"done. added={added} skipped={skipped} failed={failed}")
    rag.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
