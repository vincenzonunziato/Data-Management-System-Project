"""
Filtro massivo dei GeoKrety condivisi tramite matching globale dei Waypoint.

Lo script esegue una scansione profonda (deep-search) su tutti gli archivi
.tar.bz2 e .json del Gruppo A per estrarre ogni singolo waypoint noto 
(prefissi OP, OC, OR, GC, ecc.). Incrocia poi i risultati con gli XML 
del Gruppo B per isolare i GeoKrety condivisi.

Input: data/raw/GruppoA/*, data/raw/geokrety.xml
Output: data/processed/geokrety_id_condivisi.txt
"""

import json
import tarfile
import xml.etree.ElementTree as ET
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

WAYPOINT_REGEX = re.compile(r'^(O[A-Z]|GC)[A-Z0-9]{2,7}$', re.IGNORECASE)

def estrai_tutti_waypoint_gruppo_a(fonti):
    waypoint_trovati = set()
    
    def _cerca_wp_in_json(dati):
        if isinstance(dati, dict):
            for key in ['code', 'cache_code', 'waypoint', 'wp_name']:
                val = dati.get(key)
                if isinstance(val, str) and WAYPOINT_REGEX.match(val):
                    waypoint_trovati.add(val.upper())
            for v in dati.values():
                _cerca_wp_in_json(v)
        elif isinstance(dati, list):
            for item in dati:
                _cerca_wp_in_json(item)

    print("--- FASE 1: Ricerca Globale Waypoint (Gruppo A) ---")
    for fonte in fonti:
        if not fonte.exists(): continue
        print(f"Scansione in corso: {fonte.name}...")
        
        if fonte.suffix == '.bz2' or '.tar' in fonte.name:
            with tarfile.open(fonte, "r:bz2") as tar:
                for member in tar.getmembers():
                    if member.isfile() and member.name.endswith('.json'):
                        try: _cerca_wp_in_json(json.load(tar.extractfile(member)))
                        except Exception: pass
                    elif member.isfile() and member.name.endswith('.xml'):
                        try:
                            for event, elem in ET.iterparse(tar.extractfile(member), events=('end',)):
                                tag_name = elem.tag.split('}')[-1]
                                if tag_name in ['waypoint', 'code', 'wpt'] and elem.text:
                                    testo = elem.text.strip().upper()
                                    if WAYPOINT_REGEX.match(testo): waypoint_trovati.add(testo)
                                elem.clear()
                        except Exception: pass
        elif fonte.suffix == '.json':
            with open(fonte, 'r', encoding='utf-8') as f:
                try: _cerca_wp_in_json(json.load(f))
                except Exception: pass

    return waypoint_trovati

def trova_corrispondenze_gruppo_b(xml_files, waypoint_target):
    geokrety_match = set()
    print("\n--- FASE 2: Incrocio con i file XML (Gruppo B) ---")
    
    for xml_file in xml_files:
        if not xml_file.exists(): continue
        print(f"Scansione di {xml_file.name} per intercettare i match...")
        
        context = ET.iterparse(xml_file, events=('start', 'end'))
        current_id = None
        for event, elem in context:
            tag_name = elem.tag.split('}')[-1]
            if event == 'start' and tag_name == 'geokret':
                current_id = elem.attrib.get('id')
                wp_attr = elem.attrib.get('waypoint')
                if wp_attr and wp_attr.upper() in waypoint_target:
                    geokrety_match.add(current_id)
            elif event == 'end':
                if tag_name == 'waypoint' and current_id and elem.text:
                    if elem.text.strip().upper() in waypoint_target:
                        geokrety_match.add(current_id)
                if tag_name in ['move', 'geokret']:
                    if tag_name == 'geokret': current_id = None
                    elem.clear()
    return geokrety_match

if __name__ == "__main__":
    dir_gruppo_a = RAW_DIR / "GruppoA"
    fonti_a = [
        dir_gruppo_a / "opencaching_spain_raw.json",
        dir_gruppo_a / "opencaching_uk_raw.json",
        dir_gruppo_a / "fulldump.tar.bz2",
        dir_gruppo_a / "okapi-dump-r10518.tar.bz2",
        dir_gruppo_a / "okapi-dump-r52185.tar.bz2",
        dir_gruppo_a / "okapi-dump-r5309624.tar.bz2"
    ]
    file_b = [RAW_DIR / "geokrety.xml", RAW_DIR / "geokrety-details.xml"]

    wp_a = estrai_tutti_waypoint_gruppo_a(fonti_a)
    if wp_a:
        id_finali = trova_corrispondenze_gruppo_b(file_b, wp_a)
        output_file = PROCESSED_DIR / "geokrety_id_condivisi.txt"
        with open(output_file, 'w', encoding='utf-8') as f:
            for gk_id in sorted(id_finali, key=lambda x: int(x) if x.isdigit() else x):
                f.write(f"{gk_id}\n")
        print(f"\n[OK] Lista salvata: {len(id_finali)} GeoKrety estratti in '{output_file.name}'.")