#!/usr/bin/env python3
"""Misure con PROFILE delle query Cypher, prima e dopo vincoli e indici (Indiana Json).

Fase "prima": il database deve avere solo i due indici LOOKUP creati da Neo4j (l'import
con neo4j-admin non ne crea altri). Con --pulisci lo script elimina vincoli e indici
rimasti da prove precedenti.
Fase "dopo": esegue ../schema/schema.cypher, aspetta che gli indici siano pronti e misura
di nuovo le stesse query con gli stessi parametri.

Per ogni query: un'esecuzione a vuoto (cache calda), un'esecuzione con PROFILE salvata in
<ID>_before.txt o <ID>_after.txt (operatori, righe, db hits) e tre esecuzioni normali,
di cui si riporta la mediana dei millisecondi. Il riepilogo va in riepilogo_<fase>.json;
quando esistono entrambe le fasi, confronto.json mette prima e dopo affiancati.
Tutte le righe restituite vanno in risultati/<ID>_<fase>.json, per il confronto con MongoDB
(confronta_risultati.py, in questa cartella). Le query chiave_* misurano gli indici creati dai vincoli di unicità.

Uso:
    pip install neo4j
    python misura_profile.py --fase prima --password <password>
    python misura_profile.py --fase dopo --password <password>
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from neo4j import GraphDatabase, Query

QUI = Path(__file__).resolve().parent
QUERIES = QUI.parent / "queries"
SCHEMA = QUI.parent / "schema" / "schema.cypher"
RIPETIZIONI = 3
TIMEOUT_S = 600


def misure(p):
    """(ID della misura, file della query, parametri) per tutte le letture del workload."""
    return [
        ("A-OP1", "A-OP1", p["A-OP1"]),
        ("A-OP2", "A-OP2", {"code": p["A-OP2"]["code"]}),
        ("A-OP4", "A-OP4", {"user_id": p["A-OP4"]["user_id"]}),
        ("A2", "A2", p["A2"]),
        ("B-OP1", "B-OP1", p["B-OP1"]),
        ("B-OP2", "B-OP2", p["B-OP2"]),
        ("AGG2", "AGG2", {"user_id": p["B-OP3"]["user_id"]}),
        ("G1_tipica", "G1", {"code": p["G1"]["tipica"]["code"]}),
        ("G1_pesante", "G1", {"code": p["G1"]["pesante"]["code"]}),
        ("G2_tipico", "G2", {"gk_id": p["G2"]["tipico"]["gk_id"]}),
        ("G2_pesante", "G2", {"gk_id": p["G2"]["pesante"]["gk_id"]}),
        ("G3_raggiungibili", "G3_raggiungibili", {"partenza": p["G3"]["partenza"]}),
        ("G3_cammino", "G3_cammino", {"partenza": p["G3"]["partenza"], "arrivo": p["G3"]["arrivo"]}),
        ("G4_tipico", "G4", {"user_id": p["G4"]["tipico"]["user_id"]}),
        ("G4_pesante", "G4", {"user_id": p["G4"]["pesante"]["user_id"]}),
        # indici creati dai vincoli di unicità: una ricerca per chiave ciascuno
        ("chiave_gk_code", "chiave_gk_code", {"gk_code": p["chiavi"]["gk_code"]}),
        ("chiave_log_id", "chiave_log_id", {"log_id": p["chiavi"]["log_id"]}),
        ("chiave_move_id", "chiave_move_id", {"move_id": p["chiavi"]["move_id"]}),
        ("chiave_osm_ref", "chiave_osm_ref", {"osm_ref": p["chiavi"]["osm_ref"]}),
    ]


def testo_query(nome):
    """Testo della query senza le righe di commento iniziali e senza il ';' finale."""
    righe = (QUERIES / f"{nome}.cypher").read_text(encoding="utf-8").strip().splitlines()
    while righe and righe[0].lstrip().startswith("//"):
        righe.pop(0)
    return "\n".join(righe).strip().rstrip(";")


def istruzioni(file):
    """Istruzioni di un file .cypher separate da ';', senza le righe di solo commento."""
    out = []
    for pezzo in file.read_text(encoding="utf-8").split(";"):
        righe = [r for r in pezzo.splitlines() if r.strip() and not r.strip().startswith("//")]
        if righe:
            out.append("\n".join(righe))
    return out


def valore_json(v):
    """Valori del driver Neo4j in JSON: date in ISO 8601, punti come [longitudine, latitudine]."""
    if isinstance(v, dict):
        return {k: valore_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)) and not hasattr(v, "srid"):
        return [valore_json(x) for x in v]
    if hasattr(v, "iso_format"):
        return v.iso_format()
    if hasattr(v, "srid"):
        return [v[0], v[1]]
    return v


def operatore(n):
    return n.get("operatorType", "?").split("@")[0]


def db_hits(n):
    return n.get("dbHits", n.get("args", {}).get("DbHits", 0)) or 0


def righe_piano(n, livello=0):
    args = n.get("args", {})
    dettagli = str(args.get("Details", "")).replace("\n", " ")
    yield (f"{'| ' * livello}+{operatore(n):<34} rows={n.get('rows', args.get('Rows', '?')):<9} "
           f"db hits={db_hits(n):<10} {dettagli}")
    for c in n.get("children", []):
        yield from righe_piano(c, livello + 1)


def nodi_piano(n):
    yield n
    for c in n.get("children", []):
        yield from nodi_piano(c)


def esegui(sessione, testo, parametri, profile=False):
    t0 = time.perf_counter()
    q = Query(("PROFILE " if profile else "") + testo, timeout=TIMEOUT_S)
    risultato = sessione.run(q, parametri)
    righe = list(risultato)
    sommario = risultato.consume()
    ms = (time.perf_counter() - t0) * 1000
    return righe, sommario, ms


def indici_presenti(sessione):
    indici = [dict(r) for r in sessione.run("SHOW INDEXES YIELD name, type, entityType, labelsOrTypes, properties, owningConstraint")]
    vincoli = [dict(r) for r in sessione.run("SHOW CONSTRAINTS YIELD name, type")]
    return indici, vincoli


def pulisci(sessione):
    _, vincoli = indici_presenti(sessione)
    for v in vincoli:
        sessione.run(f"DROP CONSTRAINT `{v['name']}` IF EXISTS").consume()
    indici, _ = indici_presenti(sessione)
    for i in indici:
        if i["type"] != "LOOKUP":
            sessione.run(f"DROP INDEX `{i['name']}` IF EXISTS").consume()


def crea_schema(sessione):
    esiti = []
    for s in istruzioni(SCHEMA):
        t0 = time.perf_counter()
        try:
            sessione.run(s).consume()
            esiti.append({"istruzione": s.splitlines()[0], "esito": "ok"})
        except Exception as e:  # per esempio vincoli solo Enterprise su una Community Edition
            esiti.append({"istruzione": s.splitlines()[0], "esito": f"errore: {e.__class__.__name__}: {e}"[:300]})
        esiti[-1]["secondi"] = round(time.perf_counter() - t0, 1)
    t0 = time.perf_counter()
    sessione.run("CALL db.awaitIndexes(3600)").consume()
    return esiti, round(time.perf_counter() - t0, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fase", choices=["prima", "dopo"], required=True)
    # bolt:// diretto su 127.0.0.1: Neo4j Desktop ascolta solo su IPv4 e un'istanza singola non ha routing
    ap.add_argument("--uri", default="bolt://127.0.0.1:7687")
    ap.add_argument("--utente", default="neo4j")
    ap.add_argument("--password", required=True)
    ap.add_argument("--database", default="neo4j")
    ap.add_argument("--pulisci", action="store_true", help="elimina vincoli e indici prima della fase 'prima'")
    ap.add_argument("--solo", nargs="*", help="misura solo questi ID")
    a = ap.parse_args()

    parametri = json.loads((QUERIES / "parametri.json").read_text(encoding="utf-8"))
    driver = GraphDatabase.driver(a.uri, auth=(a.utente, a.password))
    suffisso = "before" if a.fase == "prima" else "after"
    riepilogo = {"fase": a.fase, "database": a.database, "eseguito_il": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "ripetizioni": RIPETIZIONI, "misure": {}}

    with driver.session(database=a.database) as s:
        info = s.run("CALL dbms.components() YIELD name, versions, edition").single()
        riepilogo["neo4j"] = {"versione": info["versions"][0], "edizione": info["edition"]}
        riepilogo["conteggi"] = {
            "nodi": s.run("MATCH (n) RETURN count(n) AS n").single()["n"],
            "relazioni": s.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"],
        }
        if a.fase == "prima":
            if a.pulisci:
                pulisci(s)
            indici, vincoli = indici_presenti(s)
            altri = [i["name"] for i in indici if i["type"] != "LOOKUP"] + [v["name"] for v in vincoli]
            if altri:
                sys.exit(f"Ci sono già vincoli o indici ({', '.join(altri)}): rilanciare con --pulisci")
        else:
            riepilogo["schema"], riepilogo["secondi_attesa_indici"] = crea_schema(s)
            for e in riepilogo["schema"]:
                print(f"{e['esito'][:60]:<60} {e['istruzione'][:70]}")
        riepilogo["indici"], riepilogo["vincoli"] = indici_presenti(s)

        for id_, file, par in misure(parametri):
            if a.solo and id_ not in a.solo:
                continue
            testo = testo_query(file)
            print(f"{id_} ...", flush=True)
            try:
                esegui(s, testo, par)                                   # a vuoto
                righe, sommario, ms_profile = esegui(s, testo, par, profile=True)
                tempi = [esegui(s, testo, par)[2] for _ in range(RIPETIZIONI)]
            except Exception as e:
                riepilogo["misure"][id_] = {"errore": f"{e.__class__.__name__}: {e}"[:500]}
                print(f"  errore: {e}")
                continue
            piano = sommario.profile
            nodi = list(nodi_piano(piano))
            foglie = [operatore(n) for n in nodi if not n.get("children")]
            voce = {
                "file_query": f"queries/{file}.cypher",
                "parametri": par,
                "righe_restituite": len(righe),
                "operatori_di_accesso": foglie,
                "operatori": [operatore(n) for n in nodi],
                "db_hits_totali": sum(db_hits(n) for n in nodi),
                "ms_mediana": round(statistics.median(tempi), 1),
                "ms_esecuzioni": [round(t, 1) for t in tempi],
                "ms_con_profile": round(ms_profile, 1),
                "file_profile": f"profile/{id_}_{suffisso}.txt",
                "file_risultati": f"profile/risultati/{id_}_{a.fase}.json",
            }
            riepilogo["misure"][id_] = voce
            # tutte le righe, per il confronto con MongoDB (confronta_risultati.py)
            (QUI / "risultati").mkdir(exist_ok=True)
            with open(QUI / "risultati" / f"{id_}_{a.fase}.json", "w", encoding="utf-8") as f:
                json.dump([valore_json(dict(r)) for r in righe], f, ensure_ascii=False, indent=1)
            with open(QUI / f"{id_}_{suffisso}.txt", "w", encoding="utf-8") as f:
                f.write(f"// {id_} - fase {a.fase} - Neo4j {riepilogo['neo4j']['versione']}\n")
                f.write(f"// parametri: {json.dumps(par, ensure_ascii=False)}\n")
                f.write(f"// righe restituite: {len(righe)} - db hits totali: {voce['db_hits_totali']} - "
                        f"ms (mediana di {RIPETIZIONI}): {voce['ms_mediana']}\n\n")
                f.write("PROFILE\n" + testo + "\n\n")
                f.write("\n".join(righe_piano(piano)) + "\n")
            print(f"  {voce['righe_restituite']} righe, {voce['db_hits_totali']} db hits, "
                  f"{voce['ms_mediana']} ms, accesso: {', '.join(sorted(set(foglie)))}", flush=True)

    driver.close()
    with open(QUI / f"riepilogo_{a.fase}.json", "w", encoding="utf-8") as f:
        json.dump(riepilogo, f, ensure_ascii=False, indent=1, default=str)

    prima, dopo = QUI / "riepilogo_prima.json", QUI / "riepilogo_dopo.json"
    if prima.exists() and dopo.exists():
        p, d = json.loads(prima.read_text(encoding="utf-8")), json.loads(dopo.read_text(encoding="utf-8"))
        confronto = {}
        for id_ in p["misure"]:
            mp, md = p["misure"][id_], d["misure"].get(id_, {})
            if "errore" in mp or "errore" in md or not md:
                confronto[id_] = {"prima": mp.get("errore", "ok"), "dopo": md.get("errore", "ok")}
                continue
            confronto[id_] = {
                "accesso": f"{', '.join(sorted(set(mp['operatori_di_accesso'])))} -> "
                           f"{', '.join(sorted(set(md['operatori_di_accesso'])))}",
                "db_hits": f"{mp['db_hits_totali']} -> {md['db_hits_totali']}",
                "ms": f"{mp['ms_mediana']} -> {md['ms_mediana']}",
                "righe": f"{mp['righe_restituite']} -> {md['righe_restituite']}",
            }
        with open(QUI / "confronto.json", "w", encoding="utf-8") as f:
            json.dump(confronto, f, ensure_ascii=False, indent=1)
        print(json.dumps(confronto, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
