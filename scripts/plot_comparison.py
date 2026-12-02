"""
Sammenlign to grupper (standard: KI og menneske) med en «prikk-og-strek»-figur
(dumbbell plot): én figur per ordklasse, én rad per ord, og to prikker per rad som
viser hvor stor andel av ordene i samme ordklasse (i hver gruppe) ordet utgjør.
Linjen mellom prikkene viser forskjellen, og fargen forteller hvilken gruppe som
bruker ordet mest. Til høyre står forskjellen i prosentpoeng og et forholdstall:
hvor mange ganger oftere (3,2x) eller sjeldnere (−3,2x) første gruppe bruker ordet.

Leser filene i analysis/pos-data/ (laget av classify_groups.py). Trenger ikke spaCy.

Bruk (fra prosjektmappen):
    python scripts/plot_comparison.py                     # de ti ordene med størst forskjell
    python scripts/plot_comparison.py --select ratio      # størst forholdstall (se under)
    python scripts/plot_comparison.py --select freq-b     # de vanligste ordene hos menneske
    python scripts/plot_comparison.py --top 15 --pos NOUN VERB
    python scripts/plot_comparison.py --sort signed       # KI-overvekt øverst, menneske nederst
    python scripts/plot_comparison.py --base all          # andel av alle ord, ikke bare ordklassen

    # andre grupper/tekster
    python scripts/plot_comparison.py --a mine--gpt.json --b mine--student.json \\
        --label-a GPT --label-b Student --name essays

Resultat: analysis/figures/<navn>-<ordklasse>.png og .svg
Oppsett:  pip install matplotlib

Hvilke ord som vises (--select):
    diff     (standard) ordene med størst absolutt forskjell i andel, i prosentpoeng.
             Det er lengden på linjen i figuren. Favoriserer ganske vanlige ord.
    ratio    ordene med størst forholdstall (uansett retning). Ord som er sjeldne i
             begge grupper kan få store forholdstall av ren tilfeldighet, så ord med
             færre enn --min-count forekomster til sammen (standard 5) utelates, og
             rangeringen bruker glattede tall (0,5 legges til hvert antall).
    freq-b / freq-a / mean   de vanligste ordene i andre/første gruppe, eller etter
             gjennomsnittet av begge andelene.
Rekkefølgen (--sort): rank (standard, som utvalget over) eller signed (størst
overvekt i første gruppe øverst, størst overvekt i andre gruppe nederst).
"""

import argparse
import json
import math
from pathlib import Path

import matplotlib.pyplot as plt

import common

FIGURE_DIR = common.ANALYSIS_DIR / "figures"
DEFAULT_A = "stortingssvar-svar--ki.json"
DEFAULT_B = "stortingssvar-svar--menneske.json"

POS_NAMES = {
    "NOUN": "substantiv",
    "VERB": "verb",
    "ADJ": "adjektiv",
    "ADV": "adverb",
}
COLOUR_A = "#7a1f5c"  # lilla
COLOUR_B = "#ee7733"  # oransje
GRID = "#e6e6e6"
TEXT = "#1a1a1a"
MUTED = "#555555"


def no(value, decimals=2):
    """Tall med norsk desimalkomma."""
    return f"{value:.{decimals}f}".replace(".", ",")


def lowered(label):
    """Små bokstaver i løpende tekst, men behold forkortelser som KI."""
    return label if label.isupper() else label.lower()


# --------------------------------------------------------------------- data

def group_total(data, pos, base):
    """Nevneren for andeler: ordene i ordklassen (base="pos") eller alle ord (base="all")."""
    if base == "all":
        return data["total_words"]
    return data["word_class_counts"].get(pos, 0)


def compare_words(data_a, data_b, pos, top_n=10, select="diff", sort="rank",
                  base="pos", min_count=5):
    """Velg ord i en ordklasse og regn ut andelene i hver gruppe.

    Andel = ordets forekomster / alle ord i samme ordklasse i gruppen (i prosent), eller
    alle ord i gruppen med base="all".

    select: "diff", "ratio", "freq-b", "freq-a" eller "mean" (se modulens docstring).
    sort:   "rank" (i utvalgets rekkefølge) eller "signed" (størst overvekt i a øverst).
    Hver rad har word, count_a/b, share_a/b, diff (a − b, prosentpoeng) og ratio
    (share_a / share_b, None hvis ordet bare brukes av én gruppe).
    Returnerer en liste med dicts, øverste rad først.
    """
    counts_a = data_a["word_frequencies"].get(pos, {})
    counts_b = data_b["word_frequencies"].get(pos, {})
    total_a, total_b = group_total(data_a, pos, base), group_total(data_b, pos, base)

    rows = []
    for word in set(counts_a) | set(counts_b):
        count_a, count_b = counts_a.get(word, 0), counts_b.get(word, 0)
        share_a = 100 * count_a / total_a if total_a else 0.0
        share_b = 100 * count_b / total_b if total_b else 0.0
        both = share_a > 0 and share_b > 0
        smoothed = 0.0
        if total_a and total_b:
            smoothed = math.log(((count_a + 0.5) / total_a) / ((count_b + 0.5) / total_b))
        rows.append({
            "word": word, "count_a": count_a, "count_b": count_b,
            "share_a": share_a, "share_b": share_b,
            "mean": (share_a + share_b) / 2, "diff": share_a - share_b,
            "ratio": share_a / share_b if both else None,
            "log_ratio": smoothed,
        })

    if select == "diff":
        rows.sort(key=lambda r: (-abs(r["diff"]), r["word"]))
    elif select == "ratio":
        rows = [r for r in rows if r["count_a"] + r["count_b"] >= min_count]
        rows.sort(key=lambda r: (-abs(r["log_ratio"]), r["word"]))
    else:
        key = {"freq-a": "share_a", "freq-b": "share_b", "mean": "mean"}[select]
        rows.sort(key=lambda r: (-r[key], r["word"]))
    rows = rows[:top_n]

    if sort == "signed":
        rows.sort(key=lambda r: (-r["diff"], r["word"]))
    return rows


def ratio_label(row, label_a, label_b):
    """«3,2x» (a bruker ordet oftere), «−3,2x» (sjeldnere) eller «kun KI»/«kun menneske»."""
    if row["share_a"] == 0 and row["share_b"] == 0:
        return "–"
    if row["share_b"] == 0:
        return f"kun {lowered(label_a)}"
    if row["share_a"] == 0:
        return f"kun {lowered(label_b)}"
    ratio = row["share_a"] / row["share_b"]
    value, sign = (ratio, "") if ratio >= 1 else (1 / ratio, "−")
    if round(value, 1) == 1.0:
        return "±1x"
    return f"{sign}{no(value, 1 if value < 10 else 0)}x"


# --------------------------------------------------------------------- figur

def make_title(pos, n, select, label_a, label_b):
    name = POS_NAMES.get(pos, pos.lower())
    if select == "diff":
        return f"De {n} {name}ene med størst forskjell mellom {label_a} og {lowered(label_b)}"
    if select == "ratio":
        return f"De {n} {name}ene med størst forholdstall mellom {label_a} og {lowered(label_b)}"
    if select == "mean":
        return f"De {n} vanligste {name}ene: {label_a} mot {lowered(label_b)}"
    ranked, other = (label_b, label_a) if select == "freq-b" else (label_a, label_b)
    return f"De {n} vanligste {name}ene hos {lowered(ranked)}, sammenlignet med {lowered(other)}"


def plot_pos(rows, pos, label_a, label_b, data_a, data_b, output_stem,
             base="pos", select="diff"):
    n = len(rows)
    height = 2.2 + 0.52 * n
    fig, ax = plt.subplots(figsize=(12, height))
    fig.subplots_adjust(left=0.15, right=0.72, top=1 - 1.6 / height, bottom=1.15 / height)

    y_positions = list(range(n))[::-1]  # første rad øverst
    max_share = max((max(r["share_a"], r["share_b"]) for r in rows), default=1) or 1
    # Litt plass til venstre for 0, slik at verdietiketter ikke kolliderer med ordene.
    ax.set_xlim(-max_share * 0.1, max_share * 1.18)
    ax.axvline(0, color="#bbbbbb", linewidth=1, zorder=1)
    ax.set_ylim(-0.7, n - 0.3)

    for y, row in zip(y_positions, rows):
        higher_a = row["diff"] >= 0
        line_colour = COLOUR_A if higher_a else COLOUR_B
        ax.plot([row["share_b"], row["share_a"]], [y, y], color=line_colour,
                alpha=0.35, linewidth=7, solid_capstyle="round", zorder=2)
        ax.scatter(row["share_b"], y, s=170, color=COLOUR_B, zorder=3)
        ax.scatter(row["share_a"], y, s=170, color=COLOUR_A, zorder=3)

        # verdi ved hver prikk, på utsiden av paret
        right, left = (row["share_a"], row["share_b"]) if higher_a else (row["share_b"], row["share_a"])
        right_colour, left_colour = (COLOUR_A, COLOUR_B) if higher_a else (COLOUR_B, COLOUR_A)
        offset = max_share * 0.03
        ax.text(right + offset, y, no(right), va="center", ha="left",
                fontsize=10.5, color=right_colour, fontweight="bold")
        ax.text(left - offset, y, no(left), va="center", ha="right",
                fontsize=10.5, color=left_colour, fontweight="bold")

        # to kolonner til høyre: forskjell i prosentpoeng og forholdstall
        shown = round(abs(row["diff"]), 2)
        sign = "±" if shown == 0 else ("+" if row["diff"] > 0 else "−")
        ax.annotate(f"{sign}{no(shown)}", xy=(1.04, y), xycoords=("axes fraction", "data"),
                    va="center", ha="left", fontsize=12, fontweight="bold", color=line_colour)
        ax.annotate(ratio_label(row, label_a, label_b), xy=(1.25, y),
                    xycoords=("axes fraction", "data"), va="center", ha="left",
                    fontsize=12, fontweight="bold", color=line_colour)

    ax.set_yticks(y_positions)
    ax.set_yticklabels([r["word"] for r in rows], fontsize=13, color=TEXT)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.xaxis.tick_top()
    # «Pene» tick-steg (0,1 / 0,2 / 0,5 / 1 / 2 ...), og like mange desimaler på alle.
    x_max = max_share * 1.18
    step = next(c for c in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50) if c >= x_max / 6)
    ticks = [round(i * step, 10) for i in range(int(x_max / step) + 1)]
    decimals = 0 if step >= 1 else (1 if round(step * 10, 10) == int(step * 10) else 2)
    ax.set_xticks(ticks)
    ax.set_xticklabels(["0 %" if t == 0 else f"{no(t, decimals)} %" for t in ticks])
    ax.tick_params(axis="x", length=0, labelsize=11, colors=MUTED, pad=6)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "bottom", "left"):
        ax.spines[side].set_visible(False)

    for x, text in ((1.04, "Forskjell\n(prosentpoeng)"), (1.25, f"Forhold\n({label_a} / {lowered(label_b)})")):
        ax.annotate(text, xy=(x, 1.0), xycoords="axes fraction", xytext=(0, 24),
                    textcoords="offset points", ha="left", va="bottom", fontsize=10, color=MUTED)

    # tittel, undertittel og tegnforklaring
    unit = POS_NAMES.get(pos, pos.lower()) if base == "pos" else "ord"
    fig.text(0.02, 1 - 0.12 / height, make_title(pos, n, select, label_a, label_b),
             fontsize=19, fontweight="bold", color=TEXT, ha="left", va="top")
    fig.text(0.02, 1 - 0.55 / height,
             f"Andel av alle {unit} i gruppen. Linjens farge viser hvilken gruppe som bruker ordet mest.",
             fontsize=11.5, color=MUTED, ha="left", va="top")
    legend_y = 1 - 1.18 / height
    fig.text(0.125, legend_y, "●", color=COLOUR_A, fontsize=17, ha="center", va="center")
    fig.text(0.14, legend_y, label_a, fontsize=12.5, color=TEXT, ha="left", va="center")
    fig.text(0.235, legend_y, "●", color=COLOUR_B, fontsize=17, ha="center", va="center")
    fig.text(0.25, legend_y, label_b, fontsize=12.5, color=TEXT, ha="left", va="center")

    total_a, total_b = group_total(data_a, pos, base), group_total(data_b, pos, base)
    fig.text(0.02, 0.5 / height,
             f"Forholdet viser hvor mange ganger oftere ({no(3.2, 1)}x) eller sjeldnere (−{no(3.2, 1)}x) "
             f"{label_a} bruker ordet enn {lowered(label_b)}, regnet som andel mot andel.",
             fontsize=9.5, color=MUTED, ha="left", va="bottom", style="italic")
    fig.text(0.02, 0.16 / height,
             (f"Grunnlag: {label_a} {total_a:,} {unit} (i {data_a['n_texts']} tekstbiter); "
              f"{label_b} {total_b:,} {unit} (i {data_b['n_texts']} tekstbiter). "
              "Små grupper gir usikre andeler.").replace(",", " "),
             fontsize=9.5, color=MUTED, ha="left", va="bottom", style="italic")

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "svg"):
        output = FIGURE_DIR / f"{output_stem}-{pos.lower()}.{extension}"
        fig.savefig(output, dpi=200, facecolor="white")
    plt.close(fig)
    print(f"Lagret {FIGURE_DIR / (output_stem + '-' + pos.lower())}.png/.svg")


def load(name):
    path = Path(name)
    if not path.is_file():
        path = common.POS_DIR / name
    if not path.is_file():
        raise SystemExit(f"Fant ikke {name}. Kjør classify_groups.py først.")
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--a", default=DEFAULT_A, help="Første gruppe (fil i analysis/pos-data/)")
    parser.add_argument("--b", default=DEFAULT_B, help="Andre gruppe (fil i analysis/pos-data/)")
    parser.add_argument("--label-a", default="KI")
    parser.add_argument("--label-b", default="Menneske")
    parser.add_argument("--pos", nargs="+", default=list(POS_NAMES), help="Ordklasser, f.eks. NOUN VERB")
    parser.add_argument("--top", type=int, default=10, help="Antall ord per figur")
    parser.add_argument("--select", choices=["diff", "ratio", "freq-b", "freq-a", "mean"],
                        default="diff", help="Hvilke ord som vises (se øverst i filen)")
    parser.add_argument("--sort", choices=["rank", "signed"], default="rank",
                        help="Rekkefølge: etter utvalget (standard) eller etter fortegn på forskjellen")
    parser.add_argument("--min-count", type=int, default=5,
                        help="Med --select ratio: minste antall forekomster til sammen (standard 5)")
    parser.add_argument("--base", choices=["pos", "all"], default="pos",
                        help="Andel av ordene i samme ordklasse (standard) eller av alle ord")
    parser.add_argument("--name", default="ki-mot-menneske", help="Prefiks for filnavnene")
    args = parser.parse_args()

    data_a, data_b = load(args.a), load(args.b)
    for pos in args.pos:
        rows = compare_words(data_a, data_b, pos, args.top, args.select, args.sort,
                             args.base, args.min_count)
        if not rows:
            print(f"Ingen ord for {pos}, hopper over.")
            continue
        plot_pos(rows, pos, args.label_a, args.label_b, data_a, data_b, args.name,
                 args.base, args.select)


if __name__ == "__main__":
    main()
