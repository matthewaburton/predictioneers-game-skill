# predictioneers-game-skill -- Run 'make' or 'make help' to see available commands

.DEFAULT_GOAL := help

UV := uv
SKILL_ARCHIVE := dist/predictioneers-game.skill

.PHONY: help \
        setup \
        build \
        sample colors\:audit \
        test \
        fmt fmt\:check lint typecheck check \
        release\:check marketplace \
        evals \
        clean \
        versions

#------------------------------------------------------------------------------
# Help
#------------------------------------------------------------------------------

help: ## Show available commands
	@awk '\
		/^#-+$$/ { next } \
		/^# [A-Za-z]/ { section = substr($$0, 3); next } \
		/^[a-zA-Z_:\\-]+:.*## / { \
			match($$0, /## /); \
			desc = substr($$0, RSTART + 3); \
			prefix = substr($$0, 1, RSTART - 1); \
			gsub(/\\:/, "\x01", prefix); \
			sub(/: .*/, "", prefix); \
			gsub(/\x01/, ":", prefix); \
			target = prefix; \
			targets[section] = targets[section] sprintf("  \033[36m%-22s\033[0m %s\n", target, desc); \
			order[section] = order[section] ? order[section] : ++count; \
		} \
		END { \
			for (i = 1; i <= count; i++) { \
				for (s in order) { \
					if (order[s] == i) { \
						if (i > 1) printf "\n"; \
						printf "\033[1m%s\033[0m\n", s; \
						printf "%s", targets[s]; \
					} \
				} \
			} \
		}' $(MAKEFILE_LIST)

#------------------------------------------------------------------------------
# Setup
#------------------------------------------------------------------------------

setup: ## Set up the local development environment with uv
	$(UV) sync

#------------------------------------------------------------------------------
# Build
#------------------------------------------------------------------------------

build: ## Build dist/predictioneers-game.skill
	$(UV) run python scripts/build_skill.py

#------------------------------------------------------------------------------
# Sample
#------------------------------------------------------------------------------

sample: ## Build dist/sample/presentation.html from examples/sample/content.yaml
	$(UV) run python scripts/build_sample.py

colors\:audit: sample ## Measure the sample page's colors on screen, phone, print and forced colors, with screenshots in dist/colors-audit
	$(UV) run python scripts/audit_page_colors.py dist/sample/presentation.html dist/colors-audit

#------------------------------------------------------------------------------
# Quality
#------------------------------------------------------------------------------

# pytest and basedpyright run through `python -m`: their console-script
# wrappers hard-code the .venv path in the shebang, so they break when the
# checkout moves, and `uv sync` does not rewrite them.
test: ## Run all tests
	$(UV) run python -m pytest

fmt: ## Format Python code with ruff
	$(UV) run ruff format .

fmt\:check: ## Check Python formatting with ruff
	$(UV) run ruff format --check .

lint: ## Run ruff lint checks
	$(UV) run ruff check .

typecheck: ## Run basedpyright and ty
	$(UV) run python -m basedpyright
	$(UV) run ty check

check: fmt\:check lint typecheck test build sample ## Run all quality checks, build the skill archive, and render the sample

#------------------------------------------------------------------------------
# Release
#------------------------------------------------------------------------------

release\:check: ## Check a release is ready: clean tree, a dated CHANGELOG.md section for the version, nothing under Unreleased, marketplace at most one release behind (TAG=vX.Y.Z also checks the tag)
	$(UV) run python scripts/release_check.py $(if $(TAG),--tag $(TAG)) $(if $(NOTES),--notes-to $(NOTES))

marketplace: ## Point .claude-plugin/marketplace.json at a published release by hand; the release workflow opens a pull request for this (TAG=vX.Y.Z)
	$(if $(TAG),,$(error TAG=vX.Y.Z is required))
	$(UV) run python scripts/update_marketplace.py $(TAG) $(if $(SHA256),--sha256 $(SHA256))

#------------------------------------------------------------------------------
# Agent evaluations
#------------------------------------------------------------------------------

# Not part of `check`: every case is a paid model run on your Claude login.
evals: ## Run the agent evaluations in evals/ with Claude Code; costs model usage (MODEL=..., JUDGE_MODEL=..., EVAL_ARGS="--tag trigger --runs 1")
	$(UV) run python scripts/run_agent_evals.py $(if $(MODEL),--model $(MODEL)) $(if $(JUDGE_MODEL),--judge-model $(JUDGE_MODEL)) $(if $(EVAL_ARGS),-- $(EVAL_ARGS))

#------------------------------------------------------------------------------
# Clean
#------------------------------------------------------------------------------

clean: ## Remove generated local artifacts under dist/
	rm -rf dist/

#------------------------------------------------------------------------------
# Utilities
#------------------------------------------------------------------------------

versions: ## Show uv and Python tool versions
	$(UV) --version
	$(UV) run python --version
	$(UV) run ruff --version
	$(UV) run python -m basedpyright --version
	$(UV) run ty --version
	$(UV) run python -m pytest --version
