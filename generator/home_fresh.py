"""Prospețime pe homepage: secțiunile nu arată știri mai vechi de HOME_MAX_AGE.

Arhiva completă rămâne pe paginile de categorie. Data lipsă, invalidă sau din
viitor nu dovedește prospețimea: itemul rămâne în arhivă, dar nu pe prima pagină. Până la
3 ore în viitor e un fus orar scris greșit de sursă, nu o dată de eveniment.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# 72h: regional stale (zile) pe home arăta abandon; național/județean de azi trec.
HOME_MAX_AGE = timedelta(hours=72)

_faza2_tried = False


def _ensure_faza2_hook() -> None:
    """Instalează hook-ul mini_harta o singură dată, după ce render e complet încărcat."""
    global _faza2_tried
    if _faza2_tried:
        return
    _faza2_tried = True
    try:
        from .mini_harta import install_hook
        install_hook()
    except Exception:
        pass


def home_fresh(a: dict, *, now: datetime | None = None, max_age: timedelta = HOME_MAX_AGE) -> bool:
    _ensure_faza2_hook()
    raw = a.get("published")
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    age = ref - dt
    return -timedelta(hours=3) <= age <= max_age
