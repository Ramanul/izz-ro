"""„Ce s-a întâmplat azi" pune în față subiectele despre care au scris mai multe publicații.

Măsurat 2026-12-23: cronologic, prima pagină deschidea cu pachetele de Revelion ale unui hotel,
iar asumarea bugetului pe 2027 nu apărea deloc.
"""
from datetime import datetime

from generator import render
from generator.select import dupa_acoperire


def _a(titlu, ora, sursa, entitati, categorie="politic"):
    return {"title": titlu, "slug": titlu.lower(), "category": categorie, "model": "B",
            "url": f"https://{sursa}/{titlu.lower()}", "original_link": f"https://{sursa}/{titlu.lower()}",
            "source_name": sursa, "published": f"2026-12-23T{ora}:00+00:00", "entities": entitati}


def _titluri(articole, **k):
    return [a["title"] for a in dupa_acoperire(articole, **k)]


def test_subiectul_cu_mai_multe_publicatii_trece_inaintea_celui_mai_nou():
    articole = [
        _a("Hotel", "12:00", "a.ro", ["Halep", "Poiana"], "local"),
        _a("Buget-1", "10:00", "b.ro", ["Guvern", "Niculescu"]),
        _a("Buget-2", "09:00", "c.ro", ["Guvern", "Niculescu"]),
    ]
    assert _titluri(articole) == ["Buget-1", "Hotel", "Buget-2"], (
        "din subiectul acoperit vine intai o singura stire, iar a doua ramane la coada, nu dispare")


def test_din_acelasi_subiect_vine_intai_stirea_cu_mai_multe_surse():
    una = _a("Una", "12:00", "a.ro", ["Guvern", "Niculescu"])
    multe = _a("Multe", "09:00", "b.ro", ["Guvern", "Niculescu"])
    multe["sources"] = [{"url": "https://b.ro/x"}, {"url": "https://c.ro/x"}]
    assert _titluri([una, multe]) == ["Multe", "Una"]


def test_doua_entitati_largi_nu_fac_un_subiect():
    """Pe 2026-12-20, 15 stiri diferite despre Rusia si Ucraina treceau drept una singura."""
    arhiva = [_a(f"V{i}", "01:00", "v.ro", ["Rusia", "Ucraina"]) for i in range(60)]
    azi = [_a("Singura", "12:00", "a.ro", ["X", "Y"], "local"),
           _a("Pod", "10:00", "b.ro", ["Rusia", "Ucraina", "Kerci"]),
           _a("Pod-2", "09:00", "c.ro", ["Rusia", "Kerci"]),
           _a("Cereale", "08:00", "d.ro", ["Rusia", "Ucraina", "Odesa"])]
    assert _titluri(azi)[-2:] == ["Pod-2", "Cereale"], "fara arhiva, cerealele par acelasi subiect"
    assert _titluri(azi, arhiva=arhiva) == ["Pod", "Singura", "Cereale", "Pod-2"]


def test_entitati_largi_dar_acelasi_titlu_raman_acelasi_subiect():
    arhiva = [_a(f"V{i}", "01:00", "v.ro", ["România", "UE"]) for i in range(60)]
    azi = [_a("Nou", "12:00", "a.ro", ["X", "Y"], "local"),
           _a("Încrederea românilor crește, arată Eurobarometrul", "10:00", "b.ro", ["România", "UE"]),
           _a("Eurobarometrul: încrederea românilor crește", "09:00", "c.ro", ["România", "UE"])]
    assert _titluri(azi, arhiva=arhiva)[0].startswith("Încrederea")


def test_aceeasi_publicatie_de_doua_ori_nu_inseamna_acoperire():
    articole = [
        _a("Nou", "12:00", "a.ro", ["X", "Y"]),
        _a("Serial-1", "10:00", "b.ro", ["Guvern", "Niculescu"]),
        _a("Serial-2", "09:00", "b.ro", ["Guvern", "Niculescu"]),
    ]
    assert _titluri(articole)[0] == "Nou"


def test_o_singura_entitate_comuna_nu_leaga_subiecte():
    articole = [_a("A", "12:00", "a.ro", ["România", "X"]), _a("B", "11:00", "b.ro", ["România", "Y"])]
    assert _titluri(articole) == ["A", "B"]


def test_o_categorie_nu_umple_blocul_din_fata_dar_nu_pierde_nimic():
    sport = [_a(f"S{i}", f"1{i}:00", f"s{i}.ro", [f"E{i}", f"F{i}"], "sport") for i in range(5)]
    altele = [_a("P", "08:00", "p.ro", ["P1", "P2"]), _a("L", "07:00", "l.ro", ["L1", "L2"], "local")]
    assert _titluri(sport + altele, in_fata=4) == ["S4", "S3", "P", "L", "S2", "S1", "S0"]


def test_pagina_azi_spune_cate_subiecte_au_ramas_nearatate(monkeypatch, tmp_path):
    """Pana acum scria „ai parcurs toate cele 40" in zile cu 300 de stiri."""
    class _Acum(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, 20, 0, tzinfo=tz)

    monkeypatch.setattr(render, "datetime", _Acum)
    monkeypatch.setattr(render, "OUT_DIR", str(tmp_path))
    articole = [_a(f"T{i}", f"{i % 20:02d}:00", f"s{i}.ro", [f"E{i}", f"F{i}"]) for i in range(45)]
    render._render_azi(render._env(), articole)
    pagina = (tmp_path / "azi" / "index.html").read_text(encoding="utf-8")
    assert "Ai parcurs primele 40 din cele 45 de știri publicate azi." in pagina
    render._render_azi(render._env(), articole[:3])
    pagina = (tmp_path / "azi" / "index.html").read_text(encoding="utf-8")
    assert "Ai parcurs toate cele 3 știri publicate azi." in pagina
