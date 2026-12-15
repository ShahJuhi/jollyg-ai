"""Download a small, focused set of Indian Supreme Court judgments.

Source: https://registry.opendata.aws/indian-supreme-court-judgments/
CC-BY-4.0, maintained by Dattam Labs. Public bucket, plain HTTPS works.

How it works:
  1. get metadata.parquet for one year (a few MB, one row per judgment)
  2. keep rows whose title/description/citation match --grep
  3. download only those PDFs:  data/pdf/year=YYYY/english/{path}_EN.pdf
  4. write {path}_EN.meta.json next to each PDF so ingest knows the court/date/bench

    python -m scripts.fetch_sc_india --year 2024 --grep "138|negotiable|cheque" --limit 50
    python -m scripts.fetch_sc_india --year 2024 --limit 30       # no filter, first 30
"""
import argparse
import json
import re
import time
from pathlib import Path

import httpx
import pandas as pd

BUCKET_URL = "https://indian-supreme-court-judgments.s3.amazonaws.com"
KEEP_COLS = ["title", "petitioner", "respondent", "description", "judge", "author_judge",
             "citation", "case_id", "cnr", "decision_date", "disposal_nature", "path", "nc_display"]


def get_metadata(client, year, cache_dir):
    cache = cache_dir / f"metadata_{year}.parquet"
    if not cache.exists():
        url = f"{BUCKET_URL}/metadata/parquet/year={year}/metadata.parquet"
        print("fetching", url)
        r = client.get(url)
        r.raise_for_status()
        cache.write_bytes(r.content)
    return pd.read_parquet(cache)


def pick_rows(df, pattern, limit):
    if pattern:
        hay = (df["title"].fillna("") + " " + df["description"].fillna("") + " "
               + df["citation"].fillna(""))
        df = df[hay.str.contains(pattern, flags=re.I, regex=True)]
    return df.head(limit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--grep", default="", help="regex over title/description/citation")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--out", default="data/raw/sc")
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between downloads")
    args = ap.parse_args()

    out = Path(args.out) / str(args.year)
    out.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=120, follow_redirects=True)

    df = get_metadata(client, args.year, Path(args.out))
    print(f"{len(df)} judgments in {args.year} metadata")
    rows = pick_rows(df, args.grep, args.limit)
    print(f"{len(rows)} selected")
    if rows.empty:
        print("nothing matched - loosen --grep, or look at df['description'] to see what's in there")
        return

    saved = skipped = 0
    for _, row in rows.iterrows():
        name = f"{row['path']}_EN"
        pdf_path = out / f"{name}.pdf"
        if pdf_path.exists():
            skipped += 1
            continue

        url = f"{BUCKET_URL}/data/pdf/year={args.year}/english/{name}.pdf"
        r = client.get(url)
        if r.status_code != 200:
            print(f"  {r.status_code} {name} (no english pdf?)")
            continue
        pdf_path.write_bytes(r.content)

        meta = {k: (None if pd.isna(row.get(k)) else str(row.get(k))) for k in KEEP_COLS}
        meta.update({
            "court": "Supreme Court of India",
            "year": str(args.year),
            "doc_type": "judgment",
            "source_url": url,
            "licence": "CC-BY-4.0, Indian Supreme Court Judgments dataset (Dattam Labs, AWS Open Data)",
        })
        (out / f"{name}.meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        saved += 1
        print(f"  {name}  {len(r.content) // 1024} KB  {(meta['title'] or '')[:70]}")
        time.sleep(args.delay)  # be nice to a free, volunteer-run bucket

    print(f"done: saved={saved} already_there={skipped} -> {out}")


if __name__ == "__main__":
    main()
