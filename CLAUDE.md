# recipe-validator

Simulates cooking to find recipes that won't work as written. Read `docs/ARCHITECTURE.md`
before changing the simulator's scope or fidelity.

- Python 3.12+, managed with `uv`. Run `uv run pytest` and `uv run ruff check .` before committing.
- **Write as little code as possible.** Use a maintained third-party library or tool whenever
  one does the job, and search for one before writing anything. The project is judged on
  how easy it is to maintain.
- Four separate stages, one module each under `src/recipe_validator/`: `get/` (trusted
  recipes), `parse/`, `cook/` (food simulation), `kitchen/` (cook and timing). Don't mix them.
- Tests in `tests/`.
- Keep the simulator at the lowest fidelity that catches the failure in question. Add a
  mechanism only with a test showing the recipe failure it catches.
- Physical constants come from literature; any parameter meant to be calibrated says so
  in a comment.
- API keys (`ANTHROPIC_API_KEY`, `FDC_API_KEY`) come from the environment, never the repo.
- Recipe pages live in the private repo `corrin/recipe-validator-data`, never in this
  public repo. Only trusted (tested, published) sources.
