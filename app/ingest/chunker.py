"""Legal-aware chunking.

Fixed-size chunks cut sections in half, and then the model quotes half a
proviso. So we first split on the structure lawyers actually cite (sections in
an act, numbered paragraphs in a judgment), then pack those units into chunks of
roughly `max_tokens` words. Only a unit that is too big on its own gets the
sliding window treatment.
"""
import re
from dataclasses import dataclass, field

# Statutes: we only trust the "Section 138." lines the loader wrote. Section bodies
# quote state amendments ("115. Revision.--", "Rule 15A") and those must NOT start
# a new unit - learned that the hard way on cpc.json.
STATUTE_HEADING = re.compile(r"^Section (?P<num>\d+[A-Z]*)\. ")

# Fallback for India Code PDFs, which print sections as "138. Dishonour of cheque ...—Where".
# The "Title.—" dash is the giveaway. Only used when no "Section N." lines exist.
INDIA_CODE_HEADING = re.compile(r"^\s*(?P<num>\d+[A-Z]*)\.\s+[A-Z][^\n]{2,150}?\.\s*(?:—|–|--|-)")

# Judgments: numbered paragraphs "12." / "12)". No re.I: we need a real capital
# after the number, or "12. lakh was paid" wrapped onto a new line would split.
PARA_HEADING = re.compile(r"^\s*(?P<num>\d{1,3})[\.\)]\s+(?=[A-Z\"'(])")
SENTENCE_END = re.compile(r"(?<=[.;:?!])\s+(?=[A-Z(\"'])")


@dataclass
class Chunk:
    text: str
    label: str  # human readable locator, e.g. "Section 73" or "paras 12-14"
    position: int  # order inside the document
    extra: dict = field(default_factory=dict)


def _words(s):
    return len(s.split())


def split_units(text, doc_type="judgment"):
    """Return a list of (label, text) using headings found at line starts."""
    if doc_type == "statute":
        pattern, prefix = STATUTE_HEADING, "Section "
        if not re.search(STATUTE_HEADING.pattern, text, re.M):
            pattern = INDIA_CODE_HEADING
    else:
        pattern, prefix = PARA_HEADING, "para "

    units = []
    label, buf = "preamble", []
    for line in text.split("\n"):
        m = pattern.match(line)
        if m:
            if "".join(buf).strip():
                units.append((label, "\n".join(buf).strip()))
            label = prefix + m.group("num")
            buf = [line]
        else:
            buf.append(line)

    if "".join(buf).strip():
        units.append((label, "\n".join(buf).strip()))
    return units


def _window(text, max_tokens, overlap):
    """Sliding window over sentences, used only for oversized units."""
    sentences = SENTENCE_END.split(text)
    out, cur = [], []
    for s in sentences:
        cur.append(s)
        if _words(" ".join(cur)) >= max_tokens:
            out.append(" ".join(cur))
            # carry the tail over so a holding split across the boundary survives
            tail, n = [], 0
            for prev in reversed(cur):
                n += _words(prev)
                tail.insert(0, prev)
                if n >= overlap:
                    break
            cur = tail
    if cur and (not out or " ".join(cur) != out[-1]):
        out.append(" ".join(cur))
    return out


def _merge_label(first, last):
    if first == last:
        return first
    if first.startswith("para ") and last.startswith("para "):
        return f"paras {first[5:]}-{last[5:]}"
    return f"{first} to {last}"


def chunk_text(text, max_tokens=200, overlap=40, doc_type="judgment"):
    chunks = []
    pending, pending_labels = [], []

    def flush():
        if pending:
            label = _merge_label(pending_labels[0], pending_labels[-1])
            chunks.append(Chunk("\n\n".join(pending), label, len(chunks)))
            pending.clear()
            pending_labels.clear()

    for label, body in split_units(text, doc_type):
        size = _words(body)

        if size > max_tokens:
            flush()
            for i, piece in enumerate(_window(body, max_tokens, overlap)):
                chunks.append(Chunk(piece, label, len(chunks), {"part": i + 1}))
            continue

        # Acts: one section per chunk, never packed. A chunk labelled "Section 8 to
        # Section 10" can't be cited as "Section 9", and lawyers cite sections.
        # Judgments: short paragraphs are packed, the paragraph range is still precise.
        if doc_type == "statute" or _words("\n".join(pending)) + size > max_tokens:
            flush()
        pending.append(body)
        pending_labels.append(label)

    flush()
    return chunks
