"""Decuparea foto: sursele portret se ancoreaza sus, nu pe centru (V7)."""
import importlib.util
import os

import pytest

Image = pytest.importorskip("PIL.Image")
ImageDraw = pytest.importorskip("PIL.ImageDraw")

spec = importlib.util.spec_from_file_location(
    "fetch_leadphotos_crop",
    os.path.join(os.path.dirname(__file__), "..", "tools", "fetch_leadphotos.py"))
lp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lp)


def _imagine_banda(w=200, h=400):
    im = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(0, h, 10):
        d.rectangle([0, y, w - 1, y + 9], fill=(y // 10 * 6, 0, 0))
    return im


def test_crop_portret_ancoreaza_in_treimea_superioara():
    # Sursa portret 200x400 -> tinta 100x50: skala 0.5, exces vertical 150.
    # Ancorarea pe sfert (37) pastreaza fata; centrul (75) ar taia la ochi.
    croc = lp.crop_to(_imagine_banda(), 100, 50)
    assert croc.size == (100, 50)
    prima_valoare = croc.getpixel((0, 0))[0]
    assert prima_valoare < 100  # centrul ar da ~150 (sursa y~150-200)


def test_crop_peisaj_ramane_centrat():
    # Sursa peisaj 400x100 -> tinta 100x50: excesul e orizontal, vertical 0.
    im = _imagine_banda(400, 100)
    croc = lp.crop_to(im, 100, 50)
    assert croc.size == (100, 50)
