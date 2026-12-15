# references

This folder, at `src/references/` in the Repo Remap repo, holds the three format and style rule files that the Repo Remap skill's writer and verifier agents read before they write or check any module doc. Repo Remap is a Claude Code skill that rebuilds a repo's docs bottom-up as a `README.md` (for people) and an `AGENTS.md` (for agents) in every module.

## What it is for

The skill splits its work across subagents: `rr-leaf-writer` writes docs for leaf modules, `rr-parent-writer` writes docs for parent modules, and `rr-verifier` checks each result. All three need the same rules for what a good doc looks like. Keeping those rules in one place means every agent follows the same template and the same style, and changing a rule means editing one file.

## How it works

```text
 readme-format.md         agents-format.md            style.md
          │                       │                       │
          ├───────────────────────┼───────────────────────┤
          ▼                       ▼                       ▼
┌───────────────────┐   ┌───────────────────┐   ┌───────────────────┐
│ rr-leaf-writer    │   │ rr-parent-writer  │   │ rr-verifier       │
│ leaf modules      │   │ parent modules    │   │ every module      │
└───────────────────┘   └───────────────────┘   └───────────────────┘
          │                       │                       │
          ▼                       ▼                       │
┌──────────────────────────────────────────────┐          │
│ MODULE/README.md and MODULE/AGENTS.md        │◄─────────┘
└──────────────────────────────────────────────┘  checks the two docs,
                                                  replies PASS or
                                                  a defect list

All three agents read all three rule files.
```

The two writers' instructions tell each to read the three files first and fully, and to treat them as overriding anything else in those instructions on matters of format. The verifier's instructions list the three files as the second thing it reads, after the module's own `README.md` and `AGENTS.md`. They carry no "fully" or override wording for the verifier.

## Files

- `readme-format.md` - template for a module `README.md`: a one or two sentence intro, then "What it is for", "How it works", "Files", "How to use it", "Things to know". Written for a person new to the code. Empty sections are dropped and length follows the module. It also defines the diagram style: an ASCII box diagram in a plain `text` fence, never mermaid, lines at most 78 characters wide, with an example.
- `agents-format.md` - template for a module `AGENTS.md`: title, `Path:` and `Purpose:` lines, then Scope, Architecture, Key files, Public interface, Data shapes, Invariants and constraints, Dependencies, Failure modes, Working here. Target about 200 lines, hard ceiling 300, not counting fenced diagram blocks. It includes an `awk` one-liner that counts the lines that do count. Diagrams in `AGENTS.md` are mermaid.
- `style.md` - self-containment rules (each doc must work alone, no pointers to other docs, repeat needed context, define local terms) and style rules (plain language, no emojis, no em dashes, no preamble or closing summary, ASCII box diagrams in README.md and mermaid in AGENTS.md, never invent behavior).

## How to use it

You do not run anything here. To change how generated docs look, edit the matching file, then from the repo root run:

```bash
make validate
make test
```

`make validate` confirms that every `references/<name>.md` cited in `src/SKILL.md` exists here, and the agent wiring check confirms the same for citations in `src/agents/*.md`. To check what ships, run `make build` and look in `build/repo-remap/references/`; it should hold only the three rule files.

## Things to know

- File names must be lowercase letters, digits, `-` or `_`, ending in `.md`. The citation checks only match names of that shape.
- Only the three rule files ship. This `README.md` and the `AGENTS.md` next to it are docs for this repo, not part of the skill. The Makefile's `REFERENCE_FILES` list and `build.ps1`'s `Get-ReferenceFiles` both take every `*.md` here and leave those two out.
- That list is what `make build` copies into `build/repo-remap/references/`, what `make sync-skill` copies into `~/.claude/skills/repo-remap/references/`, and what gets inlined into the combined single-file build.
- `make sync-skill` deletes every `*.md` in the installed `references/` folder, copies the list in, then compares each listed file with its installed copy one by one. It fails if the installed folder holds any file name not on the list.
- A new rule file added here ships automatically. Do not name one `README.md` or `AGENTS.md`.
- `python3 src/scripts/check_agent_wiring.py` counts every `*.md` in this folder, so its PASS line says 5 references, not 3.
- Renaming or removing a file breaks `make validate` if `src/SKILL.md` or an agent still cites the old name.
