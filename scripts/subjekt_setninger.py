"""
Hva er vanligste subjekt i hver eneste setning, uansett verb? Sammenligner KI-tekst og
menneskeskrevet tekst.

Hver setning analyseres med spaCy. Som standard sjekkes hovedsetningen (subjektet til
setningens rotord). Med --alle-ledd telles subjektet i hvert ledd, også leddsetninger
(«... som vil», «at regjeringen har ...»). Subjektet plasseres i de samme kategoriene
som i subjekt_verb.py (person, institusjon, sted, tomt subjekt, henvisende, relativt
«som», ting/abstrakt, uten subjekt), og vanligste subjektord skrives ut samlet og per
kategori.

Bruk (fra prosjektmappen, med spaCy og modellen installert):
    python scripts/subjekt_setninger.py
    python scripts/subjekt_setninger.py --topp 30
    python scripts/subjekt_setninger.py --alle-ledd --lemma
    python scripts/subjekt_setninger.py --setninger 5     # eksempelsetninger per kategori

Valg:
    --topp N        antall vanligste subjektord å vise (standard 20)
    --alle-ledd     tell subjektet i alle ledd, ikke bare hovedsetningen
    --lemma         slå sammen bøyningsformer («tiltaket», «tiltak» -> «tiltak»)
    --los-opp-som   plasser «som» i kategorien til ordet det viser til
    --setninger N   skriv ut N eksempelsetninger per kategori og gruppe

Teller tekstbitene i svarene som Pangram har merket som KI og som menneske
(KI-assistert utelatt: for lite tekst). Små modeller gjør feil på lang, formell tekst:
se over noen eksempelsetninger (--setninger) før du stoler på tallene.
"""

import argparse
from collections import Counter, defaultdict

import common
from hvem_verb import load_groups
from subjekt_verb import ORDEN, category, find_subject, pct

SUBJECT_DEPS = ("nsubj", "nsubj:pass", "csubj", "expl")


def clause_subjects(sentence, all_clauses):
    """Subjektene i en setning: [(subjekt-token eller None)]. Uten --alle-ledd: bare
    hovedsetningens subjekt (None hvis rotordet ikke har noe)."""
    if not all_clauses:
        return [find_subject(sentence.root)]
    found = [t for t in sentence if t.dep_ in SUBJECT_DEPS]
    return found or [None]


def analyse(nlp, texts, args):
    counts = Counter()
    words = Counter()
    words_by_cat = defaultdict(Counter)
    examples = defaultdict(list)
    sentences = 0
    for doc in nlp.pipe(texts, batch_size=50):
        for sentence in doc.sents:
            if not sentence.text.strip():
                continue
            sentences += 1
            for subject in clause_subjects(sentence, args.alle_ledd):
                cat = category(subject, subject.dep_ if subject is not None else None, args.los_opp_som)
                counts[cat] += 1
                if subject is not None:
                    word = (subject.lemma_ if args.lemma and subject.lemma_ else subject.lower_).lower()
                    words[word] += 1
                    words_by_cat[cat][word] += 1
                if len(examples[cat]) < args.setninger:
                    examples[cat].append(sentence.text.strip().replace("\n", " "))
    return {"counts": counts, "words": words, "by_cat": words_by_cat,
            "examples": examples, "sentences": sentences}


def report(results, args):
    groups = list(results)
    unit = "ledd" if args.alle_ledd else "setninger"
    totals = {g: sum(results[g]["counts"].values()) for g in groups}
    print(f"\n=== Subjekt i {'alle ledd' if args.alle_ledd else 'hovedsetningen'} ===")
    print(f"{'':<20}" + "".join(f"{g} (n={totals[g]} {unit})".rjust(34) for g in groups))
    for cat in ORDEN:
        line = f"{cat:<20}"
        for g in groups:
            k = results[g]["counts"][cat]
            line += f"{k:>10}  {pct(k, totals[g])}".rjust(34)
        print(line)

    print(f"\n--- Vanligste subjektord ({args.topp}) ---")
    for g in groups:
        n = max(sum(results[g]["words"].values()), 1)
        print(f"\n{g}:")
        for word, count in results[g]["words"].most_common(args.topp):
            print(f"  {word:<22}{count:>6}  {pct(count, n)}")

    print("\n--- Vanligste subjektord per kategori ---")
    for cat in ORDEN:
        lines = []
        for g in groups:
            top = results[g]["by_cat"][cat].most_common(8)
            if top:
                lines.append(f"  {g}: " + ", ".join(f"{w} ({c})" for w, c in top))
        if lines:
            print(f"\n{cat}")
            print("\n".join(lines))

    if args.setninger:
        for g in groups:
            for cat in ORDEN:
                for sentence in results[g]["examples"][cat]:
                    print(f"\n  [{g} / {cat}] {sentence}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topp", type=int, default=20)
    parser.add_argument("--alle-ledd", action="store_true")
    parser.add_argument("--lemma", action="store_true")
    parser.add_argument("--los-opp-som", action="store_true")
    parser.add_argument("--setninger", type=int, default=0, metavar="N")
    parser.add_argument("--modell", default="nb_core_news_sm")
    args = parser.parse_args()

    try:
        import spacy
        nlp = spacy.load(args.modell)
    except (ImportError, OSError) as error:
        raise SystemExit(f"Kunne ikke laste spaCy-modellen {args.modell}: {error}\n"
                         f"Installer med: pip install spacy && python -m spacy download {args.modell}")

    groups = load_groups(common.load_records())
    if not any(groups.values()):
        raise SystemExit("Ingen tekstbiter med Pangram-kategori. Kjør check_pangram.py først.")
    results = {g: analyse(nlp, texts, args) for g, texts in groups.items()}
    report(results, args)


if __name__ == "__main__":
    main()
