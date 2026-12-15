"""Download bare acts as JSON from the civictech-India repo on GitHub.

    python -m scripts.fetch_bare_acts

Only acts that are still in force and parse cleanly are on by default.
IPC / CrPC / Evidence Act are in that repo too, but were replaced by
BNS / BNSS / BSA from 1 July 2024, so don't index them as current law.
hma.json is a CSV squashed into JSON keys - unusable without hand repair.
"""
import argparse
from pathlib import Path

import httpx

BASE = "https://raw.githubusercontent.com/civictech-India/Indian-Law-Penal-Code-Json/main"

ACTS = {
    "nia": "Negotiable Instruments Act, 1881",
    "cpc": "Code of Civil Procedure, 1908",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw/acts")
    ap.add_argument("--acts", nargs="+", default=list(ACTS))
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for code in args.acts:
        r = httpx.get(f"{BASE}/{code}.json", timeout=60, follow_redirects=True)
        r.raise_for_status()
        (out / f"{code}.json").write_bytes(r.content)
        print(f"{code}.json  {len(r.content) // 1024} KB  ({ACTS.get(code, '?')})")


if __name__ == "__main__":
    main()
