#!/usr/bin/env python3
"""agent-swarm — spawn work across multiple AI coding CLIs, with a lane-health guard,
automatic fallback, and a different-family verify pass (producer != verifier).

The idea: you have several agentic CLIs installed (Grok, OpenAI Codex, Claude Code). Instead of
betting a task on one, `swarm` routes it: it builds on the abundant lane, and if that lane is capped
or hanging it fails over to another — and it can VERIFY the result with a *different model family* so
"the builder checks its own work" never happens.

Two commands:
    swarm.spawn(task, cwd)          -> {lane, status, output}     # do work: grok -> codex -> self
    swarm.verify(work, cwd)         -> {lane, status, output}     # a DIFFERENT family reviews it

CLI:
    python swarm.py "<task>" [--cwd DIR] [--verify] [--timeout N] [--prefer grok,codex,self]

Why a "lane guard": a rate-capped CLI (notably Grok) can HANG silently rather than error — the process
never returns and prints nothing. `probe_lane()` exercises the CLI under a hard timeout so a capped lane
is detected in seconds and skipped, instead of burning the full per-task timeout on a dead stream.

Standard library only. No API keys — every lane is an installed, logged-in CLI.
"""
import os
import sys
import shutil
import tempfile
import subprocess
import argparse

HOME = os.path.expanduser("~")

# Resolve each CLI once (PATH first, then a couple of common install locations). None => not installed.
def _resolve(name, fallbacks):
    p = shutil.which(name)
    if p:
        return p
    for f in fallbacks:
        if os.path.exists(f):
            return f
    return None

GROK = _resolve("grok", [os.path.join(HOME, ".grok", "bin", "grok.exe")])
CODEX = _resolve("codex", [os.path.join(HOME, "AppData", "Roaming", "npm", "codex.cmd")])
CLAUDE = _resolve("claude", [os.path.join(HOME, ".local", "bin", "claude.exe")])

# Default routing. WORK builds on grok (the abundant lane) then falls to "self" (the caller's model does
# it inline). VERIFY runs on a DIFFERENT family than the builder, so the check is genuinely independent.
WORK_LANES = ["grok", "self"]
VERIFY_LANES = ["codex", "self"]

# Substrings that mean a lane is rate-capped / out of quota (returned in output rather than as a clean error).
CAP_MARKERS = ("usage limit", "exhausted", "402", "429", "quota", "try again at", "rate limit")

# Guidance injected into every spawned agent. Generic and safe-by-default.
AGENT_BRIEF = (
    "\n\n--- You are an autonomous agent with full latitude to be thorough. Contained by construction: "
    "work ONLY under the given working directory. NEVER take a destructive or irreversible action "
    "(publishing, deploying, sending, spending, deleting outside the workdir, using credentials) — stage "
    "it and flag it instead of doing it. VERIFY your claims against the real files before saying done. "
    "Clean up any process you start. Report real results with evidence; do not inflate."
)


def _cli_for(lane):
    return {"grok": GROK, "codex": CODEX, "claude": CLAUDE}.get(lane)


def _capped(text):
    low = (text or "").lower()
    return any(m in low for m in CAP_MARKERS)


def probe_lane(lane, timeout=45, tries=2):
    """Health-probe a lane: run a trivial prompt under a HARD timeout. True if it answers on ANY try.
    Retries because a healthy lane can hang intermittently; mark it DOWN only if every try hangs.
    This is the check "is the binary installed" cannot do — a capped CLI is installed but hangs."""
    exe = _cli_for(lane)
    if not exe:
        return False
    for _ in range(max(1, tries)):
        tmp = tempfile.mkdtemp(prefix="lane_probe_")
        try:
            argv, stdin_text = _argv(lane, exe, "Reply with one word: OK", tmp, mode="single")
            proc = subprocess.run(argv, cwd=tmp, capture_output=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, input=stdin_text)
            if proc.returncode == 0 and (proc.stdout or "").strip():
                return True
        except subprocess.TimeoutExpired:
            continue  # this attempt hung — retry before ruling the lane down
        except Exception:
            return False
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return False


def _argv(lane, exe, prompt, cwd, mode="agent", max_turns=40):
    """Build (argv, stdin_text) per CLI. stdin_text is None unless the CLI takes the prompt on STDIN."""
    if lane == "grok":
        argv = [exe, "--cwd", cwd]
        if mode == "agent":
            argv += ["--always-approve", "--max-turns", str(max_turns)]
        argv += ["-p", prompt, "--output-format", "plain"]
        return argv, None
    if lane == "codex":
        # Codex reads the prompt on STDIN (a long prompt as an argv arg fails with a usage error).
        return [exe, "exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "-"], prompt
    if lane == "claude":
        return [exe, "-p", prompt, "--output-format", "text", "--dangerously-skip-permissions"], None
    return None, None


def _run(lane, task, cwd, max_turns, timeout):
    exe = _cli_for(lane)
    if not exe:
        return None, f"{lane}-missing"
    argv, stdin_text = _argv(lane, exe, task, cwd, mode="agent", max_turns=max_turns)
    proc = subprocess.Popen(argv, cwd=cwd, stdin=(subprocess.PIPE if stdin_text is not None else None),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    try:
        out, _ = proc.communicate(input=stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        return None, f"{lane}-timeout"
    finally:
        _kill_tree(proc)  # clean up the process + any children on every path
    return (None, f"{lane}-capped") if _capped(out) else (out, f"{lane}-ok")


def _kill_tree(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def spawn(task, cwd=".", prefer=None, max_turns=40, timeout=1200):
    """Run a task on the first healthy lane in `prefer` (default grok -> self). Falls through capped/down
    lanes. Returns {lane, status, output}; output is None on the "self" fallback (the caller does it inline)."""
    cwd = os.path.abspath(cwd)
    full = task + AGENT_BRIEF
    for lane in (prefer or WORK_LANES):
        if lane == "self":
            return {"lane": "self", "status": "self-fallback", "output": None}
        if not probe_lane(lane):       # lane guard: skip a capped/hung lane in seconds, don't hang on it
            continue
        out, status = _run(lane, full, cwd, max_turns, timeout)
        if status.endswith("-ok"):
            return {"lane": lane, "status": status, "output": out}
        # capped / timed out / missing -> try the next lane
    return {"lane": "self", "status": "all-lanes-down", "output": None}


def verify(work, cwd=".", prefer=None):
    """producer != verifier: a DIFFERENT model family adversarially reviews `work` and runs the real
    failure case where it can — instead of the builder blessing its own output."""
    task = ("Adversarially review the work below. Assume it has a bug. Find what is wrong — errors, gaps, "
            "false claims, unverified assumptions — and CONSTRUCT AND RUN the real failure case where you "
            "can (do not just re-read). Report only real findings, each with evidence. If nothing real "
            "survives, say so plainly. WORK TO CHECK:\n" + work)
    return spawn(task, cwd=cwd, prefer=(prefer or VERIFY_LANES), max_turns=50)


def _main():
    ap = argparse.ArgumentParser(description="Spawn work across Grok / Codex / Claude CLIs with a lane guard, "
                                             "fallback, and a different-family verify pass.")
    ap.add_argument("task")
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--verify", action="store_true", help="adversarial different-family review mode")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--prefer", default="", help="comma lanes, e.g. grok,codex,self")
    a = ap.parse_args()
    prefer = [x.strip() for x in a.prefer.split(",") if x.strip()] or None
    res = verify(a.task, cwd=a.cwd, prefer=prefer) if a.verify else spawn(a.task, cwd=a.cwd, prefer=prefer, timeout=a.timeout)
    print(f"\n=== lane={res['lane']} status={res['status']} ===")
    if res["status"].endswith("-fallback") or res["status"] == "all-lanes-down":
        print("All external lanes are down/capped — run this task inline yourself.")
    elif res.get("output"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(res["output"][-2000:])


if __name__ == "__main__":
    _main()
