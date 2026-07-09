---
name: agent-swarm
description: >-
  Spawn a coding task across multiple installed AI CLIs (Grok / OpenAI Codex / Claude Code) with a
  lane-health guard, automatic fallback, and a different-family adversarial verify pass (producer !=
  verifier). Use when you want to offload work to another agent lane, fail over when a lane is capped
  or hanging, or have a different model family independently check a result.
---

# agent-swarm skill

Route work to other agentic CLIs instead of doing everything in one model, and get an independent
different-family review of the result.

## When to use

- **Offload build/research/probe work** to an abundant lane (e.g. Grok) to keep the driving model free
  for judgment.
- **Fail over** automatically when a lane is rate-capped or hanging.
- **Verify** — get an adversarial review from a *different* model family than the builder.

## How to use

Do work (Grok → Codex → run-it-yourself fallback):

```bash
python swarm.py "<task>" --cwd <dir>
```

Adversarial different-family review of a result:

```bash
python swarm.py "<the work / result to check>" --verify
```

Force a routing order:

```bash
python swarm.py "<task>" --prefer codex,grok,self
```

## Return contract

`spawn` / `verify` return `{lane, status, output}`:

- `status` ends in `-ok` → the named `lane` did it; `output` is its result.
- `status` is `self-fallback` / `all-lanes-down` → every external lane is capped/down; run the task
  inline yourself.

## Notes

- No API keys — each lane is a logged-in CLI.
- A capped CLI can **hang silently**; the built-in lane guard probes under a hard timeout and skips it,
  so a dead lane never eats the full task timeout.
- Every spawned agent is told to stage (not fire) destructive/irreversible actions and to verify before
  claiming done.
