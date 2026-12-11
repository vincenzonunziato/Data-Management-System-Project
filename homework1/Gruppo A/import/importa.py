#!/usr/bin/env python3
"""
Import dei file puliti OpenCaching in MongoDB - Data Management GeoCache Project.

Legge, per ogni nodo, i file prodotti da pulisci_okapi.py

    <cartella>/<NODO>/geocaches.jsonl
    <cartella>/<NODO>/logs.jsonl
    <cartella>/<NODO>/users.jsonl

e li carica nel database (default: opencaching) in tre collezioni:

    caches   _id = codice della cache (es. "OP0001")
    logs     _id = log_id
    users    _id = user_id

Trasformazioni rispetto ai file puliti (le uniche):
  - il campo chiave diventa _id (code, log_id, user_id);
  - le date diventano date vere (BSON Date, in UTC). Lo scostamento orario
    originale non viene conservato; logs.date_created, che nei file ha solo
    il giorno, diventa la mezzanotte UTC di quel giorno;
  - ogni cache riceve recent_logs: copia ridotta dei suoi ultimi N log
    (log_id, user_id, type, date, recommended), dal piu' recente; [] se non
    ha log. Viene costruita in MongoDB con una pipeline ($group con $topN,
    poi $merge).

Lo script non crea validatori ne' indici (oltre a quello di _id): vengono
creati dopo, dagli script in schema/ e indexes/, cosi' gli explain "prima"
partono da collezioni senza indici.

Uso:
    python importa.py "<cartella dei dati puliti>" --ricrea

Opzioni:
    --uri URI        default mongodb://localhost:27017
    --db NOME        default opencaching
    --ricrea         cancella e ricrea le tre collezioni se esistono gia'
    --nodi PL DE     importa solo questi nodi
    --recenti N      log copiati in recent_logs (default 20)
    --lotto N        documenti per insert_many (default 5000)
    --out FILE       rapporto (default: report_import.json accanto allo script)

Richiede Python 3.8+ e pymongo (pip install pymongo).
"""

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    from pymongo import MongoClient
    from pymongo.errors import BulkWriteError, PyMongoError
except ImportError:
    sys.exit("ERRORE: manca pymongo. Installalo con:  pip install pymongo")

VERSIONE = "1.0"
COLLEZIONI = {  # collezione: (file, campo che diventa _id, campi data, campi con solo il giorno)
    "caches": ("geocaches.jsonl", "code", ("date_hidden", "date_created", "last_modified", "last_found"), ()),
    "logs": ("logs.jsonl", "log_id", ("date",), ("date_created",)),
    "users": ("users.jsonl", "user_id", ("first_log", "last_log"), ()),
}
CAMPI_STATS = ("count", "size", "avgObjSize", "storageSize", "nindexes", "totalIndexSize")


def data_vera(testo, solo_giorno):
    """Stringa ISO 8601 -> datetime UTC (BSON Date)."""
    if solo_giorno:
        return datetime.strptime(testo, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if testo.endswith("Z"):
        testo = testo[:-1] + "+00:00"
    d = datetime.fromisoformat(testo)
    if d.tzinfo is None:          # nei file puliti non succede: le date senza scostamento sono segnalate
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def converti(rec, chiave, campi_data, campi_giorno, problemi):
    doc = {"_id": rec.pop(chiave)}
    doc.update(rec)
    for campo, solo_giorno in [(c, False) for c in campi_data] + [(c, True) for c in campi_giorno]:
        valore = doc.get(campo)
        if valore is None:
            continue
        try:
            doc[campo] = data_vera(valore, solo_giorno)
        except (TypeError, ValueError, OverflowError):
            del doc[campo]
            problemi[f"{campo}_non_convertita_e_omessa"] += 1
    return doc


def statistiche(db, nome):
    """Riepilogo di $collStats (lo stesso di db.<collezione>.stats())."""
    try:
        s = next(db[nome].aggregate([{"$collStats": {"storageStats": {}}}]))["storageStats"]
    except (PyMongoError, StopIteration) as e:
        return {"errore": str(e)}
    return {k: s.get(k) for k in CAMPI_STATS}


def carica(db, nome, file, chiave, campi_data, campi_giorno, lotto, esito):
    problemi = esito.setdefault("problemi", Counter())
    lette = inserite = 0
    errori = Counter()
    batch = []

    def invia():
        nonlocal inserite
        try:
            inserite += len(db[nome].insert_many(batch, ordered=False).inserted_ids)
        except BulkWriteError as e:
            inserite += e.details.get("nInserted", 0)
            for err in e.details.get("writeErrors", []):
                errori[f"codice_{err.get('code')}"] += 1
        batch.clear()

    with file.open(encoding="utf-8") as f:
        for riga in f:
            riga = riga.strip()
            if not riga:
                continue
            lette += 1
            batch.append(converti(json.loads(riga), chiave, campi_data, campi_giorno, problemi))
            if len(batch) >= lotto:
                invia()
            if lette % 500_000 == 0:
                print(f"    {lette:,} righe", flush=True)
    if batch:
        invia()
    return lette, inserite, errori


def costruisci_recenti(db, n):
    """recent_logs = ultimi n log di ogni cache, dal piu' recente (a parita' di data: _id decrescente)."""
    pipeline = [
        {"$group": {
            "_id": "$cache_code",
            "recent_logs": {"$topN": {
                "n": n,
                "sortBy": {"date": -1, "_id": -1},
                "output": {"log_id": "$_id", "user_id": "$user_id", "type": "$type",
                           "date": "$date", "recommended": "$recommended"},
            }},
        }},
        {"$merge": {"into": "caches", "on": "_id", "whenMatched": "merge", "whenNotMatched": "discard"}},
    ]
    db.logs.aggregate(pipeline, allowDiskUse=True)
    senza = db.caches.update_many({"recent_logs": {"$exists": False}}, {"$set": {"recent_logs": []}})
    return senza.modified_count


def controlla_recenti(db, n):
    """Confronta recent_logs con i log: quanti elementi attesi, quanti presenti, date in ordine."""
    esiste = {"$gt": [{"$size": "$c"}, 0]}
    attesi = next(db.logs.aggregate([
        {"$group": {"_id": "$cache_code", "log": {"$sum": 1}}},
        {"$lookup": {"from": "caches", "localField": "_id", "foreignField": "_id",
                     "pipeline": [{"$project": {"_id": 1}}], "as": "c"}},
        {"$group": {"_id": None,
                    "cache_con_log": {"$sum": {"$cond": [esiste, 1, 0]}},
                    "elementi_attesi": {"$sum": {"$cond": [esiste, {"$min": ["$log", n]}, 0]}},
                    "codici_cache_dei_log_assenti_in_caches": {"$sum": {"$cond": [esiste, 0, 1]}}}},
    ], allowDiskUse=True), {"cache_con_log": 0, "elementi_attesi": 0, "codici_cache_dei_log_assenti_in_caches": 0})
    presenti = next(db.caches.aggregate([
        {"$project": {"k": {"$size": "$recent_logs"},
                      "primo": {"$first": "$recent_logs.date"},
                      "ordinato": {"$eq": ["$recent_logs.date",
                                           {"$sortArray": {"input": "$recent_logs.date", "sortBy": -1}}]}}},
        {"$group": {"_id": None, "cache": {"$sum": 1},
                    "cache_con_recent_logs": {"$sum": {"$cond": [{"$gt": ["$k", 0]}, 1, 0]}},
                    "elementi": {"$sum": "$k"}, "massimo": {"$max": "$k"},
                    "non_in_ordine": {"$sum": {"$cond": ["$ordinato", 0, 1]}}}},
    ]), {})
    # la data del primo elemento deve essere la data piu' recente tra i log della cache
    diverse = next(db.logs.aggregate([
        {"$group": {"_id": "$cache_code", "ultima": {"$max": "$date"}}},
        {"$lookup": {"from": "caches", "localField": "_id", "foreignField": "_id",
                     "pipeline": [{"$project": {"_id": 0, "primo": {"$first": "$recent_logs.date"}}}],
                     "as": "c"}},
        {"$match": {"c.0": {"$exists": True}, "$expr": {"$ne": ["$ultima", {"$first": "$c.primo"}]}}},
        {"$count": "n"},
    ], allowDiskUse=True), {"n": 0})["n"]
    return {
        "cache_con_log": attesi["cache_con_log"],
        "codici_cache_dei_log_assenti_in_caches": attesi["codici_cache_dei_log_assenti_in_caches"],
        "cache_con_recent_logs": presenti.get("cache_con_recent_logs"),
        "elementi_attesi": attesi["elementi_attesi"],
        "elementi_presenti": presenti.get("elementi"),
        "massimo_elementi": presenti.get("massimo"),
        "cache_con_recent_logs_non_in_ordine": presenti.get("non_in_ordine"),
        "cache_con_primo_elemento_non_piu_recente": diverse,
    }


def main():
    ap = argparse.ArgumentParser(description="Import dei file puliti OpenCaching in MongoDB")
    ap.add_argument("cartella", type=Path, help="cartella con una sottocartella per nodo (PL, DE, ...)")
    ap.add_argument("--uri", default="mongodb://localhost:27017")
    ap.add_argument("--db", default="opencaching")
    ap.add_argument("--ricrea", action="store_true")
    ap.add_argument("--nodi", nargs="*")
    ap.add_argument("--recenti", type=int, default=20)
    ap.add_argument("--lotto", type=int, default=5000)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("report_import.json"))
    args = ap.parse_args()

    if not args.cartella.is_dir():
        sys.exit(f"ERRORE: cartella non trovata -> {args.cartella}")
    nodi = sorted(p.name for p in args.cartella.iterdir() if p.is_dir() and (p / "geocaches.jsonl").is_file())
    if args.nodi:
        nodi = [n for n in nodi if n in args.nodi]
    if not nodi:
        sys.exit("ERRORE: nessun nodo trovato (serve <NODO>/geocaches.jsonl).")

    t0 = time.time()
    client = MongoClient(args.uri, serverSelectionTimeoutMS=10_000)
    try:
        info = client.server_info()
    except PyMongoError as e:
        sys.exit(f"ERRORE: MongoDB non raggiungibile su {args.uri} ({e})")
    hello = client.admin.command("hello")
    db = client[args.db]
    print(f"MongoDB {info['version']} | {'replica set ' + hello['setName'] if hello.get('setName') else 'standalone'}"
          f" | database '{args.db}' | nodi {', '.join(nodi)}")

    esistenti = [c for c in COLLEZIONI if c in db.list_collection_names() and db[c].estimated_document_count()]
    if esistenti and not args.ricrea:
        sys.exit(f"ERRORE: le collezioni {esistenti} contengono gia' dati. Usa --ricrea per cancellarle e ricaricarle.")
    for c in COLLEZIONI:
        db.drop_collection(c)

    rapporto = {
        "script": f"importa.py v{VERSIONE}",
        "eseguito_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "server": {"versione": info["version"], "replica_set": hello.get("setName")},
        "database": args.db, "nodi": nodi, "recent_logs_n": args.recenti,
        "collezioni": {},
    }
    for nome, (file, chiave, campi_data, campi_giorno) in COLLEZIONI.items():
        esito = rapporto["collezioni"][nome] = {"per_nodo": {}, "problemi": Counter()}
        t = time.time()
        for nodo in nodi:
            percorso = args.cartella / nodo / file
            if not percorso.is_file():
                esito["per_nodo"][nodo] = "file assente"
                continue
            print(f"[{nome}] {nodo} ...", flush=True)
            lette, inserite, errori = carica(db, nome, percorso, chiave, campi_data, campi_giorno, args.lotto, esito)
            esito["per_nodo"][nodo] = {"righe": lette, "inserite": inserite, **({"errori": dict(errori)} if errori else {})}
        esito["secondi"] = round(time.time() - t, 1)
        esito["documenti"] = db[nome].count_documents({})
        esito["problemi"] = dict(esito["problemi"])
        print(f"[{nome}] {esito['documenti']:,} documenti | {esito['secondi']} s", flush=True)

    rapporto["stats_prima_di_recent_logs"] = {c: statistiche(db, c) for c in COLLEZIONI}

    print(f"[recent_logs] ultimi {args.recenti} log per cache ...", flush=True)
    t = time.time()
    senza_log = costruisci_recenti(db, args.recenti)
    rapporto["recent_logs"] = {"secondi_costruzione": round(time.time() - t, 1), "cache_senza_log": senza_log}
    t = time.time()
    rapporto["recent_logs"]["controlli"] = controlla_recenti(db, args.recenti)
    rapporto["recent_logs"]["secondi_controlli"] = round(time.time() - t, 1)
    rapporto["stats_dopo_recent_logs"] = {c: statistiche(db, c) for c in COLLEZIONI}
    rapporto["secondi_totali"] = round(time.time() - t0, 1)

    args.out.write_text(json.dumps(rapporto, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    k = rapporto["recent_logs"]["controlli"]
    print(f"[recent_logs] elementi {k['elementi_presenti']:,} su {k['elementi_attesi']:,} attesi "
          f"| fuori ordine {k['cache_con_recent_logs_non_in_ordine']} "
          f"| primo non piu' recente {k['cache_con_primo_elemento_non_piu_recente']}")
    for c in COLLEZIONI:
        a, b = rapporto["stats_prima_di_recent_logs"][c], rapporto["stats_dopo_recent_logs"][c]
        print(f"  {c:7} {b.get('count'):>10,} doc | avgObjSize {a.get('avgObjSize')} -> {b.get('avgObjSize')} B")
    print(f"\nFatto in {rapporto['secondi_totali']} s. Rapporto: {args.out}")


if __name__ == "__main__":
    main()
