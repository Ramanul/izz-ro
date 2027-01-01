import os
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)

SITE = {"name": "IZZ.ro", "tagline": "Știri românești, cu surse la vedere",
                "descriptor": "Portal de știri",
                "url": "https://izz.ro", "lang": "ro", "contact": "contact@izz.ro"}

# Surse = DOAR publicații cu RSS oficial. Agențiile de presă sunt EXCLUSE (conținut licențiat).
SOURCES = {
            # Surse niche primele -> bugetul AI le proceseaza prioritar (altfel general le infometeaza)
    # lifestyle / fashion / discounturi — rubrici noi (2026-07-16, cerute de owner).
    # Feed-urile sunt candidati validati cu tools/feed_check.py in CI (sandbox-ul n-are internet);
    # cele care nu raspund / nu-s RSS se taie inainte de merge.
            "unica":      {"name": "Unica",            "url": "https://www.unica.ro/feed",             "category": "lifestyle"},
            "csid":       {"name": "CSÎD",             "url": "https://www.csid.ro/feed",              "category": "sanatate"},
            # sanatate — surse dedicate (scindate din lifestyle 2026-07-17)
            "sfatulparintilor": {"name": "Sfatul Părinților", "url": "https://www.sfatulparintilor.ro/feed", "category": "sanatate"},
            "urban":      {"name": "Urban.ro",         "url": "https://urban.ro/feed",                 "category": "lifestyle"},
            "elle":       {"name": "Elle România",     "url": "https://www.elle.ro/feed",              "category": "lifestyle"},
            "avantaje":   {"name": "Avantaje",         "url": "https://www.avantaje.ro/feed",          "category": "lifestyle"},
    # cultura — literatură, film, arte (2026-07-17)
            "liternet":   {"name": "Liternet",        "url": "https://feed.liternet.ro/agenda.xml",       "category": "cultura"},
            "scena9":     {"name": "Scena 9",         "url": "https://www.scena9.ro/feed",              "category": "cultura"},
            "bookhub":    {"name": "Bookhub",         "url": "https://bookhub.ro/feed",                 "category": "cultura"},
            "nwradu":       {"name": "NwRadu",         "url": "https://www.nwradu.ro/feed/",           "category": "discounturi"},
    # local — primărie (UAT); judetean — consilii județene + ziare județene.
    # Cerința owner 2026-07-17: informații de la primării și județe. 16 candidați verificați
    # cu feedcheck.yml in CI (run 29588587064, 2026-07-17): doar cei 3 de mai jos au feed VIU.
    # Cazuti la verificare (nu re-adauga fara re-test): primariatm/apulum/sibiu/primariacraiova/
    # baiamare/primariagalati/cjmaramures = 404, cjalba = 403, icc.ro = timeout, cjsuceava =
    # unreachable, oradea/rss = 0 intrari; primariaclujnapoca (2024) si primaria-constanta (2022)
    # raspund dar sunt inghetate. Majoritatea primariilor NU au RSS -> acoperirea "toate
    # primariile din tara" cere faza "Monitor Local" (html_list pe paginile de anunturi).
            "pr_buzau":     {"name": "Primăria Buzău",      "url": "https://primariabuzau.ro/feed/",         "category": "local"},
            "cj_cluj":      {"name": "CJ Cluj",             "url": "https://www.cjcluj.ro/feed/",            "category": "judetean"},
            "cj_timis":     {"name": "CJ Timiș",            "url": "https://www.cjtimis.ro/feed",            "category": "judetean"},
            # CJ cazuti la feedcheck 2026-07-20 (nu re-adauga fara re-test): arad/bihor/ilfov/sibiu=GOL, buzau=502, iasi=timeout, calarasi=inghetat 2022
            "cj_botosani":  {"name": "CJ Botoșani",         "url": "https://www.cjbotosani.ro/feed/",         "category": "judetean"},
            "cj_galati":    {"name": "CJ Galați",           "url": "https://cjgalati.ro/feed/",               "category": "judetean"},
            "cj_giurgiu":   {"name": "CJ Giurgiu",          "url": "https://cjgiurgiu.ro/feed/",              "category": "judetean"},
            "cj_ialomita":  {"name": "CJ Ialomița",         "url": "https://cjialomita.ro/feed/",             "category": "judetean"},
            "cj_vaslui":    {"name": "CJ Vaslui",           "url": "https://cjvs.eu/feed/",                   "category": "judetean"},
            "cj_vrancea":   {"name": "CJ Vrancea",          "url": "https://cjvrancea.ro/feed/",              "category": "judetean"},
    # judetean — ZIARE JUDETENE cu RSS (flux excelent, spre deosebire de paginile de primărie
    # care sunt blocate/JS). Acoperă "informații de la județe" cerute de owner. Categoria e
    # PINNED (axă geografică): un articol de la ziarul județean rămâne 'judetean', nu e mutat pe
    # temă. Cei 7 de mai jos = feed VIU la feedcheck (run 29605677325, 2026-07-17). Cazuti la
    # verificare (nu re-adauga fara re-test): stiridecluj.ro/feed=404, ziuaconstanta rss.html=
    # 0 intrari, gds.ro=403, ebihoreanul=500. Acoperire: Cluj/Iasi/Timis/Brasov.
    # `judet` NU e decor: primariile isi codeaza judetul in cheie (`pl_cluj_...`), ziarele nu —
    # `zcj` nu spune nimanui ca e Cluj. Campul asta deschide potrivirea pe SATE pentru sursa
    # respectiva (`geo.clasifica(text, judet)`): fara el, „Dezmir" sau „Urseni" nu inseamna
    # nimic pentru poarta si stirea ramane pe judetean. Se pune DOAR pe surse cu un singur judet;
    # publicatiile regionale de mai jos acopera mai multe si de aceea nu-l au.
            "zcj":          {"name": "Ziua de Cluj",        "url": "https://zcj.ro/feed",                    "category": "judetean", "judet": "CLUJ"},
            "bzi":          {"name": "BZI Iași",            "url": "https://www.bzi.ro/feed",                "category": "judetean", "judet": "IASI"},
            "ziaruldeiasi": {"name": "Ziarul de Iași",      "url": "https://www.ziaruldeiasi.ro/rss",        "category": "judetean", "judet": "IASI"},
            "pressalert":   {"name": "PressAlert Timișoara","url": "https://www.pressalert.ro/feed/",         "category": "judetean", "judet": "TIMIS"},
            "tion":         {"name": "Timiș Online",        "url": "https://www.tion.ro/feed/",              "category": "judetean", "judet": "TIMIS"},
            "bizbrasov":    {"name": "BizBrașov",           "url": "https://www.bizbrasov.ro/feed",          "category": "judetean", "judet": "BRASOV"},
            "newsbv":       {"name": "News Brașov",         "url": "https://newsbv.ro/feed/",                "category": "judetean", "judet": "BRASOV"},
    # judetean — Maramures (nivel judet; regiunea istorica ≈ judetul, deci ziarele MM sunt județene)
            "actualmm":     {"name": "actualMM",            "url": "https://actualmm.ro/feed/",              "category": "judetean", "judet": "MARAMURES"},
            "emaramures":   {"name": "eMaramureș",          "url": "https://www.emaramures.ro/feed/",        "category": "judetean", "judet": "MARAMURES"},
    # judetean — VALUL 1 al extinderii pe presa judeteana (2026-08-04). Fiecare URL de aici a fost
    # cerut REAL de pe IP-ul de acasa pe 2026-08-03 si a intors un feed cu intrari proaspete —
    # niciunul nu e ghicit dupa tiparul `<domeniu>/feed/`, care e exact felul in care valul
    # anterior de 79 de candidati a produs ~30% caderi. NU verifica astea cu `feedcheck.yml`:
    # ruleaza pe runnere GitHub, unde furnizorul serveste pagina de challenge (vezi READ FIRST
    # din specs/istoric-executie.md), deci un verdict „mort" de acolo nu inseamna nimic.
    # Se intra in VALURI de ~15, nu toate odata: bugetul AI e ~10 apeluri de iteme noi pe rulare.
    # Forma `www` unde apare mai jos NU e cosmetica — fara ea raspunsul e un 30x in plus.
            "cvlpress":     {"name": "Cuvântul Libertății",  "url": "https://cvlpress.ro/feed/",              "category": "judetean", "judet": "DOLJ"},
            "alba24":       {"name": "Alba24",               "url": "https://alba24.ro/feed",                 "category": "judetean", "judet": "ALBA"},
            "zidezi":       {"name": "Zi de Zi",             "url": "https://www.zi-de-zi.ro/feed/",          "category": "judetean", "judet": "MURES"},
            "monitorulbt":  {"name": "Monitorul de Botoșani","url": "https://www.monitorulbt.ro/feed/",       "category": "judetean", "judet": "BOTOSANI"},
            "turnulsfatului": {"name": "Turnul Sfatului",    "url": "https://www.turnulsfatului.ro/feed/",    "category": "judetean", "judet": "SIBIU"},
            "bihon":        {"name": "Bihon",                "url": "https://www.bihon.ro/feed/",             "category": "judetean", "judet": "BIHOR"},
            "mytex":        {"name": "MyTex",                "url": "https://mytex.ro/feed/",                 "category": "judetean", "judet": "BRASOV"},
    # `b365` e SINGURA sursa din val FARA `judet`, si nu din scapare. BUCURESTI e in geo.REGIUNI,
    # dar are ZERO randuri in data/sate_judet.csv, deci campul n-ar deschide nicio potrivire pe
    # sate — iar `test_toate_ziarele_judetene_declara_un_judet_cunoscut` interzice exact asta, pe
    # buna dreptate: un `judet` care nu deschide nimic e o declaratie pe care datele n-o sustin,
    # si tace in loc sa dea eroare. Nu-l „completa" ca sa arate ca celelalte; testul pica.
            "b365":         {"name": "B365",                 "url": "https://b365.ro/feed/",                  "category": "judetean", "judet": "BUCURESTI"},
    # Saptamanale cerute explicit de owner. `gazetadecluj` e SINGURUL feed din val cu bozo=1
    # (SAXParseException); feedparser recupereaza 9 intrari si fetch.py tolereaza asta, dar e la
    # o modificare de XML distanta de zero. Daca apare vreodata ca „200 dar 0 articole ...
    # SAXParseException" in `dead`, asta e — nu re-diagnostica reteaua.
    # `saptamanagiurgiuveana` NU e la radacina: WordPress-ul lor sta sub /wp/, si de aia calea
    # ghicita `<domeniu>/feed/` daduse 404 si sursa fusese declarata moarta pe nedrept.
            "gazetadecluj": {"name": "Gazeta de Cluj",       "url": "https://gazetadecluj.ro/feed/",          "category": "judetean", "judet": "CLUJ"},
            "sptgiurgiu":   {"name": "Săptămâna Giurgiuveană","url": "https://saptamanagiurgiuveana.ro/wp/feed/", "category": "judetean", "judet": "GIURGIU"},
    # `monitorulsv` NU ARE RSS DELOC — /feed/, /rss, /rss/, /feed/rss/ si /?feed=rss2 intorc toate
    # 200 si aterizeaza tacut pe homepage, /rss.xml e 404, iar HTML-ul homepage-ului nu contine
    # niciun „rss"/„feed" si niciun <link rel=alternate>. Intra doar prin sitemap-ul de stiri, deci
    # `"type": "sitemap_news"` e OBLIGATORIU: fara cheia aia fetch.py il trateaza ca RSS si
    # feedparser da 0. robots.txt e „User-Agent: *" fara Disallow si declara chiar acest sitemap —
    # aceeasi baza pe care sta deja `piataauto`.
            "monitorulsv":  {"name": "Monitorul de Suceava", "url": "https://www.monitorulsv.ro/sitemap-news.xml", "category": "judetean", "judet": "SUCEAVA", "type": "sitemap_news"},
    # NEadaugate DELIBERAT din acelasi lot verificat, ca sa nu fie re-cautate:
    # · `monitorulexpres.ro` (BV) — feed viu, dar ar fi a PATRA sursa de Brasov si scrie curent
    #   despre Covasna; a-i pune `judet: BRASOV` e exact nepotrivirea pe care campul o previne.
    #   Daca se adauga, se adauga FARA `judet`.
    # · `gazetademaramures.ro` — feedul e real si bogat (50 de intrari, la `/rss`, NU `/feed/`),
    #   dar pe masina asta orice cerere catre el moare cu CERTIFICATE_VERIFY_FAILED: lantul e
    #   complet, insa radacina „ISRG Root YR" lipseste SI din magazinul sistemului SI din certifi
    #   2026.05.20 (testate separat, pica identic). http:// face 301 la https, deci nu exista
    #   ocolire. Adaugat asa, ar fi permanent `dead`. De testat pe un runner inainte, nu aici.
    # · `dobrogeanoua.ro` — mort definitiv, nu e o problema de cale: e o pagina statica index.php
    #   cu 13 linkuri si ani 2010-2016, fara robots/sitemap. CONSTANTA e oricum acoperita.
                "aradon": {"name": "ARADON", "url": "https://www.aradon.ro/feed/", "category": "judetean", "judet": "ARAD"},
            "argesulonline": {"name": "Argeș Online", "url": "https://argesulonline.ro/feed/", "category": "judetean", "judet": "ARGES"},
            "desteptarea": {"name": "Desteptarea.ro", "url": "https://www.desteptarea.ro/feed/", "category": "judetean", "judet": "BACAU"},
            "bistriteanul": {"name": "Bistrițeanul.ro", "url": "https://bistriteanul.ro/feed/", "category": "judetean", "judet": "BISTRITA-NASAUD"},
            "rasunetul": {"name": "Răsunetul", "url": "https://rasunetul.ro/rss.xml", "category": "judetean", "judet": "BISTRITA-NASAUD"},
            "timponline": {"name": "TimpOnline.ro", "url": "https://timponline.ro/feed/", "category": "judetean", "judet": "BISTRITA-NASAUD"},
            "stiridebuzau": {"name": "Știri de Buzău", "url": "https://stiridebuzau.ro/feed/", "category": "judetean", "judet": "BUZAU"},
            "caon": {"name": "Caon.ro", "url": "https://caon.ro/feed/", "category": "judetean", "judet": "CARAS-SEVERIN"},
            "resita": {"name": "Reșița.ro", "url": "https://resita.ro/feed/", "category": "judetean", "judet": "CARAS-SEVERIN"},
            "focuspress": {"name": "FocusPress", "url": "https://focuspress.ro/feed/", "category": "judetean", "judet": "CONSTANTA"},
            "haromszek": {"name": "Háromszék", "url": "https://feeds.feedburner.com/3szekHirek", "category": "judetean", "judet": "COVASNA", "lang": "hu"},
            "damboviteanul": {"name": "Dâmbovițeanul", "url": "https://damboviteanul.ro/feed/", "category": "judetean", "judet": "DAMBOVITA"},
            "monitoruldegalati": {"name": "Monitorul de Galați", "url": "https://www.monitoruldegalati.ro/feed", "category": "judetean", "judet": "GALATI"},
            "gorjeanul": {"name": "Gorjeanul", "url": "https://www.gorjeanul.ro/feed/", "category": "judetean", "judet": "GORJ"},
            "pandurul": {"name": "Pandurul", "url": "https://www.pandurul.ro/rss.php", "category": "judetean", "judet": "GORJ"},
            "szekelyhon": {"name": "Székelyhon", "url": "https://szekelyhon.ro/rss/szekelyhon_hirek.xml", "category": "judetean", "judet": "HARGHITA", "lang": "hu"},
            "servuspress": {"name": "Servuspress", "url": "https://servuspress.ro/feed", "category": "judetean", "judet": "HUNEDOARA"},
            "monitorulneamt": {"name": "Monitorul de Neamț", "url": "https://monitorulneamt.ro/feed/", "category": "judetean", "judet": "NEAMT"},
            "olt": {"name": "Olt.ro", "url": "https://olt.ro/feed/", "category": "judetean", "judet": "OLT"},
            "observatorulph": {"name": "Observatorul Prahovean", "url": "https://www.observatorulph.ro/feed", "category": "judetean", "judet": "PRAHOVA"},
            "presasm": {"name": "PresaSM", "url": "https://www.presasm.ro/feed", "category": "judetean", "judet": "SATU MARE"},
            "magazinsalajean": {"name": "Magazin Sălăjean", "url": "https://www.magazinsalajean.ro/feed", "category": "judetean", "judet": "SALAJ"},
            "deltanews": {"name": "DeltaNews.ro", "url": "https://www.deltanews.ro/feed/", "category": "judetean", "judet": "TULCEA"},
            "estnews": {"name": "Est News", "url": "https://estnews.ro/feed/", "category": "judetean", "judet": "VASLUI"},
            "vremeanoua": {"name": "Vremea Nouă", "url": "https://vremeanoua.ro/feed/", "category": "judetean", "judet": "VASLUI"},
            "monitoruldevrancea": {"name": "Monitorul de Vrancea", "url": "https://www.monitoruldevrancea.ro/feed/", "category": "judetean", "judet": "VRANCEA"},
            "curierul": {"name": "Curierul de Vâlcea", "url": "https://www.curierul.ro/feed/", "category": "judetean", "judet": "VALCEA"},
# regional — publicatii MULTI-JUDET pe regiuni istorice (cercetare agenti + feedcheck
    # run 29776432687, 2026-07-20). 16 cu feed VIU. Cazuti (nu re-adauga fara re-test):
    # transilvaniareporter=timeout (posibil lent, re-testabil), crisanaonline=301 loop,
    # ziarulevenimentul=404, bucovinamedia/dobrogeatv=0 intrari. Exclusi motivat: TransilvaniaON
    # (retea SEO), pressalert (deja judetean), gds.ro (403 recurent), newsmoldova (amesteca Chisinau).
            "ziarultransilvaniei":  {"name": "Ziarul Transilvaniei",  "url": "https://ziarultransilvaniei.ro/feed/",   "category": "regional"},
            "gazetadetransilvania": {"name": "Gazeta de Transilvania","url": "https://gazetadetransilvania.ro/feed/",  "category": "regional"},
            "expressdebanat":       {"name": "Express de Banat",      "url": "https://expressdebanat.ro/feed/",        "category": "regional"},
            "ziuadevest":           {"name": "Ziua de Vest",          "url": "https://www.ziuadevest.ro/feed/",        "category": "regional"},
            "banatnews":            {"name": "Banat-News",            "url": "https://banat-news.ro/feed/",            "category": "regional"},
            "criticarad":           {"name": "Critic Arad",           "url": "https://www.criticarad.ro/feed/",        "category": "regional"},
            "zch":                  {"name": "ZCH News",              "url": "https://zch.ro/feed/",                   "category": "regional"},
            "stirilemoldovei":      {"name": "Știrile Moldovei",      "url": "https://stirilemoldovei.ro/feed/",       "category": "regional"},
            "newsbucovina":         {"name": "NewsBucovina",          "url": "https://www.newsbucovina.ro/feed/",      "category": "regional"},
            "stirimuntenia":        {"name": "Știri din Muntenia",    "url": "https://stiri-muntenia.ro/feed/",        "category": "regional"},
            "zdp":                  {"name": "Ziarul de Ploiești",    "url": "https://www.zdp.ro/feed/",               "category": "regional"},
            "jurnalulolteniei":     {"name": "Jurnalul Olteniei",     "url": "https://jurnalulolteniei.ro/feed/",      "category": "regional"},
            "cronicaolteniei":      {"name": "Cronica Olteniei",      "url": "https://cronicaolteniei.ro/feed/",       "category": "regional"},
            "stirileolteniei":      {"name": "Știrile Olteniei",      "url": "https://stirileolteniei.ro/feed/",       "category": "regional"},
            "dobrogeanews":         {"name": "DobrogeaNews",          "url": "https://www.dobrogeanews.ro/feed/",      "category": "regional"},
            "dobrogeaonline":       {"name": "Dobrogea Online",       "url": "https://www.dobrogeaonline.ro/feed/",    "category": "regional"},
    # extern — Europa/UE/vecinatate (en, AI traduce) + surse ro
            "bbc_europe": {"name": "BBC Europe",    "url": "https://feeds.bbci.co.uk/news/world/europe/rss.xml", "category": "extern", "lang": "en"},
            "guardian_eu":{"name": "The Guardian",  "url": "https://www.theguardian.com/world/europe-news/rss",  "category": "extern", "lang": "en"},
            "politico_eu":{"name": "Politico EU",   "url": "https://www.politico.eu/feed/",                      "category": "extern", "lang": "en"},
            "dw_europe":  {"name": "DW Europe",     "url": "https://rss.dw.com/rdf/rss-en-eu",                   "category": "extern", "lang": "en"},
            "el_moldova": {"name": "Europa Liberă", "url": "https://moldova.europalibera.org/api/epiqq",          "category": "extern"},
            "extern":     {"name": "Digi24 Extern", "url": "https://www.digi24.ro/rss/stiri/externe",            "category": "extern"},
    # ============================================================================
    # VAL 2026-08-21 — candidati extrasi din istoricul de navigare al owner-ului
    # (Google Takeout / Chrome, 27.205 vizite intre 2026-05-23 si 2026-08-21). Criteriul de
    # triaj: publicatie de stiri cu site propriu, vizitata de cel putin 10 ori. Excluse
    # explicit din acelasi set, ca sa nu fie re-cautate:
    #   · mediafax.ro (243 vizite, a doua cea mai citita) — AGENTIE, cade pe AGENCY_BLOCKLIST
    #   · ziare.com (50) — agregator, republica continut licentiat de la terti
    #   · interfans.org (48), forzainterforums.com (20) — forumuri, nu publicatii
    #   · inter.it (19) — site oficial de club, comunicate, nu presa
    #   · fifa.com (314) — comunicate de federatie, aceeasi problema
    #
    # ATENTIE — NICIUNUL dintre URL-urile de mai jos nu a fost cerut din sandbox: acolo
    # proxy-ul intoarce 403 la orice host extern. Sunt cai probabile, exact tiparul care a
    # produs ~30% caderi la valul de 79 din iulie. Se verifica cu `feedcheck.yml` (dispatch,
    # runnerii au internet) INAINTE de merge, si se taie ce nu raspunde.
    # ----------------------------------------------------------------------------
    # AI — rubrica noua (owner 2026-08-21). Prima in bloc: e categoria cea mai infometata
    # (0 surse dedicate azi), iar ordinea dictului decide ordinea bugetului AI.
    # tech
            "connect":    {"name": "Connect.ro",       "url": "https://www.connect.ro/feed/",           "category": "tech"},
            "zonait":     {"name": "ZonaIT",           "url": "https://zonait.ro/feed/",                "category": "tech"},
    # sport — `fcinter1908` e, dupa Google, cel mai vizitat site real din istoric (763 vizite
    # in 89 de zile). E in ITALIANA: fara `lang` ar fi fost publicat brut. Vezi process.py,
    # garda `source_lang != "ro"`.
            "fcinter1908": {"name": "FC Inter 1908",   "url": "https://www.fcinter1908.it/feed/",       "category": "sport", "lang": "it"},
            "as_ro":      {"name": "Antena Sport",     "url": "https://www.as.ro/rss",                  "category": "sport"},
            "sportro":    {"name": "Sport.ro",         "url": "https://www.sport.ro/rss",               "category": "sport"},
    # auto
            "automarket": {"name": "AutoMarket",       "url": "https://www.automarket.ro/rss/",         "category": "auto"},
    # judetean — Timisoara; owner-ul e din Timis, iar `tion` si `pressalert` sunt deja acolo.
            "opiniatm":   {"name": "Opinia Timișoarei", "url": "https://www.opiniatimisoarei.ro/feed/", "category": "judetean", "judet": "TIMIS"},
    # economic
            "profit":     {"name": "Profit.ro",        "url": "https://www.profit.ro/rss",              "category": "economic"},
    # general / politic — volum mare, deci la coada blocului
            "antena3":    {"name": "Antena 3 CNN",     "url": "https://www.antena3.ro/rss",             "category": "general"},
            "adevarul":   {"name": "Adevărul",         "url": "https://adevarul.ro/rss",                "category": "general"},
            "observator": {"name": "Observator",       "url": "https://observatornews.ro/rss",          "category": "general"},
            "stiripesurse": {"name": "Știri pe surse", "url": "https://www.stiripesurse.ro/feed",       "category": "general"},
            "evz":        {"name": "Evenimentul Zilei", "url": "https://evz.ro/sitemap-news.xml",       "category": "politic", "type": "sitemap_news"},
    # ----------------------------------------------------------------------------
    # VERDICTUL `feedcheck` run 32455583095 (2026-08-21, runner GitHub, IP cu internet):
    # 15 din 21 VII. Taiate, cu motivul masurat — NU re-adauga fara sa gasesti alta cale:
    #   · eurosportro — `https://www.eurosport.ro/rss.xml` -> HTTP 404
    #   · historia    — `https://historia.ro/feed/`        -> HTTP 404
    #   · newsweekro  — `https://newsweek.ro/feed/`        -> HTTP 404
    #   · gazzetta    — `https://www.gazzetta.it/rss/home.xml` raspunde 200 cu 8 intrari, dar
    #     cea mai noua e din 2023-12-08. Feed INGHETAT de 2 ani si jumatate, adica mort in
    #     practica; aceeasi regula sub care au cazut deja primariaclujnapoca si constanta.
    # PASTRATE desi n-au putut fi verificate (nu inseamna vii, inseamna neverificabile de acolo):
    #   · stiripesurse — HTTP 403, IP de datacenter respins (acelasi tipar ca ziaruldeiasi,
    #     despre care s-a masurat pe 2026-08-05 ca raspunde 200 de pe o retea obisnuita)
    #   · evz          — HTTP 429, rate-limit pe IP
    # ============================================================================
            "gsp":        {"name": "GSP",          "url": "https://www.gsp.ro/rss.xml",                "category": "sport"},
            "digisport":  {"name": "Digi Sport",   "url": "https://www.digisport.ro/rss",               "category": "sport"},
            "prosport":   {"name": "ProSport",     "url": "https://www.prosport.ro/feed/",              "category": "sport"},
            "startup":    {"name": "Start-up.ro",  "url": "https://start-up.ro/feed/",                 "category": "tech"},
            # "playtech": {"name": "Playtech",     "url": "https://playtech.ro/feed/",                 "category": "tech"},   # publica lifestyle/social, nu tech - dezactivat
                # "iqool":    {"name": "iQool",        "url": "https://iqool.ro/feed/",                    "category": "tech"},   # DNS mort - dezactivat
            # Fara RSS -> sitemap Google News (legal, robots.txt Allow, XML stabil fara Cloudflare).
            "piataauto": {"name": "Piata Auto MD", "url": "https://piataauto.md/sitemap-news.xml", "category": "auto", "type": "sitemap_news", "enrich_sitemap": True},
            "autocritica": {"name": "AutoCritica",  "url": "https://www.autocritica.ro/feed/",          "category": "auto"},
            # Surse cu volum mare
            "spotmedia":  {"name": "Spotmedia",    "url": "https://spotmedia.ro/rss",                  "category": "general"},
            "digi24":     {"name": "Digi24",       "url": "https://www.digi24.ro/rss",                 "category": "general"},
            "hotnews":    {"name": "HotNews",      "url": "https://www.hotnews.ro/rss",                "category": "general"},
            "g4media":    {"name": "G4Media",      "url": "https://www.g4media.ro/feed",               "category": "politic"},
            "recorder":   {"name": "Recorder",     "url": "https://recorder.ro/feed/",                 "category": "politic"},
            "contributors":{"name": "Contributors", "url": "https://www.contributors.ro/feed/",          "category": "politic"},
            "tolo":       {"name": "Tolo.ro",      "url": "https://www.tolo.ro/feed/",                  "category": "politic"},
            "libertatea": {"name": "Libertatea",  "url": "https://www.libertatea.ro/rss",             "category": "general"},
            "zf":         {"name": "Ziarul Financiar", "url": "https://www.zf.ro/rss",                 "category": "economic"},
            "economica":  {"name": "Economica",    "url": "https://www.economica.net/rss",             "category": "economic"},
            "economedia": {"name": "Economedia",   "url": "https://economedia.ro/feed/",               "category": "economic"},
            "cursdeguv":  {"name": "Curs de Guvernare", "url": "https://cursdeguvernare.ro/feed",       "category": "economic"},
            "protv":      {"name": "Știrile ProTV","url": "https://stirileprotv.ro/rss",               "category": "general"},
}
from generator.local_sources import load_gold_sources
# Rescanarea completa 2026-09-05 (3187 site-uri, re-verificare pe eșecuri + feed-uri
# citite individual): doar 828 din 1453 feed-uri marcate "rss_ok" au chiar conținut
# din 2026, iar datele din fișierul vechi erau în mare parte artefact (1052/1274 cu
# data exact 2026-01-01, ne-parseate). Lista nouă poartă datele REALE din feed-uri.
_GOLD_CSV = os.path.join(ROOT, "data", "primarii_lists", "gold_integrare_2026-09-05.csv")
_gold = load_gold_sources(_GOLD_CSV, int(os.environ.get("LOCAL_GOLD_LIMIT", "300")))
# Bugetul AI proceseaza in ordinea dictului (niche-first) -> sursele locale intra
# imediat dupa blocul 'local' literal, nu la coada (altfel sunt infometate de buget).
if _gold:
    _items = list(SOURCES.items())
    _idx = max((i for i, (_k, _v) in enumerate(_items) if _v.get("category") == "local"),
               default=len(_items) - 1)
    _items[_idx + 1:_idx + 1] = list(_gold.items())
    SOURCES = dict(_items)

# Surse locale FARA RSS validate individual (probe 2026-09-05): WordPress REST API
# (wp_json) si liste e-adm „notice" (html_list). Inserate imediat DUPA blocul GOLD —
# tot inainte de sursele non-locale, ca invariant-ul niche-first (testul de ordine
# pl_ < gsp) sa ramana valabil. GOLD castiga pe ciocnire: un feed viu e mai bogat.
from generator.local_sources import load_html_sources
_HTML_CSV = os.path.join(ROOT, "data", "primarii_lists", "html_sources_2026-09-05.csv")
_html = load_html_sources(_HTML_CSV, int(os.environ.get("LOCAL_HTML_LIMIT", "250")))
if _html:
    _hitems = [(k, v) for k, v in _html.items() if k not in SOURCES]
    if _hitems:
        _items = list(SOURCES.items())
        _idx = max(i for i, (_k, _v) in enumerate(_items) if _k.startswith("pl_"))
        _items[_idx + 1:_idx + 1] = _hitems
        SOURCES = dict(_items)

# A doua tura de disambiguare, GLOBALA: omonimele INTRE loturi (GOLD vs wp_json vs surse
# literale) nu se vad in loaderele individuale — 2x Măgura, 2x Cristești masurate 09-06.
from generator.local_sources import disambigueaza_nume_in_config
disambigueaza_nume_in_config(SOURCES)

# Exclude orice URL/sursă de agenție (verificare suplimentară pe domeniul linkului)
AGENCY_BLOCKLIST = ["agerpres", "mediafax", "reuters", "afp.com", "apnews", "ap.org"]

# ORDINEA E BARA DE NAVIGARE, nu o listă alfabetică: `templates/base.html` afișează
# primele 9 inline si restul sub „mai multe". Cerinta owner 2026-08-21: cele patru trepte
# geografice — national, regional, judetean, local — trebuie sa fie VIZIBILE si numite
# explicit, nu ascunse in dropdown. Inainte stateau pe pozitiile 12-14, deci pe telefon nu
# le vedea nimeni (vezi si comentariul de la `.subnav` din static/styles.css, care masurase
# deja ca „exact categoriile geografice ramaneau nedescoperite").
# `general` isi PASTREAZA slug-ul (SEO: /general/ e indexat) si primeste doar eticheta
# „National" — treapta de sus a scarii. Slug-ul nu se schimba, doar textul afisat.
CATEGORIES = ["general", "regional", "judetean", "local",
              "politic", "economic", "extern", "sport", "ai",
              "tech", "auto", "sanatate", "cultura", "lifestyle", "discounturi"]

# ── CIOBURI (mai multe Workere Free, specs/multi-worker-free-2026-11.md) ──────────────────
# Fiecare categorie primeste un Worker propriu pe ruta `izz.ro/<categorie>/*`; `local/` e prea
# mare pentru un singur Worker la 10x, deci se imparte dupa PRIMUL CARACTER al numelui din
# `local/` (rutele Workers accepta doar `*` la coada -- felia 0, IZZ-0455, a confirmat pe live
# rutele pe litera si pe cifra). Grupurile sunt pe distributia MASURATA a primelor litere
# (2026-11-08: a 552, p 499, c 329, s 173, u 165, o 150, r 147, d 145), nu pe alfabet egal.
# Cifrele merg impreuna: paginarea categoriei e `/local/<n>/`. Un caracter care nu e in niciun
# grup ramane pe Workerul principal -- exact unde l-ar trimite si rutarea, deci nu se rupe nimic.
SHARD_SUBJECT_PREFIX = "subiect/"
LOCAL_SHARD_GROUPS = ["0123456789", "a", "p", "bc", "defghi", "jklmnoqr", "stuvwxyz"]
# Cioburile PUBLICATE ca Workere proprii (`deploy-worker.yml`, inaintea principalului, fail-closed).
# Restul raman servite de principal, care pana la felia 4 are oricum toate fisierele. Pilot
# (felia 2): `auto`, cea mai mica categorie cu trafic. Revenire: scoate numele de aici SI
# `npx wrangler delete --name izz-ro-<ciob>` -- altfel Workerul ramane cu rutele lui si
# serveste continut inghetat.
# Felia 3 completa (2026-11-09): toate cele 21 de cioburi (14 cat-* + 7 local-*).
SHARDS_LIVE = [
    "cat-auto",
    "cat-ai",
    "cat-tech",
    "cat-cultura",
    "cat-sanatate",
    "cat-general",
    "cat-judetean",
    "cat-lifestyle",
    "cat-politic",
    "cat-economic",
    "cat-extern",
    "cat-sport",
    "cat-discounturi",
    "cat-regional",
    "local-cifre",
    "local-a",
    "local-p",
    "local-bc",
    "local-defghi",
    "local-jklmnoqr",
    "local-stuvwxyz",
]

# Categorii in INSAMANTARE: nou-adaugate, cu surse de volum mic — pot fi goale fara sa pice
# QA (warn, nu FAIL). Se scot de aici dupa ce categoria s-a populat stabil.
SEED_CATEGORIES = {"regional", "judetean", "local", "ai"}

# Categorii GEOGRAFICE (axa proprie): articolele surselor cu aceste categorii NU sunt
# re-clasificate pe tema de catre AI (vezi process._resolve_category). Un ziar judetean
# ramane in sectiunea 'local', nu ajunge pe sport/politic dupa continut.
PINNED_CATEGORIES = {"regional", "judetean", "local"}

# Categorii care si-au schimbat NUMELE de-a lungul timpului. Istoricul lui
# `data/articles.json` pastreaza articolele vechi sub numele de atunci, iar o categorie
# moarta nu mai primeste pagina de articol la randare, dar tot produce linkuri catre ea
# din listari -- adica exact legaturi interne rupte. Orice cod care scoate articole din
# istoric trece prin harta asta (vezi tools/recupereaza_404.py).
CATEGORII_REDENUMITE = {"zonal": "judetean"}

# Etichete AFISATE (owner 2026-07-17): slug-ul din URL ramane neschimbat (SEO), doar
# textul din nav/titluri/carduri foloseste aceste nume. Fallback = slug capitalizat.
# EXCEPTIE explicita a owner-ului (2026-08-12): categoria 'zonal' a fost redenumita
# 'judetean' inclusiv in slug/URL, cu redirect 301 de la /zonal/* -- vezi render.py
# (_write_redirects) si tools/migrate_zonal_to_judetean.py pentru cele 295 de articole
# deja publicate sub vechiul slug.
CATEGORY_LABELS = {
    "general": "Național", "politic": "Politică", "economic": "Economie",
    "extern": "Externe", "tech": "Tech", "sport": "Sport", "auto": "Auto",
    "sanatate": "Sănătate", "cultura": "Cultură", "lifestyle": "Lifestyle",
    "discounturi": "Discounturi", "regional": "Regional", "judetean": "Județean", "local": "Local",
    # Rubrica AI (owner 2026-08-21). Slug scurt `ai` — respecta conventia celorlalte slug-uri
    # (un cuvant: general/politic/tech) si da un URL curat, /ai/. Eticheta afisata e intreaga,
    # ca cititorul sa nu ghiceasca ce inseamna doua litere in bara.
    "ai": "Inteligență artificială",
}

# Cate cuvinte trebuie sa aduca `description` PESTE titlu ca itemul sa merite sintetizat.
# Sub prag nu exista nimic de sintetizat, iar un model caruia i se cere totusi un rezumat nu
# poate produce decat o parafraza a titlului — dacă titlul este senzaționalist, modelul poate produce o reformulare fluentă, dar tot senzaționalistă,
# care trece de orice verificare de FORMA. Vezi `specs/sinteza-fara-substanta.md`.
# Pragul 5 e ales pe distributia masurata (2026-08-04, 256 de iteme): 56 de iteme au 0 cuvinte
# noi, 2 au 1-4, 17 au 5-9, 181 au 10+. Deci taie exact grupul imposibil (23%) si lasa in pace
# zona ambigua. E o manetă: ridicat la 10 ar taia 29%.
# NU se aplica surselor oficiale (pl_/cj_/pr_) — alea nu trec prin AI deloc (`process_official`).
MIN_SUBSTANTA_CUVINTE = 5

# Model B+C
PROMPT_VERSION = "v2-esenta"  # versiunea regulilor AI; la schimbare, articolele vechi se reprocesează
BATCH_SIZE = 10                # articole model-B procesate intr-UN singur apel AI (economie quota).
# clustere model-C procesate intr-UN singur apel AI. MASURAT 2026-08-16: cate un apel per
# cluster epuiza bugetul la 17-18 clustere/rulare, lasand 0 apeluri pentru model B -- coada
# de articole amanate a crescut monoton 0->84->152->220 in 8 ore (4 citiri din build.yml).
# 3 e un compromis: destul de mic ca sursele evenimentelor sa nu se amestece in promptul AI
# (fiecare cluster ramane un bloc separat, etichetat), destul de mare ca 17-18 clustere sa
# incapa in ~6 apeluri in loc de 17-18. Vezi process.py:process_clusters_batch. Cautat in
# registru inainte (`cluster batch`, `model c`, `buget AI`): niciun precedent respins.
CLUSTER_BATCH_SIZE = 3
                               # Ridicat 6->10 (owner 2026-08-02, "riscam, vedem ce iese"): ~+67%
                               # articole/rulare. Cere maxOutputTokens marit (gemini.py, 4096) ca
                               # lotul JSON sa nu se trunchieze -> altfel pierdere tacuta de lot.
TITLE_MAX_WORDS = 22           # titlu: soft-cap care transmite faptul complet (nu mai taie la 12)
# Cate anunturi oficiale fara continut se completeaza din pagina institutiei la o rulare.
# La ~12 rulari pe zi, cele ~4.100 ramase se inchid in aproximativ o saptamana.
ANUNT_EXTRAS_PE_RULARE = int(os.getenv("ANUNT_EXTRAS_PE_RULARE", "60"))
TEASER_MAX_WORDS = 40          # B: teaser scurt ("extras foarte scurt")
SYNTHESIS_MAX_WORDS = 90       # C: sinteză multi-sursă (doar pentru clustere importante)
CLUSTER_MIN_SOURCES = 2        # >=2 surse pe același eveniment -> candidat pentru C
STORY_MAX_MEMBRI = 40          # schelet de timeline per sinteza C (IZZ-0418); trecerea peste
                               # e semnal de clustering prea larg, nu ceva de stocat orbeste
RELATED_MIN_SHARED = 2         # "Articole conectate": minim entitati comune. 1 singura entitate
                               # comuna (de regula o tara larga: "Franța") = zgomot, nu relevanta.
# Cat timp ramane un articol PUBLICAT. `state.expire()` sterge din stare tot ce trece de prag,
# iar site-ul fiind generat static asta inseamna ca PAGINA DISPARE: Google ramane cu adresa in
# index si serveste 404 cititorului.
#
# Ridicat 7 -> 30 (owner 2026-08-20), dupa ce Search Console a aratat 193 de pagini "Nu a fost
# gasita". Verificat pe exportul lor: 186 din 186 nu mai erau in `articles.json`, iar unul
# urmarit prin istoric (`seceta-extrema-...-albia-dunarii`) fusese adaugat pe 5 aug si sters pe
# 10 aug, in commitul `897f180f` care a scos 107 articole intr-o singura rulare. Efectul se
# vedea in trafic: "maria baetica" - pozitia 7,5 in Google, 18 afisari, ZERO clicuri, fiindca
# pagina nu mai exista.
#
# Motivul vechi ("incape in quota free Gemini") NU se sustine: `state.merge()` pastreaza
# articolele existente cu procesarea lor, deci un articol vechi nu mai consuma niciun apel AI,
# iar consumul e plafonat separat prin `max_ai_calls`. Constrangerea reala e DIMENSIUNEA:
# `data/articles.json` e comis in repo la fiecare rulare (~12/zi). Masurat la TTL 7: 5.062
# articole = 5,9 MB (~1.186 octeti/articol, ~723 articole/zi). Proiectie: 30 zile ~ 21.700
# articole ~ 25 MB; 90 de zile ar da ~77 MB - de aceea 30, nu mai mult.
#
# Doua efecte secundare cunoscute, cautate in registru inainte de schimbare:
#   IZZ-0104 - pipeline-ul sare itemele din feed deja peste TTL (main.py:486). Cu pragul la 30,
#     stiri de pana la 30 de zile din feeduri devin eligibile. Bugetul ramane plafonat de
#     `max_ai_calls`, deci costul nu creste; se schimba doar CE intra in el.
#   IZZ-0143 - cele 62 de articole din surse fara substanta erau lasate "sa expire pe TTL".
#     Acum raman 30 de zile, nu 7. Daca deranjeaza, se curata explicit, nu prin scurtarea TTL.
# Efect pozitiv colateral: setul de aur pentru masuratori nu mai erodeaza la fel de repede
# (STATE.md nota 17 din 40 de randuri deja expirate).
#
# Plafonul se ridica definitiv doar prin arhiva separata de starea de lucru (paginile raman
# publicate, articolele ies doar din procesare) - proiect separat, programat pe 21 aug.
#
# COBORAT 30 -> 21 pe 2026-09-09, la intoarcerea pe Workers FREE (specs/cloudflare-free-2026-09.md).
# Nu e o preferinta editoriala, e aritmetica plafonului de 20.000 de fisiere: numarat pe starea
# reala, cu arta mutata in pagina, 21 de zile dadeau 16.882 de fisiere (84% din plafon) iar 24 de
# zile 20.330 (102% -- deploy refuzat). Pe regimul VECHI, cu arta ca fisiere, planul gratuit
# ar fi permis 9 zile: mutarea artei in HTML e ce cumpara saptamanile.
#
# COBORAT 21 -> 20 pe 2026-09-14, fiindca ingestul a crescut peste mediana de 590/zi pe care
# fusese dimensionat 21. NU s-a stricat nimic si NU se pierduse arhiva: masurat in aceeasi zi,
# supapa `_articole_publicabile()` nu taia nimic (12.882 articole in fereastra, din care doar
# 84,2% ajung pagini = 10.846, sub podeaua de 12.800), iar plafonul REAL al gazdei e inca
# 100.000 pana pe 22 septembrie. Ce sarise era MARJA conservatoare a lui
# `test_podeaua_absoluta_ramane_deasupra_ferestrei_TTL`, care cere ca fereastra sa incapa in
# podea chiar daca rata de supravietuire ar sari la 100%: 12.882 > 12.800, cu 82.
# Restaurarea marjei costa o zi de arhiva si tine garda verde inainte de 22 septembrie, cand
# plafonul chiar scade de cinci ori. Numarat pe starea reala, variind doar fereastra:
# 20 de zile = 11.829 articole (971 sub podea, marja 7,6%); 19 = 10.900 (1.900, 15%).
# Ales 20, nu 19: fiecare zi taiata e arhiva indexata care moare, adica exact ce reclama
# issue #198, iar 19 ar plati inca o zi pentru o marja de care nu e nevoie azi.
# Literal, nu `os.getenv`: `tests/test_reguli.py` citeste cifra de aici si o compara cu fiecare
# rationament scris in repo. Un TTL configurabil din mediu ar rupe garda aia tacut.
# 20 -> 11 -> 12 (2026-10-03, decizie delegata de proprietar in chat, Q1+Q5; precedente
# IZZ-0410): tripwire-ul test_buget_fisiere a crapat in noaptea asta — 20.543 articole in
# fereastra vs 12.600 pagini sub buget, dupa ce #408 a adus datele reale de publicare.
# Masurari consecutive pe starea reala:
#   intai:        TTL 13 -> 13.045 (NU incape) / 12 -> 12.208 / 11 -> 11.176
#   dupa taierea surselor tech-en fara valoare masurata de cititor (xda, thenewstack,
#   kitguru, marktechpost — ~450 articole in stare, nimeni nu le-a dat click relevant,
#   spre deosebire de fcinter1908 care are 763 vizite măsurate si ramane):
#                 TTL 12 -> 10.665 (marja 1.935 ~ 2 zile de ingest median)
# Se revine spre 13 daca ingestul median coboara sub ~900/zi sustinut (autom. lunara).
# 12 -> 11 (2026-10-25, owner approved in chat): a7bf06ae has 13.025 raw articles
# in the date-based 12-day window, above the 12.600 early safety floor. Eleven days
# retain 11.833 (767 spare); the actual publication floor/quality guards are unchanged.
# 11 -> 21 (2026-11-09, Felia 4 Pasul 1, aprobat de proprietar in chat; IZZ-0454,
# specs/multi-worker-free-2026-11.md §4/§10): toate cele 21 de cioburi sunt live si
# categoriile migrate au fost scoase din dist/main (#576, 925f1b477: main = 1.527 fisiere,
# cel mai mare ciob = local-a cu 1.076 fisiere). Bugetul de 17.000 si plafonul de 20.000
# se aplica acum per Worker/ciob, nu global pe output/.
# 21 -> 45 (2026-11-09, Felia 4 Pasul 2, aprobat de proprietar in chat): la TTL=21 (#577,
# 47abf0490, run 42609450933) cel mai mare Worker are 1.527 fisiere (main), cat-sport 959,
# local-a 874 (7,6% din plafonul de 20.000).
# 45 -> 90 (2026-11-09, Felia 4 Pasul 3 — Felia 4 COMPLETA, aprobat de proprietar in chat):
# la TTL=45 (#578, 7323ccbd4, run 42613345998) cel mai mare Worker are 1.527 fisiere (7,6%
# din plafonul de 20.000).
ARTICLE_TTL_DAYS = 90

# Plafonul de fisiere al gazdei. Gazda e un Worker cu Static Assets de pe 2026-08-22
# (#211, 40ac007), iar contul se intoarce pe **Workers FREE** din 2026-09-22 (decizie
# proprietar 2026-09-09). Pe Free plafonul e 20.000 de fisiere per versiune de Worker,
# nu 100.000 ca pe Paid; fisierul individual ramane 25 MiB pe ambele.
# Citit din documentatie pe 2026-09-09, nu dedus prin bracket:
# developers.cloudflare.com/workers/platform/limits/#static-assets
#
# Incidentul pe care garda il apara e real, si de-aia NU o stergem: gazda refuza
# deploy-ul supradimensionat si NU raporteaza inapoi in pipeline (jobul de continut trece
# verde, esecul apare 25 de minute mai tarziu in `release-probe`, ca "izz.ro serveste <sha
# vechi>"). Asa a stat site-ul inghetat 21 de ore pe 63bcc9bd (2026-08-21 10:25 -> 08-22
# 07:00), cu sase rulari complete picate una dupa alta. Pe Free marja e de cinci ori mai
# mica, deci garda conteaza de cinci ori mai mult.
#
# Randarea nu lasa marimea output-ului pe seama ingestului: `_taie_la_buget()` scoate din
# publicare articolele cele mai vechi pana cand proiectia intra in bugetul de mai jos.
# Bugetul e 85% din plafon -- restul de 15% acopera ce nu se poate prezice inainte de
# scriere (fotografii reale, coperti, pagini de subiect care apar din entitati noi).
OUTPUT_FILE_BUDGET = int(os.getenv("OUTPUT_FILE_BUDGET", "17000"))
# Plafonul GAZDEI, separat de bugetul de mai sus. Bugetul e tinta la care randarea taie
# (depasirea lui inseamna ca rezerva a derivat -> avertisment); plafonul e punctul de la
# care Cloudflare REFUZA deploy-ul. Peste el randarea trebuie sa moara zgomotos: altfel
# iese cu cod 0, jobul de continut ramane verde si esecul reapare 25 de minute mai tarziu in
# `release-probe` -- exact bucla tacuta din 2026-08-21.
# ATENTIE: 20.000 e plafonul planului FREE. Daca abonamentul urca inapoi pe Workers Paid,
# plafonul redevine 100.000 si cifra de aici se ridica odata cu el -- NU invers.
OUTPUT_FILE_CEILING = int(os.getenv("OUTPUT_FILE_CEILING", "20000"))
# Fisierele care NU stau in directoarele de articol: static, categorii cu paginare,
# subiecte + feedurile lor, ghiduri, instrumente, harta, sitemapuri, feed, cautare.
# MASURAT cu `tools/count_output.py` pe randarea din 2026-09-09, la 12.475 de pagini publicate
# (fereastra plina de 30 de zile din stare): 4.072 de fisiere care nu sunt nici pagina de articol,
# nici imagine de articol -- 1.627 pagini de subiect, 297 de feeduri, 638 de pagini de paginare si
# ~1.584 fixe (static/, legal, ghiduri, harta, sitemapuri, cautare). Rotunjit in sus la 4.200.
# La regimul tinta (TTL 21) restul scade spre ~3.500, deci cifra e o limita superioara, nu o
# estimare -- directia sigura, fiindca din ea se calculeaza cate articole incap.
# Include paginile de paginare si de subiect, care stau INAUNTRUL directoarelor de categorie --
# o prima masuratoare le-a numarat gresit ca pagini de articol si bugetul a iesit cu 183 peste.
# Se scade din buget INAINTE de imparteala pe articole: paginile de articol au prioritate
# absoluta. Remasoara cu `tools/count_output.py` dupa orice rubrica sau sectiune noua.
OUTPUT_NON_ARTICLE_RESERVE = int(os.getenv("OUTPUT_NON_ARTICLE_RESERVE", "4400"))
# Cate articole, de la cel mai nou spre cel mai vechi, primesc `cover.jpg` propriu (og:image
# 1200x630 cu titlul desenat). Restul cad pe coperta STATICA a categoriei (15 fisiere,
# generate o data per build). Motivul e ca og:image conteaza cat timp articolul chiar se
# distribuie: la ~590 de articole/zi, 1.200 acopera ultimele ~2 zile. Pe Paid nu exista
# motiv sa fie plafonat; pe Free, 12.600 de coperti ar fi 63% din plafonul intreg.
OG_COVER_MAX_ARTICLES = int(os.getenv("OG_COVER_MAX_ARTICLES", "1200"))
# Fisierele de imagine din directorul articolului (fotografie de lead, imagine din date,
# `cover.jpg`). Oprite DOAR in jobul `mirror`: paginile raman pe oglinda si dupa expirare, iar
# imaginile ajunsesera la 2,88 din cei 3,73 GB publicati, plafonul GitHub Pages fiind 1 GB
# (masurat 2026-10-31). Primarul le pastreaza: articolul activ se citeste de acolo.
ARTICLE_IMAGE_FILES = os.getenv("ARTICLE_IMAGE_FILES", "1") != "0"
# Pagini de articol usoare, DOAR in jobul `mirror` (vezi `pagina_usoara` in templates/base.html).
# Masurat 2026-12-23: cele 34.882 de articole din fereastra TTL x 19,3 KB, plus 209 MB de alte
# pagini, umpleau singure plafonul de 950 MB. Fiecare publicare taia ~8.000 de pagini, le readucea
# pe cele inca in TTL si pierdea exact arhiva expirata pentru care exista oglinda. Usoara, o
# pagina are 4,7 KB, iar oglinda intreaga 375 MB.
ARTICLE_LIGHT_PAGES = os.getenv("ARTICLE_LIGHT_PAGES", "0") == "1"
# Graful de subiecte: de la cate articole primeste o entitate pagina proprie, si de la cate
# primeste si feed RSS. Pragul de 2 producea 3.671 de pagini din care 2.145 aveau exact
# doua-trei articole -- thin content pentru Google si 21% din plafonul gratuit pentru noi.
# Pragul 3 e si o regula editoriala mai buna, nu doar o taiere: o entitate cu doua aparitii
# nu e un subiect, e o coincidenta.
SUBJECT_MIN_ARTICLES = int(os.getenv("SUBJECT_MIN_ARTICLES", "3"))
SUBJECT_FEED_MIN_ARTICLES = int(os.getenv("SUBJECT_FEED_MIN_ARTICLES", "12"))
MAX_PER_SOURCE = 8             # redus de la 12 ca sa scada apelurile AI/rulare
# Homepage-ul este un tablou de bord, nu arhiva zilei: patru carduri per categorie pastreaza
# orientarea larga, iar restul raman accesibile prin pagina de categorie. Limita reduce DOM-ul
# si timpul de citire initial, fara a taia acoperirea editoriala sau indexarea individuala.
HOME_CARDS_PER_CATEGORY = 4
# Sub prag, rubrica nu e o secțiune de homepage. Rămâne în nav. Reversibil.
HOME_MIN_SECTIUNE = 8
# Cate secțiuni de categorie incap pe prima pagina. Toate rubricile rămân în bara de
# categorii și pe /sectiuni/, iar articolele lor rămân indexate pe pagina de categorie —
# limita taie doar DOM-ul primei pagini (rebranding 2026-11-07: 14 secțiuni × 4 carduri
# insemnau 60+ de carduri pe un ecran; ținta e ≤24). Se aleg cele mai active din fereastra
# curenta, apoi se afiseaza in ordinea din config.CATEGORIES. Reversibil: 10 -> 99.
HOME_SECTIUNI = 10

AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini")  # "gemini" | "anthropic" | "ollama" (local, gratuit — vezi generator/providers/ollama.py)
# Fallback AUTOMAT pe Qwen local cand providerul de mai sus (gemini/anthropic) esueaza (429,
# quota, cheie lipsa) -- vezi process.get_provider(). Implicit ON: fara Ollama pornit local,
# `available()` esueaza rapid si nu schimba nimic. Se dezactiveaza cu AI_FALLBACK_OLLAMA=0.
AI_FALLBACK_OLLAMA = os.getenv("AI_FALLBACK_OLLAMA", "1") == "1"
# Router multi-provider opt-in. Fluxul legacy Gemini + Ollama ramane implicit.
AI_ROUTER_MODE = os.getenv("AI_ROUTER_MODE", "legacy").strip().lower()
AI_FALLBACK_PROVIDERS = os.getenv("AI_FALLBACK_PROVIDERS", "").strip()

# IndexNow (Bing/Seznam/Yandex): cheia e PUBLICA prin protocol (motorul o citeste de la
# https://izz.ro/<cheie>.txt ca dovada ca detinem domeniul). render.py scrie fisierul,
# tools/indexnow_submit.py anunta URL-urile noi la fiecare rulare a pipeline-ului.
INDEXNOW_KEY = "f9b2f9cd7e5e9677f83454b525ad2c77"
