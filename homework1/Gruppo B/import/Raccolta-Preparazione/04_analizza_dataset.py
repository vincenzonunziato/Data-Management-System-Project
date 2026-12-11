"""
Profilazione statistica del dataset storico completo.

Scansiona il file JSON Lines finale contenente lo storico dei log 
e delle coordinate estratte via API, calcolando metriche aggregate 
(volumi, copertura spaziale, estensione temporale) per la documentazione.

Input: data/processed/geokrety_completi_finali.jsonl
Output: Stampa a terminale delle metriche.
"""

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_INPUT = BASE_DIR / "data" / "processed" / "geokrety_completi_finali.jsonl"

def main():
    if not FILE_INPUT.exists():
        print(f"ERRORE: File {FILE_INPUT.name} non trovato.")
        return

    totale_geokrety = 0
    totale_log = 0
    totale_posizioni = 0
    posizioni_con_coordinate = 0
    geokrety_con_percorso = 0
    geokrety_con_almeno_2_posizioni = 0

    data_min = None
    data_max = None

    print(f"Analisi di {FILE_INPUT.name} in corso...")

    with FILE_INPUT.open("r", encoding="utf-8") as f:
        for riga in f:
            if not riga.strip():
                continue

            try:
                gk = json.loads(riga)
            except json.JSONDecodeError:
                continue
            
            totale_geokrety += 1

            if totale_geokrety == 1:
                campi = set(gk.keys())
                print("\n--- STRUTTURA CAMPIONE ---")
                print("Campi:", sorted(campi))
                print("ID:", gk.get("id"), "| Nome:", gk.get("name"))

            moves = gk.get("moves") or []
            percorso = gk.get("percorso_storico") or []

            totale_log += len(moves)
            totale_posizioni += len(percorso)

            if percorso:
                geokrety_con_percorso += 1

            coordinate_distinte = set()

            for posizione in percorso:
                lat = posizione.get("lat")
                lon = posizione.get("lon")
                data = posizione.get("date")

                if lat is not None and lon is not None:
                    posizioni_con_coordinate += 1
                    coordinate_distinte.add((lat, lon))

                if data:
                    giorno = data[:10]
                    if data_min is None or giorno < data_min:
                        data_min = giorno
                    if data_max is None or giorno > data_max:
                        data_max = giorno

            if len(coordinate_distinte) >= 2:
                geokrety_con_almeno_2_posizioni += 1

    print("\n=== RISULTATI DATASET JSONL ===")
    print(f"GeoKrety totali: {totale_geokrety:,}")
    print(f"Log totali: {totale_log:,}")
    print(f"Posizioni storiche totali: {totale_posizioni:,}")
    print(f"Posizioni con coordinate: {posizioni_con_coordinate:,}")
    print(f"GeoKrety con storico: {geokrety_con_percorso:,}")
    print(f"GeoKrety con >= 2 coordinate diverse: {geokrety_con_almeno_2_posizioni:,}")
    print(f"Data più vecchia (Log): {data_min}")
    print(f"Data più recente (Log): {data_max}")

if __name__ == "__main__":
    main()