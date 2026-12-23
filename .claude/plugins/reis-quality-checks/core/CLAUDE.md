# CLAUDE.md — `core/`

Read-only shared engine for the toolkit. **Do not modify any file in this directory** without an explicit engineering review — `core/` is consumed by `qcheck` and by every tool's `run(ctx)` dispatch path. Breakage here breaks all 12 tools at once.

Consumers (consultants) configure the toolkit through `<project>/quality-checks/<client>/project.yaml` (one sub-project per client delivery, created by `qcheck init <client>`), `expected-values.yaml`, and per-tool metadata under `tools/<tool>/`. They never edit `core/` (it's inside their site-packages, after `pip install`). The legacy flat layout — `quality-checks/project.yaml` directly under the umbrella — is still recognised for back-compat.

## Modules

| Module | Role |
|--------|------|
| `cli.py` | The `qcheck` console-script entrypoint. Subcommands: `init`, `list`, `run`, `report`, `coverage`, `diagnose`, `doctor`. |
| `__main__.py` | Allows `python -m core` as a no-PATH fallback for `qcheck`. |
| `runner.py` | Loads `tools/<tool_id>/runner_hook.py` via `importlib.util.spec_from_file_location` (handles hyphens in folder names), calls its `run(ctx)`, persists the verdict via `result_store`. Exposes `dispatch_via_main(...)` for tools whose runner_hook hasn't yet got a rich per-check `run(ctx)`. |
| `loader.py` | Two responsibilities: (a) `package_root()` — locate the installed package root (parent of core/), used to find shipped `reference/` data and `tools/<id>/runner_hook.py`. (b) `find_config_dir(explicit=, start=, project=)` — walk up from CWD looking for the consumer's `quality-checks/` umbrella, then resolve the active leaf sub-project via the `project` selector (auto-picks when exactly one sub-project exists, or for the legacy flat layout). `--config-dir` and `QCHECK_CONFIG_DIR` env var override discovery; `--project / -p` selects the leaf when the umbrella holds multiple. `load_project(config_dir)` reads `project.yaml` + `expected-values.yaml`, auto-loads `<config_dir>/.env` via `python-dotenv`, returns a frozen `ProjectContext` with per-tool `outputs_dir_for(tool_id)` and `inputs_dir_for(tool_id)` methods (both rooted at the leaf, so writes are project-scoped). |
| `catalogue.py` | Loads `reference/process-model.json` (via `package_root()`), applies R1 (filter by project modules) + R2 (always-required refs DPS01/DPS02). Discovers each tool's `manifest.yaml: covers:` to compute per-checklist automation coverage. Backbone of `qcheck coverage`. |
| `db_connector.py` | Centralised psycopg2 wiring (`connect(ctx)` context manager). `diagnose(ctx)` probes server version + visible schemas. |
| `llm_adapter.py` | Optional Anthropic call. Active only when `llm: true` in `project.yaml`. Used today only by `check-reports`. |
| `result_store.py` | Writes `<config_dir>/outputs/<tool_id>/run_<timestamp>.json` with the canonical schema documented at the top of the file. Append-only — never overwrites. Per-tool subfolder so each tool's runs sit together. |
| `reporter.py` | Single-file HTML renderer (no template engine, embedded CSS). Reads a `run_*.json`, writes `report_*.html` next to it. |
| `doctor.py` | Backs `qcheck doctor`. Detects whether `qcheck` is on PATH; if not, locates `qcheck.exe` (Windows: `%APPDATA%\Python\Python*\Scripts`; otherwise `sysconfig` user/system schemes), and offers to add the directory to user PATH (Windows: registry `HKCU\Environment`; Unix: append to `~/.bashrc` / `~/.zshrc`). No admin required. |

## What Claude can do here

- Read the modules to understand behaviour and explain the engine to a user.
- Quote module paths and line numbers when explaining how a tool flows through the engine end-to-end.
- Help debug: trace why a `qcheck run` produced an unexpected result by walking through `cli.py → loader.py → runner.py → tools.<id>.runner_hook → result_store.py`.

## What Claude must NOT do here

- Edit, refactor, or rename anything under `core/` without explicit engineering approval. The `core.runner.dispatch_via_main` signature, the `ProjectContext` shape, the canonical JSON schema in `result_store.py`, the `loader.find_config_dir` walk-up contract — these are contracts the 12 `runner_hook.py` files (and the parked dashboard) depend on.
- Add new modules to `core/` for one-off needs. Cross-tool helpers can land here, but only after a real second consumer needs them.
- Move secrets (DB password, `ANTHROPIC_API_KEY`) into yaml. They belong in `<config_dir>/.env` only.

## Engine contracts (do not break)

1. **`runner_hook.run(ctx)` signature** — every tool's `run(ctx)` takes a `ProjectContext` and returns a verdict dict with the canonical shape `{tool, phase, checks: [{id, status, expected, actual, ecart?}, ...]}`. Adding fields is fine ; renaming any of these breaks 12 tools at once.
2. **JSON output schema** — documented at the top of `result_store.py`. Consumed by `reporter.py` and (when reawakened) by the dashboard's UI. Don't reorder or rename top-level keys.
3. **`qcheck run --tool <id> [tool-args]` pass-through** — the `parse_known_args` trick in `cli.py` lets unknown args flow into `ctx.args`. The `_prompt_for_missing_inputs` helper synthesises additional args from the tool's `manifest.yaml:inputs:` schema before dispatch. Don't break this chain.
4. **`manifest.yaml:inputs:` schema** — keys are CLI flag names; each entry has `type` (file / path / string / boolean / choice), `required`, optional `description`, `extensions`, `choices`, `default`. The engine reads it at run time to prompt for required inputs that aren't on the CLI.
5. **`importlib.util.spec_from_file_location` loader** — used because tool folder names contain hyphens (`aml-spec-checker`) that Python imports forbid. Don't replace with `importlib.import_module` — it'll break on hyphens.
6. **Path resolution split** — `package_root()` is for shipped data (reference/, tools/); `find_config_dir()` is for consumer config (quality-checks/). Don't conflate them; don't add a new `__file__`-based config path.
