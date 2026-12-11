#!/usr/bin/env python3
"""Sceglie dai dati i parametri delle query dell'homework 2 e li scrive in parametri.json.

Le operazioni dell'homework 1 usano gli stessi parametri delle misure di allora
(Gruppo A: explain/riepilogo.json; Gruppo B: queries/01_queries.js e 02_aggregations.js),
così i risultati restano confrontabili. Per le operazioni nuove G1-G4 si sceglie, dai CSV
prodotti da converti_csv.py, un caso "tipico" e un caso "pesante" (supernodo), perché
PROFILE mostri entrambi i comportamenti.

Uso:
    python scegli_parametri.py --csv "<cartella dei CSV>"
"""

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict, deque
from pathlib import Path


def righe(cartella, nome):
    with open(Path(cartella) / f"{nome}.csv", encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        next(r)
        yield from r


def vicino_alla_mediana(conteggi, minimo=1):
    """Chiave il cui conteggio è la mediana tra quelle con almeno `minimo`."""
    validi = sorted((c, k) for k, c in conteggi.items() if c >= minimo)
    return validi[len(validi) // 2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--uscita", default=str(Path(__file__).with_name("parametri.json")))
    a = ap.parse_args()

    # cache: stato e ritrovamenti (Found it) da logged.csv
    stato = {r[0]: r[4] for r in righe(a.csv, "caches")}
    trovate = Counter()
    for r in righe(a.csv, "logged"):
        if r[3] == "Found it":
            trovate[r[1]] += 1
    disponibili = Counter({c: n for c, n in trovate.items() if stato.get(c) == "Available"})
    g1_tipica = vicino_alla_mediana(disponibili, minimo=10)
    g1_pesante = disponibili.most_common(1)[0]

    # movimenti: tipo per id, GeoKret per id
    drop = set()
    per_gk = Counter()
    for r in righe(a.csv, "moves"):
        if r[3] == "drop":
            drop.add(r[0])
        per_gk[int(r[0].split("-")[0])] += 1
    g2_pesante = per_gk.most_common(1)[0]

    # G4: drop in una cache, per proprietario del GeoKret
    proprietario = {r[1]: r[0] for r in righe(a.csv, "gk_owns")}
    drop_in_cache = Counter()
    for r in righe(a.csv, "at"):
        if r[0] in drop:
            gk = r[0].split("-")[0]
            if gk in proprietario:
                drop_in_cache[proprietario[gk]] += 1
    g4_tipico = vicino_alla_mediana(drop_in_cache, minimo=3)
    g4_pesante = drop_in_cache.most_common(1)[0]

    # G3: grafo dei passaggi tra cache
    uscenti = defaultdict(list)
    for r in righe(a.csv, "gk_hop"):
        uscenti[r[0]].append(r[1])
    gradi = Counter({c: len(v) for c, v in uscenti.items()})
    g3_partenza = vicino_alla_mediana(gradi, minimo=3)
    # cache più lontana raggiungibile dalla partenza (visita in ampiezza), per shortestPath
    dist = {g3_partenza[1]: 0}
    coda = deque([g3_partenza[1]])
    while coda:
        x = coda.popleft()
        for y in uscenti.get(x, ()):
            if y not in dist:
                dist[y] = dist[x] + 1
                coda.append(y)
    raggiungibili_3 = sum(1 for d in dist.values() if 1 <= d <= 3)
    a_quattro = sorted(c for c, d in dist.items() if d == 4)
    arrivo = a_quattro[0] if a_quattro else max(dist, key=dist.get)

    p = {
        "A-OP1": {"lon": 14.535974, "lat": 53.441064, "raggio_m": 5000,
                  "origine": "homework 1 del Gruppo A (cella con più cache disponibili)"},
        "A-OP2": {"code": "OP18C6", "origine": "homework 1 del Gruppo A (cache con più log)"},
        "A-OP4": {"user_id": "780ffc86c6fe1bfa0566457093eebd93", "origine": "homework 1 del Gruppo A (utente con più log)"},
        "A2": {"da": "2025-01-01T00:00:00Z", "a": "2026-01-01T00:00:00Z", "origine": "homework 1 del Gruppo A"},
        "B-OP1": {"gk_id": 33029, "da": "2012-01-01T00:00:00Z", "a": "2025-12-31T23:59:59Z",
                  "origine": "homework 1 del Gruppo B (Q1)"},
        "B-OP2": {"lon": 14.51192, "lat": 53.545, "raggio_m": 5000, "origine": "homework 1 del Gruppo B (Q2)"},
        "B-OP3": {"user_id": "a0bdd8417144d5031dd7e7ec93207071", "origine": "homework 1 del Gruppo B (AGG2)"},
        "chiavi": {"gk_code": "GK8105", "log_id": "48909f2c1d0244ce8aec45a71502a0dc", "move_id": 697908,
                   "osm_ref": "way:358309206",
                   "origine": "gk_code e move_id del GeoKret 33029 di B-OP1; log_id di un log della cache OC1203; osm_ref di un elemento vicino alla cache OP4A21 (tutti presenti negli export)"},
        "G1": {"tipica": {"code": g1_tipica[1], "found_it": g1_tipica[0]},
               "pesante": {"code": g1_pesante[0], "found_it": g1_pesante[1]},
               "origine": "cache disponibili: mediana tra quelle con almeno 10 Found it, e la più trovata"},
        "G2": {"tipico": {"gk_id": 33029}, "pesante": {"gk_id": g2_pesante[0], "movimenti": g2_pesante[1]},
               "origine": "GeoKret dell'homework 1 del Gruppo B, e quello con più movimenti"},
        "G3": {"partenza": g3_partenza[1], "passaggi_uscenti": g3_partenza[0],
               "raggiungibili_in_3_passaggi": raggiungibili_3, "arrivo": arrivo,
               "distanza_minima": dist[arrivo], "grado_uscente_mediano": statistics.median(gradi.values()),
               "grado_uscente_massimo": gradi.most_common(1)[0],
               "origine": "cache con grado uscente mediano (almeno 3); arrivo a 4 passaggi, il primo in ordine alfabetico"},
        "G4": {"tipico": {"user_id": g4_tipico[1], "drop_in_cache": g4_tipico[0]},
               "pesante": {"user_id": g4_pesante[0], "drop_in_cache": g4_pesante[1]},
               "origine": "proprietari con almeno 3 drop in cache dei loro GeoKrety: mediana e massimo"},
    }
    with open(a.uscita, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    print(json.dumps(p, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
