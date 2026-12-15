# Repo Remap

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Skill](https://img.shields.io/badge/Skill-v1.4.0-green.svg)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-129%20passing-brightgreen.svg)](src/scripts/test_module_tree.py)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](src/scripts/module_tree.py)
[![Sponsored by Electi](https://img.shields.io/badge/Sponsored%20by-Electi-red.svg)](https://www.electiconsulting.com)

**A [Claude Code](https://docs.anthropic.com/en/docs/claude-code) skill that rebuilds a repository's documentation as a bottom-up tree of self-contained `README.md` and `AGENTS.md` files.**

This repository holds the skill's source (`src/`), plus the build scripts, version files and checks that package and guard it. You install the skill into Claude Code, open any project, and say "remap this repo".

## What it is for

Documentation rots quietly. The root README was true two refactors ago, half the subdirectories have no docs, and the docs that exist describe modules that have since been split or renamed. People and agents then act on stale claims.

Asking a model to "document the repo" from the top down makes this worse. Every child description becomes a guess drawn from a directory name.

Repo Remap goes the other way. It maps the repo into modules, orders them deepest first, and writes the leaves before anything above them. A parent is written from its children's finished docs plus its own source files, so each layer summarizes text that already exists.

Each documented directory gets two files, because the readers want opposite things:

- `README.md` is for a person who has never seen the code: plain words, short sentences, the shape of the problem.
- `AGENTS.md` is for an agent working in that directory: paths, signatures, data shapes, invariants, failure modes and rules for changing the code.

Both are self-contained. No file points at another doc in the tree, so any single file is enough to act on. Existing docs are read as claims to verify and then overwritten, so commit before you run it.

Use it when docs are stale after a refactor, when a repo has no per-module docs, or when onboarding a person or an agent. Trigger phrases: "remap this repo", "the docs are out of date", "document every module", "generate AGENTS.md files across the codebase", "re-onboard me to this project". Skip it when you only need one file explained or API reference generated from docstrings.

## How it works

The main conversation becomes an orchestrator. It never reads source or doc bodies. It hands each module to a subagent (a separate Claude worker with its own context) and keeps only the module list and short replies.

A module is a directory with more than 2 direct source files (more than N with `--min-files N`), or with a qualifying directory somewhere below it. The repo root always qualifies. A leaf is a module with no qualifying module below it; every other module is a parent. Directories that do not qualify get no docs of their own; the nearest qualifying ancestor reads and covers them.

```text
              User: "remap this repo"
                        │
                        ▼
              ┌───────────────────┐
              │ SKILL.md          │
              │ main conversation │
              │ becomes the       │
              │ rr-orchestrator   │
              └───────────────────┘
                        │ Step 0
                        ▼
          ┌──────────────────────────────┐
          │ scripts/module_tree.py       │
          │ qualifying modules,          │
          │ deepest first                │
          └──────────────────────────────┘
                        │
                        ▼
          ┌──────────────────────────────┐
          │ Pass 1: rr-leaf-writer       │
          │ one per leaf, same depth     │
          │ runs in parallel             │
          └──────────────────────────────┘
                        │
                        ▼
          ┌──────────────────────────────┐
          │ rr-verifier, per module      │   FAIL: the writer runs again
          │ PASS or defect list          │   with a FIX block, max 2
          └──────────────────────────────┘   retries, then module is open
                        │ PASS
                        ▼
          ┌──────────────────────────────┐
          │ Pass 2 and 3: rr-parent-     │
          │ writer, once all children    │
          │ are verified or open         │
          └──────────────────────────────┘
                        │
                        ▼
          rr-verifier again, then the next level up,
          ending at the repo root. The run closes with the final report
          and a colored report from scripts/report.py
```

| Step | Who | What happens |
| --- | --- | --- |
| Step 0 | `rr-orchestrator` | Runs the mapper and orders modules deepest first. Confirms the list with you above roughly 25 modules. |
| Pass 1 | `rr-leaf-writer` | Writes both files for each leaf from its source files. Overwrites old docs completely. |
| Check | `rr-verifier` | After every writer: `PASS`, or `FAIL` with up to 15 defect lines. Read-only. |
| Pass 2 and 3 | `rr-parent-writer` | Writes both files for each parent, one level at a time, from its children's docs and its own files. The root goes last. |
| Report | `rr-orchestrator` | Pipes a run ledger to `scripts/report.py`: a colored summary, a bar per pass, a module table and the open items. A copy is saved so `less -R <path>` shows it in color. |

If a child is rewritten after its parent was written, every ancestor is redone. Every worker reads the same three rule files in `src/references/` before it writes or checks anything.

**Ignored by default**: `.git`, `.hg`, `.svn`, `.idea`, `.vscode`, `__pycache__`, `node_modules`, `bower_components`, `vendor`, `venv`, `.venv`, `env`, `virtualenv`, `dist`, `build`, `out`, `target`, `.next`, `.nuxt`, `.svelte-kit`, `coverage`, `.terraform`, `.gradle`, `.tox`, `.cache`, `site-packages`, and caches such as `.pytest_cache`, `.mypy_cache`, `.ruff_cache`. Dotted directories are skipped except `.github`. Compiled and generated files (`.pyc`, `.pyo`, `.class`, `.o`, `.so`, `.dll`, `.dylib`, `.log`, `.lock`, `.map`, `.min.js`, `.min.css`, `.snap`) do not count toward the file total.

## Files

```text
repo-remap/
├── LICENSE          Apache License 2.0
├── VERSION          single source of truth for the version (1.4.0)
├── TEST_COUNT       live unittest pass count (129), checked by make test
├── CHANGELOG.md     version history; top entry must match VERSION
├── Makefile         Unix/Linux/macOS build channel
├── build.ps1        Windows PowerShell 7+ build channel
└── src/
    ├── SKILL.md     the protocol Claude reads
    ├── agents/      4 subagent files: rr-orchestrator, rr-leaf-writer,
    │                rr-parent-writer, rr-verifier
    ├── references/  readme-format.md, agents-format.md, style.md
    └── scripts/     module_tree.py and report.py (ship), 5 check_*.py
                     gates, 8 test_*.py suites
```

- `src/SKILL.md` - the protocol: definitions, the passes, agent roles, dispatch rules, reporting and a checklist. Its frontmatter holds three build placeholders (`__SKILL_VERSION__`, `__SKILL_DATE__`, `__SKILL_COMMIT__`).
- `src/agents/` - four subagent definitions. The orchestrator plans and tracks the run. The leaf and parent writers write docs. The verifier checks them and runs on the `sonnet` model; the other three inherit the caller's model.
- `src/references/` - the README format, the AGENTS format (target about 200 lines, ceiling 300, fenced diagrams not counted) and the self-containment and style rules.
- `src/scripts/module_tree.py` - the read-only mapper. Standard library only.
- `src/scripts/report.py` - renders the end-of-run colored report from a JSON ledger on stdin and saves a copy. Standard library only. Ships.
- `src/scripts/check_*.py` - dev-only gates that keep badges, changelog, ignore list and agent wiring in agreement with the code, plus the test-count gate.
- `src/scripts/test_*.py` - dev-only unittest suites.
- `Makefile`, `build.ps1` - the same targets in two shells.

## How to use it

Requires Python 3.8+ for the mapper. No `pip install`.

Install from a clone (on Windows use `.\build.ps1 sync-skill`):

```bash
git clone https://github.com/NikolasMarkou/repo-remap.git
cd repo-remap
make sync-skill
```

`make sync-skill` prunes old files, copies `SKILL.md`, `scripts/module_tree.py`, `scripts/report.py`, `references/` and `agents/rr-*.md` into `~/.claude/skills/repo-remap/`, copies `rr-*.md` into `~/.claude/agents/` so Claude Code offers them as subagent types, and compares every copy with its source. In `~/.claude/agents/` it only touches `rr-*.md`.

Other install routes:

- Zip: download `repo-remap-v*.zip` from the GitHub Releases page and run `unzip repo-remap-v*.zip -d ~/.claude/skills/`. Optionally also `cp ~/.claude/skills/repo-remap/agents/rr-*.md ~/.claude/agents/` so the named subagent types exist.
- Single file: `repo-remap-combined.md` from the release holds `SKILL.md`, the references and the agents inlined, for pasting into context. It has no script, so Claude maps the repo by hand.

Then, in any project, say "remap this repo". Run the mapper alone to preview the module order:

```bash
python3 src/scripts/module_tree.py /path/to/some/repo
python3 src/scripts/module_tree.py /path/to/some/repo --min-files 3
python3 src/scripts/module_tree.py /path/to/some/repo --ignore fixtures generated
```

It prints qualifying modules grouped by depth, deepest first, each with its direct file count, `leaf` or `parent of N`, and a `[README]`, `[AGENTS]` or `[README+AGENTS]` marker where docs already exist, then a SKIPPED list. It exits 1 if the root is not a directory and never writes files.

Fallbacks: with no mapper the orchestrator builds the list by hand; with no `rr-*` subagent types it spawns general-purpose subagents told to read the matching agent file; with no subagents at all it runs the passes in the main conversation.

### Build, test and release

| Unix/Linux/macOS | Windows (PowerShell 7+) | What it does |
| --- | --- | --- |
| `make build` | `.\build.ps1 build` | Stage `build/repo-remap/` and stamp version, date and commit into `SKILL.md` |
| `make build-combined` | `.\build.ps1 build-combined` | Single file: `SKILL.md` plus inlined references and agents |
| `make package` | `.\build.ps1 package` | Validate, build, zip into `dist/` (default target) |
| `make package-combined` | `.\build.ps1 package-combined` | Validate, then copy the single file into `dist/` |
| `make package-tar` | `.\build.ps1 package-tar` | Validate, build, tarball into `dist/` |
| `make validate` | `.\build.ps1 validate` | Frontmatter, placeholders, cited files, agent frontmatter, and the four parity gates. Fast, does not run the test suite |
| `make lint` | `.\build.ps1 lint` | `py_compile` every script |
| `make test` | `.\build.ps1 test` | Lint, unittest discovery, then the `TEST_COUNT` gate |
| `make clean` | `.\build.ps1 clean` | Remove `build/`, `dist/` and `src/scripts/__pycache__` |
| `make list` | `.\build.ps1 list` | Build, then list package files |
| `make sync-skill` | `.\build.ps1 sync-skill` | Deploy to `~/.claude/skills/repo-remap` and `~/.claude/agents` |
| `make help` | `.\build.ps1 help` | Target list |

Run the tests by hand with `python3 -m unittest discover -s src/scripts -p "test_*.py" -v`. There are 129 tests in 8 suites: build_channels 27, check_agent_wiring 13, check_changelog_parity 10, check_ignore_parity 11, check_readme_parity 12, check_test_count 11, module_tree 18, report 27. These per-suite numbers are hand-maintained; `TEST_COUNT` and the tests badge are the machine-checked count.

To release: bump `VERSION`, add a `## [X.Y.Z] - YYYY-MM-DD` entry at the top of `CHANGELOG.md`, update the version badge above, then run `make validate && make test`. After adding or removing tests, write the new `Ran N tests` number to `TEST_COUNT`, update the tests badge above and the per-suite counts in this section.

A package contains only `SKILL.md`, `scripts/module_tree.py`, `scripts/report.py`, `agents/rr-*.md`, the three `references/*.md` rule files, `README.md`, `LICENSE`, `CHANGELOG.md` and `VERSION`. Gate and test scripts, and the `README.md` and `AGENTS.md` files inside `src/`, stay in the repo.

## Things to know

- A remap overwrites completely: every qualifying module's docs are replaced. Old files are read as claims first, so accurate content survives on its merits, but structure is not preserved.
- `src/SKILL.md` must never hold a literal version. The build substitutes the three `__SKILL_*__` placeholders.
- `Makefile` and `build.ps1` must change together. `src/scripts/test_build_channels.py` fails on drift. The PowerShell channel is verified by reading it and by that test, not by running it here.
- `build`, `build-combined`, `package*` and `list` call `git rev-parse --short HEAD`, so they need a git checkout.
- The Makefile uses GNU `sed -i "..."`. BSD `sed` on stock macOS expects a suffix after `-i`.
- `make test` runs the suite twice: once directly, then again inside `check_test_count.py`.
- `sync-skill` fails with `ERROR: sync diff mismatch` if an installed `SKILL.md`, `module_tree.py`, `report.py`, `VERSION`, reference or agent differs from source, and on any unexpected file in the installed `references/` or `agents/`. `README.md`, `LICENSE` and `CHANGELOG.md` are copied but not compared.
- Only `src/agents/rr-*.md` counts as an agent, and `README.md` and `AGENTS.md` in `src/references/` are never treated as references.
- The ignore-list paragraph above and the two badges are checked by gates. Edit them only to match `module_tree.py`, `VERSION` and `TEST_COUNT`.
- `src/SKILL.md` lists only some ignored directories and mentions "lockfile-only dirs", which the script does not detect. The full list is in `src/scripts/module_tree.py`.
- Needs `git`, `zip`, `tar`, `sed` and `diff` for the Unix build, GNU make, and PowerShell 7+ for `build.ps1`.

Sponsored by [Electi Consulting](https://www.electiconsulting.com). Licensed under Apache License 2.0.
