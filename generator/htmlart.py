"""Agent grafic (HTML/CSS) — compune imaginea articolului din TIPOGRAFIE si GEOMETRIE,
in paleta site-ului. Randata ulterior cu headless Chromium (tools/gen_images.py). Aici doar
construim HTML-ul (pur, testabil, fara Chromium).

De ce HTML/CSS si nu Pillow: gradienturi netede, umbre, blend-modes, tipografie web ->
calitate de design peste ce poate desena Pillow. Chromium nu exista in build-ul Cloudflare,
deci randarea se face in GitHub Actions.

REPROIECTAT 2026-08-05, dupa a treia sesizare a proprietarului ca "desenele arata ca de copii".
Versiunea anterioara avea DOUA defecte de fond, si niciunul nu se putea repara prin rafinare:

  1. PICTOGRAME DE INTERFATA FOLOSITE CA ILUSTRATIE. Iconitele sunt desenate pentru ~24px:
     contur gros, forma schematica, zero detaliu. Exact ce le face bune la 24px le face sa
     arate infantil scalate la 300-620px. Nu exista set de iconite care sa rezolve asta --
     problema e categoria de artefact, nu calitatea lui.
  2. CULOARE ALEATORIE SATURATA. `hsl(seed*360/256, 70%, 92%)` plimba nuanta pe tot cercul
     cromatic, deci pe aceeasi pagina apareau verde crud langa roz langa portocaliu -- in
     timp ce site-ul are o paleta editoriala sobra (cerneala/hartie/auriu, vezi styles.css).
     Coperti care nu apartin site-ului pe care stau.

Acum: zero figurativ, paleta derivata din tokenurile din static/styles.css (§8), diferentiere
prin COMPOZITIE si valoare, nu prin nuanta. Titlul NU se pune pe bannerul de site -- e deja
pe pagina, sub imagine.
"""
import base64
import datetime
import hashlib
import json
import math
import os
import re

from . import config, geo, ton
from .util import url_https

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
ART_W, ART_H = 960, 504
COVER_W, COVER_H = 1200, 630
PHI = 1.618

_FONT_B64 = None

# Paleta: derivata din static/styles.css (§8 -- nu inventam culori). Fiecare intrare e
# (accent inchis, fundal deschis). Saturatie joasa deliberat: diferentiaza cardurile intre
# ele fara sa iasa din identitatea editoriala. Aurul ramane constanta care leaga totul.
_PALETE = [
    ("#173a5e", "#f7f1e6"),   # navy pe hartie calda (rebranding 2026-11-07: era #1f2a44/#faf5e6)
    ("#14161a", "#fbfaf7"),   # --ink pe --paper
    ("#39443a", "#f2f4ee"),   # masliniu
    ("#453a31", "#faf5ef"),   # pamant ars
    ("#2f3d4a", "#f1f3f6"),   # ardezie
    ("#463043", "#f8f2f5"),   # prun
]
# Alama de decor (fire, filete). Era #c9a227 — aurul „viu" al vechii identitati; acum e
# arama mată a sistemului „hartie curata" (--brass din styles.css, folosită doar ca decor).
GOLD = "#a8823a"
# Compozitia calma a stirilor locale/judetene (`.art--geo` in styles.css, aceleasi valori):
# cerneala pe hartie calda, forma locului in aur luminos. NU `#8b6918` — tonul acela, pe
# suprafete mari, se citea maroniu (sesizarea proprietarului 2026-10-17). Din aceeasi zi
# arta nu-l mai foloseste deloc: aurul e doar `GOLD` (decor), textul ia accentul paletei —
# un aur care trece 3:1 ca text pe hartie deschisa ajunge inapoi la mustar.
GEO_INK = "#14161a"
GEO_BG = "#fbfaf7"
GEO_AUR = "#c8a458"


def _font() -> str:
    """Seriful rasterului = ACELASI cu al site-ului (Newsreader).

    Pana in rebranding (2026-11-07) era Playfair 800: coperta si titlul din pagina erau doua
    serife diferite, iar cititorul le vedea una langa alta. Fisierul e o instanta statica 700,
    subsetata la română, din variabila OFL — vezi generator/assets/LICENSES.md.
    """
    global _FONT_B64
    if _FONT_B64 is None:
        p = os.path.join(_ASSETS, "Newsreader_700Bold.ttf")
        _FONT_B64 = base64.b64encode(open(p, "rb").read()).decode() if os.path.exists(p) else ""
    return _FONT_B64


def _eticheta_categorie(cat: str) -> str:
    """Numele afisat al categoriei, cu diacritice — nu slug-ul URL.

    Coperta e limba cititorului: „Sănătate", nu „sanatate". Caderea pe capitalizat
    pastreaza contractul filtrului `cat_label` (render.py): o categorie noua neconfigurata
    arata decente pana intra in `config.CATEGORY_LABELS`."""
    cat = (cat or "").strip()
    if not cat:
        return ""
    return config.CATEGORY_LABELS.get(cat, cat.capitalize())


_CURATED_ENTITIES = (
    # Programe, finante si concepte economice
    ("Noua Casă", r"\b(?:noua\s+cas[aă]|prima\s+cas[aă])\b"),
    ("IMM Invest", r"\bimm\s+invest\b"),
    ("Black Friday", r"\bblack\s+friday\b"),
    ("Pilonul II", r"\bpilonul\s+(?:al\s+)?(?:ii|2|doi)\b"),
    ("Pilonul III", r"\bpilonul\s+(?:al\s+)?(?:iii|3|trei)\b"),
    ("Neptun Deep", r"\bneptun\s+deep\b"),
    ("Gaze naturale", r"\bgaze(?:lor)?\s+naturale\b"),
    ("Salariul minim", r"\bsalari(?:ul|ului)?\s+minim\b"),
    ("RO e-Factura", r"\b(?:ro\s+)?e[- ]factur[aă]\b"),
    ("Bursa de Valori", r"\b(?:bursa\s+de\s+valori|bvb)\b"),
    ("Fondul Proprietatea", r"\bfondul\s+proprietatea\b"),
    ("BNR", r"\b(?:bnr|banc[aă]\s+na[tț]ional[aă])\b"),
    ("Banca Transilvania", r"\bbanca\s+transilvania\b"),
    ("CEC Bank", r"\bcec\s+bank\b"),
    ("Revolut", r"\brevolut\b"),
    ("ANAF", r"\banaf\b"),
    ("ANRE", r"\banre\b"),
    ("Transelectrica", r"\btranselectrica\b"),
    ("Transgaz", r"\btransgaz\b"),
    ("Romgaz", r"\bromgaz\b"),
    ("OMV Petrom", r"\b(?:omv\s+petrom|petrom)\b"),
    ("Hidroelectrica", r"\bhidroelectrica\b"),
    ("E.ON", r"\be\.on\b"),
    ("Delgaz Grid", r"\bdelgaz\s+grid\b"),
    ("eMAG", r"\bemag\b"),
    ("Altex", r"\baltex\b"),
    ("RetuRo", r"\breturo\b"),
    ("Temu", r"\btemu\b"),
    ("CFR Marfă", r"\bcfr\s+marf[aă]\b"),
    ("Tarom", r"\btarom\b"),
    # Tehnologie si AI
    ("Apple", r"\bapple\b"),
    ("Samsung", r"\bsamsung\b"),
    ("Google", r"\bgoogle\b"),
    ("Microsoft", r"\bmicrosoft\b"),
    ("Meta", r"\bmeta\b"),
    ("OpenAI", r"\bopenai\b"),
    ("NVIDIA", r"\bnvidia\b"),
    ("AMD", r"\bamd\b"),
    ("Intel", r"\bintel\b"),
    ("Starlink", r"\bstarlink\b"),
    ("SpaceX", r"\bspacex\b"),
    ("Ubisoft", r"\bubisoft\b"),
    ("Hitachi", r"\bhitachi\b"),
    ("Sony", r"\bsony\b"),
    ("PlayStation", r"\bplaystation\b"),
    ("Nintendo", r"\bnintendo\b"),
    ("TikTok", r"\btiktok\b"),
    ("YouTube", r"\byoutube\b"),
    ("WhatsApp", r"\bwhatsapp\b"),
    # Auto
    ("Dacia", r"\bdacia\b"),
    ("Renault", r"\brenault\b"),
    ("Volkswagen", r"\bvolkswagen\b"),
    ("Audi", r"\baudi\b"),
    ("BMW", r"\bbmw\b"),
    ("Mercedes", r"\bmercedes(?:-benz)?\b"),
    ("Tesla", r"\btesla\b"),
    ("Ferrari", r"\bferrari\b"),
    ("Porsche", r"\bporsche\b"),
    ("BYD", r"\bbyd\b"),
    ("Volvo", r"\bvolvo\b"),
    # Sport
    ("FCSB", r"\bfcsb\b"),
    ("CFR Cluj", r"\bcfr\s+cluj\b"),
    ("Rapid", r"\b(?:fc\s+rapid|rapid\s+bucure[sș]ti)\b"),
    ("Dinamo", r"\b(?:fc\s+dinamo|dinamo\s+bucure[sș]ti)\b"),
    ("Universitatea Craiova", r"\buniversitatea\s+craiova\b"),
    ("Real Madrid", r"\breal\s+madrid\b"),
    ("Barcelona", r"\bbarcelona\b"),
    # Institutii
    ("Guvernul", r"\bguvern(?:ul|ului)?\b"),
    ("Senatul", r"\bsenat(?:ul|ului)?\b"),
    ("Comisia Europeană", r"\bcomisi[ai]\s+european[aă]\b"),
    ("Curtea Constituțională", r"\b(?:curtea\s+constitu[tț]ional[aă]|ccr)\b"),
)

_IGNORE_ENTITIES = frozenset({
    "românia", "romania", "bucurești", "bucuresti", "ue", "sua", "china", "rusia", "europa",
    "cluj", "timiș", "timis", "iași", "iasi", "constanța", "constanta", "brașov", "brasov",
    "shanghai", "beijing", "londra", "paris", "berlin", "tokyo", "new york", "washington", "moscova"
})


_FORBIDDEN_FALLBACK_LABELS = frozenset({
    "național", "national", "politică", "politica", "economie", "economic",
    "auto", "sport", "tech", "tehnologie", "inteligență artificială", "inteligenta artificiala",
    "ai", "local", "știri", "stiri", "general", "extern"
})


def extrage_sumar_articol(a: dict) -> str:
    """Extrage rezumatul canonic al articolului conform modelului:
    - Model C: synthesis (fallback: description, teaser, summary, lead)
    - Model B / altul: teaser (fallback: description, synthesis, summary, lead)
    """
    model = (a.get("model") or "").upper()
    if model == "C":
        return (a.get("synthesis") or a.get("description") or a.get("teaser") or a.get("summary") or a.get("lead") or "").strip()
    return (a.get("teaser") or a.get("description") or a.get("synthesis") or a.get("summary") or a.get("lead") or "").strip()


def _carlig_tematic(a: dict) -> str:
    """Cârlig tematic specific articolului:
    1. Entitate / instituție / localitate sigură din titlu.
    2. Entitate / localitate sigură din rezumat.
    3. Expresie tematică scurtă derivată din titlu clarificată de rezumat.
    4. Fallback editorial neutru (niciodată numele secțiunii/categoriei).
    """
    titlu = (a.get("title") or "").strip()
    sumar = extrage_sumar_articol(a)
    cat = (a.get("category") or "").strip()
    if not titlu and not sumar:
        return _eticheta_categorie(cat) or "Știri"

    def _gaseste_entitate_in_text(text: str, in_titlu: bool = True) -> str | None:
        if not text:
            return None

        # 1. Entități consacrate / programe recunoscute
        for name, pattern in _CURATED_ENTITIES:
            if re.search(pattern, text, re.I):
                return name

        if cat == "sport":
            if re.search(r"\brapid\b", text, re.I):
                return "Rapid"
            if re.search(r"\bdinamo\b", text, re.I):
                return "Dinamo"

        # 2. Tipare dinamice de instituții publice și autorități (inclusiv 'Garda', adjective minuscule și conectori)
        m_inst = re.search(
            r"\b((?:Ministerul|Consiliul|Inspectoratul|Curtea|Direc[tț]ia|Agen[tț]ia|Autoritatea|Prim[aă]ria|Prefectura|Tribunalul|Judec[aă]toria|Parchetul|Poli[tț]ia|Spitalul|Universitatea|Academia|Comisia|Organiza[tț]ia|Federa[tț]ia|Alian[tț]a|Garda)(?:(?:\s+(?:de|pentru|al|a|ale|și|si|în|in|din))?\s+[a-zăâîșțáéíóöőúüű0-9&._-]+){1,4})\b",
            text,
            re.IGNORECASE,
        )
        if m_inst:
            raw_inst = m_inst.group(1).strip()
            # Oprim capturarea înainte de verbe predicative / auxiliare (ex: ' a intensificat', ' au decis')
            inst_nume = re.split(r"\s+(?:a|au|va|vor|a\s+fost|au\s+fost)\s+", raw_inst, flags=re.I)[0].strip()
            inst_nume = re.sub(r"\s+(?:a|au|va|vor)$", "", inst_nume, flags=re.I).strip()
            if inst_nume and inst_nume[0].islower():
                inst_nume = inst_nume[0].upper() + inst_nume[1:]
            hu_map = {
                "gyergyoszentmiklos": "Gyergyószentmiklós",
                "gyergyószentmiklós": "Gyergyószentmiklós",
                "csikszereda": "Csíkszereda",
                "csíkszereda": "Csíkszereda",
                "sepsiszentgyorgy": "Sepsiszentgyörgy",
                "sepsiszentgyörgy": "Sepsiszentgyörgy",
            }
            for k, v in hu_map.items():
                inst_nume = re.sub(rf"\b{k}\b", v, inst_nume, flags=re.I)
            if inst_nume.lower() not in _IGNORE_ENTITIES and len(inst_nume) <= 44:
                return inst_nume

        # 3. Localități specifice cu diacritice (ex. maghiare)
        m_loc_hu = re.search(r"\b(Gyergy[oó]szentmikl[oó]s|Cs[ií]kszereda|Sepsiszentgy[oö]rgy)\b", text, re.IGNORECASE)
        if m_loc_hu:
            hu_map = {
                "gyergyoszentmiklos": "Gyergyószentmiklós",
                "gyergyószentmiklós": "Gyergyószentmiklós",
                "csikszereda": "Csíkszereda",
                "csíkszereda": "Csíkszereda",
                "sepsiszentgyorgy": "Sepsiszentgyörgy",
                "sepsiszentgyörgy": "Sepsiszentgyörgy",
            }
            return hu_map.get(m_loc_hu.group(1).lower(), m_loc_hu.group(1).capitalize())

        # 4. Entități NER din pipeline prezente în text
        entities = a.get("entities") or []
        for ent in entities:
            ent_clean = str(ent).strip()
            if not ent_clean or len(ent_clean) > 36 or len(ent_clean) < 3:
                continue
            if ent_clean.lower() in _IGNORE_ENTITIES:
                continue
            if re.search(r"\b" + re.escape(ent_clean) + r"\b", text, re.I):
                return ent_clean

        # 5. Acronime oficiale
        m_acr = re.search(
            r"\b(DNA|DIICOT|ANAF|ANRE|CCR|CNA|CNAIR|TAROM|CFR|SRI|SIE|MAI|MAPN|MAE|ANPC|ASF|BVB|BNR|NATO|OMS|ONU|UE|FMI|BCE|NASA|ESA|CJUE)\b",
            text,
        )
        if m_acr:
            return m_acr.group(1)

        if in_titlu:
            # 6. Companii semnalate lexical
            m_comp = re.search(
                r"\b(?:platforma|aplicația|aplicatia|jocul|compania|societatea|firma|grupul|start-up-ul|startup-ul|producătorul|producatorul|brandul|serviciul|rețeaua|reteaua)\s+([A-Z0-9ĂÂÎȘȚ][a-zA-Z0-9ĂÂÎȘȚ._-]+)\b",
                text,
                re.I,
            )
            if m_comp:
                c = m_comp.group(1).strip()
                if c.lower() not in _IGNORE_ENTITIES and len(c) >= 3:
                    return c

            # 7. Nume proprii / branduri între ghilimele
            m_ghil = re.search(r"[„\"«]([A-Z0-9ĂÂÎȘȚ][a-zA-Z0-9ĂÂÎȘȚăâîșț&._ -]{2,28})[”\"»]", text)
            if m_ghil:
                cg = m_ghil.group(1).strip()
                if cg.lower() not in _IGNORE_ENTITIES and len(cg) >= 3:
                    return cg

        return None

    # Prioritate 1: din titlu
    ent_titlu = _gaseste_entitate_in_text(titlu, in_titlu=True)
    if ent_titlu and ent_titlu.lower() not in _FORBIDDEN_FALLBACK_LABELS:
        return ent_titlu

    # Prioritate 2: din rezumat
    ent_sumar = _gaseste_entitate_in_text(sumar, in_titlu=False)
    if ent_sumar and ent_sumar.lower() not in _FORBIDDEN_FALLBACK_LABELS:
        return ent_sumar

    # Prioritate 3: Expresie tematică specifică derivată din titlu clarificată de rezumat
    from generator.art_generativ import clasifica_domeniu
    dom = str(clasifica_domeniu(title=titlu, summary=sumar, category=cat))

    t_low = f"{titlu} {sumar}".lower()
    if dom == "cariera_educatie":
        if any(w in t_low for w in ("cv", "recrutare", "angajare", "job", "carieră", "cariera")):
            return "CV ȘI RECRUTARE"
        if any(w in t_low for w in ("bacalaureat", "evaluare", "elev", "profesor", "școală", "scoala", "liceu")):
            return "EDUCAȚIE ȘI ȘCOLI"
        return "PIAȚA MUNCII"
    elif dom == "sanatate":
        if any(w in t_low for w in ("spital", "medic", "chirurg", "urgență", "urgenta")):
            return "SPITALE ȘI MEDICI"
        if any(w in t_low for w in ("tratament", "medicament", "terapie", "oncologie", "cancer")):
            return "TRATAMENTE ȘI MEDICINĂ"
        return "SĂNĂTATE PUBLICĂ"
    elif dom == "auto_trafic":
        if "rutier" in t_low or "accident" in t_low or "circulație" in t_low or "circulatie" in t_low:
            return "SIGURANȚĂ RUTIERĂ"
        if any(w in t_low for w in ("autostradă", "autostrada", "drum", "șosea", "sosea", "pod", "pasaj")):
            return "INFRASTRUCTURĂ RUTIERĂ"
        return "INDUSTRIA AUTO"
    elif dom == "energie_economic":
        if any(w in t_low for w in ("energie", "gaz", "gaze", "electric", "eolian", "solar", "nuclear")):
            return "ENERGIE ȘI RESURSE"
        if any(w in t_low for w in ("bancă", "banca", "dobândă", "dobanda", "credit", "bnr")):
            return "SISTEMUL BANCAR"
        if any(w in t_low for w in ("buget", "fiscal", "impozit", "taxe", "tva", "deficit")):
            return "BUGET ȘI FISCALITATE"
        return "FINANȚE ȘI ECONOMIE"
    elif dom == "cultura_turism":
        if any(w in t_low for w in ("turism", "hotel", "cazare", "vacanță", "vacanta", "sejur")):
            return "DESTINAȚII ȘI TURISM"
        if any(w in t_low for w in ("patrimoniu", "monument", "istoric", "muzeu")):
            return "PATRIMONIU CULTURAL"
        return "ARTĂ ȘI CULTURĂ"
    elif dom == "tech":
        if any(w in t_low for w in ("cibernetic", "cyber", "hacker", "malware", "ransomware", "atac")):
            return "SECURITATE CIBERNETICĂ"
        if any(w in t_low for w in ("inteligență", "inteligenta", "ai", "algoritm", "robot")):
            return "INTELIGENȚĂ ARTIFICIALĂ"
        return "TEHNOLOGIE ȘI INOVAȚIE"
    elif dom == "politica_institutii":
        if any(w in t_low for w in ("alegeri", "vot", "prezidențiale", "parlamentare")):
            return "ALEGERI ȘI VOT"
        if any(w in t_low for w in ("diplomație", "diplomatie", "ambasador", "externe", "summit")):
            return "RELAȚII DIPLOMATICE"
        return "DECIZII ȘI ADMINISTRAȚIE"
    elif dom == "sport":
        if any(w in t_low for w in ("fotbal", "meci", "gol", "campionat", "cupa")):
            return "FOTBAL"
        return "COMPETIȚII SPORTIVE"

    # Prioritate 4: Fallback editorial neutru (NU categoria)
    return "ACTUALITATE"


def _cifra_cheie(titlu: str) -> str | None:
    """Indicator cantitativ financiar reprezentativ din titlu (procente, multiplicatori, sume, pret/unitate)."""
    if not titlu or not isinstance(titlu, str):
        return None
    t = titlu.strip()
    if not t:
        return None

    # Filtre negative: legi, decrete, articole, date, ore, topuri
    t_clean = re.sub(
        r"\b(?:legea|decretul|ordinul|oug|hg|hcl|articolul|art\.|nr\.)\s*(?:nr\.)?\s*[\w\d/.-]+",
        "",
        t,
        flags=re.I,
    )
    t_clean = re.sub(r"\b\d{1,2}:\d{2}\b", "", t_clean)
    t_clean = re.sub(
        r"\b\d{1,2}\s+(?:ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|septembrie|octombrie|noiembrie|decembrie)\b",
        "",
        t_clean,
        flags=re.I,
    )
    t_clean = re.sub(r"\btop\s+\d+\b", "", t_clean, flags=re.I)

    # 1. Pret pe unitate (500 de lei pe MWh, 0,35 lei/kWh, 100 €/MWh)
    m_unit = re.search(
        r"(\d+(?:[.,]\d+)?)\s*(?:de\s+)?(lei|euro|€)\s*(?:pe|/)\s*([MmKkGg]?[Ww]h)\b",
        t_clean,
        re.I,
    )
    if m_unit:
        val, mon, u = m_unit.group(1), m_unit.group(2).lower(), m_unit.group(3).upper()
        mon_str = "€" if mon in ("euro", "€") else "lei"
        return f"{val} {mon_str}/{u}"

    m_unit_inv = re.search(r"(\d+(?:[.,]\d+)?)\s*€\s*/\s*([MmKkGg]?[Ww]h)\b", t_clean, re.I)
    if m_unit_inv:
        return f"{m_unit_inv.group(1)} €/{m_unit_inv.group(2).upper()}"

    # 2. Tranzitie procentuala (de la X% la Y% -> Y%)
    m_tranz = re.search(
        r"\bde\s+la\s+([+-]?\d+(?:[.,]\d+)?)\s*%\s*(?:la|p[aâ]n[aă]\s+la)\s*([+-]?\d+(?:[.,]\d+)?)\s*%",
        t_clean,
        re.I,
    )
    if m_tranz:
        return f"{m_tranz.group(2)}%"

    # 3. Interval procentual (intre X% si Y%)
    m_interv = re.search(
        r"\b(?:intre|între)\s*([+-]?\d+(?:[.,]\d+)?)\s*%?\s*(?:si|și)\s*([+-]?\d+(?:[.,]\d+)?)\s*%",
        t_clean,
        re.I,
    )
    if m_interv:
        return f"{m_interv.group(1)}–{m_interv.group(2)}%"

    # 4. Sume compacte mari: miliarde si milioane
    sume = []
    for m in re.finditer(
        r"(?:([€$])\s*)?(\d+(?:[.,]\d+)?)\s*(?:de\s+)?(?:\bmld\.|\b(?:miliarde?|mld)\b)\s*(?:de\s+)?(?:(lei|euro|dolari)\b|([€$]))?",
        t_clean,
        re.I,
    ):
        pref_mon, val, mon1, mon2 = m.group(1), m.group(2), m.group(3), m.group(4)
        moneda = (pref_mon or mon1 or mon2 or "").lower()
        mon_str = ""
        if moneda in ("euro", "€"):
            mon_str = " €"
        elif moneda == "lei":
            mon_str = " LEI"
        elif moneda in ("$", "dolari"):
            mon_str = " $"
        sume.append(f"{val} MLD{mon_str}".strip())

    for m in re.finditer(
        r"(?:([€$])\s*)?(\d+(?:[.,]\d+)?)\s*(?:de\s+)?(?:\bmil\.|\b(?:milioane?|mil)\b)\s*(?:de\s+)?(?:(lei|euro|dolari)\b|([€$]))?",
        t_clean,
        re.I,
    ):
        pref_mon, val, mon1, mon2 = m.group(1), m.group(2), m.group(3), m.group(4)
        moneda = (pref_mon or mon1 or mon2 or "").lower()
        mon_str = ""
        if moneda in ("euro", "€"):
            mon_str = " €"
        elif moneda == "lei":
            mon_str = " LEI"
        elif moneda in ("$", "dolari"):
            mon_str = " $"
        sume.append(f"{val} MIL{mon_str}".strip())

    # 5. Procente simple
    procente = re.findall(r"([+-]?\d+(?:[.,]\d+)?)\s*(?:%|la\s+sut[aă]\b)", t_clean, re.I)

    # 6. Multiplicatori (10x, 10×, de 10 ori)
    multis = []
    for m in re.finditer(r"\b(?:de\s+)?(\d+(?:[.,]\d+)?)\s*(?:ori|[xX×])\b", t_clean):
        val = m.group(1)
        if not re.search(r"\b\d+\s*[xX]\s*\d+\b", t_clean):
            multis.append(f"{val}×")

    # Anti-ambiguitate: concurenta de valori financiare fara ierarhie clara -> None
    total_valori = len(sume) + len(procente) + len(multis)
    if total_valori > 1:
        return None

    if len(procente) == 1:
        return f"{procente[0]}%"
    if len(sume) == 1:
        return sume[0]
    if len(multis) == 1:
        return multis[0]

    return None


def _treapta_callout(val: str) -> int:
    """Trepte de marime a fontului pentru callout financiar, fara trunchiere arbitrara.
    0: scurt (<=3 car, ex: 5%, 10x) -> 14.5cqw
    1: mediu (4-7 car, ex: 2 MLD €, 60 MIL €) -> 8.4cqw
    2: lung (>=8 car, ex: 500 lei/MWH, 187 MIL LEI) -> 5.4cqw
    """
    n = len((val or "").strip())
    if n <= 3:
        return 0
    elif n <= 7:
        return 1
    return 2


def _eticheta(a: dict) -> str:
    """Textul etichetei: locul la stirile de loc, carlig tematic la stirile tematice, altfel categoria (vezi geo.eticheta_copertei).

    La o stire LOCALA eticheta nu are voie sa fie judetul cand textul numeste localitatea
    (sesizarea proprietarului 2026-10-17: „TIMIȘ" pe un incendiu din Gottlob, numit in teaser)."""
    loc = _loc_local(a)
    if loc:
        return loc[3]
    cat = (a.get("category") or "").strip()
    if cat not in _GEO_CALM:
        return _carlig_tematic(a)
    return geo.eticheta_copertei(a) or _eticheta_categorie(cat) or "Județean"


def _subtitlu(a: dict) -> str:
    """A doua linie, discreta. Goala cand ar repeta eticheta (categorie == judet afisat)."""
    cat = (a.get("category") or "").strip()
    if not cat:
        return ""
    sub = _eticheta_categorie(cat)
    if sub.lower() == _eticheta(a).strip().lower():
        return ""
    return sub


# Data publicarii ca ELEMENT DE DESIGN (reproiectare 2026-09-06): coperta clasica era
# diagnosticata "~80% spatiu alb, template gol". Fiecare template umple acum canvasul cu
# tipografie mare si cu DATA stirii — fapt stabil din stare, nu provenienta (sect. 7 nu
# interzice data; numele surselor raman pe card, nu pe imagine).
_ZILE_RO = ("luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică")
_LUNI_RO = ("ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie",
            "august", "septembrie", "octombrie", "noiembrie", "decembrie")


def _data_copertei(a: dict) -> dict | None:
    """{zi, zi_n, wk, luna, an} din `published`, sau None daca e irecuperabila."""
    pub = (a.get("published") or "")[:10]
    try:
        d = datetime.date.fromisoformat(pub)
    except ValueError:
        return None
    return {"zi": f"{d.day:02d}", "zi_n": str(d.day), "wk": _ZILE_RO[d.weekday()],
            "luna": _LUNI_RO[d.month - 1], "an": str(d.year)}


def _et_px(et: str, trepte: tuple[tuple[int, int], ...], k: float) -> int:
    """Marimea etichetei treptata pe lungime: numele lungi nu se taie din cadru."""
    n = len((et or "").strip())
    for plafon, px in trepte:
        if n <= plafon:
            return int(px * k)
    return int(trepte[-1][1] * k)


def _rand_sub(sb: str, k: float) -> str:
    """Randul de subtitlu cu filet auriu inline; gol cand subtitlul e gol."""
    if not sb:
        return ""
    return (f'<div style="margin-top:{18 * k:.0f}px;display:flex;align-items:center;gap:{14 * k:.0f}px">'
            f'<span style="width:{64 * k:.0f}px;height:{3 * k:.0f}px;background:{GOLD};'
            f'display:inline-block"></span>'
            f'<span class="sub" style="margin-top:0;font-size:{18 * k:.0f}px;'
            f'letter-spacing:{4 * k:.0f}px">{sb}</span></div>')


_GRAIN = ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E"
          "%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2'/%3E%3C/filter%3E"
          "%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.5'/%3E%3C/svg%3E\")")


def _base_css(w: int, h: int) -> str:
    # Tipografia scaleaza cu latimea, ca bannerul (960) si coperta og (1200) sa arate la fel.
    k = w / ART_W
    return (
        "*{margin:0;padding:0;box-sizing:border-box}"
        f"@font-face{{font-family:PF;font-weight:700;src:url(data:font/ttf;base64,{_font()})}}"
        f"html,body{{width:{w}px;height:{h}px;overflow:hidden}}"
        f".stage{{position:relative;width:{w}px;height:{h}px;overflow:hidden;font-family:PF}}"
        f".grain{{position:absolute;inset:0;background-image:{_GRAIN};opacity:.05;"
        "mix-blend-mode:multiply;pointer-events:none}"
        # Eticheta: un singur tratament tipografic in tot fisierul. Pana pe 2026-08-05, un
        # template din patru isi desena propria varianta la 64px si aceeasi pagina arata
        # judetul la doua marimi diferite pe carduri alaturate.
        f".eticheta{{font-weight:700;font-size:{44*k:.0f}px;letter-spacing:{5*k:.0f}px;"
        "text-transform:uppercase;line-height:1}"
        f".sub{{font-weight:700;font-size:{15*k:.0f}px;letter-spacing:{4*k:.0f}px;"
        "text-transform:uppercase;opacity:.55;margin-top:" + f"{14*k:.0f}px}}"
        f".filet{{height:{3*k:.0f}px;background:{GOLD};border:0}}"
        f".marca{{position:absolute;font-weight:700;font-size:{13*k:.0f}px;letter-spacing:"
        f"{3*k:.0f}px;text-transform:uppercase;opacity:.4}}"
    )


def _t_editorial(a, acc, bg, k):
    """Pagina intai: bara de sus cu data, tipografie mare centrate vertical, filet dublu."""
    et, sb = _eticheta(a), _subtitlu(a)
    dt = _data_copertei(a)
    et_px = _et_px(et, ((8, 128), (13, 102), (18, 82), (99, 60)), k)
    # Fara data, bara de sus ramane doar cu marca din stanga. Inainte punea tot "izz.ro" si
    # in dreapta, deci coperta de categorie (care n-are data) scria brandul de doua ori
    # pe acelasi rand.
    sus = f"{dt['wk']} {dt['zi_n']} {dt['luna']} {dt['an']}" if dt else ""
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;left:{56 * k:.0f}px;right:{56 * k:.0f}px;top:{30 * k:.0f}px;'
        f'display:flex;justify-content:space-between;align-items:baseline">'
        f'<span class="marca" style="position:static;font-size:{15 * k:.0f}px;opacity:.65">izz.ro</span>'
        f'<span class="marca" style="position:static;font-size:{13 * k:.0f}px">{sus}</span></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;right:{56 * k:.0f}px;top:{68 * k:.0f}px;'
        f'height:{3 * k:.0f}px;background:{GOLD}"></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{92 * k:.0f}px;bottom:{96 * k:.0f}px;'
        f'display:flex;flex-direction:column;justify-content:center;max-width:{660 * k:.0f}px">'
        f'<div class="eticheta" style="font-size:{et_px}px;letter-spacing:{2 * k:.0f}px;'
        f'line-height:1.04">{et}</div>{_rand_sub(sb, k)}</div>'
        f'<div style="position:absolute;right:{-150 * k:.0f}px;bottom:{-190 * k:.0f}px;'
        f'width:{430 * k:.0f}px;height:{430 * k:.0f}px;border-radius:50%;'
        f'border:{2 * k:.0f}px solid {acc};opacity:.10"></div>'
        f'<div style="position:absolute;right:{-60 * k:.0f}px;bottom:{-260 * k:.0f}px;'
        f'width:{300 * k:.0f}px;height:{300 * k:.0f}px;border-radius:50%;'
        f'background:{acc};opacity:.05"></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;right:{56 * k:.0f}px;bottom:{34 * k:.0f}px;'
        f'display:flex;justify-content:space-between;align-items:baseline">'
        f'<span class="marca" style="position:static;font-size:{11 * k:.0f}px;opacity:.5">Portalul știrilor tale</span>'
        f'<span class="marca" style="position:static;font-size:{11 * k:.0f}px;opacity:.5">{sb}</span></div>'
        f'<div class="grain"></div></div>'
    )


def _t_inversat(a, acc, bg, k):
    """Noaptea: fond inchis, cifra zilei uriasa in aur — contrastul maxim din set."""
    et, sb = _eticheta(a), _subtitlu(a)
    dt = _data_copertei(a)
    et_px = _et_px(et, ((8, 84), (13, 68), (18, 54), (99, 42)), k)
    numeral = (f'<div style="position:absolute;right:{56 * k:.0f}px;bottom:{34 * k:.0f}px;'
               f'text-align:right;line-height:1">'
               f'<div class="marca" style="position:static;font-size:{16 * k:.0f}px;opacity:.6">{dt["wk"]}</div>'
               f'<div style="font-weight:800;font-size:{232 * k:.0f}px;color:{GOLD};line-height:.92">{dt["zi"]}</div>'
               f'<div style="font-weight:800;font-size:{20 * k:.0f}px;letter-spacing:{7 * k:.0f}px;'
               f'text-transform:uppercase;opacity:.85">{dt["luna"]}</div></div>') if dt else ""
    return (
        f'<div class="stage" style="background:{acc};color:{bg}">'
        f'<div style="position:absolute;inset:{18 * k:.0f}px;border:{2 * k:.0f}px solid {GOLD};opacity:.5"></div>'
        f'<div style="position:absolute;left:{64 * k:.0f}px;top:{0};bottom:{0};'
        f'display:flex;flex-direction:column;justify-content:center;max-width:{500 * k:.0f}px">'
        f'<div class="eticheta" style="font-size:{et_px}px;letter-spacing:{2 * k:.0f}px;'
        f'line-height:1.06">{et}</div>'
        f'<div style="width:{190 * k:.0f}px;height:{3 * k:.0f}px;background:{GOLD};margin:{22 * k:.0f}px 0 0"></div>'
        f'<div class="sub" style="font-size:{18 * k:.0f}px;margin-top:{16 * k:.0f}px">{sb}</div></div>'
        f'<div style="position:absolute;left:{-90 * k:.0f}px;top:50%;transform:translateY(-50%) '
        f'rotate(45deg);width:{380 * k:.0f}px;height:{380 * k:.0f}px;border:{1 * k:.0f}px solid {bg};'
        f'opacity:.14"></div>{numeral}'
        f'<div class="marca" style="left:{64 * k:.0f}px;bottom:{40 * k:.0f}px">izz.ro</div>'
        f'<div class="grain"></div></div>'
    )


def _t_banda(a, acc, bg, k):
    """Coltul: banda inchisa la stanga cu eticheta; in dreapta, categoria-fantomă si data."""
    et, sb = _eticheta(a), _subtitlu(a)
    dt = _data_copertei(a)
    et_px = _et_px(et, ((8, 42), (13, 34), (18, 28), (99, 22)), k)
    banda_jos = (f'<div style="position:absolute;left:{40 * k:.0f}px;bottom:{38 * k:.0f}px;'
                 f'opacity:.7;font-weight:800;font-size:{14 * k:.0f}px;letter-spacing:{3 * k:.0f}px;'
                 f'text-transform:uppercase;line-height:1.6">{dt["wk"]},<br>{dt["zi_n"]} {dt["luna"]}</div>'
                 ) if dt else ""
    data_dr = (f'<div style="position:absolute;right:{64 * k:.0f}px;top:{56 * k:.0f}px;text-align:right">'
               f'<div class="eticheta" style="font-size:{72 * k:.0f}px">{dt["zi_n"]}</div>'
               f'<div class="sub" style="margin-top:{8 * k:.0f}px;font-size:{17 * k:.0f}px">{dt["luna"]}</div>'
               f'<div style="width:{64 * k:.0f}px;height:{3 * k:.0f}px;background:{GOLD};'
               f'margin:{14 * k:.0f}px 0 0 auto"></div></div>') if dt else ""
    fantoma = sb or "stiri"
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;left:0;top:0;bottom:0;width:{300 * k:.0f}px;background:{acc}"></div>'
        f'<div style="position:absolute;left:{300 * k:.0f}px;top:0;bottom:0;width:{3 * k:.0f}px;background:{GOLD}"></div>'
        f'<div style="position:absolute;left:{40 * k:.0f}px;top:{56 * k:.0f}px;bottom:{110 * k:.0f}px;'
        f'display:flex;flex-direction:column;justify-content:center;max-width:{220 * k:.0f}px">'
        f'<div class="eticheta" style="font-size:{et_px}px;color:{bg};letter-spacing:{2 * k:.0f}px;'
        f'line-height:1.08">{et}</div></div>'
        f'<div style="position:absolute;left:{40 * k:.0f}px;width:{190 * k:.0f}px;height:{2 * k:.0f}px;'
        f'background:{GOLD};top:50%"></div>{banda_jos}{data_dr}'
        f'<div style="position:absolute;right:{-12 * k:.0f}px;bottom:{-34 * k:.0f}px;font-weight:800;'
        f'font-size:{168 * k:.0f}px;letter-spacing:{2 * k:.0f}px;text-transform:uppercase;'
        f'opacity:.06;white-space:nowrap">{fantoma}</div>'
        f'<div class="marca" style="right:{24 * k:.0f}px;bottom:{34 * k:.0f}px;color:{acc};opacity:.6">izz.ro</div>'
        f'<div class="grain"></div></div>'
    )


def _t_arc(a, acc, bg, k):
    """Sigiliul: cerc dublu auriu cu cifra zilei; eticheta mare ancorata la stanga."""
    et, sb = _eticheta(a), _subtitlu(a)
    dt = _data_copertei(a)
    et_px = _et_px(et, ((8, 92), (13, 74), (18, 60), (99, 46)), k)
    cx, cy, r = int(764 * k), int(252 * k), int(168 * k)
    sigiliu = (f'<div style="position:absolute;left:{cx - r}px;top:{cy - r}px;width:{2 * r}px;height:{2 * r}px;'
               f'border-radius:50%;border:{2 * k:.0f}px solid {GOLD};opacity:.6"></div>'
               f'<div style="position:absolute;left:{cx - r + int(14 * k)}px;top:{cy - r + int(14 * k)}px;'
               f'width:{2 * r - int(28 * k)}px;height:{2 * r - int(28 * k)}px;border-radius:50%;'
               f'border:{1 * k:.0f}px solid {GOLD};opacity:.35"></div>'
               f'<div style="position:absolute;left:{cx - r}px;top:{cy - int(58 * k)}px;width:{2 * r}px;'
               f'text-align:center;line-height:1">'
               f'<div style="font-weight:800;font-size:{96 * k:.0f}px;color:{acc}">{dt["zi"]}</div>'
               f'<div style="font-weight:800;font-size:{15 * k:.0f}px;letter-spacing:{5 * k:.0f}px;'
               f'text-transform:uppercase;opacity:.55;margin-top:{6 * k:.0f}px">{dt["wk"]}</div>'
               f'<div style="font-weight:800;font-size:{13 * k:.0f}px;letter-spacing:{4 * k:.0f}px;'
               f'text-transform:uppercase;opacity:.55">{dt["luna"]}</div></div>') if dt else ""
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{56 * k:.0f}px;'
        f'width:{int(120 * k)}px" class="filet"></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{96 * k:.0f}px;bottom:{64 * k:.0f}px;'
        f'display:flex;flex-direction:column;justify-content:center;max-width:{470 * k:.0f}px">'
        f'<div class="eticheta" style="font-size:{et_px}px;letter-spacing:{2 * k:.0f}px;'
        f'line-height:1.05">{et}</div>{_rand_sub(sb, k)}</div>'
        f'<div style="position:absolute;left:{540 * k:.0f}px;top:{cy}px;width:{cx - r - int(540 * k)}px;'
        f'height:{1 * k:.0f}px;background:{acc};opacity:.2"></div>'
        f'<div style="position:absolute;left:{cx + r - int(7 * k)}px;top:{cy - int(7 * k)}px;'
        f'width:{14 * k:.0f}px;height:{14 * k:.0f}px;border-radius:50%;background:{GOLD}"></div>{sigiliu}'
        f'<div class="marca" style="left:{56 * k:.0f}px;bottom:{34 * k:.0f}px">izz.ro</div>'
        f'<div class="grain"></div></div>'
    )


# ---- silueta judetului -----------------------------------------------------
# Geometria vine din `data/harta_judete.json`, al carui antet isi declara sursa: Natural Earth,
# DOMENIU PUBLIC. Deci zero cerere de retea la randare, zero licenta de tert, zero termeni de
# serviciu de respectat. Alternativa evidenta — tile-uri raster de la OpenStreetMap — ar fi
# insemnat cereri automate catre serverul lor la fiecare rulare, pe care politica lor de tile-uri
# o interzice; aici nu se pune problema, fisierul e deja in repo si e deja folosit de harta
# stirilor (`render.py:590`).
#
# De ce asta NU incalca „zero figurativ" din reproiectarea 2026-08-05: critica de atunci tintea
# PICTOGRAMELE DE INTERFATA scalate de la 24px la 300px+ — contur gros, forma schematica, zero
# detaliu. Silueta unui judet e opusul: contur cartografic real, cu zeci de vertexuri, care
# CASTIGA detaliu la marime mare in loc sa-l piarda. Si, spre deosebire de eticheta „ECONOMIC"
# scrisa pe coperta unui articol economic, spune ceva adevarat si specific despre articol.
_HARTA_PATH = os.path.join(_ROOT, "data", "harta_judete.json")
_HARTA = None
_HARTA_INLINE_CACHE: dict[str, dict | None] = {}
_NUM = re.compile(r"-?\d+(?:\.\d+)?")

_PORTRAITS_PATH = os.path.join(_ROOT, "data", "portraits.json")
_INCADRARE_PATH = os.path.join(_ROOT, "data", "portrete_incadrare.json")
_INCADRARE: dict[str, dict] | None = None
_PORTRETE_LIBERE: dict[str, dict] | None = None


def incadrare_portrete() -> dict[str, dict]:
    """Unde e fata in fiecare portret (`tools/incadrare_portrete.py`), cheiat pe `img`.

    Lipsa fisierului nu opreste nimic: fara incadrare, medalionul cade pe `center 20%` din
    CSS — comportamentul de dinainte de 2026-10-16, deci o degradare, nu o pagina stricata."""
    global _INCADRARE
    if _INCADRARE is None:
        try:
            with open(_INCADRARE_PATH, encoding="utf-8") as f:
                _INCADRARE = json.load(f) or {}
        except (OSError, ValueError):
            _INCADRARE = {}
    return _INCADRARE
_PORTRETE_CERUTE: set[str] = set()
_CREDIT_FREE_RE = re.compile(r"^(cc0|cc[ -]?zero|public domain|pd([ -]|$))", re.I)


def _portrete_libere() -> dict[str, dict]:
    """Portretele din `data/portraits.json` cu licenta fara obligatie de credit (Public domain / CC0).

    Doar activele `Public domain` si `CC0` pot aparea pe carduri si pe prima pagina, unde nu
    exista legenda de atribuire (`content/legal/images.md`, `tests/test_image_policy.py`).

    Fisierul NU e copiat aici: `_portret_liber` il inscrie in `_PORTRETE_CERUTE`, iar
    `render.build()` copiaza exact ce s-a cerut, la finalul randarii. Invariantul vechi
    („portretele sunt deja in output, copytree-ul le-a adus pe toate") a fost inlocuit
    pentru ca publica 1.789 de fisiere din care doar 661 erau referite — 1.128 de fisiere
    (6,3% din plafonul Workers Free de 20.000) platite pentru nimic.
    """
    global _PORTRETE_LIBERE
    if _PORTRETE_LIBERE is None:
        out: dict[str, dict] = {}
        incadrare = incadrare_portrete()
        try:
            with open(_PORTRAITS_PATH, encoding="utf-8") as f:
                raw = json.load(f) or {}
            for k, v in raw.items():
                if not isinstance(v, dict) or v.get("miss"):
                    continue
                img = (v.get("img") or "").strip()
                lic = (v.get("license") or "").strip()
                if not img or not _CREDIT_FREE_RE.match(lic):
                    continue
                inc = incadrare.get(img) or {}
                if inc.get("respins"):
                    # poza de grup / fata de cativa pixeli: coperta generata e mai onesta
                    continue
                if os.path.exists(os.path.join(_ROOT, "media", img)):
                    out[k] = {"img": img, "name": (v.get("name") or k).strip(),
                              "taiere": inc.get("taiere")}
        except (OSError, ValueError):
            out = {}
        _PORTRETE_LIBERE = out
    return _PORTRETE_LIBERE


# ---- persoana potrivita stirii --------------------------------------------------
# Sesizarea proprietarului 2026-10-16 pe /extern/: copertile purtau chipul primei entitati
# care avea portret, oricat de marginala. Masurat pe `data/articles.json`, in aceeasi zi:
# Trump pe „Ucraina ar fi epuizat stocul de rachete Patriot…” (numit doar in rezumat), Trump
# pe „Presedintele Zelenski cere sprijin…” (alt om in titlu), Jair Bolsonaro pe o stire despre
# FIUL lui, Flavio. O fotografie pe coperta spune „despre EL e vorba"; daca nu e adevarat,
# minte mai tare decat orice eticheta. Regula de mai jos poate doar SCOATE portrete — eroarea
# ei cade pe coperta generata, niciodata pe o fata gresita.
_PARTICULE = frozenset({"da", "de", "del", "der", "di", "dos", "du", "la", "le", "van", "von", "bin", "al", "el"})
# Cuvinte care stau cu majuscula inaintea unui nume fara sa fie prenumele altcuiva: functii
# si substantive la inceput de propozitie („Administratia Trump…"). Inceputul de propozitie
# NU e scutit altfel: masurat pe titlurile din `data/articles.json` (2026-10-16), cuvintele cu
# majuscula din fata unui nume de familie, la inceput de titlu, erau „Administratia" (6) si
# prenumele ALTOR oameni — „Cristela Georgescu", „North West", „Flavio Bolsonaro".
_FUNCTII = frozenset({
    "presedintele", "presedinta", "premierul", "premiera", "liderul", "lidera", "ministrul",
    "ministra", "fostul", "fosta", "regele", "regina", "printul", "printesa", "papa",
    "cancelarul", "senatorul", "senatoarea", "generalul", "miliardarul", "antrenorul",
    "jucatorul", "jucatoarea", "candidatul", "candidata", "ambasadorul", "secretarul",
    "guvernatorul", "primarul", "primarita", "deputatul", "deputata", "comisarul", "seful",
    "sefa", "directorul", "fondatorul", "actorul", "actrita", "cantaretul", "cantareata",
    "liderii", "omul", "afaceristul", "magnatul", "oligarhul", "dictatorul", "vicepresedintele",
    "purtatorul", "sportivul", "tenismanul", "tenismena", "atacantul", "portarul", "pilotul",
    "administratia", "guvernul", "regimul", "echipa", "clubul", "familia", "era", "epoca",
})
_CUV = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
# `portraits.json` tine si entitati NEUMANE (SAFE_TYPES din tools/fetch_portraits.py: tari,
# companii, aeroporturi). Pentru ele „numele de familie" nu exista: „Transilvania" dintr-un
# titlu despre vreme nu e Banca Transilvania. Un nume care incepe cu un substantiv comun de
# institutie sau de stat se cere INTREG, contiguu.
_PREFIX_NEUMAN = frozenset({
    "banca", "aeroportul", "organizatia", "universitatea", "partidul", "ministerul", "muzeul",
    "compania", "grupul", "uniunea", "consiliul", "curtea", "fundatia", "institutul",
    "agentia", "republica", "regatul", "federatia", "asociatia", "spitalul", "teatrul",
    "primaria", "guvernul", "parlamentul", "biserica", "catedrala", "palatul", "castelul",
    "stadionul", "clubul", "liga", "academia", "colegiul", "liceul", "societatea", "fondul",
    "comisia", "autoritatea", "inspectoratul", "politia", "jandarmeria", "statele",
    "emiratele", "arabia", "noua", "marea", "insulele", "orasul", "municipiul", "comuna",
})
_GEO_CATEGORII = frozenset({"local", "judetean", "regional"})
# Numele unui om pus pe un loc sau o institutie: „strada Maica Domnului", „Liceul Mihai
# Viteazul", „Aeroportul Henri Coanda". Stirea e despre loc — chipul omului ar minti.
_MARCAJ_LOC = frozenset({
    "strada", "str", "strazii", "bulevardul", "bd", "bdul", "calea", "aleea", "piata", "soseaua",
    "intrarea", "splaiul", "cartierul", "comuna", "comunei", "satul", "orasul", "orasului",
    "municipiul", "liceul", "liceului", "colegiul", "colegiului", "scoala", "scolii",
    "universitatea", "universitatii", "spitalul", "spitalului", "parcul", "parcului",
    "aeroportul", "aeroportului", "stadionul", "stadionului", "biserica", "catedrala",
    "manastirea", "fundatia", "baza", "portul", "statia", "statiei", "podul", "sala",
})


def _cuvinte(text: str) -> list[tuple[str, int, int]]:
    """(cuvant, start, end) pe textul fara diacritice — pozitii in acelasi sir."""
    return [(m.group(0), m.start(), m.end()) for m in _CUV.finditer(text)]


def _inceput_de_propozitie(text: str, start: int) -> bool:
    prefix = text[:start].rstrip(" \t ")
    return not prefix or prefix[-1] in ".!?:;\"«„“”—–(\n"


def _tokeni_nume(nume: str) -> tuple[set[str], set[str]]:
    """(tot numele, partea care il identifica in text). Prenumele singur NU identifica
    („Donald" nu e Trump), deci pentru 2+ tokeni identificatorii sunt cei de dupa primul."""
    from .util import strip_diacritics
    tok = [t for t in _CUV.findall(strip_diacritics(nume or "")) if t]
    toti = {t.lower() for t in tok}
    sens = [t for t in tok if t.lower() not in _PARTICULE]
    ident = sens[1:] if len(sens) >= 2 else sens
    return toti, {t.lower() for t in ident if len(t) >= 3}


def persoana_potrivita(a: dict, nume: str, *, in_titlu: bool) -> bool:
    """`nume` e chiar persoana despre care e stirea `a`?

    `in_titlu=True` (coperta): numele trebuie sa fie in TITLU — persoana pomenita doar in
    rezumat e context, nu subiect. `in_titlu=False` (caseta „In imagini" de pe articol):
    ajunge sa fie in titlu sau in corp.

    In ambele cazuri, un nume de familie lipit de ALT prenume („Flavio Bolsonaro" pentru
    entitatea Jair Bolsonaro) sau urmat de alt nume („Dan Barna" pentru Nicusor Dan,
    „Trump Jr." pentru Donald Trump) inseamna omonim: niciun portret, nu o ghicire.
    """
    from .util import strip_diacritics
    toti, ident = _tokeni_nume(nume)
    if not ident:
        return False
    titlu = strip_diacritics(a.get("display_title") or a.get("title") or "")
    corp = strip_diacritics(" ".join(x for x in (a.get("teaser"), a.get("synthesis")) if x))
    plin = " ".join(_CUV.findall(strip_diacritics(nume or "")))
    # Omonim geografic: „Mihail Kogalniceanu", „Avram Iancu", „Nicolae Balcescu" sunt si
    # comune. Pe o stire locala/judeteana numele e, practic mereu, localitatea.
    if (a.get("category") in _GEO_CATEGORII or a.get("judet")) \
            and geo._index().get(plin.upper()) == "local":
        return False
    if plin.split(" ", 1)[0].lower() in _PREFIX_NEUMAN:
        tipar = re.compile(r"\b" + r"\s+".join(map(re.escape, plin.split())) + r"\b", re.I)
        return bool(tipar.search(titlu) or (not in_titlu and tipar.search(corp)))
    gasit_in_titlu = False
    gasit = False
    for camp, text in (("titlu", titlu), ("corp", corp)):
        cuv = _cuvinte(text)
        for i, (w, st, _en) in enumerate(cuv):
            if w.lower() not in ident:
                continue
            # inceputul numelui (primul token al lui, daca e lipit inainte): cine sta in fata lui?
            j = i
            while j > 0 and cuv[j - 1][0].lower() in toti:
                j -= 1
            if j > 0 and cuv[j - 1][0].lower() in _MARCAJ_LOC:
                return False
            # vecinul din stanga: alt prenume = alt om
            if i > 0:
                pw, _pst, pen = cuv[i - 1]
                lipit = text[pen:st].strip() == ""
                if lipit and pw[:1].isupper() and pw.lower() not in toti and pw.lower() not in _FUNCTII:
                    return False
            # vecinul din dreapta: „Dan Barna", „Trump Jr"
            if i + 1 < len(cuv):
                nw, nst, _nen = cuv[i + 1]
                lipit = text[_en:nst].strip() == ""
                if (lipit and nw[:1].isupper() and nw.lower() not in toti
                        and not _inceput_de_propozitie(text, nst)):
                    return False
            gasit = True
            if camp == "titlu":
                gasit_in_titlu = True
    return gasit_in_titlu if in_titlu else gasit


def _cheie_nume(s: str) -> str:
    from .util import strip_diacritics
    return re.sub(r"\s+", " ", strip_diacritics((s or "").strip().lower()))


def _pozitie_in_titlu(a: dict, *nume: str) -> int:
    """Indexul primului cuvant identificator al numelui in titlu; foarte mare daca lipseste."""
    from .util import strip_diacritics
    titlu = strip_diacritics(a.get("display_title") or a.get("title") or "").lower()
    poz = 10 ** 6
    for n in nume:
        _toti, ident = _tokeni_nume(n)
        for t in ident:
            m = re.search(r"\b" + re.escape(t) + r"\b", titlu)
            if m:
                poz = min(poz, m.start())
    return poz


def subiect_titlu(a: dict, *registre: dict) -> tuple[str, dict] | None:
    """(cheie, inregistrare) pentru persoana despre care e stirea, sau None.

    Dintre entitatile cu portret (cautate in `registre`, in ordine) care trec
    `persoana_potrivita(in_titlu=True)`, castiga cea numita PRIMA in titlu — subiectul
    gramatical, nu ordinea extragerii AI. Inainte se lua prima entitate cu portret LIBER:
    pe „Volodimir Zelenski îi răspunde Marinei Le Pen…" coperta purta chipul lui Le Pen,
    fiindca doar ea avea portret Public domain (masurat pe randarea locala, 2026-10-17).
    """
    best: tuple[int, int, str, dict] | None = None
    for i, e in enumerate(a.get("entities") or []):
        key = _cheie_nume(e)
        rec = next((r[key] for r in registre if r and key in r), None)
        if not rec:
            continue
        nume_rec = rec.get("name") or ""
        # Entitatea AI e scrisa ca in articolul romanesc („Zelenski"), numele din Wikidata
        # adesea altfel („Zelensky") — oricare din doua identifica persoana in text.
        if not (persoana_potrivita(a, e, in_titlu=True)
                or persoana_potrivita(a, nume_rec, in_titlu=True)):
            continue
        cand = (_pozitie_in_titlu(a, e, nume_rec), i, key, rec)
        if best is None or cand[:2] < best[:2]:
            best = cand
    return (best[2], best[3]) if best else None


# CC BY / CC BY-SA cu versiune — aceeasi allowlist POZITIVA ca `render._CREDIT_REQUIRED_LICENSE`
# (paritatea e verificata in tests/test_foto_arhiva.py). Duplicata, nu importata: modulul asta
# ruleaza si fara render (tools/gen_images.py).
_CREDIT_REQ_RE = re.compile(r"^cc[ -]?by(?:[ -]sa)?[ -](\d)\.(\d)(?:[ -](\w+))?", re.I)
_PORTRETE_TOATE: dict[str, dict] | None = None


def _portrete_toate() -> dict[str, dict]:
    """Toate portretele publicabile: fara credit (PD/CC0) SI cu credit (CC BY / CC BY-SA).

    Serveste DOAR alegerii subiectului (`subiect_titlu`): cine e omul din titlu nu depinde de
    licenta pozei lui. Ce se afiseaza unde decide in continuare licenta (`_portret_liber`)."""
    global _PORTRETE_TOATE
    if _PORTRETE_TOATE is None:
        out: dict[str, dict] = {}
        incadrare = incadrare_portrete()
        try:
            with open(_PORTRAITS_PATH, encoding="utf-8") as f:
                raw = json.load(f) or {}
            for k, v in raw.items():
                if not isinstance(v, dict) or v.get("miss"):
                    continue
                img, lic = (v.get("img") or "").strip(), (v.get("license") or "").strip()
                if not img or not (_CREDIT_FREE_RE.match(lic) or _CREDIT_REQ_RE.match(lic)):
                    continue
                if (incadrare.get(img) or {}).get("respins"):
                    continue
                if os.path.exists(os.path.join(_ROOT, "media", img)):
                    rec = {"img": img, "name": (v.get("name") or k).strip(),
                           "taiere": (incadrare.get(img) or {}).get("taiere"),
                           "credit_required": not _CREDIT_FREE_RE.match(lic)}
                    page = url_https(v.get("page"))
                    if rec["credit_required"] and not page:
                        continue   # fara pagina-sursa https creditul ar fi incomplet sau nesigur
                    if page:
                        # Creditul se ataseaza si portretelor PD/CC0: cardul il
                        # arata mereu cand exista metadate, ca provenienta sa nu
                        # dispara doar pentru ca licenta nu o cere (audit vizual V7).
                        rec["credit"] = {"artist": (v.get("artist") or "").strip(), "page": page,
                                         "license": lic, "license_url": license_url_cc(lic)}
                    out[k] = rec
        except (OSError, ValueError):
            out = {}
        _PORTRETE_TOATE = out
    return _PORTRETE_TOATE


def license_url_cc(license_name: str | None) -> str | None:
    """URI-ul licentei CC BY / CC BY-SA, ca `render._license_url` (paritate testata)."""
    m = _CREDIT_REQ_RE.match((license_name or "").strip())
    if not m:
        return None
    sa = "-sa" if re.search(r"[ -]sa[ -]", " " + (license_name or "").strip().lower() + " ") else ""
    url = f"https://creativecommons.org/licenses/by{sa}/{m.group(1)}.{m.group(2)}/"
    return f"{url}{m.group(3).lower()}/" if m.group(3) else url


def _portret_card(a: dict) -> dict | None:
    """Portretul omului din titlu pentru CARD si hero, sau None.

    Domeniu public / CC0 ca pana acum, plus CC BY / CC BY-SA DOAR cu creditul complet atasat
    (`rec["credit"]`): cardul il afiseaza vizibil sub imagine (`_card.html`, `.card-credit`), deci
    imaginea nu ajunge niciodata intr-o zona fara legenda (`content/legal/images.md`). Coperta og
    (previzualizarea sociala) nu foloseste functia asta: acolo nu exista loc de credit.
    """
    if not (a.get("entities") or []):
        return None
    # D5: la subiect greu pagina niciun sablon nu arata chipul (card/hero
    # suprima miniatura) — nici nu-l inscriem la copiere, altfel fisierul
    # ajunge orfan in output (bijecția din test_portrete_doar_folosite).
    if ton.subiect_greu_pagina_articol(a):
        return None
    libere, toate = _portrete_libere(), _portrete_toate()
    ales = subiect_titlu(a, libere, toate)
    if not ales:
        return None
    rec = libere.get(ales[0]) or toate.get(ales[0])
    if not rec or (rec.get("credit_required") and not rec.get("credit")):
        return None
    _PORTRETE_CERUTE.add(rec["img"])
    return rec


def _portret_liber(a: dict) -> dict | None:
    """Portretul Public domain / CC0 al persoanei despre care e stirea, sau None.

    Nu „prima entitate cu portret": entitatile vin in ordinea extragerii AI, nu a importantei,
    iar o persoana pomenita in treacat nu are ce cauta pe coperta (`persoana_potrivita`).
    Subiectul se alege intai (`subiect_titlu`, peste TOATE portretele), apoi licenta: daca omul
    din titlu are doar poza cu credit obligatoriu, cardul ramane fara chip — nu primeste chipul
    altcuiva care se intampla sa aiba poza libera."""
    if not (a.get("entities") or []):
        return None
    libere = _portrete_libere()
    if not libere:
        return None
    ales = subiect_titlu(a, libere, _portrete_toate())
    if not ales or ales[0] not in libere:
        return None
    rec = libere[ales[0]]
    # Inscriere, nu copiere: acest modul nu stie OUT_DIR-ul randarii.
    _PORTRETE_CERUTE.add(rec["img"])
    return rec


def portrete_cerute() -> set[str]:
    """Caile relative (sub `media/`) ale portretelor pe care arta inline le afiseaza.

    Le citeste `render.build()` la finalul randarii ca sa copieze in `output/portraits/`
    EXACT atat. Fara asta, un `<img class="art-portret">` desenat de `_art.html` ar arata
    o imagine sparta — portretul e referit din grafica, nu din sablonul de articol.
    """
    return set(_PORTRETE_CERUTE)


def reset_portrete_cerute() -> None:
    """Goleste registrul la inceputul unei randari.

    Necesar pentru ca a doua randare din acelasi proces (teste, sau `--render-only` dupa
    pipeline) sa nu copieze portretele cerute de randarea anterioara: ar ramane fisiere
    nereferite in output, exact risipa pe care registrul o elimina.
    """
    _PORTRETE_CERUTE.clear()


def _harta_inline(cod: str | None, d: str | None = None) -> dict | None:
    """Geometria scalata pentru cutia 330x300 din `_art.html` (cache per forma).

    Implicit e judetul `cod`; cu `d` dat (conturul unei localitati, vezi `_uat_path`) se scaleaza
    acel contur, dupa bbox-ul LUI — o comuna cat un punct pe harta judetului umple acum cutia.
    """
    if not cod:
        return None
    key = f"{cod}|{d}" if d else cod   # calea insasi e cheia: fara hash, fara coliziuni
    if key not in _HARTA_INLINE_CACHE:
        d = d or _harta().get(cod)
        b = _bbox(d) if d else None
        if not b:
            _HARTA_INLINE_CACHE[key] = None
        else:
            x0, y0, x1, y1 = b
            lw, lh = max(x1 - x0, 0.01), max(y1 - y0, 0.01)
            s = min(330.0 / lw, 300.0 / lh)
            tx, ty = (330.0 - lw * s) / 2 - x0 * s, (300.0 - lh * s) / 2 - y0 * s
            _HARTA_INLINE_CACHE[key] = {
                "d": d,
                "transform": f"translate({tx:.2f} {ty:.2f}) scale({s:.4f})",
                "sw": f"{2.2 / s:.2f}",
            }
    return _HARTA_INLINE_CACHE[key]


# ---- conturul LOCALITATII (UAT) pentru stirile primariilor -----------------------
# Cerere proprietar 2026-10-17: pe stirile locale/judetene ramane FORMA locului, nu data.
# Conturul UAT-ului e mai precis decat judetul, dar il folosim DOAR unde e sigur: sursa e
# primaria acelei localitati (`pl_<judet>_<localitate>`), deci cheia sursei numeste locul in
# clar. Orice altceva (nume negasit, sursa de presa) cade pe silueta judetului, ca pana acum —
# o forma gresita e mai rea decat una mai larga (§7).
_UAT_DIR = os.path.join(_ROOT, "static", "harta-stiri", "data", "uat")
_UAT_CACHE: dict[str, dict[str, str]] = {}


def _uat_nume(s: str) -> str:
    from .util import strip_diacritics
    return re.sub(r"[\s-]+", " ", strip_diacritics(s or "").upper()).strip()


def _uat_judet(cod: str) -> dict[str, str]:
    """`{NUME UAT: path}` pentru judetul `cod`, citit o data. Lipsa fisierului -> `{}`."""
    if cod not in _UAT_CACHE:
        out: dict[str, str] = {}
        try:
            with open(os.path.join(_UAT_DIR, f"{cod}.json"), encoding="utf-8") as f:
                for u in json.load(f).get("uats") or []:
                    nume, d = _uat_nume(u.get("name") or ""), u.get("path") or ""
                    if nume and d:
                        # nume dublat in acelasi judet -> ambiguu, deci nefolosibil
                        out[nume] = "" if nume in out else d
        except (OSError, ValueError):
            out = {}
        _UAT_CACHE[cod] = out
    return _UAT_CACHE[cod]


# Aliasuri deterministe pentru UAT-uri a caror denumire oficiala ANCPI difera de slug-ul
# istoric al sursei sau de ortografierea cu a/i (CIUHOI -> SANIOB conf. Legii 139/2012, RISCA -> RASCA).
_UAT_ALIASES: dict[tuple[str, str], str] = {
    ("BIHOR", "CIUHOI"): "SANIOB",
    ("CLUJ", "RISCA"): "RASCA",
}


def _uat_path(a: dict, cod: str | None) -> str | None:
    """Conturul localitatii a carei primarie a publicat stirea `a`, sau None."""
    if not cod:
        return None
    from .localities import parse_source_slug
    parsed = parse_source_slug(a.get("source") or "")
    if not parsed:
        return None
    uat_k = _uat_nume(parsed[1])
    uat_k = _UAT_ALIASES.get((cod, uat_k), uat_k)
    return _uat_judet(cod).get(uat_k) or None


# Cuvintele dupa care un nume de UAT e chiar un loc („din Gottlob", „Primăria Băicoi").
_LOCATIV = frozenset({"DIN", "IN", "LA", "LANGA", "SPRE", "LOCALITATEA", "LOCALITATII", "COMUNA",
                      "COMUNEI", "ORASUL", "ORASULUI", "MUNICIPIUL", "MUNICIPIULUI", "SATUL",
                      "SATULUI", "PRIMARIA", "PRIMARIEI", "ZONA"})
_JUDET_CUV = frozenset({"JUDETUL", "JUDETULUI", "JUD", "JUDETUL"})


def _norm_aliniat(text: str) -> str:
    """Textul normalizat CARACTER CU CARACTER (aceeasi lungime): litera fara diacritice, mare;
    orice alt semn -> spatiu. Pozitiile raman aliniate cu originalul, ca numele afisat sa se
    poata lua din text cu diacriticele lui."""
    from .util import strip_diacritics
    out = []
    for ch in text:
        b = strip_diacritics(ch).upper()
        out.append(b if len(b) == 1 and b.isalnum() else " ")
    return "".join(out)


_UAT_RE: dict[str, re.Pattern | None] = {}


def _uat_re(cod: str):
    """Un singur regex pe judet, cu toate numele de UAT (cel mai lung intai). Cautarea pe
    toata tara ruleaza pe fiecare stire locala de la o sursa nationala; nume-cu-nume costa ~110 s
    pe starea reala, un regex compilat pe judet costa cat o trecere."""
    if cod not in _UAT_RE:
        nume = sorted((k for k, d in _uat_judet(cod).items() if d and len(k) >= 4), key=len, reverse=True)
        alt = "|".join(re.escape(k).replace(r"\ ", " +") for k in nume)
        _UAT_RE[cod] = re.compile(rf"(?<![A-Z0-9])({alt})(?![A-Z0-9])") if alt else None
    return _UAT_RE[cod]


def _uat_din_text(a: dict, cod: str, strict: bool = False):
    """(cheie, contur, nume afisat) al UAT-ului din judetul `cod` numit in titlu, teaser sau
    sinteza; altfel None. In titlu ajunge numele; in teaser/sinteza trebuie precedat de un
    cuvant de loc („din", „comuna"...), ca „Victoria" sau „Unirea" sa nu devina localitati.
    Numele precedat de „județul" e judetul, nu orasul omonim („din județul Iași").
    `strict` (cautarea pe toata tara): cuvant de loc si in titlu, nume scris cu majuscula, fara
    sinteza si fara omonimele straine — acolo judetul nu mai e o ancora."""
    rx = _uat_re(cod)
    if rx is None:
        return None
    uats = _uat_judet(cod)
    for camp in (("title", "teaser") if strict else ("title", "teaser", "synthesis")):
        orig = a.get(camp) or ""
        t = _norm_aliniat(orig)
        gasite = []
        for m in rx.finditer(t):
            k = re.sub(" +", " ", m.group(1))
            inainte = t[:m.start()].split()
            prec = inainte[-1] if inainte else ""
            if prec in _JUDET_CUV:
                continue
            locativ = prec in _LOCATIV
            if (strict or camp != "title") and not locativ:
                continue
            afisat = orig[m.start():m.end()]
            if strict and (k in _OMONIME_STRAINE or not afisat[:1].isupper()):
                continue
            gasite.append((locativ, len(k), k, afisat))
        if gasite:
            _loc, _n, k, afisat = max(gasite)
            return k, uats[k], afisat
    return None


def _loc_local(a: dict):
    """(judet, cheie UAT, contur, nume afisat) pentru o stire `local` care numeste o localitate
    din judetul etichetei sau al sursei; altfel None. Doar `local`: la `judetean` judetul E
    subiectul."""
    if a.get("category") != "local":
        return None
    et = _uat_nume(geo.eticheta_copertei(a) or "")
    judete = _harta()
    cod = next((c for c in judete if _uat_nume(geo.eticheta_judet(c)) == et), None)
    if et and not cod:
        return None   # eticheta e deja o localitate (sau altceva): o lasa pe ea
    cod = cod or _judet(a)
    if cod == "BUCURESTI":
        return None
    if not cod:
        # sursa nationala, fara loc in eticheta („LOCAL"): o localitate numita DUPA un cuvant de
        # loc, intr-un singur judet din toata tara; altfel nimic (Afumati IF/DJ ramane ambiguu)
        gasite = [(c, g) for c in judete if c != "BUCURESTI"
                  for g in [_uat_din_text(a, c, strict=True)] if g]
        if len(gasite) != 1:
            return None
        cod, gasit = gasite[0]
        return cod, gasit[0], gasit[1], gasit[2]
    gasit = _uat_din_text(a, cod)
    return (cod, gasit[0], gasit[1], gasit[2]) if gasit else None


# Localitati al caror nume, intr-o sursa care NU e din judetul lor, inseamna aproape mereu
# altceva: o capitala straina sau un prenume. Masurat 2026-10-17 pe ultimele 400 de stiri
# locale/judetene: „Roma" (2 stiri despre Italia -> comuna Roma, BT), „Matei" (actorul Matei
# Dima -> comuna Matei, BN). O sursa din judetul lor le deseneaza in continuare.
_OMONIME_STRAINE = frozenset({"ROMA", "MATEI"})


def _forma_loc(a: dict) -> tuple[str | None, str | None, str]:
    """(judet, contur de localitate sau None, subtitlu) pentru arta unei stiri locale/judetene.

    Forma urmeaza ETICHETA afisata (`geo.eticheta_copertei`), nu alt semnal: cardul care scrie
    „IAȘI" desenează Iasiul. Pana acum silueta venea doar din cheia sursei, deci 13 din 20 de
    carduri locale (masurat pe /local/, 2026-10-17) aratau numele locului langa o cutie goala,
    iar eticheta si forma puteau sa nu spuna acelasi lucru. Riscul de eroare e al etichetei, nu
    unul nou: forma doar il face vizibil, nu il adauga.

    Ordinea, de la sigur la mai putin sigur:
      1. eticheta e un judet -> silueta judetului;
      2. eticheta e o localitate dintr-un singur judet (sau din judetul sursei, la omonime) ->
         conturul UAT-ului, cand localitatea e chiar un UAT; altfel silueta judetului ei;
      3. altfel judetul sursei, ca inainte (`_judet`), cu UAT-ul primariei daca sursa e una.
    La o stire LOCALA, pasul 1 deseneaza UAT-ul resedintei (`geo.RESEDINTE`): „IAȘI" pe /local/
    e orasul; doar /judetean/ pastreaza conturul judetului (sesizarea proprietarului 2026-10-17:
    105 din 159 de carduri locale cu eticheta-judet aratau judetul).
    Subtitlul e judetul cand eticheta e o localitate, si nimic cand eticheta e chiar judetul:
    „LOCAL" sub nume repeta badge-ul cardului (auditul din 2026-10-17, sect. 5.2).
    """
    loc = _loc_local(a)
    if loc:
        jud = geo.eticheta_judet(loc[0]) or ""
        return loc[0], loc[2], "" if _uat_nume(jud) == loc[1] else jud   # „IAȘI" fara „Iași" sub
    et = _eticheta(a).strip()
    cheie = _uat_nume(et)
    sursa = _judet(a)
    cod = d = None
    judete = _harta()
    for c in judete:
        if _uat_nume(geo.eticheta_judet(c)) == cheie:
            cod = c
            break
    if cod and a.get("category") == "local" and cod in geo.RESEDINTE:
        # stire LOCALA cu eticheta = numele judetului si nicio localitate in text: resedinta
        # DOAR cand eticheta o numeste („Iași", „Cluj" -> Cluj-Napoca). „Timiș" nu inseamna
        # Timisoara: acolo ramane judetul, nu un oras ghicit.
        res = _uat_nume(geo.RESEDINTE[cod])
        if res == cheie or res.startswith(cheie + " "):
            d = _uat_judet(cod).get(res) or None
    if not cod and cheie:
        cand = {j for j in geo.judetele_localitatii(cheie) if j in judete}
        if sursa in cand:
            cod = sursa
        elif cheie in _OMONIME_STRAINE:
            pass   # „Roma" dintr-o sursa nationala e Italia, nu comuna din Botosani
        elif len(cand) == 1:
            cod = next(iter(cand))
        if cod:
            uat_k = _UAT_ALIASES.get((cod, cheie), cheie)
            d = _uat_judet(cod).get(uat_k) or None
    if not cod and sursa:
        cod, d = sursa, _uat_path(a, sursa)
    if not cod:
        return None, None, ""
    jud = geo.eticheta_judet(cod) or ""
    sub = "" if _uat_nume(jud) == cheie else jud
    return cod, d, sub


def _harta() -> dict:
    """`{cod judet: path SVG}`. Citit o data si tinut pe modul — randam mii de imagini per rulare.

    Orice esec de citire da `{}`, nu exceptie: coperta cade pe template-urile vechi. Un fisier
    de date lipsa nu are voie sa opreasca pipeline-ul (§7 — mai bine sobru decat stricat).
    """
    global _HARTA
    if _HARTA is None:
        try:
            with open(_HARTA_PATH, encoding="utf-8") as f:
                _HARTA = json.load(f).get("judete") or {}
        except (OSError, ValueError):
            _HARTA = {}
    return _HARTA


def _bbox(d: str):
    """Cutia de incadrare a unui path. Fisierul foloseste DOAR M/L/Z (verificat pe toate cele 42),
    deci numerele sunt perechi x,y in ordine si nu e nevoie de un parser de path."""
    n = [float(x) for x in _NUM.findall(d)]
    if len(n) < 4:
        return None
    xs, ys = n[0::2], n[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def _silueta(cod: str | None, latime: float, inaltime: float, culoare: str, op: float) -> str:
    """SVG cu judetul scalat sa umple cutia data, pastrand proportia. "" cand lipseste geometria.

    Silueta intra INTREAGA in cutie: un judet taiat de margine nu se mai citeste ca judet, ci ca
    o pata (masurat vizual 2026-09-04, prima varianta o ancora la -110px si o taia pe trei parti).
    Judetele au forme foarte diferite (Constanta e alungita, Ilfov e compact), deci se scaleaza
    dupa bbox-ul PROPRIU, nu dupa viewbox-ul comun al tarii — altfel Ilfov ar aparea ca un punct.
    Grosimea conturului se imparte la scara, ca sa ramana constanta in pixeli pe toate judetele.
    """
    d = _harta().get(cod or "")
    return _silueta_d(d, latime, inaltime, culoare, op)


def _silueta_d(d: str | None, latime: float, inaltime: float, culoare: str, op: float,
               contur_op: float = .5) -> str:
    """Ca `_silueta`, pentru un path dat (judet sau localitate)."""
    b = _bbox(d) if d else None
    if not b:
        return ""
    x0, y0, x1, y1 = b
    lw, lh = max(x1 - x0, 0.01), max(y1 - y0, 0.01)
    s = min(latime / lw, inaltime / lh)
    tx, ty = (latime - lw * s) / 2 - x0 * s, (inaltime - lh * s) / 2 - y0 * s
    return (f'<svg width="{latime:.0f}" height="{inaltime:.0f}" '
            f'viewBox="0 0 {latime:.0f} {inaltime:.0f}" aria-hidden="true" focusable="false">'
            f'<g transform="translate({tx:.2f} {ty:.2f}) scale({s:.4f})">'
            f'<path d="{d}" fill="{culoare}" fill-opacity="{op}" stroke="{GOLD}" '
            f'stroke-opacity="{contur_op}" stroke-width="{2.2 / s:.2f}" stroke-linejoin="round"/>'
            f'</g></svg>')


def _judet(a: dict) -> str | None:
    """Codul judetului pe care coperta il poate desena, sau None.

    DOAR din cheia sursei (`geo.judet_sursa`), care il codeaza in clar (`pl_vrancea_...`, `cj_cluj`)
    — determinist, fara euristica. Titlul e refuzat deliberat ca sursa: o stire locala poate numi
    alt judet decat cel despre care e vorba, iar o silueta GRESITA e mai rea decat niciuna (§7).
    `regional` e exclus din acelasi motiv: acopera mai multe judete, deci oricare ar fi o minciuna.
    Masurat 2026-09-04 pe `data/articles.json`: 2.923 din cele 5.264 de articole cu axa geografica.
    """
    if (a.get("category") or "") not in ("local", "judetean"):
        return None
    cod = geo.judet_sursa(a.get("source"))
    return cod if cod and cod in _harta() else None


def _sub_harta(a: dict, cod: str) -> str:
    """Sub eticheta sta JUDETUL, nu categoria: el explica silueta si adauga ceva ce cardul nu are.
    Cade pe categorie cand eticheta E deja judetul — „CLUJ / CLUJ" n-ar spune nimic in plus.

    NU e inclusa in `gen_images._semnatura()`, si asta e deliberat: semnatura decide ce imagine se
    REGENEREAZA, iar adaugarea judetului acolo ar invalida-o pentru toate cele ~2.900 de articole
    locale deodata. Exact regenerarea in masa refuzata de proprietar (`IZZ-0163`) si exact modul in
    care `IZZ-0162` era pe cale sa stearga ~8.900 de imagini intr-o rulare. Consecinta acceptata:
    silueta apare pe copertile generate DE ACUM INCOLO, nu retroactiv; `FORCE_REGEN=1` le aduce
    pe cele vechi cand proprietarul decide asta.
    """
    nume = geo.eticheta_judet(cod) or ""
    return nume if nume.strip().lower() != _eticheta(a).strip().lower() else _subtitlu(a)


def _t_harta(a, acc, bg, k):
    """Silueta reala a judetului in dreapta, tipografia in stanga, in limbajul reproiectarii
    din 2026-09-06: bara de sus cu data si filet auriu, eticheta treptata, filet inline la
    subtitlu, bara de jos. Se alege doar cand judetul e cunoscut (vezi `_judet`).

    Alinierea la limbajul ala NU e cosmetica: dupa merge-ul cu main, un `_t_harta` ramas in
    stilul vechi ar fi dat articolelor locale exact coperta criticata acolo ca „~80% spatiu
    alb", pe langa carduri care poarta data. Latimea tipografiei e plafonata la 520px (fata de
    660 la `editorial`), ca numele lungi sa nu intre peste silueta (masurat: la 520px si 104px, „FLOREȘTI"
    ajungea la 14px de ea).
    """
    cod, d, sb = _forma_loc(a)
    et = _eticheta(a)
    et_px = _et_px(et, ((8, 92), (13, 76), (18, 62), (99, 48)), k)
    # Fara data (cerere proprietar 2026-10-17: pe local/judetean ramane forma locului) si cu
    # forma in AUR, nu in culoarea textului: aceeasi compozitie ca arta din pagina (`.art--geo`).
    acc, bg = GEO_INK, GEO_BG
    forma = _silueta_d(d or _harta().get(cod or ""), 330 * k, 300 * k, GEO_AUR, 1, contur_op=1)
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;right:{40 * k:.0f}px;top:{104 * k:.0f}px;'
        f'bottom:{72 * k:.0f}px;display:flex;align-items:center;line-height:0">'
        f'{forma}</div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;right:{56 * k:.0f}px;top:{30 * k:.0f}px;'
        f'display:flex;justify-content:space-between;align-items:baseline">'
        f'<span class="marca" style="position:static;font-size:{15 * k:.0f}px;opacity:.65">izz.ro</span></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;right:{56 * k:.0f}px;top:{68 * k:.0f}px;'
        f'height:{3 * k:.0f}px;background:{GOLD}"></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{92 * k:.0f}px;bottom:{96 * k:.0f}px;'
        f'display:flex;flex-direction:column;justify-content:center;max-width:{470 * k:.0f}px">'
        f'<div class="eticheta" style="font-size:{et_px}px;letter-spacing:{2 * k:.0f}px;'
        f'line-height:1.04">{et}</div>{_rand_sub(sb, k)}</div>'
        f'<div class="grain"></div></div>'
    )


_TEMPLATES = [_t_editorial, _t_inversat, _t_banda, _t_arc]
# Numele compozitiilor, in ACEEASI ordine: `stil_inline` le trimite in clasa CSS
# `art--<nume>`, iar `build_html(sablon=...)` le cauta dupa nume. Perechea e verificata
# imediat mai jos, nu prin convenite: desincronizata, ar da tacut alta compozitie decat
# arata rasterul pentru acelasi articol.
_NUME_TEMPLATE = ("editorial", "inversat", "banda", "arc")
assert len(_NUME_TEMPLATE) == len(_TEMPLATES)


def _tile_xt_yt(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Coordonatele FRACTIONARE de dala Web Mercator pentru (lat, lon)."""
    n = 2 ** z
    xt = (lon + 180) / 360 * n
    lat_r = math.radians(lat)
    yt = (1 - math.log(math.tan(lat_r) + 1 / math.cos(lat_r)) / math.pi) / 2 * n
    return xt, yt


def _t_cutremur(a, ch, acc, bg, k):
    """Coperta din date: harta OSM cu epicentrul (sursa EMSC) si panou editorial.

    Dalile vin de la tile.openstreetmap.org randate de Chromium in Actions
    (atribuirea obligatorie e tiparita pe imagine). Epicentrul cade la ~62% din
    latimea hartii, cu inele aurii concentrice — figura intreaga e geometrica,
    nu figurativa (regula din docstringul modulului).
    """
    et = ch.get("loc") or _eticheta(a)
    dt = _data_copertei(a)
    mag_ro = f'M {ch["mag"]:.1f}'.replace(".", ",")
    panel_w = 300
    cw = ART_W - panel_w
    epi_x, epi_y = (panel_w + int(cw * 0.62)) * k, int(ART_H * 0.5) * k
    xt, yt = _tile_xt_yt(ch["lat"], ch["lon"], 8)
    x0, y0 = int(xt) - 1, int(yt) - 1
    px, py = (xt - x0) * 256, (yt - y0) * 256
    grid_left, grid_top = epi_x - px * k, epi_y - py * k
    dale = "".join(
        f'<img src="https://tile.openstreetmap.org/8/{x0 + c}/{y0 + r}.png" '
        f'style="position:absolute;left:{grid_left + c * 256 * k:.0f}px;'
        f'top:{grid_top + r * 256 * k:.0f}px;width:{256 * k:.0f}px;height:{256 * k:.0f}px;'
        f'filter:grayscale(1) sepia(.14) brightness(1.05) contrast(.92)">'
        for c in range(4) for r in range(3))
    inele = "".join(
        f'<div style="position:absolute;left:{epi_x - r * k:.0f}px;top:{epi_y - r * k:.0f}px;'
        f'width:{2 * r * k:.0f}px;height:{2 * r * k:.0f}px;border-radius:50%;'
        f'border:{3 * k:.0f}px solid {GOLD};opacity:{op}"></div>'
        for r, op in ((52, ".9"), (34, ".65"), (18, "1")))
    data_txt = f'{dt["zi_n"]} {dt["luna"]} {dt["an"]}' if dt else ""
    adanc = f' · adâncime {ch["adancime"]} km' if ch.get("adancime") else ""
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;left:0;top:0;bottom:0;width:{panel_w * k:.0f}px;'
        f'background:{bg}"></div>{dale}{inele}'
        f'<div style="position:absolute;left:{epi_x - 9 * k:.0f}px;top:{epi_y - 9 * k:.0f}px;'
        f'width:{18 * k:.0f}px;height:{18 * k:.0f}px;border-radius:50%;background:{GOLD};'
        f'outline:{3 * k:.0f}px solid {bg}"></div>'
        f'<div style="position:absolute;left:{panel_w * k:.0f}px;top:0;bottom:0;'
        f'width:{3 * k:.0f}px;background:{GOLD}"></div>'
        f'<div style="position:absolute;left:{44 * k:.0f}px;top:{52 * k:.0f}px">'
        f'<div style="width:{96 * k:.0f}px;height:{3 * k:.0f}px;background:{GOLD}"></div>'
        f'<div class="eticheta" style="font-size:{40 * k:.0f}px;margin-top:{26 * k:.0f}px">{et}</div>'
        f'<div class="sub" style="margin-top:{10 * k:.0f}px">CUTREMUR</div></div>'
        f'<div style="position:absolute;left:{44 * k:.0f}px;bottom:{96 * k:.0f}px;line-height:1">'
        f'<div style="font-weight:800;font-size:{84 * k:.0f}px;color:{acc}">{mag_ro}</div>'
        f'<div style="font-weight:800;font-size:{16 * k:.0f}px;opacity:.7;margin-top:{10 * k:.0f}px">'
        f'{data_txt}{adanc}</div></div>'
        f'<div class="marca" style="left:{44 * k:.0f}px;bottom:{34 * k:.0f}px">izz.ro</div>'
        f'<div style="position:absolute;right:{12 * k:.0f}px;bottom:{10 * k:.0f}px;'
        f'background:{bg};opacity:.85;padding:{4 * k:.0f}px {8 * k:.0f}px">'
        f'<span class="marca" style="position:static;opacity:.65">'
        f'Hartă © OpenStreetMap · Seisme: EMSC</span></div>'
        f'<div class="grain"></div></div>'
    )


def _t_meteo(a, ch, acc, bg, k):
    """Coperta din date: prognoza pe 7 zile pentru localitatea stirii.

    Apare doar cand `eventdata.attach` a atasat `event_chart` (fail-safe la
    sursa: datele vin din api.open-meteo.com, etichetate pe imagine). Cifrele
    NU se recomputa aici — desenam exact ce e in stare.
    """
    zile = ch["zile"]
    lo = min(z["min"] for z in zile) - 2
    hi = max(z["max"] for z in zile) + 2
    x0, x1, y0, y1 = 350 * k, 920 * k, 150 * k, 390 * k
    step = (x1 - x0) / len(zile)
    bw = step * 0.5
    cols = []
    for i, z in enumerate(zile):
        cx = x0 + (i + .5) * step
        hmax = (z["max"] - lo) / (hi - lo) * (y1 - y0)
        hmin = (z["min"] - lo) / (hi - lo) * (y1 - y0)
        cols.append(
            f'<div style="position:absolute;left:{cx - bw / 2:.0f}px;width:{bw:.0f}px;'
            f'top:{y1 - hmax:.0f}px;height:{hmax - hmin:.0f}px;background:{GOLD};'
            f'border-radius:{9 * k:.0f}px"></div>'
            f'<div style="position:absolute;left:{cx:.0f}px;top:{y1 - hmax - 30 * k:.0f}px;'
            f'transform:translateX(-50%);font-weight:800;font-size:{22 * k:.0f}px">{z["max"]}°</div>'
            f'<div style="position:absolute;left:{cx:.0f}px;top:{y1 - hmin + 6 * k:.0f}px;'
            f'transform:translateX(-50%);font-weight:800;font-size:{15 * k:.0f}px;'
            f'opacity:.5">{z["min"]}°</div>'
            f'<div style="position:absolute;left:{cx:.0f}px;top:{y1 + 16 * k:.0f}px;'
            f'transform:translateX(-50%);font-weight:800;font-size:{20 * k:.0f}px">{z["lit"]}</div>'
            f'<div style="position:absolute;left:{cx:.0f}px;top:{y1 + 42 * k:.0f}px;'
            f'transform:translateX(-50%);font-weight:800;font-size:{13 * k:.0f}px;'
            f'opacity:.5">{z["zi"]}</div>')
    return (
        f'<div class="stage" style="background:{bg};color:{acc}">'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{56 * k:.0f}px;'
        f'width:{int(120 * k)}px" class="filet"></div>'
        f'<div style="position:absolute;left:{56 * k:.0f}px;top:{78 * k:.0f}px">'
        f'<div class="eticheta">{ch.get("localitate") or _eticheta(a)}</div>'
        f'<div class="sub">Prognoză · 7 zile</div></div>'
        f'<div style="position:absolute;left:{x0 - 10 * k:.0f}px;top:{y1 + 4 * k:.0f}px;'
        f'width:{x1 - x0 + 10 * k:.0f}px;height:{2 * k:.0f}px;opacity:.25;background:{acc}"></div>'
        f'{"".join(cols)}'
        f'<div class="marca" style="left:{56 * k:.0f}px;bottom:{44 * k:.0f}px">izz.ro</div>'
        f'<div class="marca" style="right:{20 * k:.0f}px;bottom:{28 * k:.0f}px">'
        f'Sursa datelor: {ch.get("sursa") or "open-meteo.com"}</div>'
        f'<div class="grain"></div></div>'
    )


def _seed(a: dict) -> bytes:
    """Semintele de compozitie ale articolului `a` — sursa unica pentru raster si pentru
    arta desenata in pagina.

    UN SINGUR LOC, fiindca e o invarianta: `build_html` si `stil_inline` TREBUIE sa aleaga
    aceeasi paleta si acelasi sablon pentru acelasi articol, altfel og:image-ul arata altfel
    decat pagina pe care o anunta. Cu doua copii ale expresiei, invarianta tinea prin
    coincidenta (`tests/test_arta_inline.py` o verifica — dar un test prinde, nu previne).

    SHA-256, nu SHA-1, si nu din superstitie. Aici digestul nu apara nimic: din el ies un
    index de paleta si unul de sablon, deci o coliziune inseamna „doua stiri seamana", nu o
    semnatura falsificata. Prima incercare a fost tocmai asta, scrisa ca `# nosemgrep` cu
    justificarea alaturi — si a esuat MASURAT: semgrep chiar recunoaste suprimarea (SARIF:
    `suppressions: [{kind: inSource}]`, constatarea iese din numarul de blocking), dar
    pastreaza rezultatul in SARIF, iar GitHub ridica alerta oricum si botul o re-posteaza pe
    PR la fiecare atingere a liniei. Reparatia adevarata e in poarta care nu citeste
    `suppressions` — cale protejata (§10), deci nu a mea (IZZ-0316). Ce ramane sub controlul
    codului e algoritmul, iar aici nu costa nimic sa fie cel pe care nimeni nu-l discuta.

    Ce a costat schimbarea, ca sa nu se re-deschida: semintele noi remixeaza paletele si
    sabloanele, deci copertile `media/<aid>.c.jpg` desenate inainte nu se mai potrivesc cu
    arta din pagina. Tranzitoriu si autovindecator: fereastra og e de ~1.200 de articole
    (~2 zile), iar `tools/gen_images.py` prune-uieste copertile iesite din ea si le deseneaza
    din nou pe cele intrate. Dupa o rotatie completa a ferestrei, nimic nu mai difera.

    `art_id()` de mai jos ramane pe SHA-1 DELIBERAT: acolo digestul e NUMELE FISIERULUI din
    `media/`. Schimbat, ar redenumi peste 12.000 de fisiere comise si ar rupe fiecare imagine
    deja publicata. Alt uz, alt calcul — nu-l „repara" la pachet cu asta.
    """
    return hashlib.sha256((a.get("title") or "x").encode()).digest()


def build_html(a: dict, cover: bool = False, sablon: str | None = None) -> str:
    """HTML pentru imaginea articolului. cover=True -> 1200x630 (og); altfel 960x504 (banner).

    Păstrează paritatea strictă cu stilul inline de pe card și permalink.
    """
    s = a.get("art_style") or stil_inline(a)
    acc, bg = _PALETE[s["pal"]]
    w, h = (COVER_W, COVER_H) if cover else (ART_W, ART_H)
    ch = a.get("event_chart") or {}
    if ch.get("tip") == "meteo" and ch.get("zile"):
        body = _t_meteo(a, ch, acc, bg, w / ART_W)
    elif ch.get("tip") == "cutremur" and ch.get("lat") is not None:
        body = _t_cutremur(a, ch, acc, bg, w / ART_W)
    elif sablon:
        body = _TEMPLATES[_NUME_TEMPLATE.index(sablon)](a, acc, bg, w / ART_W)
    elif (a.get("category") or "") in _GEO_CALM:
        body = _t_harta(a, acc, bg, w / ART_W)
    else:
        tpl_name = s.get("tpl") if s.get("tpl") in _NUME_TEMPLATE else _NUME_TEMPLATE[_seed(a)[4] % len(_NUME_TEMPLATE)]
        body = _TEMPLATES[_NUME_TEMPLATE.index(tpl_name)](a, acc, bg, w / ART_W)
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{_base_css(w, h)}</style></head>"
            f"<body>{body}</body></html>")


def art_id(a: dict) -> str:
    """ID stabil (din URL/titlu) — numele imaginii comise, independent de slug-ul de render."""
    key = a.get("url") or a.get("original_link") or a.get("title") or ""
    return hashlib.sha1(key.encode()).hexdigest()[:16]


# ---- arta DESENATA IN PAGINA (Workers Free, 2026-09-09) --------------------
# Compozitiile de mai sus sunt tipografie si geometrie: fond plat, eticheta majuscula,
# filete aurii, cercuri, cifra zilei. Nimic figurativ, nimic fotografic. Un browser le
# deseneaza direct, vectorial, fara sa descarce 960x504 de pixeli — deci pe planul gratuit
# Cloudflare (20.000 de fisiere/versiune) nu mai are rost sa existe fisierul.
#
# Ce intoarce `stil_inline` NU e HTML: e DESCRIEREA compozitiei. Culorile si marimile stau
# in `static/styles.css` (§8: template-urile nu hardcodeaza culori), iar `templates/_art.html`
# le pune pe DOM. Semintele sunt aceleasi ca in `build_html`, deci un articol pastreaza exact
# compozitia si paleta pe care le avea ca raster. (`_NUME_TEMPLATE` sta langa `_TEMPLATES`.)
#
# Praguri WEB, calibrate 2026-10-01 pe metricile reale ale Playfair 800 (sonda
# notes/sonda_latime_etichete_2026-10-01.py): cel mai lat cuvant simplu al fiecarei
# trepte trebuie sa incapa pe un singur rand in coloana oricarei compozitii. Diverg de
# tabelele raster `_et_px` (8/13/18) INTENTIONAT: rasterul lasa cuvintele prea lungi sa
# depaseasca incet caseta (nu le taie niciodata), pe web insa `overflow-wrap: anywhere`
# taie prin cuvant („DÂMBOVIȚ / A”), deci pragurile web sunt mai stranse. Coeficientii
# per treapta si per compozitie stau in `static/styles.css`, langa `.art-label`.
_ET_TREPTE = (8, 11, 14)


def _treapta_eticheta(et: str) -> int:
    s = (et or "").strip()
    if not s:
        return 0
    cuvinte = s.split()
    max_w = max(len(c) for c in cuvinte) if cuvinte else len(s)
    total_len = len(s)
    criteriu = max(max_w, int(total_len * 0.65))
    for i, plafon in enumerate(_ET_TREPTE):
        if criteriu <= plafon:
            return i
    return len(_ET_TREPTE)


def stil_inline(a: dict, folosite: set[tuple[str, int, str]] | None = None) -> dict:
    """Descrierea artei desenate in pagina pentru `a` (compozitie, paleta, texte, data, harta/portret/scena 3D)."""
    # Forțare randare full-bleed când articolul dispune de o fotografie reală validă în 'image_url'
    img_url = (a.get("image_url") or "").strip()
    if img_url and img_url.startswith(("http://", "https://", "/")):
        return {
            "tpl": "fullbleed",
            "pal": 0,
            "eticheta": "",
            "sub": "",
            "treapta": 0,
            "data": None,
            "full_bleed": True,
            "image_url": img_url,
        }

    seed = _seed(a)
    et = _eticheta(a)
    cat = (a.get("category") or "").strip()
    # Local/judetean: forma si subtitlul urmeaza eticheta afisata (`_forma_loc`).
    geo_cat = cat in _GEO_CALM
    if geo_cat:
        cod, d, sub = _forma_loc(a)
        harta = _harta_inline(cod, d) if cod else None
    else:
        sub, harta = _subtitlu(a), None

    geo = geo_cat
    portret = None if (harta or geo) else _portret_card(a)
    callout = None if geo else _cifra_cheie(a.get("title") or "")

    titlu = (a.get("title") or "").strip()
    sumar = extrage_sumar_articol(a)
    from generator.art_generativ import (
        _PALETE_DOMENIU,
        _MOTIVE_DOMENIU,
        clasifica_domeniu,
        genereaza_scena_generativa,
    )
    domeniu = str(clasifica_domeniu(title=titlu, summary=sumar, category=cat))

    templates = ("arc",) if geo else _NUME_TEMPLATE
    palettes = _PALETE_DOMENIU.get(domeniu, (0, 1, 2, 3, 4, 5))
    motifs = _MOTIVE_DOMENIU.get(domeniu, ("warm_geometry",))

    offset_tpl = seed[4] % len(templates)
    offset_pal = seed[0] % len(palettes)
    offset_mot = seed[2] % len(motifs)

    ales_tpl = templates[offset_tpl]
    ales_pal = palettes[offset_pal]
    ales_mot = motifs[offset_mot]

    if folosite is not None and not (harta or portret):
        gasit = False
        for i in range(len(templates)):
            t_cand = templates[(offset_tpl + i) % len(templates)]
            for j in range(len(palettes)):
                p_cand = palettes[(offset_pal + j) % len(palettes)]
                for k in range(len(motifs)):
                    m_cand = motifs[(offset_mot + k) % len(motifs)]
                    if (t_cand, p_cand, m_cand) not in folosite:
                        ales_tpl, ales_pal, ales_mot = t_cand, p_cand, m_cand
                        gasit = True
                        break
                if gasit:
                    break
            if gasit:
                break

    res = {
        "tpl": ales_tpl,
        "pal": ales_pal,
        "eticheta": et,
        "sub": sub,
        "treapta": _treapta_eticheta(et),
        "data": None if geo else _data_copertei(a),
    }
    if callout:
        res["callout"] = callout
        res["treapta_callout"] = _treapta_callout(callout)
    if geo:
        res["geo"] = True
    if harta:
        res["harta"] = harta
    elif portret:
        res["portret"] = portret
    else:
        res["scena_3d"] = genereaza_scena_generativa(
            a, seed, title=titlu, category=cat, summary=sumar, stil_impus=ales_mot
        )
    return res


def aloca_stiluri_lista(articles: list[dict], limit: int = 12) -> None:
    """Alocă stiluri în ordinea vizuală a listei și garantează că primele `limit` (12)
    carduri care folosesc artă generată au triplete (template, paletă, motiv) unice.
    Fotografiile reale nu consumă o tripletă de artă.
    """
    folosite: set[tuple[str, int, str]] = set()
    for idx, a in enumerate(articles):
        has_real_photo = bool(a.get("art_path") or a.get("photo_path") or a.get("image_url"))
        track_unicitate = (idx < limit) and not has_real_photo
        st = stil_inline(a, folosite=folosite if track_unicitate else None)
        a["art_style"] = st
        if track_unicitate and st and not st.get("full_bleed"):
            motiv = st.get("scena_3d", {}).get("stil") or ("harta" if st.get("harta") else ("portret" if st.get("portret") else "default"))
            folosite.add((st["tpl"], st["pal"], motiv))


# Categoriile cu compozitia calma (`.art--geo`). Aceleasi doua ca la `_judet`: sunt stirile
# a caror imagine spune UNDE, nu ziua.
_GEO_CALM = frozenset({"local", "judetean"})
