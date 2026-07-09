# agent-swarm

Spawn work across multiple AI coding CLIs — **Grok**, **OpenAI Codex**, **Claude Code** — with a
**lane-health guard**, automatic **fallback**, and a **different-family verify** pass so no model ever
grades its own work.

No API keys. Every "lane" is an agentic CLI you already have installed and logged in.

## Why

If you have more than one coding agent installed, betting a task on a single one is fragile:

- **Lanes cap and *hang*.** A rate-limited CLI (Grok especially) can stall silently — the process never
  returns and prints nothing. `agent-swarm` **probes a lane under a hard timeout** before using it, so a
  capped lane is detected in seconds and skipped, instead of burning your full timeout on a dead stream.
- **Fallback.** Build on the abundant lane; if it's down, fail over automatically to the next.
- **Producer ≠ verifier.** The most useful review is from a *different model family* than the one that
  built the thing. `--verify` runs an adversarial pass on another lane and asks it to construct-and-run
  the real failure case — not to bless the output.

## Prerequisites

At least one of these CLIs installed and authenticated (more = better routing):

| Lane   | CLI                                   |
|--------|---------------------------------------|
| grok   | [Grok CLI](https://grok.com)          |
| codex  | [OpenAI Codex CLI](https://openai.com)|
| claude | [Claude Code](https://claude.com/claude-code) |

Python 3.9+. Standard library only — nothing to `pip install`.

## Install

```bash
git clone https://github.com/<you>/agent-swarm.git
cd agent-swarm
```

## Usage

```bash
# Do work: builds on Grok, falls back to Codex, then to "run it yourself"
python swarm.py "add a --json flag to the report command" --cwd ./myproject

# Adversarial review by a DIFFERENT family (producer != verifier)
python swarm.py "$(cat build_result.txt)" --verify

# Choose the routing order explicitly
python swarm.py "refactor the parser" --prefer codex,grok,self
```

From Python:

```python
import swarm
r = swarm.spawn("write tests for utils.py", cwd="./myproject")   # {lane, status, output}
v = swarm.verify(r["output"], cwd="./myproject")                 # a different family reviews it
```

If every external lane is capped/down, `spawn` returns a `self`/`all-lanes-down` status — meaning "no
worker is available, do it inline yourself."

## How it works

- `probe_lane(lane)` — runs a trivial prompt under a hard timeout, retried, so an *installed-but-capped*
  CLI (which hangs) is ruled out fast. "Binary exists" ≠ "lane is alive."
- `spawn(task)` — walks the preferred lanes, skips any the guard marks down, runs the first healthy one,
  cleans up the process tree on every path.
- `verify(work)` — routes to a family different from the builder and prompts an adversarial review.

## License

MIT © 2026 Krishna Dogra. See [LICENSE](LICENSE).
