"""
Nettverksdiagram over ord og ministre i svarene (ikke spørsmålene), for tre
ordmengder: alle ord (alle svar), KI-ord og menneskeord (tekstbitene Pangram har
merket som KI eller menneske).

1. Tobinnet (bimodal) graf: noder er de N hyppigste ordene (type = ord) og ministrene
   (type = minister). Hver enkelt forekomst av et ord i et svar til en minister er én
   egen kant (parallelle kanter, vekt 1).
2. Enmodus-graf: bare ord. To ord får en kant hvis begge er brukt i svar fra samme
   minister. Vekt = antall ministre som har brukt begge.
3. Nodestørrelse = gradtall (antall andre ord et ord er koblet til), skalert 1-10.
4. ForceAtlas2 (egen implementasjon i numpy, som i Gephi) plasserer nodene.

Med mange vanlige ord henger nesten alle ord sammen med nesten alle andre. Derfor
tar hvert ord bare med sine sterkeste koblinger i layout, figur og Gephi-filene (--neighbours).
«Sterkest» = flest felles ministre, og ved likt antall mest like bruksprofil på tvers
av ministre (cosinus). Gradtallet regnes på hele grafen.

Ministeren er den spørsmålet var rettet til (se plot_ministers.py). Stoppord
(«og», «som», «det» ...) er utelatt som standard.

Bruk (fra prosjektmappen):
    python scripts/build_network.py                      # alle, ki og menneske
    python scripts/build_network.py --groups ki --top 1000
    python scripts/build_network.py --neighbours 5 --keep-stopwords

Resultat i analysis/network/<gruppe>/ (alle, ki, menneske):
    bimodal-noder.csv, bimodal-kanter.csv, bimodal-nettverk.gexf
    ord-noder.csv, ord-kanter.csv, ord-nettverk.gexf   (åpnes i Gephi: Fil > Åpne)
    ord-nettverk.png / .svg                            (figuren)
"""

import argparse
import csv
import re
from collections import Counter, defaultdict
from xml.sax.saxutils import escape

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection

import common

OUT_DIR = common.ANALYSIS_DIR / "network"
GROUPS = {"alle": "alle ord", "ki": "KI-ord", "menneske": "menneskeord"}

STOPWORDS = set("""
og i jeg det at en et den til er som på de med han av ikke ikkje der så var meg seg men ett
har om vi min mitt ha hadde hun nå over da ved fra du ut sin dem oss opp man kan hans hvor
eller hva skal selv sjøl her alle vil bli ble blei blitt kunne inn når være kom noen noe ville
dere som deres kun ja etter ned skulle denne for deg si sine sitt mot å meget hvorfor dette
disse uten hvordan ingen din ditt blir samme hvilken hvilke sånn inni mellom vår hver hvem
vors hvis både bare enn fordi før mange også slik vært være båe begge siden dykk dykkar dei
deira deires deim di då eg ein eit eitt elles honom hjå ho hoe henne hennar hennes hit hvem
ikkje ingi inkje korleis korso kva kvar kvarhelst kven kvi kvifor me medan mi mine mykje no
nokon noka nokor noko nokre si sia sidan so somt somme um upp vere vore verte vort varte vart
må bør får gjør gjennom dermed derfor imidlertid videre fortsatt både enten dels blant
under mer mest ved gjøre gjort gjelder fått får skulle måtte hele helt ca nr jf mv bl.a
""".split())

TOKEN = re.compile(r"[^\W\d_]+")


def tokenize(text, keep_stopwords=False):
    text = re.sub(r"\[tabell utelatt\]", " ", text or "").lower()
    return [t for t in TOKEN.findall(text)
            if len(t) > 1 and (keep_stopwords or t not in STOPWORDS)]




# ------------------------------------------------------------------ grafene

def group_texts(record, group):
    """Tekstene i et svar som hører til gruppen (hele svaret, eller tekstbiter)."""
    if group == "alle":
        return [record.get("svar") or ""]
    windows = (record.get("svar-pangram") or {}).get("windows") or []
    return [w.get("text", "") for w in windows if w.get("kategori") == group]


def build_bimodal(records, top_n, keep_stopwords, group):
    """-> (ord, ministre, tellinger[(ord, minister)], totalt[ord])"""
    per_minister = defaultdict(Counter)
    for record in records:
        for text in group_texts(record, group):
            per_minister[common.addressed_minister(record)].update(tokenize(text, keep_stopwords))
    total = Counter()
    for counter in per_minister.values():
        total.update(counter)
    words = [w for w, _ in total.most_common(top_n)]
    ministers = sorted(m for m in per_minister if any(per_minister[m][w] for w in words))
    counts = {(w, m): per_minister[m][w] for w in words for m in ministers if per_minister[m][w]}
    return words, ministers, counts, total


def project(words, ministers, counts):
    """Enmodus-projeksjon. -> (felles ministre (n x n), profil-likhet (n x n), bruk (n x m))"""
    usage = np.array([[counts.get((w, m), 0) for m in ministers] for w in words], dtype=float)
    incidence = (usage > 0).astype(float)
    shared = incidence @ incidence.T
    np.fill_diagonal(shared, 0)
    norm = usage / np.maximum(np.linalg.norm(usage, axis=1, keepdims=True), 1e-9)
    similarity = norm @ norm.T
    np.fill_diagonal(similarity, 0)
    return shared, similarity, usage


def strongest_edges(shared, similarity, neighbours):
    """Hvert ord beholder sine `neighbours` sterkeste koblinger (flest felles ministre,
    deretter mest lik bruksprofil). Da får også sjeldne ord kanter, ikke bare de
    vanligste. -> indekser (i, j) med i < j, uten dubletter."""
    n = len(shared)
    score = np.where(shared > 0, shared + similarity, -1.0)
    np.fill_diagonal(score, -1.0)
    k = min(neighbours, n - 1)
    nearest = np.argpartition(-score, k - 1, axis=1)[:, :k]
    rows = np.repeat(np.arange(n), k)
    cols = nearest.ravel()
    valid = score[rows, cols] > 0
    a, b = np.minimum(rows, cols)[valid], np.maximum(rows, cols)[valid]
    keys = np.unique(a.astype(np.int64) * n + b)
    return keys // n, keys % n


def scale_sizes(degree, low=1.0, high=10.0):
    degree = np.asarray(degree, dtype=float)
    span = degree.max() - degree.min()
    return np.full(len(degree), (low + high) / 2) if span == 0 else low + (high - low) * (degree - degree.min()) / span


# -------------------------------------------------------------- ForceAtlas2

def forceatlas2(weights, iterations=1000, scaling=10.0, gravity=1.0, seed=1,
                linlog=False, prevent_overlap=None):
    """ForceAtlas2 (Jacomy m.fl. 2014) slik Gephi gjør det: frastøting
    ∝ (grad+1)(grad'+1)/avstand, tiltrekning ∝ vekt × avstand, tyngdekraft mot
    sentrum og adaptiv hastighet. weights: symmetrisk matrise. -> (n x 2)"""
    rng = np.random.default_rng(seed)
    n = len(weights)
    pos = rng.uniform(-1, 1, (n, 2)) * np.sqrt(n)
    deg = (weights > 0).sum(axis=1).astype(float)
    mass = deg + 1
    old = np.zeros((n, 2))
    speed, speed_efficiency, tolerance = 1.0, 1.0, 1.0
    for _ in range(iterations):
        delta = pos[:, None, :] - pos[None, :, :]
        dist = np.linalg.norm(delta, axis=2)
        np.fill_diagonal(dist, 1.0)
        dist = np.maximum(dist, 1e-6)
        # frastøting
        rep = scaling * mass[:, None] * mass[None, :] / dist ** 2
        np.fill_diagonal(rep, 0)
        force = (delta * rep[:, :, None]).sum(axis=1)
        # tiltrekning
        factor = weights * (np.log1p(dist) / dist if linlog else 1.0)
        force -= (delta * factor[:, :, None]).sum(axis=1)
        # tyngdekraft
        norm = np.maximum(np.linalg.norm(pos, axis=1), 1e-6)
        force -= gravity * mass[:, None] * pos / norm[:, None]
        # adaptiv hastighet
        swing = np.linalg.norm(force - old, axis=1)
        traction = np.linalg.norm(force + old, axis=1) / 2
        total_swing = (mass * swing).sum()
        total_traction = (mass * traction).sum()
        if total_swing > 0:
            target = tolerance * total_traction / total_swing
            if total_swing / n > 0 and (total_swing / max(total_traction, 1e-9)) > 2:
                speed_efficiency *= 0.5
            speed_efficiency = min(speed_efficiency * (1.05 if total_swing / max(total_traction, 1e-9) < 0.5 else 1.0), 10)
            target = speed_efficiency * target
            speed = min(target, speed * 1.5) if speed else target
        node_speed = 0.1 * speed / (1 + speed * np.sqrt(swing))
        fnorm = np.maximum(np.linalg.norm(force, axis=1), 1e-9)
        node_speed = np.minimum(node_speed, 10.0 / fnorm)
        pos = pos + force * node_speed[:, None]
        old = force
    return pos - pos.mean(axis=0)


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def write_graphml(path, node_rows, edge_rows):
    """Enkel GraphML (uten ekstra bibliotek). node_rows: (id, {attr: verdi})."""
    def kind(value):
        return "double" if isinstance(value, float) else "long" if isinstance(value, int) else "string"
    attrs = {}
    for _, data in node_rows:
        for key, value in data.items():
            attrs.setdefault(key, kind(value))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">']
    for key, typ in attrs.items():
        lines.append(f'<key id="{key}" for="node" attr.name="{key}" attr.type="{typ}"/>')
    lines.append('<key id="weight" for="edge" attr.name="weight" attr.type="double"/>')
    lines.append('<graph id="G" edgedefault="undirected">')
    for node_id, data in node_rows:
        lines.append(f'<node id="{escape(node_id)}">')
        lines += [f'<data key="{k}">{escape(str(v))}</data>' for k, v in data.items()]
        lines.append("</node>")
    for source, target, weight in edge_rows:
        lines.append(f'<edge source="{escape(source)}" target="{escape(target)}">'
                     f'<data key="weight">{weight}</data></edge>')
    lines += ["</graph>", "</graphml>"]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_gexf(path, nodes, edges):
    """GEXF 1.2 med posisjoner, størrelse og farge (viz-modulen), som Gephi leser
    direkte. nodes: (id, label, {attr: verdi}, x, y, størrelse, farge-hex).
    edges: (kilde, mål, vekt)."""
    types = {}
    for _, _, attrs, *_ in nodes:
        for key, value in attrs.items():
            types.setdefault(key, "double" if isinstance(value, float) else
                             "long" if isinstance(value, int) else "string")
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gexf xmlns="http://www.gexf.net/1.2draft" xmlns:viz="http://www.gexf.net/1.2draft/viz" version="1.2">',
           '<graph defaultedgetype="undirected" mode="static">',
           '<attributes class="node">']
    keys = list(types)
    out += [f'<attribute id="{i}" title="{escape(k)}" type="{types[k]}"/>' for i, k in enumerate(keys)]
    out += ['</attributes>', '<nodes>']
    for node_id, label, attrs, x, y, size, colour in nodes:
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        out.append(f'<node id="{escape(node_id)}" label="{escape(label)}">')
        out.append('<attvalues>' + "".join(
            f'<attvalue for="{i}" value="{escape(str(attrs[k]))}"/>' for i, k in enumerate(keys) if k in attrs)
            + '</attvalues>')
        out.append(f'<viz:size value="{size:.2f}"/><viz:position x="{x:.3f}" y="{y:.3f}" z="0"/>'
                   f'<viz:color r="{r}" g="{g}" b="{b}"/>')
        out.append('</node>')
    out += ['</nodes>', '<edges>']
    for i, (a, b, w) in enumerate(edges):
        out.append(f'<edge id="{i}" source="{escape(a)}" target="{escape(b)}" weight="{w}"/>')
    out += ['</edges>', '</graph>', '</gexf>']
    path.write_text("\n".join(out), encoding="utf-8")


# --------------------------------------------------------------------- figur

PALETTE = ["#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948",
           "#b07aa1", "#ff9da7", "#9c755f", "#bab0ac"]


def plot(words, pos, edge_i, edge_j, shared, size, dominant, colours, legend, group_label, path_stem,
         label_top=60):
    n = len(words)
    fig, ax = plt.subplots(figsize=(14, 12))
    ax.set_axis_off()
    ax.set_aspect("equal")
    lo, hi = np.percentile(pos, 1, axis=0), np.percentile(pos, 99, axis=0)
    pad = 0.15 * (hi - lo)
    ax.set_xlim(lo[0] - pad[0], hi[0] + pad[0])
    ax.set_ylim(lo[1] - pad[1], hi[1] + pad[1])
    w = shared[edge_i, edge_j]
    if len(w):
        s_ = (w - w.min() + 1) / (w.max() - w.min() + 1)
        rgba = np.zeros((len(w), 4)); rgba[:, :3] = 0.33; rgba[:, 3] = 0.03 + 0.15 * s_
        ax.add_collection(LineCollection(np.stack([pos[edge_i], pos[edge_j]], axis=1),
                                         colors=rgba, linewidths=0.15 + 0.8 * s_, zorder=1))
    ax.scatter(pos[:, 0], pos[:, 1], s=(size * (1.5 if n <= 500 else 0.8)) ** 2, c=[colours[dominant[x]] for x in words],
               edgecolors="white", linewidths=0.3, zorder=2)
    for i in np.argsort(-size)[:label_top]:
        ax.annotate(words[i], pos[i], ha="center", va="center", fontsize=5 + 0.4 * size[i],
                    color="#111111", zorder=3)
    handles = [plt.Line2D([], [], marker="o", ls="", color=colours[m], label=m, markersize=9) for m in legend]
    ax.legend(handles=handles, title="Ministeren som bruker ordet mest\n(i forhold til størrelsen på ministerens svar)",
              loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False, fontsize=9, title_fontsize=9)
    fig.suptitle(f"Ord som brukes i de samme ministrenes svar: {group_label}", fontsize=18,
                 fontweight="bold", x=0.02, ha="left")
    fig.text(0.02, 0.925,
             f"{n} ord. To ord henger sammen hvis de er brukt i svar fra samme minister "
             f"(hvert ord beholder sine sterkeste koblinger; {len(edge_i):,} kanter vist).\n".replace(",", " ")
             + f"Størrelse = antall ord det er koblet til (gradtall). Merket: de {label_top} med høyest gradtall. "
             "Plassering: ForceAtlas2.", fontsize=10.5, color="#555555", ha="left", va="top")
    for extension in ("png", "svg"):
        fig.savefig(f"{path_stem}.{extension}", dpi=200, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def run_group(records, group, args):
    label = GROUPS[group]
    out = OUT_DIR / group
    out.mkdir(parents=True, exist_ok=True)
    words, ministers, counts, total = build_bimodal(records, args.top, args.keep_stopwords, group)
    if len(words) < 3:
        print(f"[{label}] for få ord - hopper over")
        return
    shared, similarity, usage = project(words, ministers, counts)
    n = len(words)
    degree = (shared > 0).sum(axis=1)
    size = scale_sizes(degree)
    print(f"[{label}] {n} ord, {len(ministers)} ministre, {int(usage.sum())} forekomster, "
          f"{int((shared > 0).sum() // 2)} ord-ord-kanter i hele grafen "
          f"(gradtall {degree.min()}-{degree.max()})")

    edge_i, edge_j = strongest_edges(shared, similarity, args.neighbours)
    layout = np.zeros((n, n))
    layout[edge_i, edge_j] = layout[edge_j, edge_i] = shared[edge_i, edge_j] / shared.max()
    iterations = args.iterations or (1000 if n <= 300 else 300)
    pos = forceatlas2(layout, iterations, args.scaling, args.gravity, linlog=args.linlog)

    minister_size = usage.sum(axis=0)
    dominant = {w: ministers[int(np.argmax(usage[i] / np.maximum(minister_size, 1)))] for i, w in enumerate(words)}
    ranked = [m for m, _ in Counter(dominant.values()).most_common()]
    legend = ranked[:len(PALETTE) - 1]
    colours = {m: (PALETTE[legend.index(m)] if m in legend else PALETTE[-1]) for m in ministers}

    # --- tobinnet graf: én kant per forekomst
    bimodal_edges = [(w, f"minister:{m}", 1) for (w, m), c in counts.items() for _ in range(c)]
    write_csv(out / "bimodal-noder.csv", ["id", "label", "type"],
              [(w, w, "ord") for w in words] + [(f"minister:{m}", m, "minister") for m in ministers])
    write_csv(out / "bimodal-kanter.csv", ["kilde", "mål", "vekt"], bimodal_edges)

    # --- enmodus: de sterkeste kantene
    kept = [(words[i], words[j], int(shared[i, j])) for i, j in zip(edge_i, edge_j)]
    write_csv(out / "ord-noder.csv", ["id", "label", "type", "minister", "gradtall", "x", "y"],
              [(w, w, "ord", dominant[w], int(degree[i]), round(float(pos[i, 0]), 3), round(float(pos[i, 1]), 3))
               for i, w in enumerate(words)])
    write_csv(out / "ord-kanter.csv", ["kilde", "mål", "vekt"], kept)

    scale = 30
    word_nodes = [(w, w, {"type": "ord", "minister": dominant[w], "gradtall": int(degree[i])},
                   float(pos[i, 0]) * scale, float(pos[i, 1]) * scale, float(size[i]), colours[dominant[w]])
                  for i, w in enumerate(words)]
    write_gexf(out / "ord-nettverk.gexf", word_nodes, kept)
    index = {w: i for i, w in enumerate(words)}
    minister_nodes = []
    for j, m in enumerate(ministers):
        mine = np.where(usage[:, j] > 0)[0]
        centre = (pos[mine] * usage[mine, j][:, None]).sum(axis=0) / usage[mine, j].sum()
        minister_nodes.append((f"minister:{m}", m, {"type": "minister"},
                               float(centre[0]) * scale, float(centre[1]) * scale, 10.0, "#222222"))
    write_gexf(out / "bimodal-nettverk.gexf", word_nodes + minister_nodes, bimodal_edges)

    plot(words, pos, edge_i, edge_j, shared, size, dominant, colours, legend, label, out / "ord-nettverk")
    print(f"[{label}] lagret i {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--groups", nargs="+", choices=list(GROUPS), default=list(GROUPS),
                        help="Hvilke ordmengder (standard: alle ki menneske)")
    parser.add_argument("--top", type=int, default=2000, help="Antall ord per gruppe (standard 2000)")
    parser.add_argument("--neighbours", type=int, default=10,
                        help="Hvert ord beholder sine N sterkeste ord-ord-koblinger (standard 10)")
    parser.add_argument("--keep-stopwords", action="store_true", help="Ta med stoppord")
    parser.add_argument("--iterations", type=int, default=None,
                        help="Iterasjoner i ForceAtlas2 (standard: 1000, eller 300 ved over 300 ord)")
    parser.add_argument("--linlog", action="store_true", help="LinLog-modus i ForceAtlas2")
    parser.add_argument("--gravity", type=float, default=1.0)
    parser.add_argument("--scaling", type=float, default=2.0)
    args = parser.parse_args()

    records = common.load_records()
    for group in args.groups:
        run_group(records, group, args)


if __name__ == "__main__":
    main()
