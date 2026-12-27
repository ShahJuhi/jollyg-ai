"""Answer generation with numbered citations, plus a cheap citation check.

The LLM only ever sees the retrieved passages. It's told to cite [n] after
every claim and to say so when the passages don't answer the question.
After generation we check that every [n] actually points at a passage we sent,
because "confidently cites a case that doesn't exist" is the failure lawyers
get sanctioned for.
"""
import re

import httpx

SYSTEM_PROMPT = """You are a legal research assistant for an Indian lawyer.
Answer ONLY from the numbered sources provided. Rules:
- After every sentence that states law or facts, cite the source like [1] or [2][3].
- Name the provision or paragraph you rely on, e.g. "Section 138 of the NI Act [2]" or "para 14 [4]".
- If the sources don't answer the question, say "The provided sources do not answer this."
  Do not fill gaps from memory, even for well-known sections or cases.
- Quote short exact phrases when the wording matters (definitions, time limits, punishments).
- Bare act text may not include the latest amendments. If a judgment in the sources
  reads a section differently from the bare text, point that out.
- Be concise. This is research support, not legal advice."""

# Small local models (3B) drop rules from the top of a long prompt but follow the
# last line they read. Seen with llama3.2:3b: right answer, no [n] at all.
FORMAT_REMINDER = (
    "Answer in 1 to 3 sentences. End every sentence with the number of the source "
    "it comes from in square brackets, for example [3]."
)

NOTHING_FOUND = (
    "Nothing in the library matches this question. Try the words an Act or judgment "
    "would use, or add the document you have in mind."
)

CITE = re.compile(r"\[(\d+)\]")


def build_context(passages):
    parts = []
    for i, p in enumerate(passages, 1):
        where = ", ".join(x for x in (p.get("court"), p.get("year")) if x)
        head = f"[{i}] {p['title']} - {p['label']}" + (f" ({where})" if where else "")
        parts.append(f"{head}\n{p['text']}")
    return "\n\n---\n\n".join(parts)


def check_citations(answer, n_sources):
    cited = {int(n) for n in CITE.findall(answer)}
    bad = sorted(n for n in cited if n < 1 or n > n_sources)
    warnings = []
    if bad:
        nums = ", ".join(f"[{n}]" for n in bad)
        warnings.append(f"This answer cites {nums}, which is not one of the authorities found. Ignore that citation.")
    if not cited and "do not answer" not in answer.lower():
        warnings.append("This answer cites no authority. Check it against the side notes before relying on it.")
    return sorted(cited - set(bad)), warnings


def call_llm(settings, question, context):
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    payload = {
        "model": settings.llm_model,
        "temperature": 0.1,  # we want boring and faithful, not creative
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Sources:\n\n{context}\n\nQuestion: {question}\n\n{FORMAT_REMINDER}"},
        ],
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    resp = httpx.post(url, json=payload, headers=headers, timeout=120)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def extractive_answer(passages):
    # no LLM configured: show the best passages instead of pretending
    if not passages:
        return NOTHING_FOUND
    # the page explains that these are passages, not an answer
    lines = []
    for i, p in enumerate(passages[:3], 1):
        snippet = " ".join(p["text"].split()[:60])
        lines.append(f"{snippet}… [{i}]")
    return "\n\n".join(lines)


def answer(settings, question, passages):
    if not passages:
        return {"answer": NOTHING_FOUND,
                "cited": [], "warnings": [], "mode": "none"}

    if not settings.llm_base_url:
        return {"answer": extractive_answer(passages), "cited": [1, 2, 3][: len(passages)],
                "warnings": [], "mode": "extractive"}

    try:
        text = call_llm(settings, question, build_context(passages))
    except httpx.HTTPError as e:
        return {"answer": extractive_answer(passages), "cited": [],
                "warnings": [f"The language model did not respond ({e.__class__.__name__}), so these are the closest passages. Check that Ollama is running."],
                "mode": "extractive"}

    cited, warnings = check_citations(text, len(passages))
    return {"answer": text, "cited": cited, "warnings": warnings, "mode": "llm"}
