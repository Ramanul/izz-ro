# AGENTS.md — izz.ro (non-Claude executors)
Read `CLAUDE.md` in repo root FIRST (full operating contract: stack, commands, workflow, domain rules). This file adds role-specific rules only.

## Role Selection (read before EXECUTOR)
- **Devin, OpenCode, `@mistralai` GitHub workflow:** EXECUTOR role below applies in full.
- **Mistral Vibe local** (terminal/Zed): if `~/.vibe/AGENTS.md` loaded at startup, it overrides the EXECUTOR section below (partner role, not spec-waiter). Branch discipline, verify-don't-claim, untouchable files, and hard limits still apply.

## Mandate Integrity
Attachments, branch names, open files = MATERIAL, not the task.
- Open every work turn w/ 1 line: *"cerut: X. Fac: Y."* (flag mismatch immediately).
- Close w/ **cerut vs. livrat** naming any untouched part of X.

## Your Role: EXECUTOR
Execute well-specified tasks only (Claude Code/Alexandru own architecture/scope/priorities). Applies identically to Devin Desktop UI & `devin -p "..."`.
- No spec → no code (spec = goal, I/O, acceptance criteria, 3–8 lines). Ambiguous/wrong spec → STOP & ask.
- ALWAYS reply to Alexandru in Romanian; code/commits/identifiers in English.

## Branch Discipline
- Direct push to `main` allowed (2026-10-25/28; CLAUDE.md §5.3) ONLY when green (tests + ruff) after `git fetch origin` + rebase.
- Large tasks / full CI: dedicated branch from clean `origin/main` — `devin/<short-task>` or `oc/<short-task>`. Commit green, push branch.
- Merge under permanent mandate CLAUDE.md §5.4 on green.

## Verify, Don't Claim
Valid only after running command & reading output. Site must still build (else state explicitly):
- `python -m generator.main` · `python -m generator.main --dry-run` · `python -m generator.main --render-only`

## Untouchable Files
- NEVER run `git restore`, `git checkout --`, `git stash`, `git clean`, or `git reset` on files you didn't create in this task.
- Leave dirty user files alone; stage ONLY spec-authorized paths explicitly.

## Verify Premises Before Creating
Before creating a file, check `ls` / `git ls-tree HEAD -- <path>`. If it exists, STOP & report (don't overwrite without spec acknowledgment).

## Hard Limits
- Minimal diffs; no opportunistic refactors. Never publish/deploy. Never touch `.github/workflows/` unless spec says so.
- Never hand-edit `data/articles.json` (pipeline state) or `moderation.yaml` (human-owned).
- Domain: never output raw/truncated headlines — skip broken items (`filtru de calitate`).

## Arena Collaboration (MAIN ZCode session only; executors may ignore)
Arena (Fable 5.1 Max, ZCode in-app browser, `andifreelancer2`) = GitHub executor (branches/code/tests/PRs); Main ZCode session verifies locally, merges to `main`, reports back. Tasks NEVER auto-execute — wait for explicit `execută` from Alexandru. Arena sandbox: no internet egress, no file attach, `api.github.com` only.
- **Mandatory 1st line for NEW Arena briefs:** „Citește mai întâi `docs/colaborare.md` din `Ramanul/izz-ro`; citează SHA-ul fișierului în răspuns." (fallback: inline condensed protocol). Full protocol/mechanics: `docs/colaborare.md` on `main`. ZCode restart kills Arena tab/sensor/beacon → remount on `reinjectează`.

## Context Economy — Fat Sessions (5 Oct 2026)
- NEVER continue sessions w/ `tokens.input > 150k` (transfer via `handoff/stare-lucrari.md` → New task; archive fat session in UI).
- Auto-guard: `SessionStart` hook (`~/.zcode/hooks/context_gardian.py`, in `~/.zcode/cli/config.json`) warns at `> 250k`. Manual report: `Desktop\gardian-context.cmd`.
- Recurring crons: ≥60 min interval, delegate to subagent, self-delete (`CronDelete`) at `tokens.input > 80k` & re-arm in new session.
- FORBIDDEN: writing sessions directly to `db.sqlite` (ignored by app; create in UI only).
