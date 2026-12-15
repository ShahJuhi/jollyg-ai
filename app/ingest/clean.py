import re
from collections import Counter

# lines like "Page 3 of 41" or just "- 12 -"
PAGE_NO = re.compile(r"^\s*(page\s*\d+(\s*of\s*\d+)?|-?\s*\d{1,4}\s*-?)\s*$", re.I)

# SC judgment PDFs carry an e-signature stamp on page 1 and sometimes elsewhere
SIGNATURE_STAMP = re.compile(
    r"^\s*(signature not verified|digitally signed by\b.*|date:\s*\d{4}\.\d{2}\.\d{2}.*|\d{2}:\d{2}:\d{2}\s*ist|reason:\s*)\s*$",
    re.I,
)


def clean_text(text):
    text = text.replace("\r\n", "\n").replace("\x0c", "\n")
    # pdf extraction loves to break words across lines with a hyphen
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

    lines = [ln.rstrip() for ln in text.split("\n")]
    lines = [ln for ln in lines if not PAGE_NO.match(ln) and not SIGNATURE_STAMP.match(ln)]
    lines = _drop_running_headers(lines)

    text = "\n".join(lines)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _drop_running_headers(lines, min_repeats=4):
    """Court PDFs repeat the case title on every page. If a short line shows up
    many times it's almost certainly a header/footer, not content."""
    counts = Counter(ln.strip() for ln in lines if 0 < len(ln.strip()) < 90)
    noisy = {ln for ln, n in counts.items() if n >= min_repeats}
    return [ln for ln in lines if ln.strip() not in noisy]
