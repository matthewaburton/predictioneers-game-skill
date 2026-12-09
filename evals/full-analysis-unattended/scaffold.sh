#!/usr/bin/env bash
# Give the run what a user's machine usually has and an eval run lacks: jinja2
# and PyYAML for the report renderer. Eval runs have no network, so `uv run`
# can't fetch them inside the run. claude plugin eval runs this script as you,
# in the run's working directory, before the run (--scaffold, which
# scripts/run_agent_evals.py passes); the prompt tells the agent about .venv.
set -euo pipefail
uv venv --quiet --python python3 .venv
uv pip install --quiet --python .venv/bin/python jinja2 pyyaml
