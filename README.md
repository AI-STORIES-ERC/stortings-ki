# stortings-KI

NB: Kode og teksten i denne README-filen er generert ved hjelp av Claude og er per 2.12.2026 ikke grundig kontrollert for feil. -Jill

Skriftlige spørsmål og svar fra Stortinget, sendt gjennom en detektor for
KI-tekst, med verktøy for å laste ned nytt materiale, klassifisere det og
sammenligne menneskeskrevne og KI-skrevne tekstbiter.

Repoet inneholder dataene og alt som trengs for å **laste ned**, **klassifisere**
(med [Pangram](https://www.pangram.com/)) og **analysere** dem (ordklasser og
ordskyer for menneskeskrevne, KI-genererte og KI-assisterte tekstbiter).

> Detektorens resultat er et statistisk anslag, ikke et bevis for hvem som har
> skrevet teksten. Svarene skrives av departementene (embetsverk og statsråder),
> så «forfatter» betyr alltid et kollektiv. Se [Begrensninger](#begrensninger).

## Kom i gang

```bash
git clone <dette repoet>
cd stortings-KI

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m spacy download nb_core_news_sm
```

Dataene i `data/stortingssvar.json` kan analyseres med en gang:

```bash
python scripts/classify_groups.py                       # tell ordklasser per gruppe
python scripts/plot_wordclouds.py "stortingssvar*--*.json"
python scripts/plot_comparison.py                       # KI mot menneske, per ordklasse
```

Ordskyene havner i `analysis/wordclouds/` og sammenligningsfigurene i `analysis/figures/` (PNG og SVG).

## Oppdatere med nye spørsmål (f.eks. én gang i måneden)

```bash
python scripts/run_all.py
```

Dette laster ned de nyeste besvarte skriftlige spørsmålene, sender bare de
**nye** tekstene til Pangram og tegner analysen på nytt. Hvert trinn legger bare
til materiale: spørsmål som allerede ligger i `data/stortingssvar.json`, blir
aldri hentet på nytt, endret eller slettet. En sikkerhetskopi av forrige versjon
ligger i `data/stortingssvar.json.bak` (følger ikke med i git).

Stortingets RSS-feed dekker bare de siste 100 dagene, så oppdater minst hver
andre måned. For å gå lenger tilbake kan du hente en hel sesjon:

```bash
python scripts/fetch_stortinget.py --session 2025-2026
```

## Trinnene

| Skript | Hva det gjør | Trenger |
|---|---|---|
| `scripts/fetch_stortinget.py` | Laster ned spørsmål og svar og legger nye til i hovedfilen. Valg: `--dry-run`, `--limit N`, `--session 2025-2026`, `--rss-file FIL`. | ingenting (ingen nøkkel) |
| `scripts/check_pangram.py` | Sender hvert spørsmål og hvert svar **hver for seg** til Pangram og lagrer hele svaret. Valg: `--limit N`, `--force`, `--export-only`. | Pangram API-nøkkel |
| `scripts/classify_groups.py` | Teller ordklasser (spaCy, norsk bokmål) for grupper av tekster slått sammen. Som standard: alle *menneske*-, *KI*- og *KI-assistert*-tekstbiter i svarene. | spaCy |
| `scripts/plot_wordclouds.py` | Tegner en firedelt ordsky (substantiv, adjektiv, adverb, verb) per gruppe. | wordcloud, matplotlib |
| `scripts/plot_comparison.py` | Tegner en *dumbbell plot* (prikk-og-strek) per ordklasse: de ti ordene med størst forskjell mellom KI og menneskeskrevet tekst. Viser andel av ordene i samme ordklasse i hver gruppe, forskjellen i prosentpoeng og forholdet (f.eks. `5,0x` eller `−9,7x`: hvor mange ganger oftere eller sjeldnere KI bruker ordet). Valg: `--select diff\|ratio\|freq-b\|freq-a\|mean`, `--sort rank\|signed`, `--top`, `--pos`, `--base pos\|all`, `--min-count`. KI-assistert er utelatt (for få ord). | matplotlib |
| `scripts/plot_ministers.py` | Tegner et stolpediagram over hvilken minister spørsmålet var rettet til, som andel av hver gruppe (KI og menneske summerer hver til 100 %), med antallet ved siden av. Valg: `--unit words\|segments\|answers`, `--top`, `--sort diff\|share-a\|share-b`. | matplotlib |
| `scripts/export_texts.py` | Samler alle KI- og menneske-tekstbitene i hver sin tekstfil (`analysis/texts/ki.txt`, `menneske.txt`). Valg: `--categories`, `--ids`. | ingenting |
| `scripts/hvem_verb.py` | Skriv inn et verb (`vil`, `skal` ...) og se hvem eller hva som står rett foran det («jeg vil», «regjeringen vil», ...) med antall og andel i KI-tekst mot menneskeskrevet tekst. Alt annet samles som «annet». Valg: `--topp`, `--eksempler`, `--personer`, `--navn`. Skriver bare tekst. | ingenting |
| `scripts/subjekt_verb.py` | Som `hvem_verb.py`, men finner subjektet med syntaktisk analyse (spaCy) og sorterer det i person, institusjon, sted, tomt subjekt («det vil»), henvisende («dette vil»), relativt «som», ting/abstrakt og uten subjekt. Valg: `--setninger N`, `--detaljer N`, `--los-opp-som`. | spaCy |
| `scripts/subjekt_setninger.py` | Finner subjektet i hver setning (spaCy), uansett verb, og viser kategorier og vanligste subjektord i KI-tekst mot menneskeskrevet tekst. Valg: `--alle-ledd`, `--lemma`, `--topp N`, `--setninger N`. | spaCy |
| `scripts/plot_wordclasses.py`# | Søylediagram over andelen substantiv, verb, adjektiv og personlige pronomen (av alle ord) i KI-tekst mot menneskeskrevet tekst, med 95 % konfidensintervall og signifikanstest. Bruker pos-data fra `classify_groups.py`. | matplotlib |
| `scripts/build_network.py` | Nettverk av de 2000 hyppigste ordene og ministrene, for tre ordmengder: alle svar, KI-tekstbiter og menneske-tekstbiter. Tobinnet graf (ord–minister, én kant per forekomst) og ord–ord-graf (kant = brukt i svar fra samme minister, vekt = antall felles ministre; nodestørrelse = gradtall 1–10), plassert med ForceAtlas2. Hvert ord beholder sine sterkeste koblinger (`--neighbours`). Skriver CSV, GEXF (åpnes i Gephi) og figur til `analysis/network/<gruppe>/`. Valg: `--groups`, `--top`, `--neighbours`, `--keep-stopwords`. | matplotlib, numpy |
| `scripts/run_all.py` | Kjører alle trinnene i rekkefølge. | |

`classify_groups.py` er ikke begrenset til dette materialet. Det kan gruppere
hvilken som helst samling tekster (en mappe med `.txt`-filer eller en JSON-liste)
med enkle regler som `--group "KI=name~gpt"`. Kjør
`python scripts/classify_groups.py --help` og se docstringene for eksempler.

### Pangram API-nøkkel

Nøkkelen lagres aldri i repoet. `check_pangram.py` leter etter den i denne
rekkefølgen:

1. `--key-file STI`
2. miljøvariabelen `PANGRAM_API_KEY`
3. en fil som miljøvariabelen `PANGRAM_KEY_FILE` peker på
4. `~/.pangram/key.txt`

Slik lagrer du den uten at den havner i terminalhistorikken: kopier nøkkelen og kjør

```bash
mkdir -p ~/.pangram
pbpaste > ~/.pangram/key.txt         # macOS; på Linux bruk xclip/wl-paste
chmod 600 ~/.pangram/key.txt
```

`.gitignore` blokkerer `.env` og `*key*.txt`, men hold likevel nøkkelen utenfor
prosjektmappen. Uten nøkkel hopper `run_all.py` bare over Pangram-trinnet.

## Data

Alt ligger i én fil, `data/stortingssvar.json`: en liste med ett objekt per
spørsmål og svar, nyeste først.

```jsonc
{
  "id": "130175",                       // Stortingets spørsmåls-id
  "sesjon": "2026-2027",
  "dokument_nr": "15:566 (2026-2027)",
  "tittel": "Skriftlig spørsmål fra Marian Hussein (SV) til utenriksministeren",
  "innlevert": "09.11.2026",
  "sendt": "09.11.2026",
  "besvart": "16.11.2026 av utenriksminister Espen Barth Eide",
  "besvart_dato": "2026-11-16",         // ISO-dato, for sortering og filtrering
  "begrunnelse": "...",                 // stortingsrepresentantens begrunnelse, hvis noen
  "sporsmal": "...",                    // spørsmålet
  "svar": "...",                        // svaret (lange tabeller erstattet med [tabell utelatt])
  "url": "https://www.stortinget.no/...?qnid=130175",
  "spørsmål-pangram": { ... },          // Pangrams svar for spørsmålet
  "svar-pangram": {                     // Pangrams svar for svaret
    "headline": "Human Written",
    "prediction_short": "Human",
    "fraction_ai": 0.0,                 // andelen av teksten som er vurdert som KI-generert
    "fraction_ai_assisted": 0.0,
    "fraction_human": 1.0,
    "windows": [                        // tekstbitene Pangram har merket
      {
        "nr": 0,
        "text": "...",
        "label": "Human Written",       // Pangrams egen label
        "kategori": "menneske",         // vår: ki | ki_assistert | menneske | ukjent
        "ai_assistance_score": 0.0,
        "confidence": "High"
        // ...pluss alt annet Pangram sender for tekstbiten
      }
    ]
  }
}
```

`spørsmål-pangram` og `svar-pangram` inneholder alt Pangram sender tilbake. Bare
`nr` og `kategori` på hver tekstbit er lagt til av dette prosjektet. Poster som
ikke er sendt til Pangram ennå, mangler disse to feltene.

`check_pangram.py` skriver også to flate filer for regneark og rask oversikt:
`analysis/pangram-summary.csv` (én rad per spørsmål) og
`analysis/pangram-segments.csv` (én rad per tekstbit, koblet til spørsmålet eller
svaret med `id` og `kilde`).

### Hvor dataene kommer fra

Spørsmål og svar kommer fra Stortingets åpne data
([data.stortinget.no](https://data.stortinget.no/)) og RSS-feeder. Sjekk
[bruksvilkårene](https://data.stortinget.no/om-datatjenesten/bruksvilkar/) før du
gjenbruker dataene. Pangram er en kommersiell tjeneste. De lagrede svarene er
tjenestens resultat på disse offentlige tekstene.

## Mappestruktur

```text
stortings-KI/
├── data/
│   └── stortingssvar.json        # hovedfilen: spørsmål, svar, Pangram-resultater
├── scripts/
│   ├── fetch_stortinget.py       # 1. nedlasting
│   ├── check_pangram.py          # 2. klassifisering med Pangram
│   ├── classify_groups.py        # 3. ordklasser per gruppe
│   ├── plot_wordclouds.py        # 4. ordskyer
│   ├── plot_comparison.py        # 5. KI mot menneske: prikk-og-strek-figurer
│   ├── plot_ministers.py         # 6. fordeling på minister (stolpediagram)
│   ├── plot_wordclasses.py       # ordklasseandeler: KI mot menneske
│   ├── build_network.py          # 7. ord–minister-nettverk (ForceAtlas2)
│   ├── run_all.py                # alt ovenfor
│   ├── textgroups.py             # generell lasting og gruppering av tekster
│   └── common.py                 # felles hjelpefunksjoner
├── analysis/                     # genereres: CSV-filer, pos-data/, wordclouds/, figures/
├── tests/test_pipeline.py        # tester som kjører uten nett
├── requirements.txt
└── README.md
```

## Metodenotater og begrensninger

- **Kategorier.** Pangram merker hver tekstbit (`windows`). Vi gjør labelen om til
  `ki` (AI-Generated), `ki_assistert` (AI-Assisted) eller `menneske` (Human
  Written). Den opprinnelige labelen beholdes. Ordskyene slår sammen *tekstbitene*
  fra alle svar per kategori, så et blandet svar bidrar til mer enn én gruppe.
- **Spørsmål og svar sjekkes hver for seg**, siden de er skrevet av ulike
  personer. For å analysere spørsmålene i stedet, bruk
  `--segments-field spørsmål-pangram.windows` i `classify_groups.py`.
- **Korte tekster** gir mindre pålitelige resultater fra detektoren. Mange svar er
  noen hundre ord og har bare én tekstbit.
- **Ord, ikke lemmaer.** Ordklasser telles på ordformene slik de står (med små
  bokstaver, stoppord med) med spaCy-modellen `nb_core_news_sm`. Feilmerking kan
  forekomme, særlig i formelt eller teknisk språk.
- **RSS-feeden dekker bare skriftlige spørsmål** (ikke muntlige spørsmål eller
  interpellasjoner) besvart de siste 100 dagene av inneværende sesjon.
- Inndelingen i KI og menneske er bare så god som detektoren. Se på forskjeller
  mellom gruppene som pekepinner, og kontroller ved å lese tekstbitene i
  `analysis/pangram-segments.csv`.

## Tester

```bash
python -m unittest discover tests
```

Testene kjører uten nett og trenger verken spaCy eller Pangram-nøkkel.
