"""
Last ned skriftlige spørsmål og svar fra Stortinget og legg dem til i
data/stortingssvar.json.

Hvor listen over spørsmål hentes fra:
    (standard)       Stortingets RSS-feed med nylig besvarte skriftlige spørsmål
                     (den dekker de siste 100 dagene av sesjonen)
    --rss-file F     en kopi av feeden som du har lagret selv
    --session S      Stortingets åpne data for en hel sesjon, f.eks. 2025-2026
                     (bruk denne for å gå lenger tilbake i tid)

For hvert spørsmål hentes hele posten (spørsmål, svar, datoer, dokumentnummer) fra
Stortingets åpne API. Spørsmål som allerede ligger i filen hentes IKKE på nytt og
endres IKKE, så du kan bare kjøre skriptet igjen når du vil ha de nyeste
spørsmålene. Ingen API-nøkkel trengs.

Bruk (fra prosjektmappen):
    python scripts/fetch_stortinget.py
    python scripts/fetch_stortinget.py --dry-run          # bare tell hva som er nytt
    python scripts/fetch_stortinget.py --session 2025-2026
    python scripts/fetch_stortinget.py --limit 50
"""

import argparse
import re
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import common

RSS_URL = (
    "https://www.stortinget.no/no/Stottemeny/RSS/Rss-lister-for-besvarte-sporsmal/"
    "Skriftlige-sporsmal/Skriftlige-sporsmal-og-svar/"
)
SESSION_URL = "https://data.stortinget.no/eksport/skriftligesporsmal?sesjonid={}"
DETAIL_URL = "https://data.stortinget.no/eksport/enkeltsporsmal?NSporsmalId={}"
QUESTION_URL = (
    "https://www.stortinget.no/no/Saker-og-publikasjoner/Sporsmal/"
    "Skriftlige-sporsmal-og-svar/Skriftlig-sporsmal/?qnid={}"
)
DELAY_SECONDS = 0.5
SAVE_EVERY = 10

TITLE_RE = re.compile(
    r"^(?P<title>.*?)\.\s*Besvart:\s*(?P<date>\d{2}\.\d{2}\.\d{4})\s+av\s+(?P<by>.+)$", re.S
)


# ------------------------------------------------------------------- parsing

def local(tag):
    return tag.rsplit("}", 1)[-1]


def child(element, *names):
    """Følg direkte barn etter lokalt navn. None hvis et ledd mangler."""
    for name in names:
        element = next((c for c in element if local(c.tag) == name), None)
        if element is None:
            return None
    return element


def text_of(element, *names):
    found = child(element, *names)
    return (found.text or "").strip() if found is not None else ""


def parse_rss(xml_bytes):
    """-> liste med {'id', 'tittel', 'besvart', 'sporsmal'} i feedens rekkefølge."""
    items = []
    for item in ET.fromstring(xml_bytes).iter("item"):
        qnid = re.search(r"qnid=(\d+)", text_of(item, "link"))
        if not qnid:
            continue
        title = text_of(item, "title")
        match = TITLE_RE.match(title)
        items.append({
            "id": qnid.group(1),
            "tittel": match.group("title").strip() if match else title,
            "besvart": f"{match.group('date')} av {match.group('by').strip()}" if match else "",
            "sporsmal": common.clean_html(text_of(item, "description")),
        })
    return items


def parse_session_list(xml_bytes):
    """-> liste med {'id'} for besvarte skriftlige spørsmål i en sesjonsliste."""
    ids = []
    for element in ET.fromstring(xml_bytes).iter():
        if local(element.tag) != "sporsmal":
            continue
        status = text_of(element, "status")
        qid = text_of(element, "id")
        if qid and status in ("", "besvart"):
            ids.append({"id": qid})
    return ids


def person_name(person):
    if person is None:
        return ""
    return f"{text_of(person, 'fornavn')} {text_of(person, 'etternavn')}".strip()


def minister_title(title):
    """'utenriksministeren' -> 'utenriksminister' (formen som brukes i RSS-en)."""
    return title[:-2] if title.endswith("ministeren") else title


def parse_detail(xml_bytes, rss_item=None):
    """Bygg én post fra API-ets detaljerte spørsmåls-XML."""
    root = ET.fromstring(xml_bytes)
    rss_item = rss_item or {}
    qid = text_of(root, "id")
    number = text_of(root, "sporsmal_nummer")
    session = text_of(root, "sesjon_id")
    answered = common.iso_date(text_of(root, "besvart_dato"))

    asker = child(root, "sporsmal_fra")
    party = text_of(asker, "parti", "id") if asker is not None else ""
    to_title = text_of(root, "sporsmal_til_minister_tittel")
    title = rss_item.get("tittel") or (
        f"Skriftlig spørsmål fra {person_name(asker)} ({party}) til {to_title}"
    )
    answered_by = person_name(child(root, "besvart_av"))
    by_title = minister_title(text_of(root, "besvart_av_minister_tittel"))
    besvart = rss_item.get("besvart") or (
        f"{common.norwegian_date(answered)} av {by_title} {answered_by}".replace("  ", " ")
        if answered else ""
    )
    return {
        "id": qid,
        "sesjon": session,
        "dokument_nr": f"15:{number} ({session})" if number else "",
        "tittel": title,
        "innlevert": common.norwegian_date(text_of(root, "datert_dato")),
        "sendt": common.norwegian_date(text_of(root, "sendt_dato")),
        "besvart": besvart,
        "besvart_dato": answered,
        "begrunnelse": common.clean_html(text_of(root, "begrunnelse")),
        "sporsmal": common.clean_html(text_of(root, "sporsmal")),
        "svar": common.clean_html(text_of(root, "svar")),
        "url": QUESTION_URL.format(qid),
        "detaljer_hentet": True,
        "hentet": date.today().isoformat(),
    }


# ------------------------------------------------------------- sammenslåing

def merge_new(existing, new_records):
    """Legg til poster hvis id ikke finnes fra før. Eksisterende poster endres
    aldri. Returnerer (sammenslått liste, antall lagt til)."""
    known = {r["id"] for r in existing}
    added = [r for r in new_records if r["id"] not in known]
    return existing + added, len(added)


def needs_fetching(items, existing):
    """Spørsmål som ikke ligger i filen ennå (eller der forrige nedlasting feilet)."""
    done = {r["id"] for r in existing if r.get("detaljer_hentet") and r.get("svar")}
    return [item for item in items if item["id"] not in done]


# ------------------------------------------------------------------------ main

def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rss-file", type=Path, help="Bruk en lagret kopi av RSS-feeden")
    parser.add_argument("--session", help="Hent en hel sesjon i stedet, f.eks. 2025-2026")
    parser.add_argument("--limit", type=int, help="Hent høyst N nye spørsmål")
    parser.add_argument("--dry-run", action="store_true", help="Bare rapporter hva som er nytt")
    args = parser.parse_args()

    if args.session:
        print(f"Henter listen for sesjon {args.session} ...")
        items = parse_session_list(common.http_get(SESSION_URL.format(args.session)))
    elif args.rss_file:
        print(f"Leser {args.rss_file}")
        items = parse_rss(args.rss_file.read_bytes())
    else:
        print("Henter RSS-feeden ...")
        items = parse_rss(common.http_get(RSS_URL))

    existing = common.load_records()
    todo = needs_fetching(items, existing)
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(items)} spørsmål i listen, {len(existing)} allerede lagret, {len(todo)} å hente")
    if args.dry_run or not todo:
        return

    common.backup()
    by_id = {r["id"]: r for r in existing}
    failed = 0
    try:
        for number, item in enumerate(todo, start=1):
            print(f"[{number}/{len(todo)}] {item['id']} ...", end=" ", flush=True)
            try:
                record = parse_detail(common.http_get(DETAIL_URL.format(item["id"])), item)
                time.sleep(DELAY_SECONDS)
            except (RuntimeError, ET.ParseError) as error:
                print(f"FEILET ({error})")
                failed += 1
                continue
            # En tidligere mislykket nedlasting kan erstattes. Alt annet beholdes.
            if item["id"] not in by_id or not by_id[item["id"]].get("detaljer_hentet"):
                by_id[item["id"]] = record
            print("ok")
            if number % SAVE_EVERY == 0:
                common.save_records(list(by_id.values()))
    except KeyboardInterrupt:
        print("\nAvbrutt - lagrer det som er hentet.")
    finally:
        common.save_records(list(by_id.values()))
    print(f"\n{len(by_id)} poster i {common.DATA_FILE}")
    if failed:
        print(f"{failed} feilet - kjør skriptet igjen for å prøve på nytt.")


if __name__ == "__main__":
    main()
