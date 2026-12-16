# Coding Agent Status Bar - Makefile

.PHONY: help install uninstall run run-debug dev-hooks test coverage coverage-html lint clean

help:
	@echo "Coding Agent Status Bar"
	@echo ""
	@echo "  make install        Install this version of the app and its hooks"
	@echo "  make uninstall      Remove the app and its hooks"
	@echo "  make run            Run the menu bar app from this folder"
	@echo "  make run-debug      Same, with debug logs printed to the terminal"
	@echo "  make dev-hooks      Run the agents' hooks from this folder; make install undoes it"
	@echo "  make test           Run the Python and plugin tests"
	@echo "  make coverage       Python tests with a coverage report"
	@echo "  make coverage-html  Same, as HTML"
	@echo "  make lint           Lint Python code and shell scripts"
	@echo "  make clean          Remove caches and build artifacts"

install:
	@./install.sh

uninstall:
	@./uninstall.sh

run:
	@uv run python -c "from coding_agent_status_bar.app import main; main()"

run-debug:
	@STATUS_BAR_DEBUG=1 STATUS_BAR_LOG_LEVEL=DEBUG uv run python -c "from coding_agent_status_bar.app import main; main()"

dev-hooks:
	@for agent in claude codex antigravity cursor; do \
		uv run python integrations/coding-agent-status-bar-$$agent.py install || exit 1; \
	done

test:
	@uv run pytest tests/ -q
	@node --test --experimental-test-module-mocks tests/*.test.mjs

coverage:
	@uv run pytest tests/ --cov=src/coding_agent_status_bar --cov-report=term-missing

coverage-html:
	@uv run pytest tests/ --cov=src/coding_agent_status_bar --cov-report=html
	@open htmlcov/index.html

lint:
	@uv run ruff check src tests tools integrations
	@uvx --from shellcheck-py shellcheck install.sh uninstall.sh

clean:
	@rm -rf .coverage htmlcov/ .pytest_cache .ruff_cache src/*.egg-info
	@find . -type d -name "__pycache__" -not -path "./.venv/*" -exec rm -rf {} + 2>/dev/null || true
	@echo "Build artifacts cleaned"
