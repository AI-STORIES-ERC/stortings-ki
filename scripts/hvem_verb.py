"""
Hvem eller hva «vil»? Viser hvilket ord som står rett foran et verb, og sammenligner
KI-tekst med menneskeskrevet tekst.

Ordet rett foran verbet regnes som subjekt hvis det er
  - en persongruppe: jeg, vi, de, alle, du, dere, andre (og han, hun, man) -> vises som «jeg vil»
  - et egennavn eller en institusjon: regjeringen, Norge, Stortinget ... -> «regjeringen vil»
Alt annet samles som «annet» (også når det står tegnsetting mellom, f.eks. «..., vil»).

Egennavn finnes slik: ord som i teksten står med stor forbokstav midt i setninger
(Norge, Stortinget, Oslo ...), pluss en liste med institusjoner som ofte står med liten
forbokstav (regjeringen, departementet ...). Begge listene kan endres (--navn).
Dette er en enkel regel uten grammatisk analyse, så «annet» inneholder også ekte
subjekter (f.eks. «departementet vil» hvis det ikke står på listen). Bruk
--eksempler for å se hva som havner i «annet».

Bruk (fra prosjektmappen):
    python scripts/hvem_verb.py vil
    python scripts/hvem_verb.py vil skal kan --topp 10
    python scripts/hvem_verb.py vil --eksempler 25
    python scripts/hvem_verb.py vil --personer jeg vi de alle --navn regjeringen norge

Teller tekstbitene i svarene som Pangram har merket som KI og som menneske
(KI-assistert er utelatt: for lite tekst). Andel = prosent av alle forekomster av verbet
i gruppen.
"""

import argparse
import re
from collections import Counter

import common

PERSONER = ["jeg", "vi", "de", "alle", "du", "dere", "andre", "han", "hun", "man"]
NAVN = ["regjeringen", "departementet", "stortinget", "kommunene", "staten", "norge",
        "fylkeskommunene", "direktoratet", "politiet"]
TOKEN = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*|[.!?;:]")
SENTENCE_END = set(".!?;:")


def tokenize(text):
    return TOKEN.findall(text)


def load_groups(records):
    """-> {"KI": [tekst, ...], "Menneske": [tekst, ...]} (tekstbiter fra svarene)."""
    groups = {"KI": [], "Menneske": []}
    names = {"ki": "KI", "menneske": "Menneske"}
    for record in records:
        for window in (record.get("svar-pangram") or {}).get("windows") or []:
            group = names.get(window.get("kategori"))
            if group and window.get("text"):
                groups[group].append(window["text"])
    return groups


def learn_names(all_texts, extra, min_count=3):
    """Ord som oftest står med stor forbokstav midt i setninger, pluss `extra`.
    -> {liten bokstav: visningsform}"""
    capital, total, form = Counter(), Counter(), {}
    for text in all_texts:
        tokens = tokenize(text)
        for i in range(1, len(tokens)):
            word, before = tokens[i], tokens[i - 1]
            if word in SENTENCE_END or before in SENTENCE_END:
                continue
            total[word.lower()] += 1
            if word[0].isupper() and "-" not in word:  # T-behandling o.l. er ikke navn
                capital[word.lower()] += 1
                form.setdefault(word.lower(), word)
    names = {w: form[w] for w in capital if capital[w] >= min_count and capital[w] / total[w] > 0.5}
    for word in extra:
        names.setdefault(word.lower(), word.lower() if word.lower() not in form else form[word.lower()])
    return names


def subjects(texts, verb, persons, names):
    """Teller ordet foran verbet. -> (Counter, antall forekomster, Counter av «annet»)"""
    counts, other = Counter(), Counter()
    for text in texts:
        tokens = tokenize(text)
        for i, token in enumerate(tokens):
            if token.lower() != verb:
                continue
            before = tokens[i - 1] if i > 0 else ""
            low = before.lower()
            if low in persons:
                counts[low] += 1
            elif low in names:
                counts[names[low]] += 1
            else:
                counts["annet"] += 1
                other[low if before and before not in SENTENCE_END else "(skilletegn/start)"] += 1
    return counts, sum(counts.values()), other


def pct(k, n):
    return f"{100 * k / n:5.1f} %".replace(".", ",") if n else "    – "


def report(verb, groups, persons, names, top, examples):
    results = {g: subjects(texts, verb, persons, names) for g, texts in groups.items()}
    labels = list(groups)
    totals = {g: results[g][1] for g in labels}
    print(f"\n=== «{verb}» ===")
    print(f"{'':<26}" + "".join(f"{g} (n={totals[g]})".rjust(24) for g in labels))
    if not any(totals.values()):
        print("(ingen treff)")
        return
    combined = Counter()
    for g in labels:
        combined.update({k: v for k, v in results[g][0].items() if k != "annet"})
    # rekkefølge: etter samlet andel, så de som bare finnes i én gruppe kommer med
    order = sorted(combined, key=lambda k: -sum(results[g][0][k] / max(totals[g], 1) for g in labels))
    shown = order[:top]
    rest = order[top:]
    for key in shown:
        line = f"{key + ' ' + verb:<26}"
        for g in labels:
            k = results[g][0][key]
            line += f"{k:>10}  {pct(k, totals[g])}".rjust(24)
        print(line)
    other = {g: results[g][0]["annet"] + sum(results[g][0][k] for k in rest) for g in labels}
    line = f"{'annet':<26}"
    for g in labels:
        line += f"{other[g]:>10}  {pct(other[g], totals[g])}".rjust(24)
    print(line)
    if examples:
        for g in labels:
            common_other = results[g][2].most_common(examples)
            print(f"\n  «annet» i {g}: " + ", ".join(f"{w} ({c})" for w, c in common_other))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("verb", nargs="*", default=["vil"], help="Verb(ene) du vil undersøke (standard: vil)")
    parser.add_argument("--topp", type=int, default=15, help="Vis de N vanligste subjektene (standard 15)")
    parser.add_argument("--personer", nargs="+", default=PERSONER, help="Ord som regnes som personer")
    parser.add_argument("--navn", nargs="+", default=NAVN,
                        help="Ekstra egennavn/institusjoner (i tillegg til dem som finnes automatisk)")
    parser.add_argument("--min-navn", type=int, default=3, metavar="N",
                        help="Et ord regnes som egennavn hvis det står med stor forbokstav midt i "
                             "setninger minst N ganger (standard 3)")
    parser.add_argument("--eksempler", type=int, default=0, metavar="N",
                        help="Vis de N vanligste ordene som havner i «annet»")
    args = parser.parse_args()

    groups = load_groups(common.load_records())
    if not any(groups.values()):
        raise SystemExit("Ingen tekstbiter med Pangram-kategori. Kjør check_pangram.py først.")
    persons = {p.lower() for p in args.personer}
    names = learn_names([t for texts in groups.values() for t in texts], args.navn, args.min_navn)
    names = {w: f for w, f in names.items() if w not in persons}
    for verb in args.verb:
        report(verb.lower(), groups, persons, names, args.topp, args.eksempler)


if __name__ == "__main__":
    main()
