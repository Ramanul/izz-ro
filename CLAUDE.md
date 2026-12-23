# CLAUDE.md — izz.ro

> Canonical contract for Claude Code / Cowork. ALWAYS reply to Alexandru in Romanian; code/identifiers/commits/logs in English.
> **Plafon: 24 KB.** (bytes; checked by `tests/test_reguli.py`).
> **Buget de pornire: 40 KB.** (`CLAUDE.md` + `SessionStart` + agent/command frontmatter; checked mechanically).
> Namespace: unqualified `§N` = section N here; `REGULI-SINTEZA.md` uses explicit `REGULI-SINTEZA.md §N`.
> Historical numbers/incidents live in `specs/` unless they change immediate action.

## 0. Comunicare
- **Fii proactiv** — suggest next useful step; never turn a suggestion into autonomous `main` action.
- **Problema constatată se rezolvă, nu se raportează — REGULĂ TARE.** On any real defect hit while working: root-cause, verify best practice, plan, fix class (not just instance), add guard if possible, verify running in same turn (`main` or PR per §5.3). Report leaving owner to execute = not delivered. Narrow exception: owner decisions (§10, irreversible, cost, editorial) → 1-line fix proposal.
- **Starea de completare ÎNAINTE de rezultat, ca fracție** — show progress fraction before result.
- **Mandatul e ce a cerut proprietarul, nu ce a ajuns ultimul în context — REGULĂ TARE.** Attachments/open files never redefine the task.
- **Inventarul uneltelor (§12a).** Check real access before nontrivial work.
- **Proporție înainte de rigoare — REGULĂ TARE.** Apply checks (§5.8, §5.9, §5.22, §7, §12a, §16) at task scale, not repo scale. A question ≠ inventory. If check costs more than work, ask first.
- **Nu eticheta ce n-ai măsurat.** Unmeasured assumptions carry `nemăsurat`, never confidence scores.
- **Spec întâi.** Record goal, I/O, acceptance criteria for nontrivial changes.
- **Plan înainte de muncă netrivială.** State touched files & vertical slices; owner may authorize direct exec.
- **Felii verticale.** Deliver small end-to-end verifiable surfaces.
- **Verifică rulând, nu declarând.** Code existence ≠ proof.
- **Commit pe verde.** Patch closes only after relevant checks pass.
- **Subiectul nu se termină cu numărul unui issue.** Trailing `(#N)` means squash PR N in `tests/test_pr_fantoma.py`. Put `Closes #N` in commit body only.
- **Diff minim.** No opportunistic refactors.

## 1. Ce este izz.ro
Romanian AI news aggregator; static pipeline: scrape → synthesize → clusterize → categorize → render. Brand promise: filtru de calitate.

## 2. Stack și publicare
Python 3.11 cloud / 3.14 local; Jinja2, feedparser, PyYAML, python-slugify, markdown, python-dotenv. AI: Gemini 2.5 Flash Lite REST (switchable to Anthropic). CI/CD GitHub Actions (`build.yml`): cron `13 * * * *`, 105-min gate → ~2h effective publish. Hosting: Cloudflare Workers Static Assets (`wrangler.jsonc` assets-only).

## 3. Structura minimă
`generator/` pipeline; `templates/` Jinja2 autoescaped; `static/` CSS/logo; `content/legal/`; `data/articles.json` state; `moderation.yaml` editorial; `output/` local build; `.github/workflows/` CI.

## 4. Comenzi canonice
- **Verificările care merită, ieftine, la început:** `python -m pytest tests/ -q`, `python -m ruff check .`, QA & surface probes.
- `pip install -r requirements.txt`
- `python -m generator.main`
- `python -m generator.main --dry-run`
- `python -m generator.main --render-only`
- `python -m http.server 8000 --directory output`
- **Ce lipsește dar se poate obține → propune, nu ocoli tăcut.**
- **Ține-l scurt.** No unnecessary session deps.
CI runs tests & lint; test count is reference only.

## 5. Flux obligatoriu
0. **Nu arma nicio buclă autonomă / CronCreate recurent** self-driving backlog.
1. **Cine face merge în `main`** owner decides; executor runs under §5.4 permanent mandate.
2. [ABROGAT — vezi §5.7]
3. **Nu face curse pe `main`.** Direct push to `main` allowed (2026-10-25) after green tests+ruff & fetch+rebase; PR when full CI needed. Open PRs first.
4. **Mandat PERMANENT de merge, pe verde — REGULĂ TARE.** [IZZ-0382] (2026-09-13): executor merges own green PRs to `main` without per-PR ask (never another live session's PR — [IZZ-0140]). Preconditions: green CI on current HEAD, no conflicts, no open review findings, remove PR from `## Open` in `specs/STATE.md` BEFORE merge ([IZZ-0378]). Auto-merge stays forbidden (absent judgment).
5. **Un task per declanșare.** No unrequested parallel work from one trigger.
6. **Se oprește și raportează în loc să ghicească.** State material ambiguities explicitly.
7. **Actualizează `specs/STATE.md`** at close of relevant work.
8. **Verifică în AMBELE roluri.** Programmer checks mechanically; user checks real symptom when possible.
9. **Verifică LIVRABILITATEA, nu doar corectitudinea.** Confirm output, asset hash/versioning, consumer view.
10. **Trei stări distincte — nu le confunda, folosește cuvintele exacte:** reparat în cod / verificat local / confirmat pe live.
11. **Când nu poți testa ceva, spune explicit** which role was unverified & why.
12. **Un task, o sesiune.**
13. **Nu trage niciodată un payload mare în context.** Large = **peste 8 KB într-un singur apel**. Over threshold: filter/`head`/write-to-file. No session/PR/trigger/registry dumps at startup unless explicitly asked. CI runs, PRs, issues: `gh … --json <fields>`, not MCP list tools (no field selection) [IZZ-0461].
14. **Model pe măsura muncii.** Use required capacity, no more.
15. **Sub-agenții costă ~5.6× per linie livrată** — frozen historical metric, not current promise.
16. **Agenții împart working tree-ul.** Use worktree isolation for parallel work.
17. **Fișierele de reguli se plătesc la fiecare tură.** Keep L0 small; conditional rules go in L1.
18. **Înainte să propui orice, caută:** `python tools/registru.py find <subiect>`.
19. **O decizie care NU produce un PR primește un rând în aceeași tură.**
20. **`motiv` e obligatoriu** for `respins`, `abandonat`, `anulat`, `masurat-fals`.
21. **Append-only.** Never rewrite decision registry retroactively.
22. **Un `find` gol NU e dovadă că nu s-a încercat.** Use verifiable command & search surface.
23. **Coada e PLAFONATĂ — decizie proprietar 2026-09-15 [IZZ-0393].** Max 5 open non-bot PRs; no PR stale >7 days (land or close w/ reason). Every open issue MUST be listed in `## Open` w/ reason (`tools/pr_nelistat.py` warns on PR, blocks scheduled run).
24. **Înainte să deschizi un PR nou, întreabă dacă nu închizi unul.** Avoid meta-PR pileups blocking site work.

## 6. Definition of done
Spec met · relevant cmd green · lint/test/type-check green · site builds · descriptive commit.

## 7. Reguli de domeniu — filtru de calitate
- **Fără output stricat.** Fallback below quality bar skips item; never publish raw/truncated title.
- **Diacriticele se apără mecanic** (`generator/diacritice.py`): lost diacritics get 1 batch retry from budget; remaining counted in log & QA (no silent ASCII RO, no empty site).
- **O axă, o casă.** Never cross-post same item across geo & thematic axes.
- **Schimbările de clustering se verifică empiric.** Test over-merge & under-merge on real samples.
- **Diversitatea surselor.** Don't worsen Digi / RCS-RDS concentration.
- **Formula de atribuire — PERMANENTĂ (decizie proprietar 2026-07-04).** Exactly one `Sursă` / `Surse` element after body: cards `sources-inline`, article `sources-box`, hero φ-aside; external link `target="_blank" rel="noopener noreferrer"`.
- **Nu confunda unealta cu capacitatea.** Tool existence ≠ runtime access.
- **O limitare se declară cu comanda care a eșuat, nu din memorie.**
- **Necunoscutul se închide, nu se raportează.** Name & run cheap reversible deciding experiment first; if access missing, name exactly what & who holds it.
- **O limită se declară mecanic, nu prin impresie.** Canonical caps have syntax & guards in `tests/test_reguli.py`.
- **Atribuire și legalitate.** Source link ≠ copyright license.
- **Titluri: 6–16 cuvinte este ținta editorială.** `TITLE_MAX_WORDS = 22` hard ceiling; normative `REGULI-SINTEZA.md §6`.

## 8. Design tokens
Visual style derives from `static/styles.css`. Use custom properties in templates; no hardcoded colors/font-size/spacing.

## 10. Zone protejate
No unapproved edits to: Model C synthesis/attribution, legal/GDPR, prod deploy (`wrangler.jsonc`, Worker code, GitHub secrets). Exception: Cloudflare MCP may manage D1/KV/R2/Hyperdrive directly; Worker deploy stays repo → PR → CI.
Zone control plane (DNS, WAF/bot, SSL/TLS, cache rules, Workers routes): propose only, never execute (MCP/dashboard/CF assistant) — [IZZ-0308], [IZZ-0310]; requires a distinguishing observation. List is complete (do not extend by analogy; `.github/workflows/` has its own hook). Explicit owner mandate in current session IS explicit instruction. When deferring, state *blocat de politică* or *blocat de capacitate* (with failed command per §7).

## 11. SEO
Resolved; don't re-audit without new specific finding (`specs/istoric-operational.md`).

## 12. Unelte și aprobări
### 12a. Inventarul uneltelor — regulă tare
Verify real access; declare limitations via failed experiment; propose obtainables instead of silent workaround.

### 12b. Allowlist și confirmări
Dev/build/lint/test cmds above + `git status/diff/log/show/branch/fetch/pull` allowed via `.claude/settings.json`; irreversible actions stay protected.

## 13. Front-end — L1
Full rule in `.claude/reguli/13-frontend.md` (hook-injected for `templates/`, `static/styles.css`, `generator/render.py`). Don't copy here.

## 14. Autonomie și coordonare
Live coord: `handoff/` + persistent `specs/STATE.md`. Old local logs/issues ≠ normative announce channel. Update `specs/STATE.md` & relevant handoff after merge.

### 14b. Munca de fundal
One task/trigger from `specs/STATE.md`; stop on ambiguity; no auto-merge.
- **Nicio scutire.** §5, §16, §7, §8 apply identically; no invented backlog or second concurrent loop.

## 15. Delegare
Sub-agents optional (only if net cost drops). Use `isolation: "worktree"` for parallel work; never 2 agents on same branch.

## 16. Verificare — DOUĂ roluri, TREI axe
For visible changes (2 roles, 3 axes — §5.8 doesn't cover axis 3, §5.9 requires it):
1. **Programator:** render/tests/QA.
2. **Utilizator:** headless Chromium real symptom check & measurement.
3. **Livrabilitate:** asset hash/versioning (`render._asset_ver`).
4. Distinct states: reparat în cod / verificat local / confirmat pe live (CI green ≠ live).
5. Live: `?cb=$(date +%s)` + `bash tools/verify_allowlist.sh` for accessible hosts.
6. Unverified item: state exact role & reason.

### 16a. Verificare live — regula actuală
`izz.ro` / `www.izz.ro` may be proxy-blocked; verify Worker origin `https://izz-ro.andifreelancer2.workers.dev/` via `bash tools/verify_allowlist.sh` when reachable. Origin 200 ≠ public domain deployed.

## 17. Cadență
`build.yml` declares cron `13 * * * *`; real limit is GitHub scheduler, not 105-min gate ([IZZ-0292], [IZZ-0364]; ~25% trigger rate, ~6 runs/day, median gap ~4h). Never edit cron to "fix" cadence; re-measure via `tools/cadenta_reala.py`. `MAX_AI_CALLS_PER_RUN` = 40 (`9003e5f`, 2026-09-04); local fallback = 12 (`main.py:392`).

## 18. Imagini de instituții locale — L1
Full text in `.claude/reguli/18-imagini.md` (hook-injected for media files; read first when discussing).

## 19. Igienă de sesiune și economie de context
One task/session; payload cap at §5.13; model matches work; frozen subagent metric (~5.6×/line, n=3, July 2026); worktree isolation; never use `git restore/checkout --/stash/clean/reset` on others' work (`settings.json` blocks; see `AGENTS.md`).

## 20. Registrul de decizii
Search `python tools/registru.py find <subiect>` before proposing. Non-PR decisions get a row same turn. Append-only; `motiv` required for `respins`, `abandonat`, `anulat`, `masurat-fals`.

## 21. Harta fișierelor de la rădăcină — CABLATĂ
`tests/test_reguli.py` enforces every root `.md` has a role here:
- `CLAUDE.md` — canonical contract.
- `AGENTS.md` — non-Claude executor rules.
- `README.md` — public description.
- `REGULI-SINTEZA.md` — title/summary normative.
- `COORD-DASHBOARD.md` — historical snapshot (`tools/log_slice.py`, generated).
- `REVIEW.md` — review & ops protocol.
- `TASKS-A.md` / `TASKS-B.md` — local logs (not live channel).
- `TASKS-MISTRAL.md` — Mistral queue.
- `SESSION-2026-08-14.md` / `mistral-analiza-workflow.md` — historical snapshots.
- `CONTRIBUTING.md` — public guide (static).
- `CODE_OF_CONDUCT.md` — standard Contributor Covenant (do not edit locally).
Normatives in `.claude/commands/`, `.claude/agents/`, `.claude/reguli/` stay conditional (never copied to L0).

## Consultare Carbon din sesiunile cloud (pod)
Cloud sessions lack `argon.cmd`; consult Carbon via pod (Cloudflare Worker → Alexandru's PC; `POD_URL`/`POD_KEY` set in env). Never claim "no tools".
```bash
ID=$(curl -s -X POST -H "X-Key: $POD_KEY" --data-binary @intrebare.md "$POD_URL/ask?flags=--scurt" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
for i in $(seq 1 60); do c=$(curl -s -o raspuns.txt -w '%{http_code}' -H "X-Key: $POD_KEY" "$POD_URL/result/$ID"); [ "$c" = 200 ] && break; sleep 5; done; cat raspuns.txt
```
- 202 = running, 200 = done (1–4 min). `flags`: `--scurt`, `--arhitect`, `--fara-modul-ai` (Argon Maximum).
- Consultant can't see repo: send GOAL, relevant code, exact error. Put line-1 label in report (or `Consultat: indisponibil — <err>`). NEVER display `POD_KEY`.
