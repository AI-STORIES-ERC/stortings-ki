"""
Tell ordklasser (part-of-speech-merking med spaCy) for grupper av tekster, med alle
tekstene i hver gruppe slått sammen.

To moduser:

  Tekstbiter (standard): hver Pangram-tekstbit er én tekst, og gruppene er bitens
  kategori: menneske / ki / ki_assistert. Biter fra alle poster slås sammen per gruppe.

  Hele tekster (--whole-texts): hver posts tekst er én tekst, gruppert med regler
  på posten (f.eks. den samlede Pangram-skåren).

Fungerer på alle samlinger av tekster: i tillegg til data/stortingssvar.json kan du
oppgi en mappe med .txt-filer eller en annen .json-liste med --input. Gruppereglene
har formen NAVN=FELT OP VERDI (se textgroups.py).

Eksempler (fra prosjektmappen):

    # Svar: menneske / KI / KI-assistert tekstbiter (standard)
    python scripts/classify_groups.py

    # Spørsmål i stedet for svar, eller begge samlet
    python scripts/classify_groups.py --segments-field spørsmål-pangram.windows
    python scripts/classify_groups.py --segments-field spørsmål-pangram.windows \\
        --segments-field svar-pangram.windows

    # Hele svar, gruppert etter samlet Pangram-skår
    python scripts/classify_groups.py --whole-texts \\
        --group "KI=svar-pangram.fraction_ai>=0.8" \\
        --group "Menneske=svar-pangram.fraction_human>=0.8"

    # En mappe med .txt-filer, gruppert etter filnavn
    python scripts/classify_groups.py --input data/essays --whole-texts \\
        --group "KI=name~gpt" --group "Menneske=name~student"

Resultat: analysis/pos-data/<navn>--<gruppe>.json
Oppsett:  pip install spacy && python -m spacy download nb_core_news_sm
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import common
import textgroups

MODEL = "nb_core_news_sm"  # norsk bokmål
DEFAULT_SEGMENT_FIELD = "svar-pangram.windows"
SEGMENT_RULES = [
    "Menneske=kategori==menneske",
    "KI=kategori==ki",
    "KI-assistert=kategori==ki_assistert",
]
WHOLE_TEXT_RULES = [
    "KI=svar-pangram.fraction_ai>=0.5",
    "Menneske=svar-pangram.fraction_human>=0.5",
]

# Personlige pronomen på bokmål
PRONOUN_GROUPS = {
    "first_person_singular": {"jeg", "meg"},
    "first_person_plural": {"vi", "oss"},
    "second_person_singular": {"du", "deg"},
    "second_person_plural": {"dere"},
    "third_person_singular": {"han", "ham", "hun", "henne", "hen", "den", "det"},
    "third_person_plural": {"de", "dem"},
    "reflexive": {"seg"},
    "indefinite": {"man"},
}


def load_model():
    import spacy  # importeres her slik at de andre skriptene virker uten spaCy
    print(f"Laster spaCy-modellen: {MODEL}")
    return spacy.load(MODEL, exclude=["parser", "ner", "lemmatizer"])


def classify_texts(texts, name, nlp):
    """Tell ordklasser over mange tekster slått sammen.

    Bokstavord telles i opprinnelig form (med små bokstaver, stoppord med, uten
    lemmatisering). Tegnsetting og tall telles ikke.
    """
    word_class_counts = Counter()
    word_frequencies = defaultdict(Counter)
    pronoun_counts = {category: Counter() for category in PRONOUN_GROUPS}
    total_words = 0

    for doc in nlp.pipe(texts):
        for token in doc:
            word = token.text.lower()
            if token.pos_ == "PRON":
                for category, forms in PRONOUN_GROUPS.items():
                    if word in forms:
                        pronoun_counts[category][word] += 1
            if not token.is_alpha:
                continue
            pos = token.pos_ or "UNKNOWN"
            total_words += 1
            word_class_counts[pos] += 1
            word_frequencies[pos][word] += 1

    return {
        "book": name,
        "n_texts": len(texts),
        "total_words": total_words,
        "word_class_counts": dict(sorted(word_class_counts.items())),
        "word_frequencies": {
            pos: dict(counter.most_common()) for pos, counter in sorted(word_frequencies.items())
        },
        "personal_pronouns": {
            category: dict(counter.most_common()) for category, counter in pronoun_counts.items()
        },
    }


def slug(text):
    return re.sub(r"[^\w-]+", "-", text.lower()).strip("-")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--input", type=Path, default=common.DATA_FILE,
                        help="Mappe med .txt-filer eller en .json-fil med en liste med poster")
    parser.add_argument("--whole-texts", action="store_true",
                        help="Bruk hele tekster i stedet for Pangram-tekstbiter")
    parser.add_argument("--segments-field", action="append", metavar="STI",
                        help=f"Punktsatt sti til tekstbit-listen (standard: {DEFAULT_SEGMENT_FIELD}); "
                             "gjenta for å slå sammen flere")
    parser.add_argument("--text-field", default=None,
                        help="Feltet med teksten (standard: text for tekstbiter, svar for hele tekster)")
    parser.add_argument("--group", action="append", dest="rules", metavar="REGEL",
                        help='Gruppe-regel "NAVN=FELT OP VERDI". Gjenta for flere grupper')
    parser.add_argument("--name", help="Navn på resultatfilene (standard: utledet fra input)")
    args = parser.parse_args()

    input_path = args.input
    if not input_path.is_absolute() and not input_path.exists():
        input_path = common.ROOT / input_path
    if not input_path.exists():
        raise SystemExit(f"Fant ikke input: {args.input}")

    if args.whole_texts:
        segment_fields = None
        text_field = args.text_field or "svar"
        rules = args.rules or WHOLE_TEXT_RULES
        name = args.name or input_path.stem
    else:
        segment_fields = args.segments_field or [DEFAULT_SEGMENT_FIELD]
        text_field = args.text_field or "text"
        rules = args.rules or SEGMENT_RULES
        parts = [p.split(".")[0].replace("-pangram", "").replace("spørsmål", "sporsmal")
                 for p in segment_fields]
        name = args.name or f"{input_path.stem}-{'+'.join(parts)}"

    pairs = textgroups.load_texts(input_path, text_field, segment_fields)
    groups, unmatched = textgroups.split_into_groups(pairs, rules)
    print(f"{len(pairs)} tekster lest fra {input_path.name}")
    for group, texts in groups.items():
        print(f"  {group}: {len(texts)} tekster")
    print(f"  (ingen gruppe: {unmatched})")

    groups = {group: texts for group, texts in groups.items() if texts}
    if not groups:
        raise SystemExit("Ingen tekster passet med noen gruppe-regel (er check_pangram.py kjørt?).")

    nlp = load_model()
    common.POS_DIR.mkdir(parents=True, exist_ok=True)
    for group, texts in groups.items():
        print(f"Klassifiserer {group} ...")
        result = classify_texts(texts, f"{name}--{group}", nlp)
        result["corpus"] = name
        result["group"] = group
        output_file = common.POS_DIR / f"{slug(name)}--{slug(group)}.json"
        output_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {result['total_words']:,} ord i {result['n_texts']} tekster -> {output_file}")

    print("Ferdig.")


if __name__ == "__main__":
    main()
