"""
Profilazione esplorativa dell'XML originale.

Calcola le statistiche base del file originario dei GeoKrety:
totale oggetti, presenza di coordinate esplicite, presenza di waypoint,
e distribuzione per Paese, propedeutico alla scelta dei dataset OSM.

Input: data/raw/geokrety.xml
Output: Statistiche a terminale
"""

import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_GEOKRETY = BASE_DIR / "data" / "raw" / "geokrety.xml"

def analizza_geokrety(xml_file):
    print(f"Inizio analisi di {xml_file.name}...")
    totale, con_waypoint, con_coordinate = 0, 0, 0
    paesi = Counter()

    try:
        context = ET.iterparse(xml_file, events=('end',))
        for event, elem in context:
            tag_name = elem.tag.split('}')[-1]
            if tag_name == 'geokret':
                totale += 1
                
                ha_coord = 'lat' in elem.attrib or 'latitude' in elem.attrib or \
                           elem.find('.//position') is not None or elem.find('.//coordinates') is not None
                if ha_coord: con_coordinate += 1
                    
                ha_wp = 'waypoint' in elem.attrib or \
                        elem.find('.//waypoints') is not None or elem.find('.//waypoint') is not None
                if ha_wp: con_waypoint += 1
                    
                paese = elem.attrib.get('country')
                if not paese:
                    nodo_paese = elem.find('.//country')
                    if nodo_paese is not None and nodo_paese.text: paese = nodo_paese.text
                
                if paese: paesi[paese.strip().upper()] += 1
                else: paesi["SCONOSCIUTO"] += 1
                
                elem.clear()

        print("\n--- RISULTATI PROFILAZIONE XML ---")
        print(f"Totale GeoKrety: {totale}")
        print(f"Con Coordinate: {con_coordinate}")
        print(f"Con Waypoint: {con_waypoint}")
        print("\nTop 15 Paesi (utile per scelta PBF):")
        for p, c in paesi.most_common(15):
            print(f" - {p}: {c}")

    except Exception as e:
        print(f"Errore durante l'analisi: {e}")

if __name__ == "__main__":
    if FILE_GEOKRETY.exists():
        analizza_geokrety(FILE_GEOKRETY)