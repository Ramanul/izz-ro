# Felia 2, PR 1 — retragerea ține și pe oglindă (2026-12-05)

Din `Documents\izz-lectura-claude\lista_implementare_izz_20261030.md`, Felia 2 „Frâna". Mandat: Alexandru, 05.12.2026, „continuă implementarea" pe lista aprobată la 30.10.

**Defect măsurat în cod [FAPT].** `moderation.apply` scoate articolul din `takedowns` din randare, deci de pe primar. Oglinda (`Ramanul/ramanul.github.io`, `gh-pages`) se publică însă cu `keep_files: true` (`build.yml`, pasul „Publica pe mirror"), iar `infra/worker-404-mirror.js` servește din ea orice `/<categorie>/<slug>/` lipsă de pe primar. Un articol retras rămâne deci public la aceeași adresă, servit din oglindă. Retragerea azi nu ține.

**Scop.**
1. `generator/moderation.py`: intrarea din `data/takedown_log.jsonl` primește `pagina` = `/<category>/<slug>/` (ambele există pe toate cele 30.433 de articole din stare).
2. `tools/curata_oglinda.py retrase [--aplica]`: citește paginile din jurnal plus cheile din `takedowns` care sunt URL-uri izz.ro (pentru articolele ieșite deja din stare), le caută în arborele oglinzii (fără descărcare) și le șterge directorul întreg printr-un commit normal (`fast-import`, fără force-push), cu aceleași gărzi de cale. Fără pagini prezente: nimic de publicat, ieșire 0.
3. `.github/workflows/build.yml`, jobul `mirror`: pasul `retrase --aplica` după „Publica pe mirror" și înaintea plafonului.
4. `moderation.yaml`: blocul `takedowns` documentat: cheia (URL-sursă sau pagina izz.ro), motivul obligatoriu, durata (o rulare: 25-39 min de construire, plus cache ≤5 min la Worker), limita (istoricul git al oglinzii publice păstrează pagina; ștergerea din istoric cere force-push, decizia proprietarului).
5. Teste: `pagina` în jurnal; selecția căilor (doar `<categorie>/<slug>/`, refuză altceva); ștergerea pe oglinda-fixture din `tests/test_oglinda_curatare.py`; simularea nu publică.

**După consultare (Carbon, 05.12, RESPINS → 3 schimbări acceptate, 2 respinse pe probă).**
- Acceptat: retragerea pe ORICE sursă a unei sinteze (`sources[].url`), nu doar pe `url`.
- Acceptat: cheia izz.ro oprește și randarea (altfel publicarea o readucea pe oglindă).
- Acceptat: jurnalul și logul CI nu mai conțin titlul (repo public, verificat cu `gh repo view`).
- Respins: `concurrency` pe jobul mirror — există deja la nivel de workflow (`build.yml:26-28`, `cancel-in-progress: false`).
- Respins: un singur commit `retrase`+`plafon` — plafonul comite doar peste 950 MB, iar pagina retrasă nu mai e randată, deci publicarea nu o readuce.
- Propus separat: o rulare de urgență (`workflow_dispatch` doar randare + publicare) sub 2 minute; lista din 30.10 a acceptat 25-39 min spuse deschis.

**Audit de diff (Gemini 4 Neon Maximum, 05.12, RESPINS → 6 acceptate, 3 respinse pe probă).**
- Acceptat: `pagina_izz` cu `urlsplit` (doar calea), slug `[a-z0-9][a-z0-9-]*`; cheie izz.ro malformată = build oprit.
- Acceptat: jurnalul primește `cheie`; oglinda se curăță doar pentru retragerile încă active (una ridicată nu mai e ștearsă la fiecare rulare); pagină invalidă din jurnal = sărită și raportată, nu blocaj.
- Acceptat: avertisment punctual pe fiecare cheie-sursă fără pagină în jurnal (`probleme_retragere`).
- Acceptat: `moderation.yaml` spune că slugul (din titlu) și linkul sursei rămân în jurnalul public.
- Acceptat: căile se verifică înainte de clonare; contorul de pagini nu numără subdirectoarele.
- Respins: „slug dedublat” — `main.py:734` atribuie slugul înainte de `state.save`; 0 duplicate în 30.433 articole.
- Respins: imaginile OG — coperta stă în directorul paginii (`render.py:1485`); `og/` are doar 15 imagini de rubrică.
- Respins: `ModuleNotFoundError` — `curata_oglinda.py:36` pune rădăcina în `sys.path`.

**Audit runda 2 (Gemini 4 Neon Maximum, 05.12): APROBAT CU MODIFICARI.**
- Acceptat: gazda izz.ro din `hostname` (port, majuscule); cheie fără `http(s)://gazdă` = build oprit; fără avertisment pentru articolul retras înainte de prima randare; dedup în același lot; fără clonare pe listă goală; log clar „nimic de publicat”.
- Respins: re-ingestia și jurnalul „fail-open” — `main.py:657` filtrează doar `visible`, iar `main.py:735` salvează `combined`; articolul retras rămâne în stare cu slugul lui, deci cheia îl prinde la fiecare rulare și o scriere ratată se reia.
- Respins: „paginarea rubricii rămâne pe oglindă” — Worker-ul nu servește din oglindă un al doilea segment numeric (`infra/worker-404-mirror.js:73`), deci `/<cat>/N/` nu ajunge la cititor.

**Recenzia Codex pe #617 (P2) + Carbon, 05.12.** Rubrica se poate schimba cât articolul e în stare (`state._resync_pinned`). O cheie izz.ro potrivită o dată lasă în jurnal linkul sursei, iar de atunci retragerea merge pe orice sursă a articolului, deci ține și după mutare sau reclusterizare. Limită: dacă jurnalul e șters, legătura se pierde; cheia pusă direct pe linkul sursei nu depinde de jurnal.

**Nu se atinge.** Worker-ul (`infra/`), `wrangler.jsonc`, paginile legale, randarea, promptul Model C. „M-a rănit" (KV + Turnstile, resurse noi în cont) = PR separat, cu acordul proprietarului. Criteriul scris și procesul de reparație = PR 2.

**Limite declarate.** Istoricul git public al oglinzii păstrează pagina. Un articol ieșit din stare înainte de retragere nu are pagină în jurnal: CI-ul avertizează, iar remediul e adresa lui izz.ro în `takedowns`.

**Verificare.** `python -m pytest tests/test_moderation_config.py tests/test_oglinda_curatare.py -q`, `python -m ruff check .`, apoi suita completă. Simulare pe oglinda reală: `python tools/curata_oglinda.py retrase` (fără `--aplica`).
