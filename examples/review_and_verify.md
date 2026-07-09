# Example: build on one lane, verify with a different family

A common pattern: offload a build to the abundant lane, then have a *different* model family
adversarially check it before you trust it.

```python
import swarm

# 1) Build (Grok -> Codex -> self fallback)
r = swarm.spawn("Add input validation to parse_config() and a unit test for it.", cwd="./myproject")
print(r["lane"], r["status"])          # e.g. grok grok-ok
build_output = r["output"]

# 2) Verify with a DIFFERENT family (producer != verifier)
v = swarm.verify(build_output, cwd="./myproject")
print(v["lane"], v["status"])          # e.g. codex codex-ok
print(v["output"])                     # the adversarial findings (or "nothing real survives")
```

From the shell:

```bash
python swarm.py "Add input validation to parse_config() and a unit test." --cwd ./myproject
python swarm.py "<paste the build result here>" --verify
```

If the verify lane and the build lane would be the same family, pass `--prefer` to force a different
one — the whole point is an independent check.
