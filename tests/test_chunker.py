from pathlib import Path

from app.ingest.chunker import chunk_text, split_units
from app.ingest.clean import clean_text
from app.ingest.loaders import clean_act_text, load_file

FIX = Path(__file__).parent / "fixtures"


def act_text(name):
    text, _ = load_file(FIX / name)
    return clean_text(text)


def test_act_json_becomes_one_unit_per_section():
    labels = [label for label, _ in split_units(act_text("nia.json"), "statute")]
    assert labels == ["Section 8", "Section 9", "Section 138", "Section 139",
                      "Section 141", "Section 142", "Section 143A", "Section 147"]


def test_amendment_text_inside_cpc_does_not_split_sections():
    # cpc.json s.115 quotes state amendments that start with "115. Revision.--"
    labels = [label for label, _ in split_units(act_text("cpc.json"), "statute")]
    assert set(labels) == {"Section 10", "Section 11", "Section 115"}


def test_statute_sections_are_never_packed_together():
    chunks = chunk_text(act_text("nia.json"), max_tokens=500, doc_type="statute")
    assert all(" to " not in c.label for c in chunks)


def test_footnote_markers_removed():
    assert clean_act_text("within thirty1 days") == "within thirty days"
    assert clean_act_text("1[(3) It extends") == "[(3) It extends"
    assert "Section 138" in clean_act_text("under Section 138 of this Act")


def test_india_code_pdf_style_headings():
    text = ("138. Dishonour of cheque for insufficiency, etc., of funds in the account.—Where any\n"
            "cheque drawn by a person is returned.\n"
            "139. Presumption in favour of holder.—It shall be presumed")
    assert [l for l, _ in split_units(text, "statute")] == ["Section 138", "Section 139"]


def test_judgment_paragraphs():
    text = "JUDGMENT\n1. Leave granted.\n2. The appeal arises from an order.\n3. We have heard counsel."
    assert [l for l, _ in split_units(text)] == ["preamble", "para 1", "para 2", "para 3"]


def test_number_mid_sentence_is_not_a_paragraph():
    assert len(split_units("The amount of Rs.\n12. lakh was paid.")) == 1


def test_short_judgment_paras_are_packed_with_a_range_label():
    text = "1. Leave granted.\n2. The appeal arises from an order.\n3. We have heard counsel."
    chunks = chunk_text(text, max_tokens=200)
    assert len(chunks) == 1 and chunks[0].label == "paras 1-3"


def test_long_unit_is_windowed_with_overlap():
    body = "1. " + " ".join(f"The court considered point number {i}." for i in range(200))
    chunks = chunk_text(body, max_tokens=100, overlap=20)
    assert len(chunks) > 3 and all(c.label == "para 1" for c in chunks)
    assert " ".join(chunks[0].text.split()[-5:]) in chunks[1].text


def test_signature_stamp_and_page_numbers_removed():
    raw = "Signature Not Verified\nDigitally signed by X\nDate: 2024.03.12\n17:05:22 IST\nReason:\n1. Leave granted.\nPage 1 of 12"
    assert clean_text(raw) == "1. Leave granted."
