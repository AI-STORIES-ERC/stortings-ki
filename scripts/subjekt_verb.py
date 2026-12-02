"""
Hvem eller hva «vil»? Med syntaktisk analyse (spaCy) i stedet for å gjette ut fra ordet
foran verbet. Sammenligner KI-tekst og menneskeskrevet tekst.

For hver forekomst av verbet finner parseren subjektet (relasjonen nsubj / nsubj:pass /
expl), og subjektet plasseres i én kategori:

  person           jeg, vi, de, du, han, hun, man, alle, andre ... eller navn på en person (NER: PER)
  institusjon      regjeringen, departementet, direktoratet, kommunen, helseforetaket ... (NER: ORG)
  sted             Norge, Tromsø ... (NER: GPE/LOC)
  tomt subjekt     «det vil ...» (formelt subjekt, expl)
  henvisende       «dette vil ...», «den vil ...» (peker tilbake på noe i forrige setning)
  relativt «som»   «tiltak som vil ...» (subjektet er relativpronomenet; --los-opp-som
                   plasserer det i kategorien til ordet «som» viser til)
  ting/abstrakt    alt annet med et subjekt: «prosjektet vil», «tiltaket vil», «drift vil»
  uten subjekt     parseren fant ikke noe subjekt (ofte feilparsing eller utelatt subjekt)

Bruk (fra prosjektmappen, med spaCy og modellen installert):
    python scripts/subjekt_verb.py vil
    python scripts/subjekt_verb.py vil skal kan
    python scripts/subjekt_verb.py vil --setninger 5      # eksempelsetninger per kategori, til kontroll
    python scripts/subjekt_verb.py vil --detaljer 10      # vanligste subjektord per kategori
    python scripts/subjekt_verb.py vil --los-opp-som

Krever: pip install spacy && python -m spacy download nb_core_news_sm
Små modeller gjør feil på lang, formell tekst. Bruk --setninger og se over noen
eksempler i hver kategori før du stoler på tallene. Teller tekstbitene i svarene som
Pangram har merket som KI og som menneske (KI-assistert utelatt: for lite tekst).
"""

import argparse
from collections import Counter, defaultdict

import common
from hvem_verb import load_groups

PERSONER = {"jeg", "vi", "de", "du", "dere", "han", "hun", "man", "alle", "andre", "meg", "oss",
            "ingen", "noen", "mange", "flere", "begge"}
FORMELT = {"det", "der"}
HENVISENDE = {"dette", "den", "denne", "disse", "dét", "begge deler"}
RELATIVT = {"som", "hvilket", "hvilken"}
# Institusjoner som NER ofte overser (småbokstav i teksten). Endelser sjekkes også.
INSTITUSJONER = {"regjeringen", "departementet", "direktoratet", "stortinget", "kommunen",
                 "kommunene", "staten", "fylkeskommunene", "fylkeskommunen", "politiet",
                 "forsvaret", "tilsynet", "helseforetaket", "helseforetakene", "foretaket",
                 "foretakene", "selskapet", "etaten", "styret", "utvalget", "kommisjonen",
                 "organisasjonen", "partene", "fylkesmannen", "statsforvalteren"}
INSTITUSJON_ENDELSER = ("departementet", "direktoratet", "regjeringen", "kommunen", "kommunene",
                        "foretaket", "foretakene", "tilsynet", "etaten", "forvaltningen",
                        "myndighetene", "styret", "utvalget")

ORDEN = ["person", "institusjon", "sted", "tomt subjekt", "henvisende", "relativt «som»",
         "ting/abstrakt", "uten subjekt"]


def category(subject, dep, resolve_relative=False):
    """Plasser et subjekt-token i en kategori. Bruker bare token.lower_, .dep_, .ent_type_,
    .head, .pos_, så den kan testes uten spaCy."""
    if subject is None:
        return "uten subjekt"
    word = subject.lower_
    if dep == "expl" or word in FORMELT:
        return "tomt subjekt"
    if word in HENVISENDE:
        return "henvisende"
    if word in RELATIVT:
        if resolve_relative:
            antecedent = getattr(subject.head, "head", None)  # subject.head = verbet; verbet.head = ordet «som» viser til
            if antecedent is not None and antecedent is not subject.head:
                return category(antecedent, "nsubj", resolve_relative=False)
        return "relativt «som»"
    if word in PERSONER or subject.ent_type_ == "PER":
        return "person"
    if (subject.ent_type_ in ("ORG", "GPE_ORG") or word in INSTITUSJONER
            or word.endswith(INSTITUSJON_ENDELSER)):
        return "institusjon"
    if subject.ent_type_ in ("GPE_LOC", "LOC", "GPE"):
        return "sted"
    return "ting/abstrakt"


def find_subject(verb):
    """Subjektet til verbet (arves fra første verb ved sideordning: «vil X og vil Y»)."""
    for child in verb.children:
        if child.dep_ in ("nsubj", "nsubj:pass", "csubj", "expl"):
            return child
    if verb.dep_ == "conj" and verb.head is not verb:
        return find_subject(verb.head)
    return None


def analyse(nlp, texts, verb, resolve_relative, max_examples):
    counts, heads, examples = Counter(), defaultdict(Counter), defaultdict(list)
    for doc in nlp.pipe(texts, batch_size=50):
        for token in doc:
            if token.lower_ != verb or token.pos_ not in ("AUX", "VERB"):
                continue
            subject = find_subject(token)
            cat = category(subject, subject.dep_ if subject is not None else None, resolve_relative)
            counts[cat] += 1
            heads[cat][subject.lower_ if subject is not None else "-"] += 1
            if len(examples[cat]) < max_examples:
                examples[cat].append(token.sent.text.strip().replace("\n", " "))
    return counts, heads, examples


def pct(k, n):
    return f"{100 * k / n:5.1f} %".replace(".", ",") if n else "    – "


def report(verb, results, details, show_examples):
    groups = list(results)
    totals = {g: sum(results[g][0].values()) for g in groups}
    print(f"\n=== «{verb}» ===")
    print(f"{'':<20}" + "".join(f"{g} (n={totals[g]})".rjust(24) for g in groups))
    for cat in ORDEN:
        line = f"{cat:<20}"
        for g in groups:
            k = results[g][0][cat]
            line += f"{k:>10}  {pct(k, totals[g])}".rjust(24)
        print(line)
    if details:
        for g in groups:
            print(f"\n  Vanligste subjekter i {g}:")
            for cat in ORDEN:
                top = results[g][1][cat].most_common(details)
                if top:
                    print(f"    {cat}: " + ", ".join(f"{w} ({c})" for w, c in top))
    if show_examples:
        for g in groups:
            for cat in ORDEN:
                for sentence in results[g][2][cat]:
                    print(f"\n  [{g} / {cat}] {sentence}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("verb", nargs="*", default=["vil"], help="Verb(ene) (standard: vil)")
    parser.add_argument("--los-opp-som", action="store_true",
                        help="Plasser «som vil» i kategorien til ordet «som» viser til")
    parser.add_argument("--setninger", type=int, default=0, metavar="N",
                        help="Skriv ut N eksempelsetninger per kategori og gruppe")
    parser.add_argument("--detaljer", type=int, default=0, metavar="N",
                        help="Skriv ut de N vanligste subjektordene per kategori")
    parser.add_argument("--modell", default="nb_core_news_sm", help="spaCy-modell")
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
    for verb in args.verb:
        results = {g: analyse(nlp, texts, verb.lower(), args.los_opp_som, args.setninger)
                   for g, texts in groups.items()}
        report(verb.lower(), results, args.detaljer, args.setninger)


if __name__ == "__main__":
    main()
