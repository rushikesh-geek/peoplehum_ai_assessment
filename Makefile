.PHONY: run test eval clean

PYTHON ?= python
PORT ?= 8000

run:
	$(PYTHON) -m uvicorn app.main:app --host 0.0.0.0 --port $(PORT)

test:
	$(PYTHON) -m pytest

eval:
	$(PYTHON) -m eval.run_eval

clean:
	$(PYTHON) -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in ['.pytest_cache', 'app/__pycache__', 'tests/__pycache__']]; print('Cleaned caches')"
