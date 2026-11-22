# Documentation

## Project

- [project-plan.md](project-plan.md) - goal, success criteria, scope decisions, phases, the
  order in which the port is built
- [worklog.md](worklog.md) - what was done in each phase and batch, and what was learned
- [workflow.md](workflow.md) - how changes are made, tested, documented and committed
- [../CHANGELOG.md](../CHANGELOG.md) - repository changes

## The port

- [port/README.md](port/README.md) - status and one document per port step

## The oracle (the original game, run deterministically)

- [oracle.md](oracle.md) - seed and clock patches, the emulator, runner and comparison
  tools, reference sets, what does and does not change a game

## Writing the port

- [porting-rules.md](porting-rules.md) - rules every piece of Python must follow to match
  the original exactly (16-bit arithmetic, signed bytes, soft-float, the clock, quirks)

## The engine (what NFL.EXE does)

- [engine/overview.md](engine/overview.md) - how a simulated game runs, start to finish
- [engine/exe-structure.md](engine/exe-structure.md) - root segments and overlays
- [engine/time-model.md](engine/time-model.md) - game clock, play clock, delays, and why
  every clock read matters
- [engine/data-structures.md](engine/data-structures.md) - files the engine reads, team
  records, per-play globals, statistics, depth chart
- [engine/play-execution.md](engine/play-execution.md) - running a snap and reporting it
- [engine/special-teams-penalties.md](engine/special-teams-penalties.md) - kicks,
  scoring, penalties, timeouts
- [engine/coaches.md](engine/coaches.md) - play selection and the computer coaches
- [engine/lineups-injuries.md](engine/lineups-injuries.md) - who is on the field,
  special teams units, injuries
- [engine/soft-float.md](engine/soft-float.md) - the runtime's software floating point

## Verification

- [audit.md](audit.md) - the audit of the code map: every check, what was wrong, what
  changed

## Not in the public release

The reverse-engineering material (`analysis/`: the pseudo-C of `NFL.EXE`, its listings and the
disassembly and lifter scripts) and `reference/` (the original's captured runs) are left out
of the public release. The documents still name their files and addresses where the private
work used them.
