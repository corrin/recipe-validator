# recipe-validator

Simulates cooking to find recipes that won't work as written. Read `docs/ARCHITECTURE.md`
before changing the simulator's scope or fidelity.

- Python 3.12+, managed with `uv`. Run `uv run pytest` and `uv run ruff check .` before committing.
- **Always use the best tool for the job, to minimise the complexity of this repository and
  maximise the quality of the output.** Use the best third-party libraries and tools for
  every single step: we aren't writing recipes, parsers or cooking simulators any more than
  we absolutely have to.
- Five separate stages, one package each under `src/recipe_validator/`: `get/` (trusted
  recipes), `parse/`, and three checkers: `cook/` (is every ingredient cooked the right
  amount), `kitchen/` (a robot cook following the recipe as written: are the steps in the
  right order, with sensible timing), `taste/` (quantities and ratios). Don't mix them.
  `cook/` matters most.
- Every checker builds training data from the known-good recipes and compares a new
  recipe against it.
- Tests in `tests/`.
- Keep the simulator at the lowest fidelity that catches the failure in question. Add a
  mechanism only with a test showing the recipe failure it catches.
- Physical constants come from literature; any parameter meant to be calibrated says so
  in a comment.
- Kitchen Table (github.com/Bytesizedinfo/kitchen-table) has no licence; we treat that as
  an oversight and build on it. Food and appliance physics goes in our fork,
  `corrin/kitchen-table` (the `vendor/` submodule), and upstream as pull requests; this repo
  only drives it.
- API keys (`ANTHROPIC_API_KEY`, `DASHSCOPE_API_KEY`, `FDC_API_KEY`) come from the
  environment, never the repo.
- Recipe pages live in the private repo `corrin/recipe-validator-data`, never in this
  public repo. Only trusted (tested, published) sources.
- Credit the recipe writers and projects we build on.
