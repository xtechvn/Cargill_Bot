.PHONY: check fmt lint types boundaries deadcode test evals tools-docs install sync z3

UV ?= uv
PYTEST_FLAGS ?= -q --tb=short

install:
	$(UV) sync --all-extras

sync: install

fmt:
	$(UV) run ruff format src sample_mcp tests evals scripts formal/check_z3.py
	$(UV) run ruff check --fix src sample_mcp tests evals scripts

lint:
	$(UV) run ruff check src sample_mcp tests evals scripts

types:
	$(UV) run mypy src/cuong_agent sample_mcp

boundaries:
	$(UV) run lint-imports

deadcode:
	$(UV) run vulture src sample_mcp

tools-docs:
	$(UV) run python -m cuong_agent.tools_catalog -o docs/tools.md
	$(UV) run python -m cuong_agent.tools_catalog --check

test:
	$(UV) run pytest $(PYTEST_FLAGS)

evals:
	$(UV) run python evals/run_evals.py

z3:
	$(UV) run python formal/check_z3.py || true

# Fast feedback: format + lint + types + boundaries + deadcode + tools docs + tests
check: fmt lint types boundaries deadcode tools-docs test
	@echo "OK: make check passed"

serve:
	$(UV) run cuong-agent serve

chat:
	$(UV) run cuong-agent chat
