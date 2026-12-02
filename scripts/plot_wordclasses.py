"""
Sammenlign andelen verb, substantiv, adjektiv og personlige pronomen i KI-tekst og
menneskeskrevet tekst.

Leser ordklassetellingene fra classify_groups.py (analysis/pos-data/), så kjør det
først. Andelen er prosent av *alle* ord i gruppen. For hver ordklasse beregnes også en
95 % konfidensintervall (Wilson) og en tosidig z-test for forskjell i andel, siden
KI-gruppen er liten og små forskjeller lett er tilfeldige.

Personlige pronomen er de ordene spaCy merker som PRON og som står på listen under
(jeg, du, han, hun, det, den, vi, dere, de, meg, deg, ham, henne, oss, dem, seg, man).
Relative og demonstrative pronomen («som», «dette», «hva») og eiendomsord («sin»)
telles ikke. «Verb» er hovedverb (VERB); hjelpeverb (AUX) telles ikke.

Bruk (fra prosjektmappen):
    python scripts/plot_wordclasses.py
    python scripts/plot_wordclasses.py --name stortingssvar-svar

Resultat: analysis/figures/ordklasser-ki-menneske.png/.svg og
analysis/ordklasser-ki-menneske.csv
"""

import argparse
import csv
import json
import math

import matplotlib.pyplot as plt

import common

FIGURE_DIR = common.ANALYSIS_DIR / "figures"
PERSONAL = {"jeg", "du", "han", "hun", "det", "den", "vi", "dere", "de",
            "meg", "deg", "ham", "henne", "oss", "dem", "seg", "man"}
CLASSES = [("NOUN", "Substantiv"), ("VERB", "Verb"), ("ADJ", "Adjektiv"),
           ("PERSONLIG", "Personlige pronomen")]
COLOUR_A, COLOUR_B = "#7a1f5c", "#ee7733"  # KI, menneske
TEXT, MUTED, GRID = "#1a1a1a", "#555555", "#e6e6e6"


def no(value, decimals=1):
    return f"{value:.{decimals}f}".replace(".", ",")


def load(name, group):
    path = common.POS_DIR / f"{name}--{group}.json"
    if not path.exists():
        raise SystemExit(f"Mangler {path}. Kjør classify_groups.py først.")
    return json.loads(path.read_text(encoding="utf-8"))


def class_count(data, key):
    if key == "PERSONLIG":
        return sum(c for w, c in data["word_frequencies"].get("PRON", {}).items() if w in PERSONAL)
    return data["word_class_counts"].get(key, 0)


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def p_value(k1, n1, k2, n2):
    """Tosidig z-test for to andeler (normaltilnærming)."""
    pooled = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = abs(k1 / n1 - k2 / n2) / se
    return math.erfc(z / math.sqrt(2))


def compare(data_a, data_b):
    rows = []
    n_a, n_b = data_a["total_words"], data_b["total_words"]
    for key, label in CLASSES:
        k_a, k_b = class_count(data_a, key), class_count(data_b, key)
        lo_a, hi_a = wilson(k_a, n_a)
        lo_b, hi_b = wilson(k_b, n_b)
        rows.append({
            "klasse": label, "antall_ki": k_a, "antall_menneske": k_b,
            "andel_ki": 100 * k_a / n_a, "andel_menneske": 100 * k_b / n_b,
            "ki_lav": 100 * lo_a, "ki_høy": 100 * hi_a,
            "menneske_lav": 100 * lo_b, "menneske_høy": 100 * hi_b,
            "forskjell_pp": 100 * (k_a / n_a - k_b / n_b),
            "forhold": (k_a / n_a) / (k_b / n_b) if k_b else float("nan"),
            "p": p_value(k_a, n_a, k_b, n_b),
        })
    return rows, n_a, n_b


def plot(rows, n_a, n_b, label_a, label_b, stem):
    fig, ax = plt.subplots(figsize=(11, 6.2))
    fig.subplots_adjust(left=0.07, right=0.97, top=0.78, bottom=0.14)
    width = 0.36
    for i, row in enumerate(rows):
        for offset, key, colour, lo, hi in (
            (-width / 2, "andel_ki", COLOUR_A, "ki_lav", "ki_høy"),
            (width / 2, "andel_menneske", COLOUR_B, "menneske_lav", "menneske_høy"),
        ):
            value = row[key]
            ax.bar(i + offset, value, width=width, color=colour, zorder=3)
            ax.errorbar(i + offset, value, yerr=[[value - row[lo]], [row[hi] - value]],
                        color=TEXT, capsize=3, lw=1, zorder=4)
            ax.text(i + offset, row[hi] + 0.6, f"{no(value)} %", ha="center", va="bottom",
                    fontsize=11, fontweight="bold", color=colour)
        stars = "***" if row["p"] < 0.001 else "**" if row["p"] < 0.01 else "*" if row["p"] < 0.05 else "ikke signifikant"
        ax.text(i, -0.115, f"{row['forhold']:.2f}".replace(".", ",") + "× — " + stars,
                transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=10, color=MUTED)
    ax.set_xticks(range(len(rows)))
    ax.set_xticklabels([r["klasse"] for r in rows], fontsize=13, color=TEXT)
    ax.tick_params(axis="x", length=0, pad=6)
    ax.tick_params(axis="y", labelsize=10.5, colors=MUTED)
    ax.yaxis.set_major_formatter(lambda v, _: f"{no(v, 0)} %")
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_ylim(0, max(r["ki_høy"] for r in rows + rows) * 1.15)
    fig.text(0.02, 0.97, "Ordklasser: KI mot menneskeskrevet tekst", fontsize=19, fontweight="bold",
             color=TEXT, va="top")
    fig.text(0.02, 0.905, "Andel av alle ord i gruppen. Strekene er 95 % konfidensintervall. "
             "Under hver ordklasse: forholdet KI/menneske og signifikans (*** p<0,001, ** p<0,01, * p<0,05).",
             fontsize=10.5, color=MUTED, va="top", wrap=True)
    fig.text(0.03, 0.835, "●", color=COLOUR_A, fontsize=16, va="center")
    fig.text(0.05, 0.835, f"{label_a} ({n_a:,} ord)".replace(",", " "), fontsize=12, va="center")
    fig.text(0.25, 0.835, "●", color=COLOUR_B, fontsize=16, va="center")
    fig.text(0.27, 0.835, f"{label_b} ({n_b:,} ord)".replace(",", " "), fontsize=12, va="center")
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "svg"):
        fig.savefig(FIGURE_DIR / f"{stem}.{extension}", dpi=200, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--name", default="stortingssvar-svar", help="Prefiks på pos-data-filene")
    parser.add_argument("--group-a", default="ki")
    parser.add_argument("--group-b", default="menneske")
    parser.add_argument("--label-a", default="KI")
    parser.add_argument("--label-b", default="Menneske")
    args = parser.parse_args()

    data_a, data_b = load(args.name, args.group_a), load(args.name, args.group_b)
    rows, n_a, n_b = compare(data_a, data_b)
    stem = f"ordklasser-{args.group_a}-{args.group_b}"
    with open(common.ANALYSIS_DIR / f"{stem}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rows)
    for r in rows:
        print(f"{r['klasse']:<20} {args.label_a} {no(r['andel_ki'])} %  {args.label_b} {no(r['andel_menneske'])} %  "
              f"{r['forhold']:.2f}x  p={r['p']:.3g}")
    plot(rows, n_a, n_b, args.label_a, args.label_b, stem)
    print(f"Lagret {FIGURE_DIR / stem}.png/.svg")


if __name__ == "__main__":
    main()
