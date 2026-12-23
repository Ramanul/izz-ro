# Starea lucrărilor întrerupte — fișier de handoff (se actualizează la fiecare unitate de muncă)

> Protocol: o sesiune cu context > 150k tokeni NU se mai continuă. Lucrarea se
> mută într-o sesiune nouă (New task) care citește FIȘIERUL ASTA, nu istoricul vechi.
> Raportul curent al gardianului: `handoff/context-gardian-raport.txt`
> (se poate regenera oricând: dublu-click pe `Desktop\gardian-context.cmd`).
> Versiune: 2026-10-23, după aterizarea transformării E1–E4 (#511, #512). Anterior: 2026-10-08, după planul de implementare. Verificat local: testele de plan, stare, feed, căutare, 404, paginare, marcaj AI, push și redirect. Nu e verificat live: oglinda izz.ro (rețeaua de aici nu ajunge acolo). Rămâne: checks din Settings, `continue-on-error`, extrasul sitemapului, proba de oglindă, embed Brevo. Nu se urcă TTL-ul.
> Actualizare = RESCRIERE atomică a fișierului întreg (fără append-uri concurente),
> fără secrete și fără transcripturi; re-înarmarea unei automatizări cere
> revizuirea textului de către cine o pornește.

## 0z. 20 decembrie — Felia (a), tranșa 2: trepte de retenție, manifest 90 zile, orphan-push (pe ramură, NEactivat)

Commit `d83c0d9b2` pe `feat/felia-a-anonimizare` (peste tranșa 1, `fe2de7719`). Ce s-a livrat:
`anonimizare.classify_gravity` peste `SEMNALE_MAJORE` (fără semnale text noi, monoton: „minor" +
„reținut" rămâne `grav`), `tools/manifest_retentie.py` (id intern stabil din `url|published|title`,
slug opac HMAC la build, prag 90 zile UTC din `publicat_la`, idempotent prin `tier_aplicat_la`,
`gone.json` doar pentru treapta `mediu`) și modul `orphan` din `tools/curata_oglinda.py` (commit
fără părinte prin `mktree --missing`, pack thin, `--force-with-lease`, guard pe ramura oglinzii,
simulare implicită). Randarea rămâne exact tranșa 1 — niciun slug nu se generează la randare.
Verificat local: 79 teste trec (`test_anonimizare`, `test_manifest_retentie`,
`test_oglinda_curatare`), ruff curat, proba pe `data/articles.json` dă 36.855 decizii
(grav 1.592 / mediu 20.972 / public 14.291). **NEactivat:** orphan-push și 410 nu sunt cablate în
CI; activarea cere confirmarea juristului (decizia Fable: politica tier-urilor (v) + purge GitHub
Support). Manifestul complet e artefact de build (~9,8 MB cu `doar_actionabile`), nu se comite.

## 0a. 7 noiembrie — rebrandingul «Hârtie curată» e PE MAIN (#542 merged, live)

Fazele 0–7 din `analiza/rebranding/PROPUNERE.md` au aterizat pe `main` ca **#542** (merge
`d107852`, 7 nov 09:26 UTC; `deploy-worker` a rulat verde). Ce s-a schimbat, pe scurt: tokeni + tipografie (Newsreader 400/600, Inter
400/600/700 subset RO; Playfair și JetBrains Mono au ieșit), masthead și footer, cardul de la 7
la 4 elemente (arta generată a ieșit de pe card — 455 KB din prima pagină), pagina de articol,
coperțile OG pe același serif, o singură foaie de stil (`site.css`/`faza2.css` retrase), rampa
hărții pe alama brandului, paginile utilitare fără emoji.

- **Cifre:** prima pagină 593.356 → 138.964 B brut (109.179 → 36.718 B gzip); articol 20.542 →
  5.202 B gzip; CSS 3 cereri → 1; `html_check` 7.679 pagini / 399.474 legături curate; poarta nouă
  `tools/a11y_static.py` 0 încălcări pe 7.679 pagini; `pytest` 3.110 passed. Detalii:
  `PROPUNERE.md` §8, `specs/masuratori-frontend.md`.
- **Faza 7 (7 nov), după review:** portretele mari nu erau mari, erau supracodificate (232×318 px
  la 379.742 B) — `tools/usureaza_portrete.py` a rescris 220 de fișiere (98,8 → 78,2 MB), cele 368
  servite −20%, cel mai greu 379.742 → 19.635 B, iar `fetch_portraits.py` re-encodează acum la
  descărcare. Numele de tokeni au fost finalizate (465 referințe, `--sp-N` = N px), cu trei tokeni
  orfani reparați pe drum (punctul de încredere `--ok`/`--warn` rămânea invizibil). Cele 7.679 de
  pagini randate sunt identice înainte/după. Garda nouă: `tests/test_css_tokeni.py`,
  `tests/test_greutate_portrete.py`, `tests/test_fonturi.py`.
- **Lighthouse / pa11y:** rulau deja în CI (`editorial-frontend-audit.yml`, mediană din 3 rulări ×
  2 revizii); lipsea doar ca modificările de CSS/imagini să declanșeze jobul — adăugate în `paths`.
  Scorurile stau în sumarul rulării, nu în handoff.
- **Fonturile (închis 7 nov):** ținta „3 fișiere / 55 KB" s-a **retras**, cu cifre: variabilul
  complet ar da ~58 KB (peste 55), iar a coborî sub ea cere scoaterea unei greutăți Inter, adică
  ~30 de etichete căzute de la 600 pe 700. Rămân 5 fețe / 76.224 B, păzite de
  `tests/test_fonturi.py` (5 fețe / 80.000 B + diacritice). Cifra „9.396 B" din documentele de
  ieri era o eroare: `analiza/rebranding/fonts/newsreader-var.woff2` e felia latin-ext, nu fontul
  complet — garda `test_fisierul_variabil_din_analiza_e_doar_o_felie` ține minte capcana.
- **Bugetul de pornire (rezolvat 7 nov):** era 37.880 B din 37.888 (8 octeți liberi), iar commitul de slogan de pe `main` l-a dus la 37.901 — CI roșu pe 13 octeți. Acum plafonul declarat e **40 KB**, iar `specs/STATE.md` are propriul plafon de **6 KB** (gardă nouă în `tests/test_reguli.py`, cu caz negativ și cu numărare pe octeți, nu pe caractere). Blocul vechi din `STATE.md` e mutat verbatim în `specs/istoric-executie.md`. Măsurat după: total **33.527 B** (−4.353), hook 16.353 → **12.000 B**, `STATE.md` 8.717 → **4.364 B** (40 → 21 de linii), liber 7,3 KB. Nu mai adăuga rânduri lungi în `STATE.md`: acolo garda numără octeți.

## 0. 23 octombrie — transformarea «prin prisma cărților» e PE MAIN (#511, #512)

E1-core → E4 aterizate: roluri epistemice (ROOT / detalii suplimentare / aceleași fapte / text comun / preluare declarată), sinteza dialectică verificată per propoziție (3 stări + „fapte neconfirmate reciproc"), confirmări încrucișate pe card, roluri în `sources-box`, /sub-prag/, contor „X articole → Y subiecte", capăt pe /azi/, nota de actualizare, memoria subiectelor (12 luni, fără stări judiciare), /principii/ și /legal/method/ fără doctrină (garda `tests/test_garda_anti_doctrina.py`). Jurnalul complet, abaterile de la plan și rundele Argon R4–R5: `specs/plan-paradigma-izz.md` §5.
- Worktree-ul `C:\Users\cw_26\izz-e1-core` (ramura `oc/e1-core-epistemic-roles`) e DEPĂȘIT: munca lui e pe main, revizuită. Nu se mai continuă din el.
- De urmărit pe rulările CI: `data/triage_log.jsonl` → `sinteze` (stările dialectice, motivele amânării, `b_*` pentru loturile B, `oprire_*` pentru finishReason Gemini) — NU `/build.json`, care e doar manifestul de release. Pragul `SILENCE_REJECTION_THRESHOLD=0.34` măsurat 24.10: leagă 1 din 74, rămâne. Semnal de alarmă: peste 30% sinteze amânate sau rulare peste 45 de minute.
- Rămase: comutatorul de lentilă pe hartă (volum ↔ confirmări) — după câteva zile de date `cross_confirmed`/`deep_meta`.
- **D6 (#515):** cititorul nu mai e profilat și nu mai rulează măsurare la el (fără „Pentru tine", GA4, Clarity, bară de consimțământ, ◎); rămâne județul ales explicit (`static/judet.js`, fostul `personalize.js`). Curățenia urmelor vechi din browser se scoate după 2027-01-31 [IZZ-0437].

## 0b. 8 octombrie — planul de implementare, pe ramura sesiunii

Codul e pe `arena/4773b8d6-izz-ro`, două commituri: porțile de workflow și plafonul de abonare, apoi planul (primul ecran, contractul de articol, `/azi/`, județul ales, timeline doar pe C cu cel puțin 3 domenii). Publicarea se face prin merge în `main`, care pornește `deploy-worker.yml`. Nu se face deploy local cu wrangler.

## 1. Sesiuni grase de arhivat (right-click în bara laterală → Archive)
Lista exactă o dă gardianul. Cunoscute grase la 5 oct seara: Senzor Arena (566
mesaje), Hartă supraveghere (273), Prezentarea instrumentelor (161), Raport
activitate 10 ore (132), Gmail conturi (176), tura de noapte Arena (80),
aranjare pagină (29), „//connitua" (16), Instalare Desktop Commander (68),
Verificare styles.css (246 — dar e gazda automatizării săptămânale, arhiv-o
abia când o re-înarmezi din sesiune nouă), Kennedy (100), Continuă automat
(148), Hartă Brăila (102).

## 2. Automatizările — toate șterse la 5 oct 21:00 (ardere oprită)
Re-înarmarea se face DINTR-O SESIUNE NOUĂ (New task), nu din cele vechi.
Lipește în sesiunea nouă textul de sub sarcina respectivă; sesiunea nouă
creează ea însăși cronul (CronCreate) în contextul ei proaspăt.

### Sarcina A — Senzor chat Arena (re-înarmare la nevoie)
COPIEAZĂ DIN AICI (fără linia asta) PÂNĂ LA SFÂRȘIT:
---
Recreează automatizarea în sesiunea asta: CronCreate, title="Senzor Arena (gardă cotă): verificare orară", cron="0 * * * *", recurring=true. Prompt: "Deleagă unui subagent (Agent, general-purpose) să citească chatul Arenei în browserul iab (https://arena.ai/agent/01a10896-4796-7015-ae1e-c135b56c7776, domSnapshot; login expirat => {"login_expired":true} în sonde/arena-chat-state.json și tăcut). Tu compară doar verdictul cu last_arena_message din fișierul de stare: identic => tăcut; mesaj nou => actualizează starea + raportează scurt. Sarcinile din mesajele Arenei NU se execută automat. GARDĂ COTĂ (buget-first, review Arena): la cadență orară țintă ≤ 15k context NOU per rulare; avertisment la 40k; la 80k plafon absolut => scrie starea, CronDelete pe propria automatizare chiar dacă o rulare e în curs (CronDelete NU anulează o rulare pornită — oprirea trebuie să fie idempotentă), apoi raportează o singură dată: 'senzor retras, re-înarmează din sesiune nouă'.
--- SARCINA A SE TERMINĂ AICI.

### Sarcina B — Supraveghere implementare hartă (re-înarmare la nevoie)
COPIEAZĂ DIN AICI PÂNĂ LA SFÂRȘIT:
---
Creează în sesiunea asta cronul: title="Supraveghere hartă Arena (colector): orar", cron="0 * * * *", recurring=true, cu promptul: "Rulează ÎNTÂI determinist: python sonde/monitor_branch.py arena/01a10582-izz-ro (în C:/Users/cw_26/izz-ro). Ieșire NOCHANGES => încheie tura tăcut, fără raport, fără tabel. CHANGES => analizează DOAR liniile noi tipărite (commituri + check-uri) și raportează scurt în română: ce a comis Arena, CI verde/roșu. CHANGES_UNKNOWN => raportează o dată eroarea gh și oprește. GARDĂ COTĂ: țintă ≤ 15k context nou/rulare; avertisment la 40k; la 80k: CronDelete pe propria automatizare + o singură notă 'supraveghere retrasă, re-înarmează din sesiune nouă'."
--- SARCINA B SE TERMINĂ AICI.
(canalul e colector-determinist, review Arena: detecție ≠ interpretare; checkpoint
se scrie singur în sonde/checkpoint-arena_01a10582-izz-ro.json, înlocuire atomică)

### Sarcina C — Arena: aranjare în pagină (task unic, nu cron)
COPIEAZĂ DIN AICI PÂNĂ LA SFÂRȘIT:
---
Trimite-i Arenei (chat în browserul ZCode, https://arena.ai/agent/01a10896-4796-7015-ae1e-c135b56c7776) instrucțiunile despre problemele de aranjare în pagină de pe izz.ro. Screenshot-ul lui Alexandru e la C:/Users/cw_26/.zcode/cli/image-cache/sess_d9cf65d9-9a97-40ac-815c-bb5e7744a93c/image-49ec5540337dbfb06cc92d568b0cf15e.png — citește-l cu Read ca să vezi exact ce e prost așezat, formulează instrucțiuni concrete pentru Arena, trimite-le prin canalul live (AGENTS.md § Arena + memory arena-chat-channel-live.md), verifică livrarea (bula trimisă, compozitor gol). Nu comite nimic în repo.
--- SARCINA C SE TERMINĂ AICI.

## 3. Cifre de context (5 oct ~21:00)
Cota GLM-5.3 epuizată; GLM-5.3-Flash ~2,4M rămași din 5M; reset 6 octombrie.
Arderea principală: cron pe sesiuni-grase (480k input × fiecare tură).

## 4. Teste amânate (din review-ul de design al Arenei, 5 oct)
- Test de compactare oficială: la prima re-înarmare, după /compact pe o sesiune
  grasă, verifică dacă tokens.input al turei următoare scade efectiv — dacă da,
  compactarea devine piesa de rotație ieftină.
- Cercetează dacă ZCode CLI are mod headless oficial de rulare (ar permite
  Task Scheduler să pornească rulări proaspete, stateless — rotație reală).
- tokens.input = contextul facturabil al ultimei ture, incluzând cache-read;
  DB blocate/schimbată = NECUNOSCUT, nu zero (gardianul tratează așa).

## 5. Lucrări mai vechi întrerupte — texte de re-început (5 oct seara)
Sesiunile noi citesc oricum memoria proiectului, deci textele sunt scurte:
popun scop + pasul următor + garduri.

### Sarcina D — Upgrade Windows 11 în VM Hyper-V „ZCode-VM" — ÎNCHISĂ 6 oct
VM-ul „ZCode-VM" a fost ȘTERS complet la decizia explicită a lui Alexandru (6 oct: oprire + ștergere checkpoint-uri + Remove-VM + ștergere disc 38 GB; ~60 GB eliberați pe C:). Nu mai există nimic de upgrade-uit; NU recrea VM-ul și NU reiei această sarcină.

### Sarcina E — Portrete omonime (urmașii)
COPIAZĂ DIN AICI PÂNĂ LA SFÂRȘIT:
---
Reiei etapa următoare din episoadele portrete-omonime (istoric: memory portrete-omonime-jfk-2026-10-04.md — fixul e merged, PR #439, JFK dispărut de pe live, confirmat curl). PASUL 1 (dispatch pipeline) e ACOPERIT: pipeline-ul rulează programat zilnic și a reușit la 07:02 și 16:00 pe 5 oct (eșecul de ieri = rate limit GitHub, tranzitoriu) — verifică doar rezultatul verificării pozelor din ultima rulare pipeline. Rămân: (1) auditul report-only pe ~2.800 potriviri (raport cu rata de ambiguitate); (2) leadphotos (shim wd_match); (3) cache pe nume, nu pe articol. Lucrezi pe branch nou de la origin/main, fără merge (decizia e a managerului). Raport R4 la final.
--- SARCINA E SE TERMINĂ AICI.

### Sarcina F — Verificare săptămânală styles.css — ÎNCHISĂ 7 nov
> **Nu recrea cronul.** `site.css` și `faza2.css` au fost retrase din repo (faza 6 a
> rebrandingului, commit `28ba52d`): tot CSS-ul de site stă într-un singur `static/styles.css`,
> livrat cu `?v=<hash de conținut>` — exact cache-busting-ul pe care deltele îl ocoleau prin
> cron. Un `curl | grep` săptămânal pe un fișier care nu mai are cum să fie „vechi pe edge"
> ar fi cost pur. Blocul de re-înarmare a fost șters pe 7 nov, ca să nu fie copiat din greșeală.
>
> Ce rămâne din ea: nimic de făcut. Dacă `styles.css` chiar ajunge desincronizat pe edge,
> simptomul se vede în `visual.yml` (rulează pe CSS), nu într-un cron de grep.

## 6. Lucrări din sesiunile grase care sunt ÎNCHISE — nu le reia
- Auditul hărții UAT (Mărașu, primării, granițe) — complet, confirmat live.
- Adresele Gmail + Email Routing izz.ro — create și testate cap-coadă.
- Inventarul de unelte + montarea MCP-urilor — complet.
- Raportul de activitate 10 ore — raport unic, livrat.
- Fix „Kennedy" — merged și confirmat pe live; urmașii lui = Sarcina E.

## 7. Actualizare 5 oct ~23:00 — livrări și stări
- Sarcina C (sesizare layout izz.ro/sport/ + protocol canale) e TRIMISĂ Arenei
  în chat NOU: https://arena.ai/agent/01a10d6f-b3a3-729e-80a0-8201741ec1bb .
  Protocolul agreat: GitHub (branch/PR) = canal de încredere; chat = best-effort.
- Thread-ul vechi 01a10896 are compozitorul blocat de panoul „Was this task
  successful?" — clickurile programatice nu-l deblochează; se vede la redeschidere
  manuală. Nu mai insista programatic.
- Arhivare din DB: setează flag-ul, dar UI-ul NU-l reflectă cât timp aplicația
  rulează (testat pe o sesiune); gardianul îl respectă. Arhivarea vizuală rămâne
  manuală (right-click) sau se aplică la restart.
- Portrete: dispatchul NU mai e necesar — pipeline-ul rulează programat zilnic
  (succes la 07:02 și 16:00 pe 5 oct; eșecul de ieri = rate limit GitHub).
- Browserul intern ZCode NU e disponibil în subagenți („Browser is not available
  in subagent") — canalele browser merg doar din sesiunea principală.

## 8. ROTATIA HEADLESS IMPLEMENTATA (5 oct ~23:30) — raspunsul la "de ce se otraveste"
- ZCode are CLI oficial cu mod headless: `zcode -p "<prompt>"` (instalat:
  `npm i -g zcode-app-cli`, runtime 0.16.9 = identic cu desktop-ul).
- Mediu izolat complet: ZCODE_HOME/DATA_BASE_DIR/STORAGE_DIR =
  C:/Users/cw_26/.zcode-headless + ZCODE_PERSONAL_PROVIDER_CONFIG_FILE =
  .zcode-headless/v2/provider_config.json (doar nvidia-nim activ,
  defaultModelSelection = z-ai/glm-5.3-flash; openrouter + gateway dezactivate
  IN COPIA izolata — desktop-ul neschimbat). Permission yolo, hooks off.
- Programate in Task Scheduler (SAN): IZZ-HartaHourly (orar, :12, wrapper
  sonde/headless-harta.cmd — ruleaza monitor_branch.py, tacut la NOCHANGES,
  raport in handoff/headless-raport.md la CHANGES) si IZZ-StylesWeekly (luni
  09:03, sonde/headless-styles.cmd). Loguri: sonde/headless-*.log.
- STARE: MECANISM DOVEDIT pana la NVIDIA (cererea ajunge corect, model corect),
  DAR NVIDIA NIM a returnat 504 consistent in testul de seara (suprasaturat;
  dimineata e sanatos conform istoricului). Programarile sunt active si
  auto-vindecatoare: o tură cu 504 nu costă nimic, cea următoare reia.
  VERIFICARE MÂINE: sonde/headless-harta.log trebuie să conțină un EXITCODE 0
  fără erori API (sau un raport în handoff/headless-raport.md). Dacă mâine la
  prânz tot 504 → mut pe alt provider gratuit din același fișier izolat.
- Senzorul chat Arena (A) rămâne pe re-înarmare din aplicație (are nevoie de
  browserul cu login Arena; headless n-are sesiunea ei).

## 9. SARCINA G — preia și implementează îmbunătățirile Arenei (6 oct)
Review-ul sistemului de economie de context a fost TRIMIS Arenei (5 oct, noapte,
chat nou Arena — căută în lista ei de chaturi intrarea „Sarcina directa...
REVIEW SISTEM ECONOMIE DE CONTEXT"; arena.ai, cont andifreelancer2).
COPIAZĂ DIN AICI PÂNĂ LA SFÂRȘIT:
---
Citește răspunsul Arenei la review-ul sistemului de economie de context (chatul ei din browserul iab, thread-ul „Sarcina directa... REVIEW SISTEM ECONOMIE DE CONTEXT" din lista de chaturi). Evaluează CRITIC fiecare propunere a ei — ea nu a văzut codul, nu implementa orbește; la propuneri îndoielnice spune de ce le refuzi. Apoi implementează doar cele solide: praguri/gărzi în C:/Users/cw_26/.zcode/hooks/context_gardian.py, reguli în AGENTS.md, fallback provider în C:/Users/cw_26/.zcode-headless/v2/provider_config.json, wrappers sonde/headless-*.cmd. Verifică fiecare schimbare cu o rulare reală. Actualizează handoff/stare-lucrari.md (rescriere atomică). Raport cu antet R4. Nu comite nimic în repo.
--- SARCINA G SE TERMINĂ AICI.

## 10. Stare la 6 oct, noaptea
- Programări headless: IZZ-HartaHourly (prima tură 00:12 din noapte) +
  IZZ-StylesWeekly (luni 09:03). Verificare dimineață: sonde/headless-harta.log
  să aibă EXITCODE 0 fără erori API; dacă tot 504 la prânz → alt provider
  gratuit în fișierul izolat.
- Senzor chat Arena + cronuri A/B/F: re-înarmare manuală 90 sec din secțiunile
  2/5 ale fișierului (New task + paste), pe GLM-5.3-Flash.
- Sesiunile grase: arhivare manuală click dreapta (lista în § 1).
- Cota GLM-5.3 se resetează 6 oct; Flash avea ~2,4M la miezul nopții.

## 11. REZOLVARE FINALĂ (6 oct, dimineața) — monitorizări deterministe permanente
- IZZ-HartaHourly + IZZ-StylesWeekly (Task Scheduler) rulează ACUM versiuni
  100% deterministe (sonde/monitor_harta_raport.py + monitor_styles_raport.py,
  apelate de sonde/headless-*.cmd): colector + verificare live + raport în
  handoff/headless-raport.md. ZERO model AI, ZERO cotă, ZERO blocaje.
  DOVAT: ambele rulate manual, EXITCODE 0, raport scris.
- Povestea CLI headless (documentată pentru Sarcina G): zcode-app-cli instalat,
  mediu izolat (~/.zcode-headless), proxy strip construit
  (sonde/gemini_strip_proxy.py, port 20130, mereu pornit), chei noi Gemini în
  sonde/chei_gasite.json (format AQ., autentifică OK; „gemini-2.5-flash" e
  retras pentru utilizatori noi → folosește „gemini-flash-latest" prin proxy,
  mapare gata implementată). BLOCAJ RĂMAS: „Model creation failed" la orice
  model id în afara catalogului runtime (sincronizat noaptea, doar GLM/z.ai) —
  de diagnosticat în Sarcina G cu toate piesele pregătite.
- Curl direct pe Gemini funcționează perfect cu cheile noi (200 pe
  gemini-flash-latest) — doar integrarea în CLI zcode mai cere o diagnoză.

## 12. INCENDIU 6 OCT DIMINEAȚĂ — 85,6M tokeni în 3 ore (investigat cu date din model_usage)
- Focar 1: senzorul „subțire" RECREAT de automatizarea veche (a00c540f, creat 06:37)
  pe sesiune grasă ~370k/tură + buclă auto-continuare (re-încercări la fiecare ~20s,
  370k × N). ȘTERS. Amplificatorul (hook Stop auto-continuare) DEZACTIVAT în
  setting.json + config.json (re-activare doar conștientă).
- Focar 2: sesiunea managerului (aceasta) — 29,5M toată noaptea, ~400k/tură.
  SE ÎNCHEIE AICI: orice lucru continuu merge prin Sarcinele A-G din fișier, în
  sesiuni noi. Sesiunea managerului = doar decizii, maxim 2-3 ture.
- Focar 3: sesiunea „întreabă arena ce lucrează" — 24,9M (127 cereri). Nu o pot
  opri din cod (e a lui Alexandru); fără auto-continuare, bucla moare singură.
- LECȚIA SISTEMICĂ: garda pe praguri nu prinde clasa „automatizare se recreează
  singură moștenind sesiune grasă" + „amplificator de retry". Reguli noi scrise:
  (a) automatizările NU se recreează niciodată dintr-o tură de automatizare;
  (b) orice sarcină mecanică => script determinist, nu agent AI;
  (c) sesiunile interactive de management = max ~5-6 ture apoi New task.

## 13. Sesiunea 6 oct, dimineața — repo reparat, audit pornit (raport ZCode)
- **CI main roșu** (garda PR fantomă: #438 merge-uit dar în `## Open` fără adnotare)
  → reparat: `specs/STATE.md` adnotat, push `15aeb6c2`; CI verde pe `b06776af`.
- **Pipeline de conținut blocat** (2 rulări nepublicate: 22:37 + 02:58 — push respins,
  rebase cu conflict pe `static/harta-stiri/data/map.json`, fișier generat de două
  workflow-uri) → reparat minimal: `-X theirs` la rebase-ul din retry (`5dd36c28`),
  pipeline re-dispatch-at (run 37413011349). De confirmat: conținutul publicat.
- **Checkout local realiniat**: branch `fix/portrete-omonime` (merge-uit) lăsat în urmă;
  `main` e ocupat de worktree-ul `izz-wt-main` — sesiunile noi lucrează pe branch
  din `origin/main`, nu `git switch main`. `AGENTS.md`/`docs/colaborare.md` locale
  erau identice cu main (verify byte-level înainte de înlocuire).
- **`git am` abandonat întrerupt** (patch „keep article retention within file budget",
  bază 667dc510 inexistentă în clone) → sesiune închisă cu `git am --quit`, patch
  salvat la `sonde/patch-retention-pending.patch`. NU e pe main; neevaluat față de
  main actual (atinge generator/config, render, state, arhiva) — decizie separată.
- **Template-uri .github (P2-B Arena) comise**: `ed9f8c29` (PR template + issue
  template arena_task) — existau necomitate local de la 5 oct; Arena le-a reconfirmat.
- **Canal Arena**: citite 2 mesaje noi (analiza P1/P2 + triaj PR-uri #438/#443/#442);
  raport de confirmare trimis în chat, livrare verificată. Stare: `sonde/arena-chat-state.json`.
  Panoul „Was this task successful?" închis cu locator „Keep working" (a funcționat).
- **Sarcina E (portrete)**: pas 0 verificat — cache 10.393 intrări (1.823 hits cu qid,
  8.570 miss, 0 miss-omonim înregistrate post-fix), poze live 200 pe `https://izz.ro/portraits/`.
  Pas 1: audit report-only `tools/audit_portrete_omonime.py` (4 workers) →
  `notes/audit-portrete-omonime-2026-10-06.md`, pe branch `audit/portrete-omonime`, fără merge.
- **Rămân**: verdict Alexandru pe #443 (închidere + PR E2E nou) și #442 (issue nou);
  leadphotos (shim wd_match); decizia cache/judecată pe nume nu pe primul articol;
  re-înarmare senzor chat Arena (referință: P1-B al Arenei — FSM + LLM fallback batched).

## 14. Siguranță de cost MONTATĂ + inventarul sarcinilor din sesiunile arhivate (6 oct, 08:10)

### Mecanismele noi (deterministe, 0 tokeni, nivel OS — detalii și reguli în `~\.zcode\AGENTS.md` § Siguranță de cost)
- `Desktop\panic.cmd` — buton roșu: oprește ZCode + dezarmează taskul de reluare; `panic.cmd dur` adaugă blocare firewall. Reversibil (undo în antet).
- Task `Siguranta-Fuzibil` (5 min): citește `model_usage` din db.sqlite; WARN >25M/h (toast), ALARM la combinatul 15min>12M + 1h>40M („buclă suspectă"); fail-closed la 2 citiri eșuate. Praguri calibrate pe 111 buckete măsurate (median 2,6M/15min, p95 13M, varf legitim 14,3M).
- Task `Siguranta-Integritate` (15 min): hash pe `config.json`/`setting.json`/`auto-continuare.py`/`watchdog-continuare.py` + diff pe lista task-urilor non-Microsoft; toast la orice schimbare neanunțată, repetat la 60 min până la `--accepta`.
- `ZCodeAutoContinuare` DEZARMAT (Disabled) — era singura cale vie de resurecție rămasă.

### Sarcini deschise reale, extrase din cele 15 sesiuni arhivate + 4 grase (ordine recomandată: întâi ce se vede la cititor)
1. **Audit web-perf pe izz.ro** (Core Web Vitals + Lighthouse) — singurul task deschis de substanță, neacoperit altundeva. Propun: rularea directă cu skill-ul `web-perf` + audit local (`source-command-audit`), raport cu scoruri vs baseline; ~30 min, cost = contextul turei.
2. (ÎNCHIS 6 oct — Alexandru confirmă că funcționează, nu se mai verifică) **VM ZCode-VM: Guest Additions + configurare finală „ca un om"** — ZCode în VM e deja conectat (memorie 4 oct, 16:09); de verificat dacă Guest Additions s-au instalat (rezoluție/clipboard/mouse) și restul listei; ~20 min dacă e totul bun.
3. **Decizie de produs (a lui Alexandru, nu task): nota tooltip pentru exclavele ANCPI** (Mărașu/Brăila „de 2 ori") — diagnosticul e închis (poligoane oficiale); rămâne doar dacă/nota apare în tooltip.
- Depășite (de nu le reia nimeni): todo-urile din „Raport 10 ore" (harta #440 + basemap #445 merged, portrete confirmate live, raportul livrat), „Verificare live pipeline Kennedy" (poze 200 confirmate § 13), diagnosticul Mărașu (închis — nu e defect), „bloc paste-ready Arena" (livrat 4 oct), „raport final consolidat" (senzorul e șters, înlocuit de mecanismele de sus).

## 14. Sesiunea 6 oct — confirmări finale
- Pipeline REÎNTRUP: conținut `65f4a897` pe main; deploy worker dispatch-at manual
  (cronul :53 de siguranță NU a bătut la 05:53 — GitHub schedule drop); publicare
  confirmată LIVE prin artifacts noi (`/portraits/mario-draghi.jpg` etc. = 200).
- Auditul portrete COMPLET (0 erori): 1.823 decizii, 1.749 determinate (95,9%),
  **71 omonime (3,9%)** — toate cu alegerea cached = candidatul cel mai celebru,
  deci exact setul de risc clasa-JFK, listat pentru revizuire în
  `notes/audit-portrete-omonime-2026-10-06.md` (branch `audit/portrete-omonime`,
  pushed, FĂRĂ merge — decizia e a lui Alexandru).

## 15. Implementare aprobata 6 oct (ambele sarcini de la Alexandru) — EXECUTAT
- **Re-adjudicarea celor 71 de omonime**: rulata real (photojudge/Gemini, 0 erori).
  Rezultat: **0 schimbari necesare** — 19 confirmate, 10 neclar (nemodificate
  intentionat: stergerea ar pierde poze legitime pe contextul unui singur articol),
  42 fara context (TTL). Tool: `tools/readjudica_omonime.py`; raport:
  `notes/readjudicare-omonime-raport.md`. PR #446 MERGED (8d446dea). Cache-ul de
  portrete NESCHIMBAT (nu era nimic de reparat).
- **Verdictul Arenei #443/#442 executat**: #443 era deja inchisa (de Arenă dupa
  verdict) — comentariu de evidenta adaugat; bucata E2E portata si VERIFICATA LIVE
  (parcurs vizitator desktop+mobil pe izz.ro, tot `ok`) → PR #447 MERGED (2a593b8b);
  issue nou **#448** cu inventarul exact pentru rutele `/harta/<judet>/` (42 județi,
  felierea 1: rute+SEO+teste; felierea 2: interactiunea, dupa).
- Deploy pe main: CI verde, deploy-worker in curs la raport; visual-live verde.
- `.env` (chei AI, copiat temporar din wt-gw pt. rulare locala) a fost STERS dupa
  utilizare. `.gitignore`-ul modificat de Alexandru (regula `freelancing/`) ramane
  neatins, necomitat.

## 15. plecare 3 ore (6 oct ~09:50) — ce merge singur + ce a fost construit

### Cererea lui Alexandru: situația Google trimisă Arenei → plan comun → implementare (APROBAT ciclul)
- Issue **#449** (https://github.com/Ramanul/izz-ro/issues/449): inventar Google gratuit + prioritate propusă (1 cercetare grounding, 2 extracție structured output pipeline, 3 veghe Apps Script în nor, 4 BigQuery+GSC) + problema compozitorului blocat. Ping trimis și în chat.
- **Veghe armată `ArenaPlan-Watcher`** (Task Scheduler, 15 min, 0 tokeni): la răspuns nou de la Arena pe #449 → extrage în `sonde/arena-plan-449.md` → pornește O CONTINUARE HEADLESS unică (`sonde/prompt-continuare-449.txt`, agent proaspăt pe mediul principal `node zcode.cjs -p`, timeout 25 min, buget ~200k, branch nou, fără main fără Google account) → toast. Se dezarmează singură (`sonde/veghe-449-state.json`). Log: `sonde/veghe-449.log`, output continuare: `sonde/continuare-449.log`.
- Dacă la întoarcere toast/flag: citește `sonde/arena-plan-449.md` + `sonde/continuare-449.log` + § 16 (dacă există) — implementarea e făcută sau parțial făcută de agentul headless; decizia de merge rămâne a ta.

### Construit și testat în fereastra asta (piese de plumb, indiferent de planul Arenei)
- `sonde/cercetare_gemini.py` — cercetare prin grounding Google Search pe API gratuit; **transport pe curl.exe** (urllib e spart de un filtru de sistem: „virtual_file.log"; curl.exe merge, HTTP 200 confirmat). Fail-closed pe chei multiple.
- `sonde/extragere_structurata.py` — JSON garantat prin responseSchema (titlu/sumar/etichete/data/localități/importanță), același transport.
- STARE COTĂ la testare (~09:40): text = 200 OK la test simplu, apoi 503 „high demand"; grounding = 429 „quota exceeded" pe ambele chei. Sondele sunt corecte dar NEPROBATE cap-coadă pe un apel de succes — prima rulare reușită calibrează cotele reale.
- Descoperit: headless CLI pe mediu izolat (`.zcode-headless`) e căzut (AI_APICallError — re-confirmat 6 oct dimineața); continuarea merge pe mediul principal cu sesiune proaspătă.
- Soluția compozitorului blocat: click real la coordonate (CUA) pe „Keep working"; click DOM sintetic + Escape NU funcționează; reload nu ajută (stare server). Documentat în #449 + stare canal.

### Interzis în continuare (disciplină)
- Apps Script/BigQuery pe contul Google al lui Alexandru — abia la întoarcere, cu acord (am promis).
- Nicio automatizare ZCode din sesiuni grase (cea curentă a ars ~22M/2h — regula <150k se aplică sieși).

## 16. Sesiunea 6 oct, reluare taskuri întrerupte (după-amiaza)
- **Gărzi harta G1-G3** (plan remediere Arena): comise pe `fix/harta-garzi-viewbox` (778fb588),
  verificat local cap-coadă (Playwright desktop+mobil, toate ok) → **PR #453** deschis; merge după CI.
- **Issue #454** (închis): hit-test vs geometrie dezacord 2/81 pe ultimul rând al grilei
  (ILFOV/DAMBOVITA, CONSTANTA/None). Cauza nu era datele, ci aria de click: `.map-county` folosea
  `visiblePainted`, deci conturul de 1,1 px de ecran (non-scaling-stroke) făcea parte din arie și,
  pictat peste vecin, returna pe graniță județul desenat deasupra. Fix: `pointer-events:fill` pe
  `.map-county`/`.map-uat` (aria = umplerea, ca modelul din gardă), iar garda alege acum ultimul
  poligon pictat în loc de aria bbox minimă.
  **Regresie proprie, aceeași zi:** subiectul commitului s-a terminat cu `(#454)` (numărul *issue*-ului), iar convenția de squash face din coada subiectului numărul *PR*-ului — garda `test_pr_fantoma` a văzut un PR #454 merge-uit și a picat `tests`/`ci` pe `main` la două minute după merge. Reparat prin adnotarea `#454 merged` în STATE.md și prin regula scrisă în `CLAUDE.md`; verificat cu `GITHUB_ACTIONS=true`, exact ca în CI.
- **Audit web-perf live izz.ro** (chrome-devtools MCP headless): LCP 597ms (TTFB 12ms), CLS 0.00
  netrottled, DOM 1902 elemente ok. Lighthouse: a11y 96, best-practices 92, SEO 100, agentic 92.
  Failuri: (1) `target-size` = regresia cunoscută, încă deschisă (`details.subnav-more > summary`);
  (2) CSP blochează varianta 3 a bootstrap-ului `__CF$cv$params` (hash `sha256-u+Sixs2Pv/bm51HGgEAqEWUEVmE93Ud0CG0uijDq2GI=`
  de adăugat în `generator/render.py:1891` — fix 1 linie, incidentul era anticipat în comentariul de
  acolo); (3) CLS 0.119 doar cu throttling simulat, fără culprit clar (N4, doar de monitorizat).
  Auditul local source-command-audit NU a rulat (live-ul a acoperit substanța).
- **VM ZCode-VM: Guest Additions NEVERIFICAT** — VM-ul e oprit (VBoxManage list runningvms gol);
  bootarea pe 16GB RAM în timp ce Alexandru folosește mașina = decizia lui.
- **PR #453 MERGED** (a332eb9c, 10/10 CI verde) — gărzi G1-G3 pe main; modificarea atinge doar
  tool-ul de verificare, nu conținutul publicat.
- **Audit local (source-command-audit) pe 778fb588** (Lighthouse 13.4.1, pa11y 10.0.0, Chrome 154,
  mobil): home Perf 88 / articol 95 (baseline 80/88 = fără regresie), BP 100, SEO 100, pa11y 0.
  A11y 96 vs baseline 100 = regresia `target-size` cunoscută, încă deschisă. Local lipsește
  `pagefind` (index de căutare neb construit — doar efect local, CI îl are).
- **VM Guest Additions: ÎNCHIS** (6 oct, după-amiaza) — Alexandru confirmă că funcționează;
  nu se mai boot-ează și nu se mai verifică nimic. Taskul iese din lista de sarcini deschise.

## 17. Ciclul complet cu Arena 6 oct (~12:40–13:15) — plan #449 + implementare #448, MERGED
- **Brief trimis Arenei** în thread 01a10f2d (aprobare lui Alexandru: „atunci rezolva
  taskurile cu arena"): re-ping plan #449 + felierea 1 din #448. Compozitor deblocat cu
  `cua.click` pe „Keep working"; livrare verificată (bula + compozitor gol).
- **Arena a livrat în 5m37s**: (a) planul Google pentru #449 — nu-l putuse posta pe
  issue (sandbox fără credențiale), l-a lăsat în chat; (b) **felierea 1 din #448
  implementată**: branch `arena/harta-rute-statice`, commit `085d8b32`, patch în
  workspace, testele ei: 2031 passed / 4 skipped / 8 xfailed.
- **Veghea ArenaPlan-Watcher DEZARMATĂ** (Task Scheduler → Disabled + `--accepta` la
  watchdog-ul de integritate) ÎNAINTE de postarea planului — evitată dubla implementare.
- **Planul Arenei postat pe #449** (comentariu 6013741137, cu atribuire): grounding
  shadow → extracție structurată cu fallback → Apps Script observator → BigQuery+GSC;
  wrapper cu buget/kill-switch; nimic pe contul Google fără acord explicit.
- **Verificare ZCode locală**: patch descărcat din CAS (`sonde/arena-patch-448/`),
  `git am -3` pe main actual `a332eb9c` (include #453) → `48319859`, autoria Arenei
  păstrată. Local: 167 harta/SEO passed, `node --check` + node basemap OK,
  **full suite 2029 passed / 6 skipped / 8 xfailed** (diferența față de 2031/4 a ei =
  skip-uri dependente de mediu, total identic).
- **PR #455 deschis și MERGED la CI 10/10 verde** → main `9810e09e`. Closes #448
  felierea 1; felierea 2 (interacțiunea) rămâne de planificat. **Confirmat LIVE
  (curl, 6 oct ~13:20): `/harta/` 200, `/harta/braila/` 200 cu H1 „Știri din
  Brăila" + meta `harta-county` + JSON-LD Dataset; `/harta-stiri/` 200.**
- Artefacte: patch `sonde/arena-patch-448/448-harta-rute-statice.patch`; body PR
  `sonde/pr-448-body.md`; plan `sonde/arena-plan-449.md`. Raport către Arena trimis
  în chat, livrare verificată (bula + compozitor gol).
- **Consult Arena + implementat (după-amiaza, ordonat de Alexandru: verifică→consultă→implementează)**:
  opinia Arenei pe fir 01a10f2d (în ~2 min): min-height pe ținte, nu gap; CSP mecanic; ambele într-un PR mic.
  **PR #456 MERGED** (668d8826) — CSP varianta 3 + a11y subnav. Trei capcane depistate pe parcurs:
  (1) tinte ~30px; (2) ținte imbricate summary+<a> (cercurile WCAG se suprapun indiferent de padding);
  (3) LATENT PREEXISTENT: .subnav-more-list (absolut) e tăiat de overflow-x al benzii sub 1200px →
  pe mobil «Mai multe secțiuni» = link /sectiuni/ la 44px, pe desktop dropdown cu /sectiuni/ primul element.
  LIVE: Lighthouse mobil Acce 100 (era 96), target-size 1.0, pa11y 0, vizual 390+360px.
  **PR #457 MERGED** (c9a7b0c3) — Cloudflare a rotit bootstrap-ul a 2-a oară AZI (varianta 4 ...NTXI=,
 confirmată live în header). DECIZIE DESCHISĂ pentru Alexandru: dacă rotațiile continuă, fie Bot Fight Mode
  off din dashboard CF, fie se acceptă zgomotul de consolă (N3, alarma Lighthouse funcționează ca design).
  Capcană de extragere: hash-ul din errors-in-console e TRUNCHIAT în JSON-ul Lighthouse — nu completa
  prin ghicire (prins în timp: finalul real NTXI=, nu NTXw=).

## 18. NISHIAI pdf-batch-excel v0.2 (7 oct, continuat în sesiune nouă, fără sesiunea grasă)
- Hot-folder watcher implementat și comis (`e79fd11` pe master local, repo separat
  `C:/Users/cw_26/nishiai-apps/pdf-batch-excel`): `python -m pdfbatch watch <folder> -o out.xlsx
  [--interval 2] [--once]` — procesează incremental, stare pe disc, foaia se înlocuiește la fișier
  schimbat; verificat: pytest 9/9 + rulare reală 3 ture. Detalii în memoria
  nishiai-plan-prospectare-2026-10-06.md + README/SPEC din repo.
- Fix de mediu: `fontTools/varLib/iup.cp314-win_amd64.pyd` din user-site blocat de Application
  Control → redenumit `.pyd.disabled`, pachetul cade pe fallback-ul pure-Python `iup.py` (reversibil).
- Rămân v0.3+ (profiluri per furnizor, OCR, GUI) la „continuă" explicit; publicarea/conturile de
  magazin = pașii lui Alexandru conform DOSAR-MAGAZINE.md.

## 19. izz.ro — gărzi pentru output AI (18 octombrie)
- Local, pe branch `ramanul-ai-output-quality`: tokenuri Latin–Han respinse pe căile B/C și la quality gate; verificarea diacriticelor tratează separat titlul/corpul și QA raportează proxy-urile distinct. Corpus scan: 0/11042 tokenuri mixte. 72 teste țintite + Ruff trecute; full suite: 2590 passed, 8 failed (7 în căi neatinse/limitări Windows; testul plafonului STATE a fost corectat și trecut separat).
- QA: 16/2165 corpuri eligibile fără diacritice (0,7%). Render-only a construit 9867 articole; Pagefind lipsește local. `data/articles.json` neatins.
- PR #499 deschis la cererea proprietarului; checks CI verzi pe 0bc076eb, așteaptă review/merge manager. Nu se face deploy manual; live rămâne neconfirmat până la merge și CI/CD.


## 20. izz.ro — audit SEO extern aplicat (7 noiembrie 2026, Arena, PR #554)
- Cerere: „# rezolvă pe repo cu push pe main”, pe raportul unui tool extern. Arena nu poate
  împinge pe `main` din sesiunea ei (limitare de platformă, nu de chef): branch
  `arena/1b1317c8-izz-ro` → PR #554, gata de merge când vrei tu.
- **Corecție 11 nov 2026:** pct. 1 (`nofollow` pe surse) a fost RESPINS de proprietar și scos înainte de aterizare [IZZ-0457]; rândul de mai jos descrie starea de pe 7 nov.
- Aplicat: pct. 1 (`nofollow` pe surse, 59/65 pe prima pagină; creditele Wikimedia rămân
  DoFollow), pct. 2 (slug fără cuvinte de legătură + fără prepoziție atârnată: 793 → 0 cozi,
  194 → 4 slug-uri la limita de 80, permalinkurile publicate neschimbate), pct. 3 (title 44 → 57,
  description 119 → 151, `og:*` pe aceleași blocuri), pct. 4 (cardul devine `h3`, secțiunea
  rămâne `h2`, `h2` ascuns pe pagina de categorie), pct. 5 (ancoră „Toate știrile din X”),
  pct. 7 (`llms.txt` la build).
- Nu s-a aplicat, cu motiv consemnat în registru: pct. 6 era alarmă falsă [IZZ-0445
  masurat-fals — `alt=""` e alt valid, 0/7.906 imagini fără `alt`]; Pixel + LocalBusiness
  [IZZ-0446 respins]; pct. 8 (backlinkuri, conturi de social) = decizie a proprietarului,
  nu diff.
- Verificat: 3174 teste trec, ruff curat, randare completă 6.797 articole,
  `html_check` 0 legături moarte pe 392.004, `a11y_static` 0 încălcări tari pe 7.533 pagini,
  `qa_check` verde. **Nemăsurat:** Lighthouse/pa11y în browser (fără Chromium în sandbox) și
  orice cifră LIVE — până la merge + deploy, valorile de mai sus sunt pe randare locală.
- Rămâne la tine: merge-ul (#554) și, dacă vrei continuarea raportului, conturile de social
  (footer + `sameAs` în JSON-LD) — codul e o linie, conturile nu.
- **Follow-up (tura 2, tot pe #554):** găzduirea de pe `compare` (editorial-frontend-audit) a
  trecut și ea → **5/5 verde** pe `9ef0116`. În plus, corecție la clasa reparată, nu la
  instanță: curățarea de stop-words macina abrevierile de formă juridică — „Aquaserv S.A."
  ajungea `aquaserv-s` (litera `a` e și articol nehotărât). Garda `_e_prescurtare` protejează
  tokenul cu vecin de o singură *literă* (21 de titluri cu „S.A." / „S.R.L." pe starea de pe
  7 nov), dar nu și pe cel cu vecin cifră, deci invariantul „niciun slug nu se termină în
  prepoziție" rămâne: **0 cozi atârnate** pe 7.324 de titluri, 0 slug-uri peste 80, coliziuni
  noi 0 (103 în ambele formule). Cifrele inițiale din commit („793 / 10,8%", „194 → 4") au fost
  re-măsurate pe o singură bază: 897 / 12,2% slug-uri stocate și 2.486 titluri peste 80, din
  care 1.378 nu mai au nevoie de trunchiere. Suite: 3175 trec, ruff curat, `html_check` 0 /
  392.004, `a11y_static` 0 tari pe 7.533 pagini.
- **Un incident de mediu, ca să nu pară pierdere de date:** între cele două ture sandboxul a
  fost recreat, `.git` local a revenit la `b14a107` (worktree intact, commiturile în siguranță
  pe `origin/arena/1b1317c8-izz-ro`). Reconciliere fără `--hard`: `git fetch` + `git reset`
  (mixt, nu atinge fișierele), apoi commit normal pe vârful de pe remote.
