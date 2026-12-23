"""Frana, randurile 16, 18 si 20: pagina publica de corectii spune criteriul, durata
retragerii si reparatia. Testul cere CONCEPTELE, nu fraze exacte, ca textul sa poata fi
rescris fara sa pice; pica doar daca o promisiune dispare.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGINA = ROOT / "content" / "legal" / "corrections.md"


def _text() -> str:
    brut = unicodedata.normalize("NFKD", PAGINA.read_text(encoding="utf-8"))
    return "".join(c for c in brut if not unicodedata.combining(c)).lower()


def _sectiune(titlu: str) -> str:
    text = _text()
    m = re.search(rf"^## {titlu}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert m, f"lipseste sectiunea „{titlu}”"
    return m.group(1)


def test_criteriul_spune_ce_declanseaza_si_ce_nu():
    s = _sectiune("ce declanseaza examinarea")
    assert "eroare de fapt" in s
    assert "vatamare concreta" in s
    for caz in ("date personale", "victima", "risc fizic", "gresit in seama"):
        assert caz in s, caz
    assert "dezacord" in s
    assert re.search(r"nu duce la retragere", s) and re.search(r"nu aduce automat o scuza", s)
    assert "/legal/privacy/" in s  # cererile GDPR au procedura lor, nu acest criteriu
    assert re.search(r"\bun om\b", s)


def test_retragerea_spune_durata_deschis():
    s = _sectiune("retragerea")
    assert "25-39 de minute" in s and "de regula" in s
    assert "5 minute" in s
    assert "decizi" in s and "arhiva" in s
    assert "nu dispar automat" in s  # copiile altora si istoricul arhivei, spus deschis


def test_retragerea_nu_pomeneste_fisiere_interne():
    s = _sectiune("retragerea")
    for intern in ("moderation.yaml", "takedown", "gh-pages", "github"):
        assert intern not in s, intern


def test_reparatia_are_cele_patru_parti_si_niciun_plafon():
    s = _sectiune("reparatia")
    for parte in ("ce a fost gresit", "ce efect a avut", "scuza", "ce schimbam"):
        assert parte in s, parte
    assert "identifice" in s
    assert "rss" in s and "plafon" in s


def test_pagina_trimite_la_formularul_ranit_si_canalele_exista():
    """PR 3 adaugă formularul /legal/ranit/ și legăturile spre el din corecții și subsol."""
    text = _text()
    assert "/legal/ranit/" in text and "m-a ranit" in text
    assert "raporteaza o eroare" in text and "contact@izz.ro" in text
    ranit_md = ROOT / "content" / "legal" / "ranit.md"
    assert ranit_md.is_file()
    ranit_text = unicodedata.normalize("NFKD", ranit_md.read_text(encoding="utf-8"))
    ranit_text = "".join(c for c in ranit_text if not unicodedata.combining(c)).lower()
    assert 'id="ranit-form"' in ranit_text and "112" in ranit_text and "90 de zile" in ranit_text
    assert "nu retrage nimic" in ranit_text
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert "/legal/ranit/" in base
