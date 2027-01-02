"""Felia (a) retentie, trasa 1: clasificare public/privat + anonimizare la randare."""
from generator import anonimizare, render


def _art(nume, titlu, teaser, judet="CJ", data="2026-12-01T10:00:00+00:00", **extra):
    a = {
        "title": titlu, "display_title": titlu, "teaser": teaser, "synthesis": "",
        "category": "local", "model": "B", "judet": judet, "published": data,
        "entities": [nume] if nume else [],
    }
    a.update(extra)
    return a


def _serie(nume, n=5, intinde_zile=100, sensibil=False):
    articole = []
    for i in range(n):
        zi = 1 + (intinde_zile * i // max(n - 1, 1))
        data = f"2026-{(zi // 28) + 1:02d}-{(zi % 28) + 1:02d}T10:00:00+00:00"
        teaser = "Un minor a fost audiat de procurori." if sensibil and i == 2 else "Context neutru despre persoana."
        articole.append(_art(nume, f"Știre despre {nume} ({i})", teaser, data=data))
    return articole


def test_persoana_privata_in_context_penal_se_anonimizeaza():
    a = _art("Ion Popescu", "Ion Popescu, reținut pentru agresiune în Cluj",
             "Ion Popescu a fost reținut de polițiști după incident.")
    idx = anonimizare.index_persoane([a])
    p = anonimizare.pregateste_articol(a, idx)
    assert p["_anonimizat_privat"] is True
    assert "Popescu" not in p["title"] and "Popescu" not in p["teaser"]
    assert "I. P." in p["title"]


def test_public_prin_frecventa_fara_semnale():
    # Idx construit pe productie include SI articolul curent (revizia seq 7560
    # obs. (a)); contextul penal vine din „anchetata/dosar penal", fara semnal
    # sensibil (fara arest/retinut/acuzat in titlu sau teaser).
    seria = _serie("Maria Ionescu")
    a = _art("Maria Ionescu", "Maria Ionescu, anchetată în dosar penal pentru furt",
             "Maria Ionescu este anchetată de procurori.")
    idx = anonimizare.index_persoane(seria + [a])
    p = anonimizare.pregateste_articol(a, idx)
    assert "_anonimizat_privat" not in p
    assert "Maria Ionescu" in p["title"]


def test_semnal_sensibil_in_seria_calificanta_taie_publicul():
    seria = _serie("Maria Ionescu", sensibil=True)
    a = _art("Maria Ionescu", "Maria Ionescu, anchetată în dosar penal pentru furt",
             "Maria Ionescu este anchetată de procurori.")
    idx = anonimizare.index_persoane(seria + [a])
    p = anonimizare.pregateste_articol(a, idx)
    assert p.get("_anonimizat_privat") is True


def test_rol_public_trece_dar_minorul_taie_tot():
    idx = anonimizare.index_persoane([])
    # Revizia seq 7560 pct. 1: rolul public NU trece peste semnalul sensibil
    # obisnuit (retinut) — primarul retinut ramane privat si e anonimizat.
    a_primar_retinut = _art("Ion Popescu", "Primarul Ion Popescu, reținut pentru corupție",
                            "Ion Popescu este cercetat de DNA.")
    assert anonimizare.pregateste_articol(a_primar_retinut, idx).get("_anonimizat_privat") is True
    # Cazul pozitiv separat: primar in context penal fara niciun semnal
    # sensibil (anchetat pentru furt) ramane public, cu numele integral.
    a_primar_neutru = _art("Ion Popescu", "Primarul Ion Popescu, anchetat în dosar penal pentru furt",
                           "Ion Popescu este anchetat de procurori.")
    assert "_anonimizat_privat" not in anonimizare.pregateste_articol(a_primar_neutru, idx)
    a_minor = _art("Ion Popescu", "Primarul Ion Popescu, anchetat după ce un minor a fost rănit",
                   "Ion Popescu apare în anchetă.")
    assert anonimizare.pregateste_articol(a_minor, idx).get("_anonimizat_privat") is True


def test_omonimia_cade_pe_privat_in_cheie_separata():
    seria = _serie("Ion Popescu")
    for a in seria:
        a["judet"] = "AB"
    idx = anonimizare.index_persoane(seria)
    a_alt_judet = _art("Ion Popescu", "Ion Popescu a fost reținut pentru furt",
                       "Ion Popescu este cercetat.", judet="CJ")
    p = anonimizare.pregateste_articol(a_alt_judet, idx)
    assert p.get("_anonimizat_privat") is True


def test_slug_cu_initiala_diacritica_ramane_ascii():
    # Regresie html-gate (15.12.2026): initiala Ș bruta in slug pica
    # validarea editoriala PATH_RE ([a-z0-9-]) si oprea toata randarea.
    a = _art("Ana Ștefănescu", "Ana Ștefănescu, reținută pentru furt",
             "Ana Ștefănescu a fost reținută de polițiști.",
             slug="ana-stefanescu-retinuta-pentru-furt")
    idx = anonimizare.index_persoane([a])
    p = anonimizare.pregateste_articol(a, idx)
    assert p["slug"] == "a-s-retinuta-pentru-furt"
    assert "tefănescu" not in p["slug"] and "Ștefănescu" not in p["title"]


def test_initiale_si_varianta_fara_diacritice():
    assert anonimizare._initiale("Maria Elena Ionescu") == "M. E. I."
    text = "ana stefanescu a fost retinuta"
    assert anonimizare.anonimizeaza_text(text, "Ana Ștefănescu") == "A. Ș. a fost retinuta"


def test_zero_hit_in_html_randat():
    a = _art("Ion Popescu", "Bărbat reținut pentru agresiune în Cluj",
             "Ion Popescu a fost reținut de polițiști după incident.",
             slug="ion-popescu-retinut-pentru-agresiune-in-cluj", source_name="Sursa A",
             original_link="https://example.test/a", published_human="1 decembrie 2026",
             sources=[{"name": "Sursa A", "url": "https://example.test/a"}],
             first_source="Sursa A", anunt_fara_corp=False, ai_generat=False,
             art_path=None, art_webp=None, lead_credit=None)
    idx = anonimizare.index_persoane([a])
    p = anonimizare.pregateste_articol(a, idx)
    html = render._env().get_template("article.html").render(**render._base_ctx(
        "/local/test-anonimizare/", a=p, active_cat="local",
        topics=[], people=[], related=[]))
    assert "Popescu" not in html
    assert "I. P." in html
    # Slug-ul (drumul URL-ului, deci sitemap si feed, care deriva din el)
    # nu contine numele integral la articolele anonimizate.
    assert "popescu" not in p["slug"]
    assert p["slug"] == "i-p-retinut-pentru-agresiune-in-cluj"
    # Sitemap si feed-urile deriva din slug + titlu (render.py le construieste
    # din aceleasi copii pregatite): suprafetele lor sunt curate prin slug.
    cale_sitemap = f"https://izz.ro/local/{p['slug']}/"
    assert "popescu" not in cale_sitemap
    assert "Popescu" not in p["title"]  # titlul de item in feed


# --- Tranșa 2: treptele de retenție (decizia Fable, consult Arena 4/4) ---

def test_gravitatea_e_monotona_pe_semnal_major():
    # Fail-safe: un semnal major NU poate fi „ridicat" de contextul penal.
    # „minor" + „reținut" rămâne grav; inversul ar fi o scăpare.
    a = _art("Ion Popescu", "Bărbat reținut după ce un minor a fost rănit",
             "Ion Popescu a fost reținut; un minor e implicat.")
    assert anonimizare.classify_gravity(a) == anonimizare.GRAVITATE_GRAV
    a2 = _art("Ion Popescu", "Profesor reținut pentru agresiune sexuală asupra unui elev",
              "Ion Popescu e acuzat de agresiune sexuala.")
    assert anonimizare.classify_gravity(a2) == anonimizare.GRAVITATE_GRAV


def test_gravitatea_mediu_pe_context_penal_fara_semnal_major():
    a = _art("Ion Popescu", "Ion Popescu, reținut pentru furt",
             "Ion Popescu a fost reținut de polițiști.")
    assert anonimizare.classify_gravity(a) == anonimizare.GRAVITATE_MEDIU


def test_gravitatea_public_fara_semnal():
    a = _art(None, "Anunț important: întrerupere temporară a energiei electrice",
             "Detalii pe sursa.")
    assert anonimizare.classify_gravity(a) == anonimizare.GRAVITATE_PUBLIC


def test_gravitatea_nu_foloseste_semnale_noi():
    # Decizia Fable: „SEMNALE_MAJORE neschimbat; fără semnale text noi în T2".
    # Un spec despre cărți nu are semnal de retenție.
    a = _art(None, "Despre Legea lui Unu și Alien Mind", "Text despre cărți.")
    assert anonimizare.classify_gravity(a) == anonimizare.GRAVITATE_PUBLIC


def test_motivele_sunt_coduri_interne():
    a = _art("Ion Popescu", "Un minor a fost rănit", "Text.")
    motive = anonimizare.motive_gravitate(a)
    assert any(m.startswith("SEMNAL_MAJOR:") for m in motive)
    assert all(" " not in m for m in motive)


def test_slugul_nu_se_generaza_la_randare():
    # Decizia Fable: slug-ul opac se generează la BUILD, nu la randare. `pregateste_articol`
    # rămâne exact tranșa 1: doar inițialele, fără slug HMAC, fără flaguri de tier.
    a = _art("Ion Popescu", "Bărbat reținut după ce un minor a fost rănit",
             "Ion Popescu a fost reținut.", slug="ion-popescu-retinut")
    idx = anonimizare.index_persoane([a])
    p = anonimizare.pregateste_articol(a, idx)
    assert p["slug"] == "i-p-retinut"
    assert "_410_gone" not in p and "_orphan_push" not in p and "_gravitate" not in p
