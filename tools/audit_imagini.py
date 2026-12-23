"""Auditul registrelor de imagini (Felia B5 din consultarea Fable, 14.12.2026).

Registrele reale sunt `data/leadphotos.json` (fotografii de lead Wikidata/
Commons) si `data/portraits.json` (portrete persoane publice). Unealta
numara intrarile si pe cele fara artist/licenta/pagina — o imagine fara
aceste campuri nu poate fi creditata corect si nu are ce cauta pe site.
Doar raporteaza (exit 0); pomparea de date ramane treaba fetcherelor.
"""
import argparse
import json
import os
import sys

REGISTRE = {
    "leadphotos.json": ["artist", "license", "page"],
    "portraits.json": ["artist", "license", "page"],
}


def audiaza(data_dir: str) -> dict:
    raport = {}
    for nume, campuri in REGISTRE.items():
        cale = os.path.join(data_dir, nume)
        if not os.path.exists(cale):
            raport[nume] = {"total": 0, "lipsa": {c: 0 for c in campuri}, "absent": True}
            continue
        with open(cale, encoding="utf-8") as f:
            date = json.load(f)
        valori = list(date.values() if isinstance(date, dict) else date)
        # Intrarile `miss: true` sunt cautari fara imagine (cache negativ),
        # nu imagini fara licenta: se numara separat, nu ca goluri.
        imagini = [v for v in valori if not (isinstance(v, dict) and v.get("miss"))]
        lipsa = {
            c: sum(1 for v in imagini if not isinstance(v, dict) or not str(v.get(c, "")).strip())
            for c in campuri
        }
        raport[nume] = {"total": len(imagini), "miss": len(valori) - len(imagini), "lipsa": lipsa}
    return raport


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audit registre imagini (artist/licenta/pagina).")
    ap.add_argument("--data-dir", default="data")
    args = ap.parse_args(argv)
    raport = audiaza(args.data_dir)
    for nume, r in raport.items():
        extra = " (ABSENT)" if r.get("absent") else ""
        goluri = ", ".join(f"{c}={n}" for c, n in r["lipsa"].items())
        print(f"{nume}: total={r['total']} miss={r.get('miss', 0)} lipsa[{goluri}]{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
