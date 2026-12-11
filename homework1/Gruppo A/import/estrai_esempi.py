#!/usr/bin/env python3
"""
Estrae dal database un documento di esempio per collezione (per RELAZIONE.md).

Sceglie una cache reale che mostri il piu' possibile del modello: tra le cache
disponibili con GeoKrety e attributi prende quella che soddisfa piu' requisiti
tra aree protette, punti aggiuntivi e da 2 a 3 log (cosi' recent_logs resta
corto e leggibile); a parita', la prima per codice. Poi prende il log piu'
recente di quella cache e il suo autore.

Scrive esempi.json (Extended JSON "relaxed": le date compaiono come {"$date": ...}).

Uso:
    python estrai_esempi.py [--uri mongodb://localhost:27017] [--db opencaching]

Richiede pymongo.
"""

import argparse
import json
import sys
from pathlib import Path

try:
    from bson import json_util
    from pymongo import MongoClient
except ImportError:
    sys.exit("ERRORE: manca pymongo. Installalo con:  pip install pymongo")

BASE = {"status": "Available", "geokrety.0": {"$exists": True}, "attributes.0": {"$exists": True}}
REQUISITI = {
    "protection_areas": {"$gt": [{"$size": {"$ifNull": ["$protection_areas", []]}}, 0]},
    "alt_waypoints": {"$gt": [{"$size": {"$ifNull": ["$alt_waypoints", []]}}, 0]},
    "da_2_a_3_log": {"$in": [{"$size": {"$ifNull": ["$recent_logs", []]}}, [2, 3]]},
}


def main():
    ap = argparse.ArgumentParser(description="Documenti di esempio per la relazione")
    ap.add_argument("--uri", default="mongodb://localhost:27017")
    ap.add_argument("--db", default="opencaching")
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("esempi.json"))
    args = ap.parse_args()
    db = MongoClient(args.uri, serverSelectionTimeoutMS=10_000)[args.db]

    scelta = list(db.caches.aggregate([
        {"$match": BASE},
        {"$addFields": {"_requisiti": {k: v for k, v in REQUISITI.items()}}},
        {"$addFields": {"_punti": {"$add": [{"$cond": [f"$_requisiti.{k}", 1, 0]} for k in REQUISITI]}}},
        {"$sort": {"_punti": -1, "_id": 1}},
        {"$limit": 1},
    ]))
    if not scelta:
        sys.exit("ERRORE: nessuna cache disponibile con GeoKrety e attributi.")
    cache = scelta[0]
    rinunce = [k for k, ok in cache.pop("_requisiti").items() if not ok]
    cache.pop("_punti")
    log = db.logs.find_one({"_id": cache["recent_logs"][0]["log_id"]}) if cache.get("recent_logs") else None
    utente = db.users.find_one({"_id": log["user_id"]}) if log and log.get("user_id") else None

    esempi = {"requisiti_a_cui_si_e_rinunciato": rinunce, "caches": cache, "logs": log, "users": utente}
    testo = json_util.dumps(esempi, json_options=json_util.RELAXED_JSON_OPTIONS, ensure_ascii=False, indent=2)
    args.out.write_text(testo, encoding="utf-8")
    print(f"Cache {cache['_id']} | rinunce: {rinunce or 'nessuna'} | scritto {args.out}")


if __name__ == "__main__":
    main()
