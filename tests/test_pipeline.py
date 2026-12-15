from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.generate import check_citations
from app.ingest.pipeline import ingest_file
from app.rag import Rag
from app.retrieve import retrieve, rrf

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def rag(tmp_path):
    r = Rag(Settings(data_dir=tmp_path, embed_backend="hash", llm_base_url=""))
    ingest_file(r, FIX / "nia.json")
    ingest_file(r, FIX / "cpc.json")
    yield r
    r.close()


def test_rrf_rewards_agreement():
    order, _ = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert set(order[:2]) == {"a", "b"}
    assert order.index("d") > order.index("b")


def test_reingest_is_skipped(rag):
    _, n, skipped = ingest_file(rag, FIX / "nia.json")
    assert skipped and n == 0


def test_keyword_finds_section_138(rag):
    res = retrieve(rag, "cheque returned unpaid insufficient funds punishment", top_k=3, mode="keyword")
    assert res[0]["label"] == "Section 138"


def test_court_filter(rag):
    res = retrieve(rag, "suit", top_k=5, court="Parliament of India")
    assert res and all(r["court"] == "Parliament of India" for r in res)


def test_citation_check_flags_made_up_numbers():
    cited, warnings = check_citations("Punishable up to two years [1][7].", n_sources=3)
    assert cited == [1] and "7" in warnings[0]


def test_citation_check_flags_uncited_answer():
    _, warnings = check_citations("Punishable up to two years.", n_sources=3)
    assert warnings


def test_web_form_end_to_end(tmp_path, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "settings", Settings(data_dir=tmp_path, embed_backend="hash"))
    with TestClient(main.app) as client:
        main.app.state.rag.close()
        main.app.state.rag = Rag(main.settings)

        with open(FIX / "nia.json", "rb") as fh:
            r = client.post("/upload", files={"file": ("nia.json", fh, "application/json")},
                            data={"doc_type": "statute"}, follow_redirects=False)
        assert r.status_code == 303

        r = client.post("/ask", data={"question": "Are cheque bounce offences compoundable?"})
        assert r.status_code == 200 and "Section 147" in r.text
        assert "Negotiable Instruments Act, 1881" in r.text

        r = client.post("/api/ask", json={"question": "interim compensation"})
        assert any(s["label"] == "Section 143A" for s in r.json()["sources"])

        r = client.post("/upload", files={"file": ("x.exe", b"nope", "application/octet-stream")})
        assert r.status_code == 400
