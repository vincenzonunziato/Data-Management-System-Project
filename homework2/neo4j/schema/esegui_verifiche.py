#!/usr/bin/env python3
"""Esegue i controlli di verifica_vincoli.cypher e prova le query di scrittura (Indiana Json).

1. Ogni query di verifica_vincoli.cypher deve restituire 0 violazioni: sono le regole dei
   validatori $jsonSchema dell'homework 1 che i vincoli di Neo4j non sanno imporre.
2. A-OP3.cypher (registrare un log) e B-OP4.cypher (registrare un drop) si eseguono dentro
   una transazione che alla fine viene annullata: si controlla che funzionino e che
   aggiornino ciò che devono, senza modificare il database delle misure.

Uso:
    python esegui_verifiche.py --password <password>
Risultato: verifica_vincoli_output.json nella stessa cartella.
"""

import argparse
import json
import time
from pathlib import Path

from neo4j import GraphDatabase

QUI = Path(__file__).resolve().parent
QUERIES = QUI.parent / "queries"


def istruzioni(file):
    out = []
    for pezzo in file.read_text(encoding="utf-8").split(";"):
        righe = [r for r in pezzo.splitlines() if r.strip() and not r.strip().startswith("//")]
        if righe:
            out.append("\n".join(righe))
    return out


def impronta_archi(archi):
    """Numero di archi, somme dei contatori e SHA-256 delle righe ordinate "da|a|geokrety|passaggi|primo|ultimo".

    Lo stesso calcolo è in mongodb/misura_query.js per la collezione gk_hops: se le impronte
    coincidono, le due reti derivate contengono le stesse coppie con gli stessi contatori.
    """
    import hashlib
    righe = sorted(f"{x['da']}|{x['a']}|{x['g']}|{x['p']}|{x['primo']}|{x['ultimo']}" for x in archi)
    h = hashlib.sha256("\n".join(righe).encode("utf-8")).hexdigest()
    return {"archi": len(archi), "somma_geokrety": sum(x["g"] for x in archi),
            "somma_passaggi": sum(x["p"] for x in archi), "sha256": h}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uri", default="bolt://127.0.0.1:7687")
    ap.add_argument("--utente", default="neo4j")
    ap.add_argument("--password", required=True)
    ap.add_argument("--database", default="neo4j")
    a = ap.parse_args()
    driver = GraphDatabase.driver(a.uri, auth=(a.utente, a.password))
    out = {"eseguito_il": time.strftime("%Y-%m-%d %H:%M:%S"), "controlli": [], "scritture": {}}

    with driver.session(database=a.database) as s:
        for q in istruzioni(QUI / "verifica_vincoli.cypher"):
            t0 = time.perf_counter()
            r = s.run(q).single()
            if r is None:   # nessuna riga: la query non è scritta per restituire sempre il conteggio
                raise SystemExit(f"La query non ha restituito righe:\n{q}")
            voce = {"controllo": r["controllo"], "violazioni": r["violazioni"],
                    "secondi": round(time.perf_counter() - t0, 1)}
            out["controlli"].append(voce)
            print(f"{voce['violazioni']:>8}  {voce['controllo']}  ({voce['secondi']} s)", flush=True)

        # impronta di GK_HOP, da confrontare con la collezione gk_hops di MongoDB (neo4j/profile/confronta_risultati.py)
        t0 = time.perf_counter()
        archi = s.run("MATCH (a:Cache)-[h:GK_HOP]->(b:Cache) "
                      "RETURN a.code AS da, b.code AS a, h.geokrety AS g, h.passaggi AS p, "
                      "h.primo.epochSeconds AS primo, h.ultimo.epochSeconds AS ultimo").data()
        out["gk_hop_impronta"] = impronta_archi(archi)
        out["gk_hop_impronta"]["secondi"] = round(time.perf_counter() - t0, 1)
        print("GK_HOP", out["gk_hop_impronta"], flush=True)

        # dati esistenti su cui provare le scritture
        p = json.loads((QUERIES / "parametri.json").read_text(encoding="utf-8"))
        cache, utente_oc = p["A-OP2"]["code"], p["A-OP4"]["user_id"]
        utente_gk = p["G4"]["tipico"]["user_id"]
        gk = s.run("MATCH (g:GeoKret) WHERE EXISTS { (g)<-[:OF]-() } RETURN g.gk_code AS c LIMIT 1").single()["c"]

        prove = {
            "A-OP3": ("A-OP3.cypher", {"user_id": utente_oc, "code": cache, "log_id": "prova-hw2-0001",
                                         "type": "Found it", "date": "2026-12-09T12:00:00Z", "recommended": True},
                      "MATCH (c:Cache {code: $code}), (u:OcUser {user_id: $user_id}) "
                      "RETURN c.founds AS founds, c.recommendations AS rec, u.logs_total AS logs, "
                      "COUNT { (c)<-[:LOGGED]-() } AS log_della_cache"),
            "B-OP4": ("B-OP4.cypher", {"gk_code": gk, "user_id": utente_gk, "code": cache, "move_id": 999999999,
                                         "date": "2026-12-09T12:00:00Z"},
                      "MATCH (g:GeoKret {gk_code: $gk_code}) "
                      "RETURN COUNT { (g)<-[:OF]-() } AS movimenti, "
                      "[(g)-[:IN_CACHE]->(c) | c.code] AS in_cache, "
                      "COUNT { (g)<-[:OF]-(m) WHERE NOT EXISTS { (m)-[:NEXT]->() } } AS ultimi_movimenti"),
        }
        for nome, (file, par, stato) in prove.items():
            testo = (QUERIES / file).read_text(encoding="utf-8")
            testo = "\n".join(r for r in testo.splitlines() if not r.strip().startswith("//")).strip().rstrip(";")
            tx = s.begin_transaction()
            try:
                prima = dict(tx.run(stato, par).single())
                risultato = [dict(r) for r in tx.run(testo, par)]
                dopo = dict(tx.run(stato, par).single())
                out["scritture"][nome] = {"parametri": par, "prima": prima, "risultato": risultato, "dopo": dopo,
                                          "esito": "ok, annullata con rollback"}
            except Exception as e:
                out["scritture"][nome] = {"parametri": par, "esito": f"errore: {e.__class__.__name__}: {e}"[:500]}
            finally:
                tx.rollback()
            print(nome, json.dumps(out["scritture"][nome], ensure_ascii=False, default=str), flush=True)

    driver.close()
    (QUI / "verifica_vincoli_output.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("scritto verifica_vincoli_output.json")


if __name__ == "__main__":
    main()
