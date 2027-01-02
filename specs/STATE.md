# STATE — project execution state

> Single source of truth for where we are. Manager-owned; executors read it. Keep this file short
> and factual; settled history belongs in `specs/istoric-executie.md`.
>
> **Hard cap: ~40 lines of content.** **Plafon de octeți: 6 KB.**
>
> Ambele plafoane se verifică mecanic (`tests/test_reguli.py`). Al doilea există pentru că hook-ul
> `SessionStart` tipărește fișierul integral la fiecare pornire de sesiune: un rând de 200 de
> caractere nu e „un rând", e context plătit de fiecare dată. Blocul dinainte de condensare:
> `specs/istoric-executie.md`, secțiunea „Mutat din STATE.md pe 2026-11-07".
>
> Where the rest lives: `specs/regim-reguli.md` — unified audit closure ·
> `specs/registru.tsv` — decisions · `CLAUDE.md` — canonical contract.

**Updated:** 2027-01-01 (grupare sinteze, diagnoza indexare).

## Open
- **PR deschis:** #635 (retenție, neactivat: cere aprobarea explicită a proprietarului).
- **Paznic de cost R2 [IZZ-0459] — inert:** pornește doar cu `R2_PAZNIC_BUCKET` și două secrete ale proprietarului; R2 nu e activat.
- **Multi-Worker Free [IZZ-0454], feliile 2–4 COMPLETE (#568 merged – #579 merged, ultimul `714abdbdd`):** 21 cioburi live, max/ciob 1.527 (7,6% din 20k), TTL 90 zile. Invocări `izz-ro` măsurate: 1.086–3.620/zi, sub 4% din 100.000. Note: `handoff/to-claude/2026-11-08-multi-worker-felia2.md`.
- **Frâna, Felia 2 (lista 30.10):** `takedowns` scoate pagina și de pe oglindă (pasul `retrase` din jobul `mirror`; istoricul git public o păstrează). Rămân: criteriul scris + reparația, apoi „M-a rănit” (KV + Turnstile, acordul proprietarului).
- **Fallback 404→oglindă LIVE (#566 merged, 8 nov):** ratarea invocă Workerul; expirate 200 din oglindă.
- **Ținut deoparte (7 nov):** 3 commit-uri de artă (78f36f734, 4e59cc2c4, 2ec6ce903) nu sunt pe main; copie în backup-5-commits. Lotul local de 989 fișiere stagiate rămâne neatins.
- **Garda contradicțiilor penalty:** `generator/verifica_sinteza.py` (advisory), `specs/studiu-caz-penalty-mbappe.md`; PR din `arena/e234d218-izz-ro`.
- **Rebranding „Hârtie curată” — #542 LIVE** (merged) (`analiza/rebranding/PROPUNERE.md`, `specs/masuratori-frontend.md`).
- **Indexare (`specs/diagnostic-indexare-2027-01.md`):** `_dedup` limitat la 72h (aprobat 1 ian). `data/pagini_pastrate.txt`: 300 pagini cu clicuri (2 ian, manual). Rămas: probă live după build; Absorbitele și dublurile au pagini de mutare (`generator/redirectari.py`).
- **Transformarea «prin prisma cărților» (`specs/plan-paradigma-izz.md`):** E0–E4 pe main (#511 merged · #512 merged · #521 merged); D6 fără profilare (#515 merged); `href` extern prin `guard.url_ostil` (#516 merged). `SILENCE_REJECTION_THRESHOLD` rămâne 0,34 (leagă 1 din 74). Prima pagină are capăt și numeralele iau „de” (#592 merged 12 nov, live). Curățenia urmelor vechi din browsere: după 2027-01-31 [IZZ-0437].
- **PWA + alerte push [IZZ-0430/0431] — PE MAIN (#434 merged):** fără namespace KV + 4 secrete (`infra/PUSH-SETUP.md`), rutele dau 503.
- **Portrete rotunde (#654, 2 ian):** decupajul cuprinde capul, nu doar fața; 89 din 2.222 au capul mai lat decât poza. Rămasă: proba live după build.
- **Media pe carduri [IZZ-0403/0404 → IZZ-0416]:** portrete PD/CC0, siluete de județ, `covers.py`; marcaj AI Act la prima expunere [IZZ-0420/0423]. Pozele noi apar pe măsură ce `fetch_leadphotos`/`fetch_eventphotos` rulează în build.
- **Harta [IZZ-0405, 0433, 0434]:** pini după precizie, proveniența în panoul județului, gesturi tactile. #454 merged: aria de click = umplerea (`pointer-events:fill`), garda citește ordinea de pictare (`tests/test_harta_arie_de_click.py`).
- **FEREASTRA TTL — 90 zile (Felia 4 pas 3, aprobată 9 nov):** buget 17.000 și supapă per ciob (`config.SHARDS_LIVE`); max ciob 1.527 fișiere (7,6% din 20k). Detalii: `generator/config.py`.
- **Free-readiness — gazda ÎNCĂ PAID [IZZ-0313]:** [IZZ-0386, 0391, 0399, 0421, 0424].
- **`izz-failover` — SCOS DIN TRAFIC, 31 oct (decizie proprietar):** `izz.ro/*` stă pe `izz-ro` (`wrangler.jsonc`); revenire: `infra/README-failover.md`. Auditurile se fac pe `izz-ro.andifreelancer2.workers.dev`. **Oglinda [IZZ-0834]:** plafonul de 950 MB tăia la fiecare publicare aceleași ~7.800 de pagini, readuse la următoarea. Articolele se scriu acum ușor (`ARTICLE_LIGHT_PAGES`, ~5 KB în loc de 19); `plafon` pică dacă taie pagini din fereastra TTL. Istoricul git al repo-ului (5,3 GB, 23 dec) se micșorează doar prin rescriere: decizia proprietarului.

## Audit closure status
- **K1–K14:** re-verified in `specs/regim-reguli.md` — registru, nu substitut pentru teste. **Grounding:** blochează citate inventate și cifre străine, fails closed.
- **Coordination:** `handoff/` + `specs/STATE.md`. **Containment:** git destructiv și Edit pe control-plane refuzate [IZZ-0353]. **Journals:** takedowns șterse pe fiecare cale de publicare; ingest discards logged.
- **Near-verbatim copy:** >=15-word runs and transcribed titles block the gate. Open: calibration corpus, 2x determinism run. **Silence detection:** hourly. **Human gate:** `IZZ_REQUIRE_HUMAN_GATE`. **Main** `protected: true`, required status checks: NICIUNUL (API, 3 oct), force-push și ștergeri blocate, `enforce_admins` on [IZZ-0417].
- **Unified audit is mechanical:** `specs/audit-unificat.tsv` + `tools/audit_matrice.py` (+ `eroziune`) + `tools/cadenta_reala.py`; findings în `specs/audit-unificat.md` §5. Derivarea de stare o găsește `schedule` zilnic (#347). [IZZ-0351…0357, 0363…0367]

## Standing rules
- Cadence is the GitHub scheduler, not the 105-min gate: 25% firing, ~6 starts/day, median ~4h. Re-measure with `tools/cadenta_reala.py`; do not quote the number from memory. [IZZ-0364]
- Do not treat retired static-host origins as live origins; Worker origin is the fallback path.
- Use current handoff for coordination; every measurement needs its window and command [IZZ-0367].
- No live/GitHub/Cloudflare claim without proof. Capacity: `docs/cloudflare-free-capacity.md`.
