# Workflow

How changes are made in this repository.

## One step, one change set

Each step of the plan ([project-plan.md](project-plan.md)) is done as:

1. **Code** in `src/nflchallenge/`, one module per piece of the original, with the original
   address of every ported function in its docstring (e.g. `046C:04F4`), so code and
   pseudo-C can be compared line by line.
2. **Tests** in `tests/`, comparing with the oracle: trace values, test vectors, memory
   dumps or whole reference games. A step is finished only when its tests pass on every
   reference case.
3. **Docs**: the engine document for that part is updated with anything learned, and a
   short entry goes into [worklog.md](worklog.md) and [../CHANGELOG.md](../CHANGELOG.md).
   The step's status goes into [port/README.md](port/README.md) and the status table and
   repository layout of the top-level [../README.md](../README.md).
4. **Commit**, with a message that says what was ported and how it was verified.

## Branches and pull requests

`main` always passes the test suite. Every step is developed on its own branch
(`port/clock`, `port/loaders`, ...; other changes `docs/...` or `fix/...`), pushed to
GitHub and merged through a pull request once the full suite passes. The pull request
describes what was ported and how it was verified, so each step can be read as one unit
in the GitHub history.

A pull request, and any report of the change, says what was **removed or replaced**, not
only what was added: every deleted or rewritten line of an existing file (code, patches,
docs, test data) is named with the reason, or the description says explicitly that
nothing was removed.

## Issues

Every problem found - a mismatch with the oracle, a wrong note, a bug in the tools - gets
its own GitHub issue: what was observed, how to reproduce it (seed, teams, command) and,
once known, the cause. The branch that fixes it is named `fix/<issue number>-<topic>`, and
its pull request closes the issue ("Fixes #n").

## Tests and the original game files

Tests that need the original game (`game/` or `NFL_GAME`) or the oracle build are marked
and skipped when those are missing, so the suite runs anywhere; the full check needs
both.

## Regenerating analysis output

`analysis/c/` and `analysis/listings/` are generated from `NFL.EXE` by
`analysis/tools/regen.py` and `make_out2.py` (they need the capstone disassembler and
`NFL_GAME`). Generated files are committed so they can be read without the tools; any
change to the tools that changes them is committed together with the regenerated files.

## Reference data

`reference/` is never edited by hand. A new reference set is made with `oracle/runner.py`,
reproduced a second time, and only committed if both runs match.
