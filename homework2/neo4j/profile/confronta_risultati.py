"""Confronto dei risultati di Neo4j e MongoDB sulle stesse operazioni e sugli stessi parametri.

Legge le righe complete salvate dalle misure (percorsi relativi alla cartella homework2):
  - neo4j/profile/risultati/<ID>_dopo.json (o _prima, se manca la fase dopo), da misura_profile.py
  - mongodb/risultati/<ID>.json, da misura_query.js
e le impronte della rete derivata tra cache:
  - GK_HOP in neo4j/schema/verifica_vincoli_output.json (esegui_verifiche.py)
  - gk_hops in mongodb/misura_query_output.json (misura_query.js)

Per ogni operazione porta le righe alla stessa forma (stessi nomi di campo, date in
millisecondi UTC, punti come [longitudine, latitudine], campi assenti come null) e le
confronta nell'ordine restituito. Se l'ordine è diverso ma le righe sono le stesse, lo dice.
Per G3_cammino confronta la lunghezza del cammino: con più cammini minimi le due basi di
dati possono restituirne due diversi, entrambi corretti.

Scrive confronto_risultati.json in questa cartella. Nessun dato personale: per i campi che identificano
persone (user_id) si confrontano i valori ma nel file vanno solo gli esiti.

Uso (dalla cartella homework2/neo4j/profile): python confronta_risultati.py
"""

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

QUI = Path(__file__).resolve().parent          # homework2/neo4j/profile
HW2 = QUI.parent.parent                         # homework2
NEO4J = QUI / "risultati"
MONGO = HW2 / "mongodb" / "risultati"
USCITA = QUI / "confronto_risultati.json"

OPERAZIONI = ["A-OP1", "A-OP2", "A-OP4", "A2", "B-OP1", "B-OP2", "AGG2",
              "G1_tipica", "G1_pesante", "G2_tipico", "G2_pesante",
              "G3_raggiungibili", "G3_cammino", "G4_tipico", "G4_pesante"]


# ---------------------------------------------------------------- normalizzazione dei valori

def ms(v):
    """Data in millisecondi UTC da EJSON ({"$date": ...}) o da una stringa ISO di Neo4j."""
    if v is None:
        return None
    if isinstance(v, dict) and "$date" in v:
        d = v["$date"]
        if isinstance(d, dict):          # date prima del 1970: {"$numberLong": "..."}
            return int(d["$numberLong"])
        v = d
    if isinstance(v, str):
        # Neo4j scrive fino a 9 cifre decimali e a volte il fuso tra parentesi: si tengono i ms
        s = re.sub(r"\[.*\]$", "", v).replace("Z", "+00:00")
        m = re.match(r"^(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)$", s)
        if m:
            frazione = (m.group(2) or ".0")[1:4].ljust(3, "0")
            s = f"{m.group(1)}.{frazione}{m.group(3) or '+00:00'}"
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return round(d.timestamp() * 1000)
    raise ValueError(f"data non riconosciuta: {v!r}")


def num(v):
    """Numeri EJSON ({"$numberLong": ...}, {"$numberDouble": ...}) in numeri Python."""
    if isinstance(v, dict):
        if "$numberLong" in v or "$numberInt" in v:
            return int(next(iter(v.values())))
        if "$numberDouble" in v:
            return float(v["$numberDouble"])
    return v


def punto(v):
    """Punto come [lon, lat] da GeoJSON ({"coordinates": [...]}) o da una lista."""
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("coordinates")
    return [num(v[0]), num(v[1])] if v is not None else None


def uguali(a, b):
    """Uguaglianza con tolleranza per i numeri decimali (la conversione in CSV li riscrive)."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(uguali(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(uguali(a[k], b[k]) for k in a)
    return a == b


def chiave_riga(r):
    """Riga in forma confrontabile come insieme (i decimali arrotondati a 9 cifre)."""
    def f(v):
        if isinstance(v, float):
            return round(v, 9)
        if isinstance(v, list):
            return tuple(f(x) for x in v)
        if isinstance(v, dict):
            return tuple(sorted((k, f(x)) for k, x in v.items()))
        return v
    return json.dumps(f(r), sort_keys=True, default=str)


# ---------------------------------------------------------------- forma comune di ogni operazione
# Ogni funzione riceve le righe salvate e restituisce una lista di dizionari con gli stessi campi.

def campi(r, nomi, date=(), punti=()):
    out = {}
    for nome, sorgente in nomi.items():
        v = r.get(sorgente)
        if nome in date:
            v = ms(v)
        elif nome in punti:
            v = punto(v)
        else:
            v = num(v)
        out[nome] = v
    return out


def log_recenti(lista):
    """Log recenti di A-OP2, ordinati per data e log_id decrescenti in entrambe le basi di dati:
    in MongoDB l'ordine è quello in cui recent_logs è stato scritto, che non fa parte della query."""
    righe = [campi(x, {"log_id": "log_id", "type": "type", "date": "date", "user_id": "user_id"}, date=("date",))
             for x in (lista or []) if x.get("date") is not None or x.get("log_id") is not None]
    return sorted(righe, key=lambda x: (x["date"] or 0, x["log_id"] or ""), reverse=True)


FORME = {
    "A-OP1": (
        lambda rr: [campi(r, {"code": "code", "name": "name", "type": "type"}) for r in rr],
        lambda rr: [campi(r, {"code": "_id", "name": "name", "type": "type"}) for r in rr],
    ),
    "A-OP2": (
        lambda rr: [dict(campi(r, {"code": "code", "name": "name", "type": "type", "status": "status",
                                   "difficulty": "difficulty", "terrain": "terrain", "founds": "founds"}),
                         ultimi_log=log_recenti(r.get("ultimi_log"))) for r in rr],
        lambda rr: [dict(campi(r, {"code": "_id", "name": "name", "type": "type", "status": "status",
                                   "difficulty": "difficulty", "terrain": "terrain", "founds": "founds"}),
                         ultimi_log=log_recenti(r.get("recent_logs"))) for r in rr],
    ),
    "A-OP4": (
        lambda rr: [dict(campi(r, {"user_id": "user_id", "logs_total": "logs_total", "founds": "founds",
                                   "first_log": "first_log", "last_log": "last_log"},
                               date=("first_log", "last_log")),
                         storico=[campi(x, {"log_id": "log_id", "date": "date", "type": "type", "cache": "cache"},
                                        date=("date",)) for x in r.get("storico", []) if x.get("date") is not None])
                    for r in rr],
        lambda rr: [dict(campi(rr[0], {"user_id": "_id", "logs_total": "logs_total", "founds": "founds",
                                       "first_log": "first_log", "last_log": "last_log"},
                               date=("first_log", "last_log")),
                         storico=[campi(x, {"log_id": "_id", "date": "date", "type": "type", "cache": "cache_code"},
                                        date=("date",)) for x in rr[1:]])] if rr else [],
    ),
    "A2": (
        lambda rr: [campi(r, {"paese": "paese", "trovate": "trovate", "cache_trovate": "cache_trovate"}) for r in rr],
        lambda rr: [campi(r, {"paese": "_id", "trovate": "trovate", "cache_trovate": "cache_trovate"}) for r in rr],
    ),
}
_b1 = {"seq": "seq", "date": "date", "type": "type", "waypoint": "waypoint", "distance_km": "distance_km"}
FORME["B-OP1"] = (lambda rr: [campi(r, _b1, date=("date",)) for r in rr],) * 2
_b2 = {"gk_id": "gk_id", "seq": "seq", "date": "date", "type": "type", "elevation_m": "elevation_m",
       "location_origin": "location_origin", "location": "location"}
FORME["B-OP2"] = (lambda rr: [campi(r, _b2, date=("date",), punti=("location",)) for r in rr],) * 2
_agg2 = {"date": "date", "type": "type", "waypoint": "waypoint", "gk_id": "gk_id", "seq": "seq",
         "gk_code": "gk_code", "gk_type": "gk_type", "stato_attuale": "stato_attuale"}
FORME["AGG2"] = (lambda rr: [campi(r, _agg2, date=("date",)) for r in rr],) * 2
_g1 = {"code": "code", "name": "name", "trovatori_comuni": "trovatori_comuni"}
_g2 = {"seq": "seq", "date": "date", "type": "type", "cache": "cache", "name": "name"}
_g4 = {"gk_id": "gk_id", "cache": "cache", "lasciato": "lasciato", "ripreso": "ripreso",
       "possibili_testimoni": "possibili_testimoni"}
for v in ("tipica", "pesante"):
    FORME[f"G1_{v}"] = (lambda rr: [campi(r, _g1) for r in rr],) * 2
for v in ("tipico", "pesante"):
    FORME[f"G2_{v}"] = (lambda rr: [campi(r, _g2, date=("date",)) for r in rr],) * 2
    FORME[f"G4_{v}"] = (lambda rr: [campi(r, _g4, date=("lasciato", "ripreso")) for r in rr],) * 2
FORME["G3_raggiungibili"] = (lambda rr: [campi(r, {"raggiungibili": "raggiungibili"}) for r in rr],) * 2


# ---------------------------------------------------------------- confronto

def confronta(neo, mongo):
    if len(neo) != len(mongo):
        esito = "righe diverse"
    elif all(uguali(a, b) for a, b in zip(neo, mongo)):
        esito = "identici"
    elif sorted(map(chiave_riga, neo)) == sorted(map(chiave_riga, mongo)):
        esito = "stesse righe, ordine diverso"
    else:
        esito = "valori diversi"
    voce = {"esito": esito, "righe_neo4j": len(neo), "righe_mongodb": len(mongo)}
    if esito in ("righe diverse", "valori diversi"):
        # dove compare la prima differenza (solo il numero di riga e i nomi dei campi, non i valori)
        for i, (a, b) in enumerate(zip(neo, mongo)):
            if not uguali(a, b):
                voce["prima_riga_diversa"] = i
                voce["campi_diversi"] = sorted(k for k in set(a) | set(b) if not uguali(a.get(k), b.get(k)))
                break
    return voce


def confronta_cammino(neo, mongo):
    a, b = (neo or [{}])[0], (mongo or [{}])[0]
    ca, cb = a.get("cache") or [], b.get("cache") or []
    voce = {"passaggi_neo4j": num(a.get("passaggi")), "passaggi_mongodb": num(b.get("passaggi")),
            "stesso_cammino": ca == cb,
            "stessi_estremi": ca[:1] == cb[:1] and ca[-1:] == cb[-1:]}
    if voce["passaggi_neo4j"] == voce["passaggi_mongodb"] and voce["stessi_estremi"]:
        voce["esito"] = "identici" if ca == cb else "stessa lunghezza, cammino diverso (più cammini minimi)"
    else:
        voce["esito"] = "lunghezze diverse"
    return voce


def carica(percorso):
    with open(percorso, encoding="utf-8") as f:
        return json.load(f)


def main():
    out = {"operazioni": {}, "rete_tra_cache": {}}
    for id_ in OPERAZIONI:
        fn = next((NEO4J / f"{id_}_{fase}.json" for fase in ("dopo", "prima")
                   if (NEO4J / f"{id_}_{fase}.json").exists()), None)
        fm = MONGO / f"{id_}.json"
        if fn is None or not fm.exists():
            out["operazioni"][id_] = {"esito": "manca un file",
                                      "neo4j": fn is not None, "mongodb": fm.exists()}
            continue
        neo, mongo = carica(fn), carica(fm)
        if id_ == "G3_cammino":
            voce = confronta_cammino(neo, mongo)
        else:
            forma_neo, forma_mongo = FORME[id_]
            voce = confronta(forma_neo(neo), forma_mongo(mongo))
        voce["file_neo4j"] = str(fn.relative_to(HW2)).replace("\\", "/")
        out["operazioni"][id_] = voce
        print(f"{id_:18} {voce['esito']}")

    # rete derivata: GK_HOP (grafo) e gk_hops (MongoDB) devono avere le stesse coppie e gli stessi contatori
    try:
        neo = carica(HW2 / "neo4j" / "schema" / "verifica_vincoli_output.json")["gk_hop_impronta"]
        mongo = carica(HW2 / "mongodb" / "misura_query_output.json")["gk_hops"]["impronta"]
        chiavi = ("archi", "somma_geokrety", "somma_passaggi", "sha256")
        out["rete_tra_cache"] = {"neo4j": {k: neo[k] for k in chiavi}, "mongodb": {k: mongo[k] for k in chiavi},
                                 "esito": "identiche" if all(neo[k] == mongo[k] for k in chiavi) else "diverse"}
    except (OSError, KeyError) as e:
        out["rete_tra_cache"] = {"esito": f"impronta mancante ({e.__class__.__name__}: {e})"}
    print(f"{'GK_HOP / gk_hops':18} {out['rete_tra_cache']['esito']}")

    USCITA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"scritto {USCITA.name}")


if __name__ == "__main__":
    main()
