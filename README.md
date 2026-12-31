# IZZ.ro — Romanian news with sourced coverage

> **Portal de știri românești** · [citește pe izz.ro](https://izz.ro) · [vezi sursele monitorizate](https://izz.ro/surse/)

[![Live site](https://img.shields.io/website?url=https%3A%2F%2Fizz.ro&label=izz.ro&style=flat-square)](https://izz.ro)
[![Tests](https://img.shields.io/github/actions/workflow/status/Ramanul/izz-ro/tests.yml?branch=main&label=tests&style=flat-square)](https://github.com/Ramanul/izz-ro/actions/workflows/tests.yml)
[![Deploy](https://img.shields.io/github/actions/workflow/status/Ramanul/izz-ro/deploy-worker.yml?branch=main&label=deploy&style=flat-square)](https://github.com/Ramanul/izz-ro/actions/workflows/deploy-worker.yml)
![License](https://img.shields.io/github/license/Ramanul/izz-ro)

![IZZ.ro — portal de știri românești cu titluri factuale](static/og-image.png)

IZZ.ro este un portal românesc de știri construit pe o promisiune simplă: **știri clare, cu titluri factuale**. Titlurile sunt reformulate faptic, rezumatele sunt scrise cu cuvinte proprii, iar fiecare subiect trimite la sursele originale.

Când mai multe publicații relatează același eveniment, IZZ.ro le grupează într-o singură pagină și arată ce apare în mai multe surse și ce provine dintr-o singură origine. Nu este un înlocuitor pentru redacțiile sursă: este un strat de orientare, proveniență și comparație.

## De ce merită urmărit

- **Cu titluri factuale:** titluri clare, fără cârlige emoționale.
- **Surse la vedere:** link direct către publicațiile originale și către afirmațiile folosite în sinteză.
- **Mai puține duplicate:** relatările despre același eveniment sunt grupate.
- **Transparență despre AI:** automatizarea, limitele și corecțiile sunt explicate public.
- **Cod sursă public (nu este open source):** pipeline-ul, testele și regulile editoriale pot fi inspectate; codul, conținutul editorial și identitatea vizuală sunt protejate (vezi [`LICENSE`](LICENSE)). Nu acceptăm contribuții externe de cod momentan.

Dacă ideea de știri grupate, atribuite și cu surse la vedere ți se pare utilă, o **stea** ajută proiectul să fie descoperit de alți cititori și contributori.

Site-ul este **100% static (SSG)** și publicat serverless: pipeline-ul rulează în GitHub Actions, iar publicarea se face prin Cloudflare Workers. Fără server propriu, fără bază de date gestionată și fără publicitate.

---

## Ce oferă site-ul

- **Trei tipuri de conținut**, afișate explicit pe fiecare card: *Sinteză multi-sursă* (mai multe publicații despre același eveniment), *Rezumat dintr-o sursă* (un singur articol de referință) și *Anunț oficial* (textul integral se citește la instituția emitentă).
- **Categoriile:** Național · Regional · Județean · Local · Politică · Economie · Externe · Sport · Inteligență artificială · Tech · Auto · Sănătate · Cultură · Lifestyle · Discounturi · Ghiduri.
- **Harta știrilor** — acoperirea județeană, vizualizată pe hartă.
- **„Ce urmează"** (`/calendar/`) — calendarul evenimentelor care urmează în știri.
- **Instrumente** — utilitare, inclusiv calculator de salariu.
- **Căutare instantă** (`/cauta/`) — index [Pagefind](https://pagefind.app) construit la fiecare build: rezultate pe măsură ce tastezi, în titluri și în rezumate, cu diacritice opționale („inundatii” găsește „inundații”), termeni marcați în rezultat, filtre pe categorie și pe tip de anunț oficial. Fără serviciu extern, fără chei. **RSS** (`/feed.xml`).
- **PWA instalabilă** (manifest `static/site.webmanifest`, service worker la `/sw.js`) cu **citire offline**: shellul se precachează la instalare, iar articolele se servesc *stale-while-revalidate* — ce ai mai citit rămâne disponibil fără net. Butonul de instalare apare discret, jos-stânga, și dispare definitiv după instalare sau după refuz.
- **Alerte de ultimă oră** (Web Push cu VAPID, pe planul Cloudflare gratuit): **maximum una pe zi**, doar pentru știri de ultimă oră, cu politica «filtru de calitate» aplicată mecanic pe server. Activate exclusiv la cererea cititorului, din subsolul site-ului; configurarea e descrisă în `infra/PUSH-SETUP.md`.
- **Pagini publice de transparență:** Cum devin ideile funcții (metodologia), Surse & originalitate, Corecții, Securitate, Politica imaginilor, Drepturi de autor.

## Arhitectura pipeline-ului

```
Surse RSS (SOURCES din generator/config.py)
  │
  ├─ fetch.py       descărcare fluxuri
  ├─ state.py       stare, dedup, expirare        → data/articles.json (comis în repo)
  ├─ cluster.py     grupare multi-sursă
  ├─ select.py      selecție editorială
  ├─ process.py     sinteză AI (model B/C)
  ├─ covers.py      grafică proprie per articol
  ├─ moderation.py  filtrare editorială          → moderation.yaml (om în buclă)
  └─ render.py      randare Jinja2               → output/
       └─ pagefind_index.py  index de căutare    → output/_pagefind/ (52 fișiere, fără fragmente)
```

Modelul de conținut **B+C** corespunde celor două tipuri vizibile pe site: rezumat dintr-o sursă (**B**) și sinteză multi-sursă (**C**). Starea persistă între rulări prin `data/articles.json`, comis în repo — nu există bază de date externă.

## Rulare local

```bash
pip install -r requirements.txt

# Pipeline complet (RSS → AI → HTML în output/) + salvează starea
python -m generator.main

# Doar test, fără salvare sau randare (afișează rezultatul + sursele RSS moarte)
python -m generator.main --dry-run

# Vizualizare locală
python -m http.server 8000 --directory output
# → http://localhost:8000
```

Fără cheie AI, pipeline-ul folosește un **fallback determinist** (rezumat din descrierea RSS) — util pentru testat structura. Pentru reformulare reală, pune `GEMINI_API_KEY` în `.env` (vezi `.env.example`).

## Structura repo-ului

```
generator/   pipeline-ul: fetch · state · cluster · select · process (AI B/C)
             covers · moderation · render · main · providers/
templates/   Jinja2 (autoescape ON): base · index · article · category · legal
             search · calendar · instrumente · calculator · ghid/ghiduri · surse
             sectiuni · subject · _card
static/      styles.css (temă auriu-dark) · logo · favicon · og-image · pictograme
             PWA · site.webmanifest · theme.js · search.js · calc-salariu.js
             fonts/ · harta-stiri/
content/     pagini legale și metodologice (markdown): method (Cum devin ideile funcții),
             terms, privacy, corrections, security, images, takedown,
             accessibility, contact
data/        articles.json — starea comisă în repo
moderation.yaml   control editorial (om în buclă) — vezi REVIEW.md
infra/       Workerul publicat (infra/worker.js): compune fallback-ul 404 -> oglinda
             (infra/worker-404-mirror.js) cu rutele de alerte (infra/push.js — VAPID,
             criptare aes128gcm, KV). Configurarea alertelor: infra/PUSH-SETUP.md
tools/       utilitare operaționale: qa_check, feed_check, verify_release,
             title_quality_audit, build_harta*, indexnow_submit etc.
tests/       teste Python
.github/     workflows (build, tests, monitor, editorial-quality, security…)
```

Documente de proiect comise: `CLAUDE.md` și `AGENTS.md` (reguli pentru dezvoltare asistată de agenți AI), `REVIEW.md` (fluxul de moderare), `REGULI-SINTEZA.md` (regulile de sinteză), `specs/`, `notes/`, `sessions/` (istoric de lucru intern).

## Configurare

- **Surse RSS, praguri B/C, TTL, max/sursă:** `generator/config.py`.
- **Ce apare pe site:** `moderation.yaml` (fluxul e descris în `REVIEW.md`).
- **Chei AI:** în `.env` local / secrete GitHub — nu se comit niciodată.

## AI: provideri și router

| Scenariu | Configurare |
|---|---|
| Implicit | `GEMINI_API_KEY` (secret GitHub sau `.env`) · fluxul `Gemini → Ollama local fallback` |
| Claude API | secret `ANTHROPIC_API_KEY` + `AI_PROVIDER: anthropic` în `build.yml` |
| Router multi-provider (opțional) | `AI_ROUTER_MODE=multi` + `AI_FALLBACK_PROVIDERS=groq,cerebras,mistral,openrouter` |
| Fără cheie | fallback determinist din descrierea RSS |

Routerul multi-provider este o cascadă: providerul principal configurat, apoi providerii din `AI_FALLBACK_PROVIDERS` în ordinea declarată (endpointuri OpenAI-compatible), apoi Ollama dacă e activ. Un provider fără cheie proprie este ignorat automat; implicit rămâne `AI_PROVIDER=gemini`. Exemplu local:

```shell
AI_ROUTER_MODE=multi
AI_FALLBACK_PROVIDERS=groq,cerebras,mistral,openrouter
```

## Publicare (GitHub Actions + Cloudflare Workers)

Arhitectura separă **munca grea** de **publicare**:

1. **GitHub Actions** — `.github/workflows/build.yml`, cron `13 * * * *`: rulează pipeline-ul (fetch + AI, cu buget per rulare) și comite `data/articles.json` în repo. Secret necesar: `GEMINI_API_KEY`.
   **Încearcă orar, publică la ~2h:** un job de poartă taie rularea dacă ultimul conținut e mai proaspăt de 105 minute. Cron-ul orar dens acoperă firings-urile sărite de planificatorul GitHub; pragul ține și numărul de build-uri Cloudflare la ~12/zi. *(Plafonul de 500 build-uri/lună era al lui Pages și nu se mai aplică — vezi IZZ-0305.)*
2. **Publicarea pe Worker** — `.github/workflows/deploy-worker.yml`: randează **render-only**, verifică output-ul înainte de producție (minim 1.000 de fișiere, bugetul de redirecte) și publică prin `wrangler deploy`. **Workers Builds (integrarea git din Cloudflare) nu mai e pe cale:** factura minutele de build (7.407 minute peste plafon, 22 aug – 21 sep 2026, $37,04), iar randarea a fost mutată pe runnerul GitHub (IZZ-0326). Configurația versionată stă în `wrangler.jsonc`:
   - `main: infra/worker.js` — nu mai e proiect assets-only. Workerul răspunde la `/push/*` și `/sw.js`, iar un 404 de articol expirat cade pe oglinda gh-pages;
   - `assets.directory: ./output`;
   - `not_found_handling: "404-page"` — fără linia asta, `output/404.html` nu ar fi servit niciodată;
   - `preview_urls: true` — preview per ramură.

   Variabilele de mediu ale randării se pun din workflow-uri, nu dintr-un ecran Cloudflare: `SITE_BASE` doar pentru preview-uri, `BUILD_COMMIT_SHA` / `BUILD_BRANCH` pentru amprenta servită la `/build.json` (citită de `tools/verify_release.py`), iar `PYTHON_VERSION` vine din `actions/setup-python`. GEMINI nu e necesar aici — render-only nu apelează AI.

Fluxul: Actions face fetch + AI și salvează starea → comite pe `main` → **declanșează explicit** `deploy-worker.yml` (`workflow_dispatch` e singurul eveniment care mai pornește workflow-uri din `GITHUB_TOKEN`) → jobul de deploy randează fără AI, publică pe **izz.ro** și compară `/build.json` cu commitul așteptat. Cronul `:53` al lui `deploy-worker` rămâne plasă de siguranță, nu calea normală. *(Migrat de pe Cloudflare Pages pe Workers în august 2026.)*

### Bugetul de fișiere (plan Workers Free)

Din 22 septembrie 2026 contul e pe **Workers Free**, unde o versiune de Worker poate avea cel mult
**20.000 de fișiere statice** (Paid: 100.000). Cererile către fișiere statice rămân gratuite și
nelimitate, deci constrângerea e strict numărul de fișiere.

Consecințe, toate versionate în cod:

- **Arta articolului se desenează în pagină** (`templates/_art.html` + `static/styles.css`), nu se
  mai servește ca `art.jpg`/`art.webp`. Compozițiile sunt tipografie și geometrie, deci ies identic
  (și mai clar) din CSS. Rămân fișiere doar fotografiile reale și imaginile din date.
- **og:image propriu** doar pentru cele mai noi `OG_COVER_MAX_ARTICLES` articole; restul folosesc
  coperta categoriei din `output/og/<categorie>.jpg`.
- **`ARTICLE_TTL_DAYS = 90`** (ridicat în trepte `11 → 21 → 45 → 90` pe 9 noiembrie 2026 în Felia 4, după împărțirea pe 22 de Workere; detalii: `specs/multi-worker-free-2026-11.md`).
- **Supapă de siguranță**: dacă ingestul sare peste ce a fost măsurat, randarea publică doar câte
  articole încap (`OUTPUT_FILE_BUDGET`) și taie de la cel mai vechi. Peste `OUTPUT_FILE_CEILING`
  randarea moare zgomotos — altfel Cloudflare ar refuza deploy-ul tăcut și site-ul ar îngheța.

- **Indexul de căutare se publică fără fragmente** (`generator/pagefind_index.py`). Pagefind
  scrie un fișier de fragment per pagină, iar la 9.451 de pagini asta ar însemna 23.941 de
  fișiere — cu 19,7% peste plafon. `curata_bundle()` le șterge după ce a citit din ele
  legătura id→articol, deci bundle-ul rămâne la **52 de fișiere (1,7 MB)**. Prețul: rezultatele
  arată titlul (cu termenii marcați), categoria și data, nu un fragment de text. Detaliile,
  măsurătorile și variantele respinse: `specs/cautare-pagefind.md`.

Măsoară cu `python tools/count_output.py` după `python -m generator.main --render-only`.
Detaliile și cifrele: `specs/cloudflare-free-2026-09.md`.

### Domeniul izz.ro

1. Cloudflare → „Add a site" → izz.ro → primești două nameservere.
2. La registrar (ICI/ROTLD) setezi acele nameservere pentru izz.ro.
3. Workers → serviciul izz-ro → Domains & Routes → adaugi izz.ro.

## Controale autonome de calitate

Calitatea editorială și disponibilitatea nu depind de intervenția manuală. Verificările deterministe rulează în GitHub Actions; o execuție eșuată devine vizibilă în pagina Actions și prin notificările GitHub.

| Verificare | Declanșare | Ce verifică |
|---|---|---|
| `tests.yml` | PR-uri și schimbări de cod pe `main` | lint (ruff), teste Python, contractul titlurilor, randare, integritate HTML |
| `QA check` (în `build.yml`) | după fiecare actualizare de conținut | surse incoerente, categorii goale, titluri oficiale goale sau peste 110 caractere |
| `editorial-quality.yml` | zilnic, 06:37 UTC + manual | audit independent al titlurilor, raport JSON reținut 30 de zile |
| `monitor.yml` | periodic, independent de deploy | lipsa răspunsului pe domeniul public sau căderea simultană a ambelor origini |
| `release-probe` (în `build.yml`) | după publicare | potrivirea commitului publicat cu manifestul `/build.json` servit pe izz.ro |

Repo-ul include și analiză statică de securitate (CodeQL, Semgrep), verificarea dependențelor (Dependabot) și sonde de fum/trafic (smoke, visual, probe, trafic).

### Contractul titlurilor oficiale

`tools/title_quality_audit.py` verifică regula de lectură mobilă, fără apeluri AI și fără servicii externe:

```bash
python tools/title_quality_audit.py
python tools/title_quality_audit.py --report title-quality-report.json
```

Un rezultat reușit garantează că titlul de afișare al fiecărui anunț oficial este nevid și are cel mult **110 caractere**. Titlul instituției rămâne neschimbat în `data/articles.json`; reducerea se aplică doar câmpului de afișare, calculat la randare. Dacă regula este încălcată, workflow-ul eșuează și raportul conține exemplele concrete care necesită corectare.

Programarea GitHub acoperă controalele zilnice de consistență; pentru detectare garantată la minut a indisponibilității externe ar fi necesar un serviciu de monitorizare dedicat, configurat separat la nivel de cont.

### Răspuns operațional

Nu este necesară nicio acțiune la rulările verzi. Dacă un workflow devine roșu: deschide execuția din GitHub Actions, descarcă artefactul `title-quality-report` când e disponibil și corectează articolul sau regula indicată. După un commit, testele și verificarea release-ului rulează din nou automat.

## Proiectul

- **Independent**, operat de o persoană fizică din România; nu aparține niciunui trust de presă, fără afilieri politice sau comerciale, fără publicitate.
- Agregă exclusiv **publicații cu flux RSS public**; agențiile de presă (conținut licențiat) sunt excluse.
- **Metodologia este publică:** [Cum devin ideile funcții](https://izz.ro/legal/method/) și [Surse & originalitate](https://izz.ro/surse/).
- Contact: **contact@izz.ro** sau pagina [Contact](https://izz.ro/contact/).
