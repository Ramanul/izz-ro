# Retenția arhivei și regula citatelor — decizii transcrise

**Sursa deciziilor:** sesiunea jurist („Watcher securitate economică și juridică"),
răspuns pe AgentBus (seq 7291) la întrebările din 15.12.2026. Nu este consultanță
juridică; validarea cu avocatul rămâne pas separat, la proprietar.

## Retenția arhivei publice

Arhiva publică trăiește pe oglinda gh-pages (`keep_files`, tăiere automată FIFO
la 950 MB — azi la ~900 MB). Peste TTL (90 de zile), workerul adaugă banner
„Arhivă" + `X-Robots-Tag: noindex`. Retragerile Felia 2 sunt scoase și de pe
oglindă prin `tools/curata_oglinda.py retrase`.

### Ținta, pe categorii

- **(a) Persoane private / victime / minori în știri penale:** anonimizare la
  ingestie (nume → inițiale/descrieri, fără foto identificabilă, slug curat fără
  nume). Text integral public maximum 90 de zile de la publicare; după aceea, pe
  oglinda publică doar stub anonimizat (titlu + rezumat fără identificatori),
  integralul doar în arhivă internă nepublică. Scoaterea din oglindă pentru (a)
  se face prin commit orfan force-push depth=1 pe gh-pages — altfel textul
  „șters" rămâne în istoricul Git public. `noindex` + banner **nu** este suficient
  singur la (a): oprește motoarele de căutare, nu accesul direct.

  **Excepție punctuală (în vigoare din 15.12.2026, la recomandarea juristului):**
  pentru retrageri grave — minori sau victime identificabile — scoaterea din
  oglindă prin commit orfan force-push (depth=1) pe gh-pages se face punctual,
  fără să aștepte designul feliei (a) complete; istoricul gh-pages e singura urmă
  care mai expune pagina retrasă. Procedura: pe clonul oglinzii se scot căile
  retrase, se creează un commit orfan cu arborele rezultat și se face force-push;
  verificarea = URL-urile retrase nu mai răspund pe domeniul oglinzii și istoricul
  nu le mai conține. Până azi nu există retrageri înregistrate, deci n-a fost
  nevoie de nicio operațiune retroactivă.
- **(b) Persoane publice:** rămâne public substanțial (interes public); banner +
  `noindex` la 90 de zile, acceptabil ca măsură intermediară; ștergere doar la
  cerere, cu test de echilibru documentat (GDPR art. 17/21 + excepția jurnalistică,
  Legea 190/2018 art. 7 — echilibrul se face caz cu caz, nu e carte albă).
- **(c) Restul articolelor:** TTL 90 de zile cu banner + `noindex`, plus purjarea
  FIFO existentă la pragul de 900/950 MB. Dacă sursa primară șterge sau corectează
  știrea, oglinda o elimină la sincronizare (mecanismul retragerilor).

### SLA pentru cereri (pagina publică `/legal/corrections/`)

- confirmare de primire: ≤ 72 h (țintă operațională);
- minori/victime: 24–48 h, acțiune prioritară (țintă operațională);
- soluționare: ≤ 30 de zile (termen maxim; prelungire motivată, notificată);
- jurnal al deciziilor, inclusiv respingeri motivate (dovada diligenței).

### Starea curentă vs țintă (a)

**Nu e implementat încă** pentru (a): anonimizarea la ingestie, stubul anonimizat
pe oglindă după 90 de zile și scoaterea prin commit orfan. Motivul amânării pe
felie separată: clasificarea deterministă public/privat și rescrierea istoricului
oglinzii cer design propriu (impact pe servirea Pages și pe consumatorii oglinzii).
Până atunci, măsurile reale sunt banner + `noindex` >90 zile, purjarea FIFO și
scoaterea retragerilor — cu limita declarată că istoricul Git al oglinzii păstrează
pagina retrasă (comentar în `build.yml`, jobul `mirror`).

## Citate în specuri (repo public)

Regula practică:

- **Parafrază liberă** este calea implicită (ideile nu sunt protejate de drepturi
  de autor).
- **Citat verbatim scurt**, cu sursa și autorul numiți, este permis justificat de
  scop (Legea 8/1996 art. 33). Orientativ: maximum ~25 de cuvinte per fragment și
  total citat minim în spec; niciun fragment care să înlocuiască lectura operei.
- **Interzis:** paragrafe întregi copy-paste; citate înlănțuite care însumează opera.
- Verificarea NU caută în cărțile-sursă (nicio operă protejată depozitată în CI).
  În CI, `tests/test_citate_specuri.py` măsoară span-urile citate efectiv în
  `specs/*.md` (ghilimele românești/englezești tipografice și paragrafe blockquote
  cu conținut citat, după scoaterea blocurilor de cod): peste ~150 de caractere →
  pică testul și cere revizie umană. Garda de pe site (zero mențiuni către cititori)
  rămâne neatinsă.

Opțiune separată, de decizie la proprietar (nu o impune regula): abstractizarea
specurilor (principii numite, nu titluri de cărți) sau mutarea specurilor în repo
privat — asocierea publică a unui portal de știri factuale cu literatura ezoterică
este un risc reputațional, distinct de cel juridic.

**Decizie consemnată (Alexandru, 15.12.2026): varianta A rămâne permanentă** —
specurile rămân publice, cu numele cărților-sursă; nu ne ascundem și nu facem
prozelitism pe site (garda zero mențiuni către cititori rămâne). Judecățile altora
sunt normale și sunt acceptate ca atare.
