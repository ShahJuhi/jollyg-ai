# JollyG AI

JollyG is a legal research assistant for Indian law. Ask a question in plain English and it answers from the actual text of the Act or the judgment, citing the section or paragraph it used.

![JollyG AI answering a question about the demand notice period for a bounced cheque](assets/jollygai_demo.png)

## Data used:

- Negotiable Instruments Act, 1881 and Code of Civil Procedure, 1908
- About 50 Supreme Court judgments from 2024 on cheque dishonour

I kept it to one topic on purpose. When the Act and the judgments cover the same thing, it's easy to tell whether an answer is right.

## How it works

1. **Fetch.** Scripts download the bare acts as JSON and the judgments as PDFs with their metadata.
2. **Clean.** Strip page numbers, the e-signature block on judgments, and footnote numbers glued

   to words ("thirty1 days" → "thirty days").
3. **Chunk.** Acts are split by section, judgments by numbered paragraph, so each chunk carries a

   label like "Section 138" or "paras 12-14".
4. **Index.** Chunks go into SQLite with a keyword index (BM25), plus vectors for search by meaning.
5. **Retrieve.** Keyword and vector results are merged with Reciprocal Rank Fusion.
6. **Answer.** A local model (Ollama) gets only the top chunks and must cite them as [1], [2].

   If it cites something that doesn't exist, or nothing at all, the page flags it.

## Run it

Needs Python 3.11+ and Git. Windows PowerShell shown; on Mac/Linux activate with
`source .venv/bin/activate`.

```powershell
git clone https://github.com/<your-username>/jollyg-ai.git
cd jollyg-ai
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Get the data and build the index:

```powershell
python -m scripts.fetch_bare_acts
python -m scripts.fetch_sc_india --year 2024 --grep "138|negotiable|cheque|dishono" --limit 50
python -m scripts.ingest data/raw/acts
python -m scripts.ingest data/raw/sc
```

Start it and open http://localhost:8000:

```powershell
python -m uvicorn app.main:app --reload
```

Without a language model you get the closest passages instead of a written answer. For written
answers, install [Ollama](https://ollama.com), run `ollama pull llama3.2:3b`, and add to `.env`:

```
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.2:3b
```

Tests and the retrieval eval:

```powershell
python -m pytest -q
python -m scripts.eval --k 5
```

## Data

- Judgments: [Indian Supreme Court Judgments](https://registry.opendata.aws/indian-supreme-court-judgments/),
Dattam Labs on AWS Open Data, CC-BY-4.0.
- Bare acts: India Code text via [civictech-India](https://github.com/civictech-India/Indian-Law-Penal-Code-Json).

## Limits

A learning project and a research aid, not legal advice. It doesn't know if a judgment was later overruled or a section amended, and scanned (image-only) PDFs are skipped. Always read the source it points to.
