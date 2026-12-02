"""
Generelle hjelpefunksjoner for å laste en samling tekster og dele dem i grupper.

Kilder
    - en mappe med .txt-filer -> én tekst per fil; felt: name, text
    - en .json-fil (en liste med poster) -> én tekst per post; teksten er feltet
      gitt av `text_field` (punktsatte stier er tillatt, f.eks. "a.b")
    - med `segments_fields`: hver nøstede tekstbit (f.eks. Pangram-segmenter) er én tekst

Gruppereglene ("NAVN=FELT OP VERDI")
    OP er en av  >=  <=  >  <  ==  !=  ~   (~ betyr «inneholder», uten hensyn til store/små bokstaver)
    FELT er en punktsatt sti inn i posten, f.eks. svar-pangram.fraction_ai
    Første regel som passer, legger teksten i den gruppen. Tekster som ikke passer
    med noen regel, utelates (og telles).

    KI=svar-pangram.fraction_ai>=0.5
    Menneske=svar-pangram.fraction_human>=0.5
    KI=name~ki-tekst            (for .txt-filer: treff på filnavnet)
    Menneske=kategori==menneske (for tekstbiter: treff på bitens egne felt)
"""

import json
import operator
import re
from pathlib import Path

RULE_RE = re.compile(
    r"^\s*(?P<path>[^<>=!~]+?)\s*(?P<op>>=|<=|==|!=|>|<|~)\s*(?P<value>.+?)\s*$"
)
OPERATORS = {
    ">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt,
    "==": operator.eq, "!=": operator.ne,
}


def get_path(record, path):
    """Følg en punktsatt sti gjennom nøstede dicts. None hvis noe mangler."""
    value = record
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def load_segments(records, segments_fields, text_field="text"):
    """Flat ut nøstede tekstbiter til (bit, tekst)-par.

    `segments_fields` er punktsatte stier til en liste med tekstbit-objekter i hver
    post (f.eks. "svar-pangram.windows"). Reglene gjelder bitens egne felt
    (f.eks. kategori==ki). Posten den hører til nås som `parent.<felt>`.
    """
    pairs = []
    for record in records:
        for path in segments_fields:
            for segment in get_path(record, path) or []:
                text = segment.get(text_field)
                if isinstance(text, str) and text.strip():
                    pairs.append(({**segment, "parent": record, "source": path}, text))
    return pairs


def load_texts(source, text_field="text", segments_fields=None):
    """Returner en liste med (post, tekst) fra en mappe med .txt-filer eller en .json-fil.

    Med `segments_fields` blir hver nøstede tekstbit én tekst (se load_segments).
    """
    source = Path(source)
    if segments_fields:
        if source.suffix.lower() != ".json":
            raise SystemExit("Tekstbiter krever en .json-kilde")
        records = json.loads(source.read_text(encoding="utf-8"))
        return load_segments(records, segments_fields, text_field)
    if source.is_dir():
        files = sorted(source.glob("*.txt"))
        if not files:
            raise SystemExit(f"Ingen .txt-filer i {source}")
        return [
            ({"name": f.stem}, f.read_text(encoding="utf-8")) for f in files
        ]
    if source.suffix.lower() == ".json":
        records = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise SystemExit(f"{source} må inneholde en JSON-liste med poster")
        pairs = []
        for index, record in enumerate(records):
            text = get_path(record, text_field)
            if isinstance(text, str) and text.strip():
                record.setdefault("name", str(record.get("id", index)))
                pairs.append((record, text))
        return pairs
    raise SystemExit(f"Kilden må være en mappe med .txt-filer eller en .json-fil: {source}")


def parse_rule(spec):
    """'NAVN=FELT OP VERDI' -> (navn, sti, operator, verdi)."""
    if "=" not in spec:
        raise SystemExit(f"Ugyldig gruppe-regel (forventet NAVN=FELT OP VERDI): {spec}")
    name, expression = spec.split("=", 1)
    match = RULE_RE.match(expression)
    if not name.strip() or not match:
        raise SystemExit(f"Ugyldig gruppe-regel (forventet NAVN=FELT OP VERDI): {spec}")
    value = match.group("value")
    try:
        value = float(value)
    except ValueError:
        pass
    return name.strip(), match.group("path"), match.group("op"), value


def rule_matches(record, path, op, value):
    found = get_path(record, path)
    if found is None:
        return False
    if op == "~":
        return str(value).lower() in str(found).lower()
    if isinstance(value, float):
        try:
            found = float(found)
        except (TypeError, ValueError):
            return False
    return OPERATORS[op](found, value)


def split_into_groups(pairs, rule_specs):
    """Returner ({gruppenavn: [tekster]}, antall tekster som ikke passet med noen regel)."""
    rules = [parse_rule(spec) for spec in rule_specs]
    groups = {name: [] for name, *_ in rules}
    unmatched = 0
    for record, text in pairs:
        for name, path, op, value in rules:
            if rule_matches(record, path, op, value):
                groups[name].append(text)
                break
        else:
            unmatched += 1
    return groups, unmatched
