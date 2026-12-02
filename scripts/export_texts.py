"""
Samle tekstbitene i svarene i én tekstfil per kategori: analysis/texts/ki.txt,
analysis/texts/menneske.txt (og ki_assistert.txt hvis du ber om det).

Hver tekstbit står for seg, atskilt av en tom linje. Bruk --ids for å skrive
spørsmåls-id og tekstbitnummer på en egen linje foran hver tekstbit.

Bruk (fra prosjektmappen):
    python scripts/export_texts.py
    python scripts/export_texts.py --categories ki menneske ki_assistert --ids
"""

import argparse

import common

OUT_DIR = common.ANALYSIS_DIR / "texts"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--categories", nargs="+", default=["ki", "menneske"],
                        choices=["ki", "menneske", "ki_assistert"])
    parser.add_argument("--ids", action="store_true", help="Skriv id og tekstbitnummer foran hver tekstbit")
    args = parser.parse_args()

    records = common.load_records()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for category in args.categories:
        pieces = []
        for record in records:
            for window in (record.get("svar-pangram") or {}).get("windows") or []:
                if window.get("kategori") != category or not window.get("text", "").strip():
                    continue
                text = window["text"].strip()
                if args.ids:
                    text = f"[{record['id']}:{window.get('nr', '')}]\n{text}"
                pieces.append(text)
        path = OUT_DIR / f"{category}.txt"
        path.write_text("\n\n".join(pieces) + "\n", encoding="utf-8")
        words = sum(len(p.split()) for p in pieces)
        print(f"{path.name}: {len(pieces)} tekstbiter, {words} ord")


if __name__ == "__main__":
    main()
