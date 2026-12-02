"""
Lag firedelte ordskyer (substantiv, adjektiv, adverb og verb) fra JSON-filene i
analysis/pos-data/ (laget av classify_groups.py). Trenger ikke spaCy.

Bruk (fra prosjektmappen):
    python scripts/plot_wordclouds.py                              # alle filer
    python scripts/plot_wordclouds.py "stortingssvar*--*.json"     # bare filer som passer

Resultat: analysis/wordclouds/<filnavn>.png
Oppsett:  pip install wordcloud matplotlib

Fargene velges ut fra ordets stavemåte, så samme ord har samme farge i alle skyene
(praktisk når du sammenligner grupper).
"""

import argparse
import hashlib
import json

import matplotlib.pyplot as plt
from wordcloud import WordCloud

import common

TOP_N = 50

CATEGORIES = {
    "NOUN": "Substantiv",
    "ADJ": "Adjektiv",
    "ADV": "Adverb",
    "VERB": "Verb",
}

# ColorBrewer Set2-paletten
PALETTE = [
    "#66c2a5", "#fc8d62", "#8da0cb", "#e78ac3",
    "#a6d854", "#ffd92f", "#e5c494", "#b3b3b3",
]


def consistent_colour(word, **kwargs):
    # Stabil mellom kjøringer og filer, uavhengig av Pythons tilfeldige hash().
    digest = hashlib.md5(word.encode("utf-8")).hexdigest()
    return PALETTE[int(digest, 16) % len(PALETTE)]


def plot_file(json_file):
    data = json.loads(json_file.read_text(encoding="utf-8"))
    frequencies = data["word_frequencies"]

    fig, axes = plt.subplots(2, 2, figsize=(18, 14))
    for ax, (pos, title) in zip(axes.flatten(), CATEGORIES.items()):
        counts = frequencies.get(pos, {})
        top_words = dict(sorted(counts.items(), key=lambda item: item[1], reverse=True)[:TOP_N])

        ax.set_title(title, fontsize=26, pad=20)
        if not top_words:
            ax.axis("off")
            continue

        cloud = WordCloud(
            width=1000, height=700, background_color="white", max_words=TOP_N,
            collocations=False, relative_scaling=0.5,
        ).generate_from_frequencies(top_words)
        cloud.recolor(color_func=consistent_colour)
        ax.imshow(cloud, interpolation="bilinear")
        ax.axis("off")

    grouped = "group" in data
    if grouped:
        fig.suptitle(
            f"{data['corpus']}: {data['group']} ({data['n_texts']} tekster, "
            f"{data['total_words']:,} ord)",
            fontsize=30, y=0.995,
        )
    fig.subplots_adjust(
        left=0.03, right=0.97, top=0.93 if grouped else 0.96,
        bottom=0.04, wspace=0.12, hspace=0.18,
    )

    common.WORDCLOUD_DIR.mkdir(parents=True, exist_ok=True)
    output_file = common.WORDCLOUD_DIR / f"{json_file.stem}.png"
    fig.savefig(output_file, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Lagret {output_file}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("pattern", nargs="?", default="*.json",
                        help='Bare filer som passer med mønsteret, f.eks. "stortingssvar*--*.json"')
    args = parser.parse_args()

    json_files = sorted(common.POS_DIR.glob(args.pattern))
    if not json_files:
        raise SystemExit(
            f"Ingen filer som passer med {args.pattern} i {common.POS_DIR}. Kjør classify_groups.py først."
        )
    for json_file in json_files:
        plot_file(json_file)
    print("Ferdig med ordskyene.")


if __name__ == "__main__":
    main()
