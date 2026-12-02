"""
Kjør hele løypa i rekkefølge:

    1. fetch_stortinget.py   last ned nye spørsmål og svar
    2. check_pangram.py      send nye tekster til Pangram (hoppes over uten API-nøkkel)
    3. classify_groups.py    tell ordklasser for menneske-, KI- og KI-assisterte tekstbiter
    4. plot_wordclouds.py    tegn ordskyene
    5. plot_comparison.py    tegn prikk-og-strek-figurer: KI mot menneske
    6. plot_ministers.py     stolpediagram: fordeling på minister
    7. plot_wordclasses.py   verb, substantiv, adjektiv og personlige pronomen: KI mot menneske
    8. build_network.py      nettverk av ord og ministre (ForceAtlas2)

Bruk (fra prosjektmappen):
    python scripts/run_all.py
    python scripts/run_all.py --skip-fetch        # f.eks. bare gjøre analysen på nytt
    python scripts/run_all.py --skip-pangram

Hvert trinn legger bare til nytt materiale, så det er trygt å kjøre dette igjen
når du vil oppdatere dataene (for eksempel én gang i måneden).
"""

import argparse
import subprocess
import sys
from pathlib import Path

import check_pangram

SCRIPTS = Path(__file__).resolve().parent


def run(script, *args):
    print(f"\n=== {script} ===")
    result = subprocess.run([sys.executable, str(SCRIPTS / script), *args])
    if result.returncode != 0:
        raise SystemExit(f"{script} feilet (avslutningskode {result.returncode}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skip-fetch", action="store_true", help="Hopp over nedlastingen")
    parser.add_argument("--skip-pangram", action="store_true", help="Hopp over Pangram-sjekken")
    parser.add_argument("--skip-analysis", action="store_true", help="Hopp over trinn 3-8")
    args = parser.parse_args()

    if not args.skip_fetch:
        run("fetch_stortinget.py")

    if not args.skip_pangram:
        if check_pangram.find_api_key(required=False):
            run("check_pangram.py")
        else:
            print("\nFant ingen Pangram-nøkkel - hopper over check_pangram.py "
                  "(se README for hvordan du legger den inn).")

    if not args.skip_analysis:
        run("classify_groups.py")
        run("plot_wordclouds.py", "stortingssvar*--*.json")
        run("plot_comparison.py")
        run("plot_ministers.py")
        run("plot_wordclasses.py")
        run("build_network.py")


if __name__ == "__main__":
    main()
