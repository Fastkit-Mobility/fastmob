## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

When the user types `/graphify`, use the installed graphify skill or instructions before doing anything else.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- Hooks or incremental updates can leave files under graphify-out/ dirty, and you should still use graphify then. Skip it only if the task concerns stale or incorrect graph output or the user explicitly says not to use it.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for a broad architecture review or if query/path/explain return too little context.
- After modifying code, refresh the graph with `graphify update .`. The update uses only the AST and does not incur API charges.

## Git operations

The workspace permits edits to the working tree but exposes `.git` as read-only
inside the sandbox. For user-requested staging, commits, or other Git metadata
writes, request elevated permission before you run the Git command, without trying it in the
sandbox first.

## The AI folder (outside the repo)

The critic, implementer, loop and agent prompts (such as `docs_audit/*.md` and
`docs_audit/learn_reference/*.md`) and their run records live in `../AI/`, a sibling
folder outside this repository. Nothing from that folder is pushed to GitHub.
Do not copy it back into the repository, stage it, or include it in commits, pull requests or
merges to `main`.

## Documentation notebooks

Documentation notebooks under `docs/src/` are source files. Convert them to
normal Markdown pages, including code blocks and saved outputs, with:

```bash
uv run --group docs python scripts/build_notebook_docs.py
```

Convert the notebooks before running documentation tests or building the site
locally with Zensical. The generated `.md` files and `*_files/` directories are
ignored build artifacts. Each generated page links to the original notebook on
`main` with Colab and Binder badges.

To serve the docs locally and regenerate notebook pages automatically on port
5178, run `bash scripts/serve_docs.sh`. Override the address with
`DOCS_DEV_ADDR=127.0.0.1:8000` when needed.

Run and record notebooks on Python 3.12 or newer. The default for
`scripts/run_notebook_isolated.sh` is 3.12. Set `PYTHON=3.13` to select the newest
supported version. Do not record runs on 3.10 or older. Rerun any notebooks
recorded on 3.10 on the next pass.

Charts from `fastmob-vis` are saved in a notebook as an `<iframe>` page that embeds ECharts (1.2 MB each).
After running a notebook with charts, shrink it with `uv run python scripts/compact_vis_outputs.py NOTEBOOK`.
The docs build needs Node.js and `fastmob-vis` because
`scripts/build_notebook_docs.py` uses Node.js to draw each chart as a static
SVG (`scripts/render_echarts_widget.js`).
The task groups in `docs/reference_groups.json` must match each reference page's
`:::` entries or `scripts/update_reference_tables.py` fails.

## Repository boundaries

This repository contains the Python API, its PyO3 extension in `fastmob-py/`, and
the ecosystem documentation. [fastmob-core](https://github.com/Fastkit-Mobility/fastmob-core)
provides the kernels, and [fastmob-rs](https://github.com/Fastkit-Mobility/fastmob-rs)
provides the Polars API. [fastmob-vis](https://github.com/Fastkit-Mobility/fastmob-vis)
provides the optional charts.
[fastmob_benchmarks](https://github.com/Fastkit-Mobility/fastmob_benchmarks) contains
the performance workloads, profiling, figures generated from benchmark results,
and comparison environments. This repository contains the Python correctness tests
and their reference fixtures.

Keep `.cargo/config.toml` for builds that enable NumKong and retain the notices
under `licenses/fastmob-core/` in Python distributions. Keep
`binder/requirements.txt` aligned with the dependencies needed to open the
published notebooks, including `fastmob[vis]`.

## Development and release

Use `uv` for Python environments. See [the development guide](docs/src/about/development.md)
for setup and verification. Run `bash scripts/rebuild_extension.sh` to rebuild the
native extension in an existing `.venv`, or pass `.venv-skmob` for the isolated
scikit-mobility correctness environment.

The Python distribution version comes from `fastmob-py/Cargo.toml`. When preparing
a release, update the release notes and run `uv run python scripts/sync_docs_version.py`.
Tags named `fastmob-vX.Y.Z` trigger the wheel and source distribution workflow.
Use `scripts/build_release_wheels.sh` to reproduce supported Linux jobs locally.

## DataFrame and binding conventions

- Use Narwhals for DataFrame operations in `fastmob/`. Preserve the caller's backend
  when assembling results. Keep pandas and Polars imports in tests and examples.
- For new trajectory kernels, follow the existing indexed dispatch in
  `fastmob/measures/individual/jump_lengths.py`. Use backend-native column
  extraction and preserve row validity through the indexed Rust path.
- Prefer Arrow for dense numeric buffers. Reuse existing PyO3 adapters and
  register new extension functions in `fastmob-py/src/lib.rs`.
- Add Python correctness coverage in the matching subtree under
  `tests/correctness/`. Add or update performance workloads in the benchmark repo.

## Writing style

When writing or editing prose:

- Avoid AI vocabulary fingerprints: `delve`, `tapestry`, `multifaceted`,
  `leverage`, `foster`, `underscores`, `comprehensive`, `robust`
- Don't open with generic phrases like `In today's rapidly evolving...`
- Skip hedging (`It's important to note...`) and filler (`in order to`)
- Use commas or periods instead of em-dashes
- Cut sycophantic openers: `Great question!` `Absolutely!`
- Prefer simple words: `use` not `utilize`, `help` not `facilitate`
- Start paragraphs with your actual point, not rhetorical wind-up
