# Shortcuts. Each target is one or two plain commands you can also type yourself.
# Windows without make: copy the command under the target into PowerShell.

PY ?= python
YEAR ?= 2024
GREP ?= 138|negotiable|cheque|dishono
LIMIT ?= 50

.PHONY: install data index serve test eval reset

install:
	$(PY) -m pip install -r requirements.txt

data:
	$(PY) -m scripts.fetch_bare_acts
	$(PY) -m scripts.fetch_sc_india --year $(YEAR) --grep "$(GREP)" --limit $(LIMIT)

index:
	$(PY) -m scripts.ingest data/raw/acts
	$(PY) -m scripts.ingest data/raw/sc

serve:
	$(PY) -m uvicorn app.main:app --reload

test:
	$(PY) -m pytest -q

eval:
	$(PY) -m scripts.eval --k 5

# wipe the index (not the downloads); run `make index` after
reset:
	rm -rf var
