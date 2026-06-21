# How this was built — AI-assisted, but engineered

This repo was written with [Claude Code](https://claude.com/claude-code). Rather than hide that,
it's documented — because the *interesting* part isn't that an AI wrote code, it's the **process
discipline** that kept the output reviewable, tested, and coherent across weeks of work.

The goal of this page is to make that process auditable. Every claim below points at a real,
committed artifact you can open.

## The loop

Every non-trivial feature went through the same pipeline:

```
brainstorm ─► written spec ─► phased plan ─► issue-tracked tasks
            ─► test-driven build ─► independent subagent review ─► live verification ─► docs
```

No step was skipped because something "looked simple." The phases exist to catch the failure
modes of fast AI codegen — plausible-but-wrong logic, silent error-swallowing, scope drift, and
untested happy paths.

## 1 · Specs before code

Design decisions were written down *before* implementation, so the build had a target and the
trade-offs were explicit. See [`docs/superpowers/specs/`](superpowers/specs/):

- `2026-06-18-pocket-claude-debug-snapshot-design.md`
- `2026-06-18-pocket-claude-ui-refresh-design.md`
- `2026-06-19-pocket-claude-files-view-design.md`

## 2 · Phased, tracer-bullet plans

Each spec became a phased implementation plan built from **vertical slices** (a thin end-to-end
path first, then depth) with checkbox tasks. See [`docs/superpowers/plans/`](superpowers/plans/)
and [`plans/`](../plans/). The UI refresh was further broken into tracked work items in
[`issues/`](../issues/): foundation → conversation feel → chrome → QA/visual verification.

## 3 · Test-driven development

Features were implemented test-first. The suite in [`pocket/tests/`](../pocket/tests/) is **59
tests** covering the store layer, the FastAPI endpoints (auth, search, model, export, files,
debug-snapshot), and pure logic (markdown rendering, binary sniffing, snippet extraction, the
catastrophic-command safety net). Run it:

```bash
cd pocket && ./.venv/bin/python -m pytest -q
```

## 4 · Subagents — fan-out and adversarial review

Independent features were handed to **separate subagents**, each with a self-contained spec and a
hard "write the failing test first" instruction. A *different* agent then reviewed the combined
diff with an adversarial brief (look for injection, silent failures, broken default paths, data
leaks) — so the author and the reviewer were never the same context.

A worked example (the search / model-picker / export trio):

1. Three build subagents implemented one feature each, TDD, against a shared spec.
2. A code-review subagent audited the full diff. Its one substantive finding — unescaped SQL
   `LIKE` wildcards (`%`/`_`) in search — was applied **with a regression test**.
3. Everything was verified against the live service: each endpoint exercised over HTTP, plus a
   real **Haiku** turn driven through the WebSocket to prove the model→SDK wiring end-to-end
   (not just unit-mocked).

This mirrors the patterns in the design specs: decompose for coverage, verify independently
before trusting a result.

## 5 · Continuity across sessions

Long work doesn't fit in one context window. Two mechanisms kept state coherent:

- **Handoff journal** — a running, dated log of what shipped each session (spec'd X, built Y via
  N TDD tasks, M tests, merged) is kept *locally* (gitignored, not published). It's the breadcrumb
  trail that let a fresh session pick up exactly where the last one left off.
- **Project memory + `CONTEXT.md`** — durable facts (architecture, decisions, gotchas) live in
  [`CONTEXT.md`](../CONTEXT.md) so they never have to be re-derived.

## Why it doesn't read as "vibe-coded"

- The git history is small, themed commits with real messages — not one giant dump.
- Tests exist and pass; the safety-critical path (`safety.py`) is unit-tested.
- Error handling is deliberate (e.g. backup-before-overwrite is *ordered* so a failed backup
  aborts the write — and there's a test that would catch the wrong ordering).
- Secrets were never committed; the public endpoint is a placeholder on purpose.
- The reasoning is written down (specs, `CONTEXT.md`) so a reviewer can follow *why*, not just *what*.
