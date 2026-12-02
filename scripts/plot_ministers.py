"""
Stolpediagram: hvordan KI-tekst og menneskeskrevet tekst fordeler seg på hvilken
minister spørsmålet var rettet til. Hver gruppe summerer til 100 %, så stolpene viser
andel av gruppen, ikke antall. Da ser du for eksempel om KI-tekst er overrepresentert
i svar fra helse- og omsorgsministeren.

Ministeren hentes fra tittelen på spørsmålet («... til helse- og omsorgsministeren»).
Det er altså ministeren spørsmålet var *rettet til*, ikke nødvendigvis den som svarte
(noen spørsmål flyttes til en annen statsråd).

Leser data/stortingssvar.json (etter check_pangram.py). Trenger bare matplotlib.

Bruk (fra prosjektmappen):
    python scripts/plot_ministers.py
    python scripts/plot_ministers.py --unit answers      # tell hele svar, ikke tekstbiter
    python scripts/plot_ministers.py --top 20 --sort share-b

Hva som telles (--unit):
    words      (standard) ord i tekstbitene. Samsvarer med ordklasse-analysene og
               tar hensyn til at tekstbiter har ulik lengde.
    segments   antall tekstbiter Pangram har merket.
    answers    hele svar: KI hvis minst halvparten er KI-generert, menneske hvis
               minst halvparten er menneskeskrevet (blandede svar utelates).
KI-assistert er utelatt (for lite materiale).

Rekkefølgen (--sort): diff (standard: størst overvekt av KI øverst), share-a
(KI), share-b (menneske). Departementer utenom de --top største samles i «Andre».

Resultat: analysis/figures/ministre-<enhet>.png og .svg
"""

import argparse
import re
from collections import defaultdict

import matplotlib.pyplot as plt

import common

FIGURE_DIR = common.ANALYSIS_DIR / "figures"
COLOUR_A = "#7a1f5c"  # lilla (KI)
COLOUR_B = "#ee7733"  # oransje (menneske)
TEXT = "#1a1a1a"
MUTED = "#555555"
GRID = "#e6e6e6"
UNIT_NAMES = {"words": "ord", "segments": "tekstbiter", "answers": "svar"}
OTHER = "Andre departementer"


def no(value, decimals=1):
    return f"{value:.{decimals}f}".replace(".", ",")


# --------------------------------------------------------------------- data

addressed_minister = common.addressed_minister  # flyttet til common.py (brukes også av build_network.py)


def answer_category(record):
    """KI / menneske for et helt svar, eller None hvis det er blandet."""
    result = record.get("svar-pangram") or {}
    if result.get("fraction_ai", 0) >= 0.5:
        return "ki"
    if result.get("fraction_human", 0) >= 0.5:
        return "menneske"
    return None


def count_by_minister(records, unit="words"):
    """-> {minister: {"ki": n, "menneske": n}}. KI-assistert telles ikke."""
    counts = defaultdict(lambda: {"ki": 0, "menneske": 0})
    for record in records:
        result = record.get("svar-pangram")
        if not result:
            continue
        minister = addressed_minister(record)
        if unit == "answers":
            category = answer_category(record)
            if category:
                counts[minister][category] += 1
            continue
        for window in result.get("windows") or []:
            category = window.get("kategori")
            if category not in ("ki", "menneske"):
                continue
            counts[minister][category] += (
                window.get("word_count") or len(window.get("text", "").split())
                if unit == "words" else 1
            )
    return dict(counts)


def shares(counts, top_n=12, sort="diff"):
    """Gjør tellinger om til andeler (prosent) av hver gruppes totalsum.

    Returnerer (rader, totalsum_ki, totalsum_menneske). Hver rad har minister,
    share_a (KI), share_b (menneske), count_a, count_b. Departementer utenom de
    `top_n` med størst gjennomsnittsandel samles i «Andre departementer».
    """
    total_a = sum(c["ki"] for c in counts.values())
    total_b = sum(c["menneske"] for c in counts.values())
    rows = [{
        "minister": minister, "count_a": c["ki"], "count_b": c["menneske"],
        "share_a": 100 * c["ki"] / total_a if total_a else 0.0,
        "share_b": 100 * c["menneske"] / total_b if total_b else 0.0,
    } for minister, c in counts.items()]
    rows.sort(key=lambda r: (-(r["share_a"] + r["share_b"]), r["minister"]))

    if top_n and len(rows) > top_n:
        rest = rows[top_n:]
        rows = rows[:top_n]
        rows.append({
            "minister": OTHER,
            "count_a": sum(r["count_a"] for r in rest), "count_b": sum(r["count_b"] for r in rest),
            "share_a": sum(r["share_a"] for r in rest), "share_b": sum(r["share_b"] for r in rest),
        })

    key = {
        "diff": lambda r: -(r["share_a"] - r["share_b"]),
        "share-a": lambda r: -r["share_a"],
        "share-b": lambda r: -r["share_b"],
    }[sort]
    rest_row = [r for r in rows if r["minister"] == OTHER]
    rows = sorted((r for r in rows if r["minister"] != OTHER), key=lambda r: (key(r), r["minister"]))
    return rows + rest_row, total_a, total_b


# --------------------------------------------------------------------- figur

def plot(rows, total_a, total_b, unit, label_a, label_b, name):
    n = len(rows)
    height = 2.3 + 0.62 * n
    fig, ax = plt.subplots(figsize=(12, height))
    fig.subplots_adjust(left=0.30, right=0.80, top=1 - 1.5 / height, bottom=1.05 / height)

    bar = 0.36
    ys = list(range(n))[::-1]
    max_share = max((max(r["share_a"], r["share_b"]) for r in rows), default=1) or 1
    ax.set_xlim(0, max_share * 1.15)
    for y, row in zip(ys, rows):
        ax.barh(y + bar / 2, row["share_a"], height=bar, color=COLOUR_A, zorder=3)
        ax.barh(y - bar / 2, row["share_b"], height=bar, color=COLOUR_B, zorder=3)
        for offset, share, colour in ((bar / 2, row["share_a"], COLOUR_A), (-bar / 2, row["share_b"], COLOUR_B)):
            ax.text(share + max_share * 0.01, y + offset, f"{no(share)} %", va="center", ha="left",
                    fontsize=10.5, fontweight="bold", color=colour)

    # De faktiske tallene bak prosentene, i en kolonne til høyre.
    unit_name = UNIT_NAMES[unit]
    for y, row in zip(ys, rows):
        ax.annotate(f"{row['count_a']:,} / {row['count_b']:,}".replace(",", " "), xy=(1.03, y),
                    xycoords=("axes fraction", "data"), va="center", ha="left",
                    fontsize=10.5, color=MUTED)
    ax.annotate(f"Antall {unit_name}\n({label_a} / {label_b.lower()})", xy=(1.03, 1.0),
                xycoords="axes fraction", xytext=(0, 14), textcoords="offset points",
                ha="left", va="bottom", fontsize=10, color=MUTED)

    ax.set_yticks(ys)
    ax.set_yticklabels([r["minister"] for r in rows], fontsize=12.5, color=TEXT)
    ax.tick_params(axis="y", length=0, pad=8)
    ax.xaxis.tick_top()
    x_max = max_share * 1.15
    step = next(c for c in (1, 2, 5, 10, 20, 25, 50) if c >= x_max / 5)
    ticks = list(range(0, int(x_max) + 1, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{t} %" for t in ticks])
    ax.tick_params(axis="x", length=0, labelsize=11, colors=MUTED, pad=6)
    ax.grid(axis="x", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "bottom", "left"):
        ax.spines[side].set_visible(False)

    fig.text(0.02, 1 - 0.12 / height, "Hvilken minister spørsmålet var rettet til",
             fontsize=19, fontweight="bold", color=TEXT, ha="left", va="top")
    fig.text(0.02, 1 - 0.55 / height,
             f"Andel av alle {unit_name} i hver gruppe: {label_a} og {label_b.lower()} summerer hver til 100 %.",
             fontsize=11.5, color=MUTED, ha="left", va="top")
    legend_y = 1 - 1.12 / height
    fig.text(0.03, legend_y, "●", color=COLOUR_A, fontsize=17, ha="center", va="center")
    fig.text(0.045, legend_y, label_a, fontsize=12.5, color=TEXT, ha="left", va="center")
    fig.text(0.12, legend_y, "●", color=COLOUR_B, fontsize=17, ha="center", va="center")
    fig.text(0.135, legend_y, label_b, fontsize=12.5, color=TEXT, ha="left", va="center")

    fig.text(0.02, 0.18 / height,
             (f"Grunnlag: {label_a} {total_a:,} {unit_name}; {label_b} {total_b:,} {unit_name}. "
              "Ministeren er den spørsmålet var rettet til. Små grupper gir usikre andeler."
              ).replace(",", " "),
             fontsize=9.5, color=MUTED, ha="left", va="bottom", style="italic")

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "svg"):
        fig.savefig(FIGURE_DIR / f"{name}-{unit_name}.{extension}", dpi=200, facecolor="white")
    plt.close(fig)
    print(f"Lagret {FIGURE_DIR / (name + '-' + unit_name)}.png/.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--unit", choices=list(UNIT_NAMES), default="words",
                        help="Hva som telles: words (standard), segments eller answers")
    parser.add_argument("--top", type=int, default=12,
                        help="Vis de N største departementene, resten samles (0 = alle)")
    parser.add_argument("--sort", choices=["diff", "share-a", "share-b"], default="diff")
    parser.add_argument("--label-a", default="KI")
    parser.add_argument("--label-b", default="Menneske")
    parser.add_argument("--name", default="ministre", help="Prefiks for filnavnene")
    args = parser.parse_args()

    records = common.load_records()
    if not any(r.get("svar-pangram") for r in records):
        raise SystemExit("Ingen Pangram-resultater i hovedfilen. Kjør check_pangram.py først.")
    counts = count_by_minister(records, args.unit)
    rows, total_a, total_b = shares(counts, args.top, args.sort)
    plot(rows, total_a, total_b, args.unit, args.label_a, args.label_b, args.name)


if __name__ == "__main__":
    main()
