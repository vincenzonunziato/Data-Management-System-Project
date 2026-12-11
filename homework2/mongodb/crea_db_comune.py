#!/usr/bin/env python3
"""Database MongoDB comune dei Gruppi A e B (homework 2, Indiana Json).

1. Importa i 7 export di mongoexport nel database comune. L'import predefinito legge gli
   array JSON a blocchi in Python (../neo4j/import/leggi_export.py) e converte l'Extended
   JSON con bson.json_util: le date restano date, i $numberLong restano interi a 64 bit.
   Non dipende dal limite di 16 MB che la documentazione di mongoimport indica per
   --jsonArray (con mongoimport 100.13 l'import di file più grandi riesce lo stesso, ma non
   è garantito). Con --con-mongoimport si usa invece mongoimport --jsonArray.
2. Controlla i conteggi rispetto all'homework 1 e che le date siano di tipo date.
3. Ricrea gli indici dell'homework 1 dei due gruppi (indici_homework1.json), perché le
   misure MongoDB dell'homework 2 valgano per i modelli consegnati. Un indice già presente
   con la stessa chiave ma opzioni diverse (per esempio senza unique) è segnalato come errore.

Gli export non contengono indici: in MongoDB li ricreiamo apposta, in Neo4j no.

Lo script non sovrascrive niente senza --sostituisci: se una collezione del database esiste
già e non è vuota si ferma. Con --sostituisci elimina le 7 collezioni prima di importarle
(come --drop di mongoimport): va usato solo su un database dedicato al progetto.

Uso (dalla cartella homework2/mongodb):
    python crea_db_comune.py --dati "C:/Users/.../FULL DATA"
Opzioni utili: --uri, --db (predefinito geocaching_hw2), --sostituisci, --con-mongoimport e
--mongoimport (percorso dell'eseguibile), --senza-import se il database comune esiste già
(controlla conteggi e date e crea gli indici).
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import OperationFailure

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "neo4j" / "import"))
from leggi_export import leggi_blocchi  # noqa: E402

LOTTO = 1000   # documenti per insert_many

COLLEZIONI = [
    ("users", "group_A/opencaching.users.json", 143130, "first_log"),
    ("caches", "group_A/opencaching.caches.json", 199096, "date_hidden"),
    ("logs", "group_A/opencaching.logs.json", 6403814, "date"),
    ("gk_users", "group_B/gk_users.json", 28385, "first_move"),
    ("geokrety", "group_B/geokrety.json", 111106, "date_created"),
    ("gk_moves", "group_B/gk_moves.json", 3190978, "date"),
    ("osm_links", "group_B/osm_links.json", 44059, None),
]


def importa_python(db, nome, file):
    """Import a blocchi: ogni documento passa da bson.json_util, come farebbe mongoimport."""
    collezione = db[nome]
    n = 0
    for _, documenti in leggi_blocchi(file, object_hook=json_util.object_hook):
        for i in range(0, len(documenti), LOTTO):
            collezione.insert_many(documenti[i:i + LOTTO], ordered=True)
        n += len(documenti)
    return n


def importa_mongoimport(a, nome, file):
    cmd = [a.mongoimport, f"--uri={a.uri}", f"--db={a.db}", f"--collection={nome}",
           "--jsonArray", "--numInsertionWorkers=4", f"--file={file}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ultima = (r.stderr.strip().splitlines() or [""])[-1]
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        sys.exit(f"mongoimport non riuscito per {nome}")
    return ultima


def opzioni_diverse(indice, opzioni):
    """Opzioni richieste che l'indice esistente non ha (o ha con un altro valore)."""
    return {k: v for k, v in opzioni.items() if indice.get(k) != v}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dati", required=True, help="cartella con group_A/ e group_B/")
    ap.add_argument("--uri", default="mongodb://localhost:27017")
    ap.add_argument("--db", default="geocaching_hw2")
    ap.add_argument("--sostituisci", action="store_true",
                    help="elimina le 7 collezioni se esistono già (solo su un database dedicato)")
    ap.add_argument("--con-mongoimport", action="store_true", help="importa con mongoimport --jsonArray")
    ap.add_argument("--mongoimport", default="mongoimport", help="percorso di mongoimport")
    ap.add_argument("--senza-import", action="store_true", help="salta l'import (solo controlli e indici)")
    ap.add_argument("--uscita", default="report_db_comune.json")
    a = ap.parse_args()

    qui = Path(__file__).resolve().parent
    db = MongoClient(a.uri)[a.db]
    report = {"database": a.db, "versione_server": db.client.server_info()["version"],
              "import": {}, "controlli": {}, "indici": []}

    if not a.senza_import:
        piene = [n for n, _, _, _ in COLLEZIONI if db[n].estimated_document_count() > 0]
        if piene and not a.sostituisci:
            sys.exit(f"Il database {a.db} contiene già {', '.join(piene)}: usare --sostituisci per "
                     "eliminarle e importarle di nuovo, oppure --senza-import")
        report["import"]["metodo"] = "mongoimport --jsonArray" if a.con_mongoimport else "Python (bson.json_util)"
        for nome, rel, _, _ in COLLEZIONI:
            file = Path(a.dati) / rel
            print(f"import {nome} ...", flush=True)
            t0 = time.time()
            db[nome].drop()
            if a.con_mongoimport:
                esito = importa_mongoimport(a, nome, file)
            else:
                esito = f"{importa_python(db, nome, file)} documenti importati"
            secondi = round(time.time() - t0, 1)
            print(f"  {secondi} s - {esito}", flush=True)
            report["import"][nome] = {"secondi": secondi, "esito": esito}

    for nome, _, attesi, campo_data in COLLEZIONI:
        n = db[nome].estimated_document_count()
        voce = {"documenti": n, "attesi_homework_1": attesi, "uguali": n == attesi}
        if campo_data:
            voce[f"{campo_data} di tipo date"] = db[nome].count_documents({campo_data: {"$type": "date"}})
            voce[f"{campo_data} di tipo string"] = db[nome].count_documents({campo_data: {"$type": "string"}})
        report["controlli"][nome] = voce
        print(nome, voce, flush=True)

    indici = json.loads((qui / "indici_homework1.json").read_text(encoding="utf-8"))
    for i in indici:
        t0 = time.time()
        voce = {"gruppo": i["gruppo"], "collezione": i["collezione"], "nome": i["nome"]}
        presenti = list(db[i["collezione"]].list_indexes())
        uguale = [ix for ix in presenti if list(dict(ix["key"]).items()) == list(i["chiave"].items())]
        if uguale:
            diverse = opzioni_diverse(uguale[0], i["opzioni"])
            if diverse:
                voce["esito"] = f"errore: presente come {uguale[0]['name']} ma senza le opzioni {diverse}"
            else:
                voce["esito"] = "già presente" + ("" if uguale[0]["name"] == i["nome"]
                                                  else f" con il nome {uguale[0]['name']}")
        else:
            try:
                db[i["collezione"]].create_index(list(i["chiave"].items()), name=i["nome"], **i["opzioni"])
                voce["esito"] = "creato"
            except OperationFailure as e:
                voce["esito"] = f"errore: {e}"[:300]
        voce["secondi"] = round(time.time() - t0, 1)
        report["indici"].append(voce)
        print(f"indice {i['collezione']}.{i['nome']}: {voce['esito']} ({voce['secondi']} s)", flush=True)
    report["indici_presenti"] = {nome: [ix["name"] for ix in db[nome].list_indexes()] for nome, _, _, _ in COLLEZIONI}

    with open(qui / a.uscita, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(f"report scritto in {qui / a.uscita}")
    problemi = [n for n, v in report["controlli"].items()
                if not v["uguali"] or any(v[k] for k in v if k.endswith("di tipo string"))]
    problemi += [f"indice {v['nome']}" for v in report["indici"] if v["esito"].startswith("errore")]
    if problemi:
        sys.exit(f"Controlli non superati: {', '.join(problemi)}")


if __name__ == "__main__":
    main()
