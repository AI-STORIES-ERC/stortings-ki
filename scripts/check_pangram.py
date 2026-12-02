"""
Send hvert spørsmål og hvert svar hver for seg til Pangram (en detektor for
KI-tekst) og lagre hele svaret i data/stortingssvar.json.

For hver post legges to felt til:
    spørsmål-pangram   Pangrams svar for spørsmålsteksten
    svar-pangram       Pangrams svar for svarteksten
Hvert felt inneholder alt Pangram sender tilbake (samlede andeler, overskrift osv.)
og `windows`: tekstbitene Pangram har merket. Hver tekstbit får i tillegg
    nr         plassen i teksten
    kategori   ki | ki_assistert | menneske | ukjent   (avledet av `label`)

Tekster som allerede har et resultat hoppes over (og overskrives aldri, med mindre
du bruker --force). Når du kjører dette etter en ny nedlasting, sendes derfor bare
de nye tekstene.

API-nøkkel: lagres aldri i prosjektet. Den letes opp i denne rekkefølgen:
    1. --key-file STI
    2. miljøvariabelen PANGRAM_API_KEY
    3. filen som miljøvariabelen PANGRAM_KEY_FILE peker på
    4. ~/.pangram/key.txt

Bruk (fra prosjektmappen):
    python scripts/check_pangram.py --limit 5       # prøv noen få tekster først
    python scripts/check_pangram.py
    python scripts/check_pangram.py --export-only   # skriv bare CSV-filene på nytt

Skriver også analysis/pangram-summary.csv (én rad per spørsmål) og
analysis/pangram-segments.csv (én rad per tekstbit).
"""

import argparse
import csv
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import common

API_URL = "https://text.external-api.pangram.com/task"
DEFAULT_KEY_FILE = Path.home() / ".pangram" / "key.txt"
POLL_SECONDS = 2
TIMEOUT_SECONDS = 300
SAVE_EVERY = 5

# (feltet med teksten, feltet Pangram-resultatet lagres i)
TARGETS = [
    ("sporsmal", "spørsmål-pangram"),
    ("svar", "svar-pangram"),
]
SUMMARY_FIELDS = [
    "headline", "prediction_short", "fraction_ai", "fraction_ai_assisted",
    "fraction_human", "num_ai_segments", "num_ai_assisted_segments",
    "num_human_segments",
]
SEGMENT_FIELDS = [
    "id", "kilde", "nr", "kategori", "label", "ai_assistance_score",
    "confidence", "word_count", "start_index", "end_index", "text",
]


# ----------------------------------------------------------------------- nøkkel

def find_api_key(key_file=None, required=True):
    candidates = []
    if key_file:
        candidates.append(Path(key_file).expanduser())
    if os.environ.get("PANGRAM_API_KEY"):
        return os.environ["PANGRAM_API_KEY"].strip()
    if os.environ.get("PANGRAM_KEY_FILE"):
        candidates.append(Path(os.environ["PANGRAM_KEY_FILE"]).expanduser())
    candidates.append(DEFAULT_KEY_FILE)
    for path in candidates:
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
    if required:
        raise SystemExit(
            f"Fant ingen Pangram-nøkkel. Legg den i {DEFAULT_KEY_FILE}, eller sett "
            "PANGRAM_API_KEY / PANGRAM_KEY_FILE, eller bruk --key-file."
        )
    return None


# ------------------------------------------------------------------------ Pangram

def api_request(url, api_key, payload=None, retries=6):
    """GET/POST med nye forsøk. 429, serverfeil og avbrutte forbindelser
    venter og prøver på nytt."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"x-api-key": api_key}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(url, data=data, headers=headers)
        wait = 5 * 2 ** (attempt - 1)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")[:300]
            if error.code not in (429, 500, 502, 503, 504) or attempt == retries:
                raise RuntimeError(f"HTTP {error.code}: {body}") from None
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            print(f"(HTTP {error.code}, venter {wait} s)", end=" ", flush=True)
        except (OSError, http.client.HTTPException) as error:  # brudd, tidsavbrudd, DNS ...
            if attempt == retries:
                raise RuntimeError(str(error)) from None
            print(f"({type(error).__name__}, venter {wait} s)", end=" ", flush=True)
        time.sleep(wait)


def categorize(label):
    """Gjør Pangrams label for en tekstbit om til ki / ki_assistert / menneske.

    'AI-Generated' -> ki; 'AI-Assisted' (alt med 'assisted') -> ki_assistert;
    'Human Written' -> menneske. Den opprinnelige labelen beholdes alltid også.
    """
    low = (label or "").lower()
    if "assist" in low:
        return "ki_assistert"
    if "human" in low or "not ai" in low:
        return "menneske"
    if "ai" in low:
        return "ki"
    return "ukjent"


def enrich(result):
    """Legg `nr` og `kategori` til på hver tekstbit. Pangrams egne felt røres
    ikke. Trygt å kjøre flere ganger."""
    for number, window in enumerate(result.get("windows") or []):
        window.setdefault("nr", number)
        window["kategori"] = categorize(window.get("label"))
    return result


def check_text(text, api_key, dashboard_link=False):
    payload = {"text": text}
    if dashboard_link:
        payload["public_dashboard_link"] = True
    task = api_request(API_URL, api_key, payload)
    task_url = f"{API_URL}/{task['task_id']}"
    deadline = time.time() + TIMEOUT_SECONDS
    while time.time() < deadline:
        result = api_request(task_url, api_key)
        if result.get("stage") in ("STAGE_SUCCESS", "STAGE_FAILED"):
            result.setdefault("task_id", task["task_id"])
            return enrich(result)
        time.sleep(POLL_SECONDS)
    raise RuntimeError("Tidsavbrudd mens vi ventet på Pangram")


# ------------------------------------------------------------------------ eksport

def export_csv(records):
    """Skriv de to flate CSV-filene som brukes i regneark og til rask oversikt."""
    common.ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)

    fields = ["id", "dokument_nr", "besvart_dato"]
    for _, key in TARGETS:
        prefix = key.split("-")[0]
        fields += [f"{prefix}_ord"] + [f"{prefix}_{name}" for name in SUMMARY_FIELDS]
    with (common.ANALYSIS_DIR / "pangram-summary.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for record in records:
            row = {k: record.get(k, "") for k in ("id", "dokument_nr", "besvart_dato")}
            for text_field, key in TARGETS:
                prefix = key.split("-")[0]
                result = record.get(key) or {}
                row[f"{prefix}_ord"] = len((record.get(text_field) or "").split())
                for name in SUMMARY_FIELDS:
                    row[f"{prefix}_{name}"] = result.get(name, "")
            writer.writerow(row)

    with (common.ANALYSIS_DIR / "pangram-segments.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=SEGMENT_FIELDS)
        writer.writeheader()
        for record in records:
            for _, key in TARGETS:
                for window in (record.get(key) or {}).get("windows") or []:
                    row = {name: window.get(name, "") for name in SEGMENT_FIELDS}
                    row["id"] = record["id"]
                    row["kilde"] = key.split("-")[0]
                    writer.writerow(row)


# -------------------------------------------------------------------------- main

def process(records, api_key, args):
    sent = 0
    for number, record in enumerate(records, start=1):
        for text_field, key in TARGETS:
            text = (record.get(text_field) or "").strip()
            if not text:
                continue
            if record.get(key) and not args.force:
                continue
            if args.limit and sent >= args.limit:
                return
            print(f"[{number}/{len(records)}] {record['id']} {text_field} ...", end=" ", flush=True)
            try:
                record[key] = check_text(text, api_key, args.dashboard_link)
            except RuntimeError as error:
                print(f"FEILET ({error})")
                if "HTTP 401" in str(error) or "HTTP 402" in str(error):
                    raise SystemExit("Stopper: sjekk API-nøkkelen / kreditter.") from None
                continue
            sent += 1
            print(record[key].get("prediction_short") or record[key].get("headline"))
            if sent % SAVE_EVERY == 0:
                common.save_records(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--key-file", help="Fil som inneholder Pangram-nøkkelen")
    parser.add_argument("--limit", type=int, help="Send høyst N tekster i denne kjøringen")
    parser.add_argument("--force", action="store_true", help="Gjør om tekster som allerede har resultat")
    parser.add_argument("--export-only", action="store_true", help="Skriv bare CSV-filene på nytt")
    parser.add_argument(
        "--dashboard-link", action="store_true",
        help="Be Pangram om en OFFENTLIG dashboard-lenke per tekst (av som standard)",
    )
    args = parser.parse_args()

    records = common.load_records()
    if not records:
        raise SystemExit(f"Ingen poster i {common.DATA_FILE}. Kjør fetch_stortinget.py først.")

    # Resultater fra eldre versjoner kan mangle `kategori`. Legg den til (uten API-kall).
    for record in records:
        for _, key in TARGETS:
            if isinstance(record.get(key), dict):
                enrich(record[key])

    if not args.export_only:
        api_key = find_api_key(args.key_file)
        common.backup()
        try:
            process(records, api_key, args)
        except KeyboardInterrupt:
            print("\nAvbrutt - lagrer fremdriften.")
        finally:
            common.save_records(records)  # også ved uventede feil
    export_csv(records)
    done = sum(1 for r in records if r.get("svar-pangram"))
    print(f"\n{done}/{len(records)} svar har Pangram-resultat. Lagret i {common.DATA_FILE}")


if __name__ == "__main__":
    main()
