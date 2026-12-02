"""
Felles hjelpefunksjoner: stier, hovedfilen (JSON), HTTP med nye forsøk og tekstrensing.

Hovedfilen (data/stortingssvar.json) er én JSON-liste med ett objekt per skriftlig
spørsmål med svar. Alle skriptene legger til i den. Det som allerede står der blir
aldri overskrevet eller fjernet, med mindre du ber om det (--force).
"""

import html
import http.client
import json
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "stortingssvar.json"
ANALYSIS_DIR = ROOT / "analysis"
POS_DIR = ANALYSIS_DIR / "pos-data"
WORDCLOUD_DIR = ANALYSIS_DIR / "wordclouds"


# ------------------------------------------------------------------ hovedfilen

def load_records(path=DATA_FILE):
    """Les hovedfilen (tom liste hvis den ikke finnes ennå)."""
    path = Path(path)
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        normalise(record)
    return records


def normalise(record):
    """Fyll inn avledede felter på poster lagret av eldre versjoner."""
    if not record.get("besvart_dato"):
        match = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", record.get("besvart", ""))
        if match:
            day, month, year = match.groups()
            record["besvart_dato"] = f"{year}-{month}-{day}"
    if not record.get("sesjon"):
        match = re.search(r"\((\d{4}-\d{4})\)", record.get("dokument_nr", ""))
        if match:
            record["sesjon"] = match.group(1)
    return record


def sort_records(records):
    """Nyeste svar først. Fast rekkefølge gir små diffs i git."""
    return sorted(
        records,
        key=lambda r: (r.get("besvart_dato", ""), int(r["id"]) if str(r["id"]).isdigit() else 0),
        reverse=True,
    )


def save_records(records, path=DATA_FILE):
    """Skriv hovedfilen atomisk (en krasj etterlater aldri en halvskrevet fil)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(sort_records(records), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    tmp.replace(path)


def backup(path=DATA_FILE):
    """Ta én rullerende sikkerhetskopi (data/stortingssvar.json.bak, ikke i git)."""
    path = Path(path)
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))


# ------------------------------------------------------------------------ HTTP

def http_get(url, retries=6):
    """GET med nye forsøk. For mange forespørsler (429), serverfeil og avbrutte
    forbindelser prøves på nytt med økende ventetid. Retry-After følges hvis
    serveren sender den."""
    request = urllib.request.Request(url, headers={"User-Agent": "stortings-KI-research"})
    for attempt in range(1, retries + 1):
        wait = 5 * 2 ** (attempt - 1)  # 5, 10, 20, 40, 80 sekunder
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == retries:
                raise RuntimeError(f"{url}: HTTP {error.code}") from None
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            print(f"(HTTP {error.code}, venter {wait} s)", end=" ", flush=True)
        except (OSError, http.client.HTTPException) as error:  # brudd, tidsavbrudd, DNS ...
            if attempt == retries:
                raise RuntimeError(f"{url}: {error}") from None
            print(f"({type(error).__name__}, venter {wait} s)", end=" ", flush=True)
        time.sleep(wait)


# ------------------------------------------------------------- tekst og datoer

def clean_html(text):
    """Gjør API-ets HTML-aktige tekst om til ren tekst. Innlimte tabulatorskilte
    tabeller (vedlegg) erstattes med markøren [tabell utelatt]."""
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    out, in_table = [], False
    for line in (line.rstrip() for line in text.split("\n")):
        if line.count("\t") >= 3:
            if not in_table:
                out.append("[tabell utelatt]")
            in_table = True
            continue
        in_table = False
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def iso_date(value):
    """'2026-11-09T15:47:20' -> '2026-11-09' ('' for manglende datoer og plassholderdatoer)."""
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    if not match or match.group(1) == "0001":
        return ""
    return "-".join(match.groups())


def norwegian_date(value):
    """'2026-11-09...' -> '09.11.2026'."""
    iso = iso_date(value)
    return ".".join(reversed(iso.split("-"))) if iso else ""


def addressed_minister(record):
    """Ministeren spørsmålet var rettet til, utledet av tittelen.

    «Skriftlig spørsmål fra X (SV) til helse- og omsorgsministeren»
    -> «Helse- og omsorgsminister».
    """
    match = re.search(r"\btil\s+([^.]+?)\s*$", record.get("tittel", ""))
    if not match:
        return "Ukjent"
    title = match.group(1).strip()
    if title.endswith("ministeren"):
        title = title[:-2]
    return title[:1].upper() + title[1:]
