"""Deciziile delegate Fable (14.12.2026), verificate pe randare: D1 hibrid
(greu doar din corp schimbă pagina, nu insigna), D5 R1/R3 (fără butoane
sociale și fără fotografie la subiect greu), D3 (blocul de ajutor)."""
from generator import render


def _article(**extra):
    article = {
        "category": "general",
        "slug": "test-de-incredere",
        "title": "Titlu de test",
        "display_title": "Titlu de test",
        "published": "2026-08-19T09:00:00+00:00",
        "published_human": "19 august 2026, 12:00",
        "updated_human": "19 august 2026, 14:00",
        "model": "C",
        "synthesis": "O sinteză de test bazată pe două surse publice.",
        "teaser": "",
        "source_name": "Sursa A",
        "original_link": "https://example.test/a",
        "sources": [
            {"name": "Sursa A", "url": "https://example.test/a"},
            {"name": "Sursa B", "url": "https://example.test/b"},
        ],
        "first_source": "Sursa A",
        "anunt_fara_corp": False,
        "ai_generat": True,
        "art_path": None,
        "art_webp": None,
        "photo_path": "/general/test-de-incredere/photo.jpg?v=1",
        "lead_credit": {"name": "Fotograful X"},
    }
    article.update(extra)
    return article


def _randeaza(**extra):
    return render._env().get_template("article.html").render(**render._base_ctx(
        "/general/test-de-incredere/", a=_article(**extra), active_cat="general",
        topics=[], people=[], related=[]))


def test_greu_doar_din_corp_primeste_nota_fara_foto_si_fara_butoane_sociale():
    html = _randeaza(synthesis="Deflagrația a cuprins uzina. Mai multe persoane au murit și altele au fost rănite.")
    assert "subiect-greu-nota" in html                      # nota vine din corp (D1)
    assert "photo.jpg" not in html                          # fotografia dispare (D5 R3)
    assert "facebook.com/sharer" not in html                # fără distribuire reflexă (D5 R1)
    assert "wa.me" not in html
    assert "linkedin.com/sharing" not in html
    assert "data-copiaza-adresa" in html                    # rămâne doar copierea adresei


def test_articolul_obisnuit_pastreaza_fotografia_si_distribuirea():
    html = _randeaza()
    assert "subiect-greu-nota" not in html
    assert "photo.jpg" in html
    assert "facebook.com/sharer" in html
    assert "data-copiaza-adresa" not in html


def test_blocul_de_ajutor_ajunge_pe_pagina_la_violenta_domestica():
    html = _randeaza(
        title="Bărbat reținut pentru violență domestică, partenera la spital",
        display_title="Bărbat reținut pentru violență domestică, partenera la spital")
    assert "ajutor-lista" in html
    assert "0800 500 333" in html
    assert 'href="tel:0800500333"' in html


def test_fara_bloc_de_ajutor_la_articol_obisnuit():
    assert "ajutor-lista" not in _randeaza()
