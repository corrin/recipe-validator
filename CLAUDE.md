# recipe-validator

Simulates cooking to find recipes that won't work as written. Read `docs/ARCHITECTURE.md`
before changing the simulator's scope or fidelity.

- Python 3.12+, managed with `uv`. Run `uv run pytest` and `uv run ruff check .` before committing.
- Code lives in `src/recipe_validator/`; tests in `tests/`.
- Keep the simulator at the lowest fidelity that catches the failure in question. Add a
  mechanism only with a test showing the recipe failure it catches.
- Physical constants come from literature; any parameter meant to be calibrated says so
  in a comment.
- API keys (`ANTHROPIC_API_KEY`, `FDC_API_KEY`) come from the environment, never the repo.
- Training recipes go in `data/recipes/`. Record each one's source and licence; don't
  commit copyrighted recipe collections.
