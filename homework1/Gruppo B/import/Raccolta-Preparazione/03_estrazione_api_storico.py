"""
Integrazione storica massiva tramite API (Riprendibile).

Estrae la base anagrafica degli ID target dall'XML e interroga l'API 
ufficiale di GeoKrety per scaricare le coordinate storiche di ogni spostamento.
Lo script gestisce i limiti di rate (429) tramite delay dinamici (cloudscraper) 
e salva in modalità append, permettendo riavvii sicuri in caso di interruzione.

Input: 
    - data/processed/geokrety_id_condivisi.txt
    - data/raw/geokrety-details.xml
Output: 
    - data/processed/geokrety_completi_finali.jsonl
"""

import os
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import cloudscraper

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_ID_TARGET = BASE_DIR / "data" / "processed" / "geokrety_id_condivisi.txt"
FILE_XML_DETAILS = BASE_DIR / "data" / "raw" / "geokrety-details.xml"
FILE_OUTPUT_JSONL = BASE_DIR / "data" / "processed" / "geokrety_completi_finali.jsonl"
RITARDO = 1.0 

scraper = cloudscraper.create_scraper(browser={'browser': 'chrome', 'platform': 'windows'})

def estrai_dati_base(xml_file, target_ids):
    print(f"Estrazione anagrafica XML per {len(target_ids)} ID in corso...")
    dati = {}
    context = ET.iterparse(xml_file, events=('start', 'end'))
    current_id = None
    for event, elem in context:
        if event == 'start' and elem.tag.endswith('geokret'):
            kret_id = elem.attrib.get('id')
            if kret_id in target_ids:
                current_id = kret_id
                dati[current_id] = {"id": current_id, "moves": []}
            else: current_id = None
        elif event == 'end' and elem.tag.endswith('move') and current_id:
            nodo_id = elem.find('.//id')
            log_id = nodo_id.text if nodo_id is not None else elem.attrib.get('id', '')
            dati[current_id]["moves"].append({"log_id": log_id})
            elem.clear()
        elif event == 'end' and elem.tag.endswith('geokret'):
            if current_id:
                nodo_name = elem.find('.//name')
                nodo_owner = elem.find('.//owner')
                dati[current_id]['name'] = nodo_name.text.strip() if (nodo_name is not None and nodo_name.text) else "Sconosciuto"
                dati[current_id]['owner_id'] = nodo_owner.attrib.get('id', '') if nodo_owner is not None else elem.attrib.get('owner_id', '')
            current_id = None
            elem.clear()
    return dati

def estrai_percorso_da_api(geokret_id_numerico):
    gk_hex = "GK" + hex(int(geokret_id_numerico))[2:].upper()
    url = f"https://geokrety.org/api/v1/geokrety/{gk_hex}/statistics/altitude-profile"
    try:
        response = scraper.get(url, timeout=15)
        if response.status_code == 429:
            time.sleep(10)
            return []
        if response.status_code != 200: return []
        
        percorso = []
        for point in response.json():
            lat = point.get('lat') or point.get('latitude') or point.get('coords', {}).get('lat') or point.get('location', {}).get('lat')
            lon = point.get('lon') or point.get('longitude') or point.get('coords', {}).get('lng') or point.get('location', {}).get('lon')
            if lat is not None and lon is not None:
                percorso.append({
                    "date": point.get('moved_on_datetime'), 
                    "elevation": point.get('elevation'), 
                    "lat": float(lat), 
                    "lon": float(lon)
                })
        return percorso
    except Exception: return []

if __name__ == "__main__":
    if not FILE_ID_TARGET.exists(): 
        print(f"Errore: Manca {FILE_ID_TARGET.name}")
        exit()
        
    with open(FILE_ID_TARGET, 'r', encoding='utf-8') as f:
        target_ids = set(line.strip() for line in f if line.strip())
        
    gia_fatti = set()
    if FILE_OUTPUT_JSONL.exists():
        with open(FILE_OUTPUT_JSONL, 'r', encoding='utf-8') as f:
            for line in f: gia_fatti.add(json.loads(line).get('id'))
                
    da_fare = target_ids - gia_fatti
    
    if not da_fare: 
        print("Scraping completato! Tutti gli ID sono nel JSONL.")
        exit()
        
    dati_base = estrai_dati_base(FILE_XML_DETAILS, da_fare)
    
    print("\nInizio interrogazione API...")
    with open(FILE_OUTPUT_JSONL, 'a', encoding='utf-8') as f_out:
        for idx, kret_id in enumerate(da_fare, 1):
            print(f"[{idx}/{len(da_fare)}] API per ID {kret_id}...", end=" ")
            record = dati_base.get(kret_id, {"id": kret_id, "name": "Sconosciuto", "moves": []})
            percorso_api = estrai_percorso_da_api(kret_id)
            record["percorso_storico"] = percorso_api
            f_out.write(json.dumps(record, ensure_ascii=False) + '\n')
            print(f"Trovate {len(percorso_api)} coordinate storiche.")
            time.sleep(RITARDO)
            
    print("\nIntegrazione API terminata con successo.")