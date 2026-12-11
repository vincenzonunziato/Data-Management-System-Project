#!/usr/bin/env python3
"""Conversione degli export MongoDB in CSV per neo4j-admin database import (Indiana Json).

Legge i 7 export JSON di mongoexport (date ISODate, nessun indice) e scrive un file CSV per
ogni label e per ogni tipo di relazione del modello a grafo. Le date diventano datetime,
le coordinate GeoJSON diventano point WGS-84, gli array di stringhe diventano string[].

Una relazione si scrive solo se esistono entrambi i nodi: le chiavi che non trovano il
documento collegato si contano nel report invece di finire nel grafo.

Il movimento successivo di un GeoKret (relazione NEXT) si ricava da seq, che negli export
va da 1 al numero di movimenti di ogni GeoKret senza buchi: alla fine lo script lo verifica,
e controlla anche che le date non tornino indietro lungo la catena. Se un controllo fallisce
lo script scrive il report ma non il comando di import ed esce con codice 2: i CSV non vanno
importati (--accetta-anomalie scrive il comando lo stesso).

Con --tempo lo script si ferma dopo quel numero di secondi e riparte da dove era arrivato:
lo stato e la lunghezza dei CSV si salvano a ogni blocco letto.

Uso:
    python converti_csv.py --dati "FULL DATA" --uscita csv_neo4j
"""

import argparse
import csv
import json
import os
import pickle
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from leggi_export import leggi_blocchi

PUNTO = "point{crs:WGS-84}"
BUFFER = 4 * 1024 * 1024   # scritture grandi: molto più veloci su dischi di rete o sincronizzati

# File CSV: nome -> (collezione che lo scrive, intestazione per neo4j-admin)
FILE = {
    "oc_users": ("users", ["user_id:ID(OcUser)", "node", "caches_owned:int", "logs_total:int",
                           "founds:int", "first_log:datetime", "last_log:datetime"]),
    "gk_users": ("gk_users", ["user_id:ID(GkUser)", "geokrety_owned:int", "geokrety_held:int",
                              "moves_total:int", "first_move:datetime", "last_move:datetime"]),
    "geokrety": ("geokrety", [":ID(GeoKret)", "gk_id:int", "gk_code", "type", "type_id:int", "state",
                              "state_id:int", "missing:boolean", "collectible:boolean", "parked:boolean",
                              "distance_km:int", "places_count:int", "moves_count:int", "has_path:boolean",
                              "path_points_count:int", f"location:{PUNTO}", "location_source", "waypoint",
                              "date_created:datetime", "date_updated:datetime", "last_move_id:long",
                              "cache_code", "cache_link", "cache_distance_m:float", "quality_flags:string[]"]),
    "gk_owns": ("geokrety", [":START_ID(GkUser)", ":END_ID(GeoKret)"]),
    "gk_holds": ("geokrety", [":START_ID(GkUser)", ":END_ID(GeoKret)"]),
    "caches": ("caches", ["code:ID(Cache)", "name", "node", "type", "status", "size", "difficulty:float",
                          "terrain:float", "country", "country_raw", "state", f"location:{PUNTO}",
                          "date_hidden:datetime", "date_created:datetime", "last_modified:datetime",
                          "last_found:datetime", "founds:int", "notfounds:int", "recommendations:int",
                          "watchers:int", "willattends:int", "rating:int", "rating_votes:int",
                          "trip_time:float", "trip_distance:float", "req_passwd:boolean",
                          "needs_maintenance:boolean", "gc_code", "attributes:string[]",
                          "languages:string[]", "images_count:int", "description_length:int",
                          "quality_flags:string[]"]),
    "oc_owns": ("caches", [":START_ID(OcUser)", ":END_ID(Cache)"]),
    "in_cache": ("caches", [":START_ID(GeoKret)", ":END_ID(Cache)"]),
    "logged": ("logs", [":START_ID(OcUser)", ":END_ID(Cache)", "log_id", "type", "date:datetime",
                        "date_created:datetime", "recommended:boolean", "comment_length:int",
                        "images_count:int", "needs_maintenance:boolean", "oc_team_entry:boolean",
                        f"location:{PUNTO}"]),
    "moves": ("gk_moves", [":ID(Move)", "seq:int", "move_id:long", "type", "type_id:int", "date:datetime",
                           f"location:{PUNTO}", "location_origin", "elevation_m:int", "distance_km:int",
                           "waypoint", "quality_flags:string[]"]),
    "of": ("gk_moves", [":START_ID(Move)", ":END_ID(GeoKret)"]),
    "next": ("gk_moves", [":START_ID(Move)", ":END_ID(Move)"]),
    "made": ("gk_moves", [":START_ID(GkUser)", ":END_ID(Move)"]),
    "at": ("gk_moves", [":START_ID(Move)", ":END_ID(Cache)", "link", "distance_m:float"]),
    "gk_hop": ("gk_moves", [":START_ID(Cache)", ":END_ID(Cache)", "geokrety:int", "passaggi:int",
                            "primo:datetime", "ultimo:datetime"]),
    "osm_features": ("osm_links", ["osm_ref:ID(OsmFeature)", "osm_type", "osm_id:long", "name",
                                   "categories:string[]", "country", "tags"]),
    "near": ("osm_links", [":START_ID(Cache)", ":END_ID(OsmFeature)", "category", "distance_m:float",
                           f"location:{PUNTO}", "link", "cache_distance_m:float", "waypoint"]),
}

# Ordine di lettura: prima le collezioni le cui chiavi servono alle relazioni delle successive.
COLLEZIONI = [
    ("users", "group_A/opencaching.users.json"),
    ("gk_users", "group_B/gk_users.json"),
    ("geokrety", "group_B/geokrety.json"),
    ("caches", "group_A/opencaching.caches.json"),
    ("logs", "group_A/opencaching.logs.json"),
    ("gk_moves", "group_B/gk_moves.json"),
    ("osm_links", "group_B/osm_links.json"),
]

# Etichetta o tipo di relazione di ogni file, per il comando di import.
TIPO = {"oc_users": "OcUser", "gk_users": "GkUser", "geokrety": "GeoKret", "caches": "Cache",
        "moves": "Move", "osm_features": "OsmFeature", "gk_owns": "OWNS", "oc_owns": "OWNS",
        "gk_holds": "HOLDS", "in_cache": "IN_CACHE", "logged": "LOGGED", "of": "OF", "next": "NEXT",
        "made": "MADE", "at": "AT", "near": "NEAR", "gk_hop": "GK_HOP"}
NODI = ["caches", "oc_users", "geokrety", "gk_users", "moves", "osm_features"]

EPOCA = datetime(1970, 1, 1, tzinfo=timezone.utc)


# ---------- conversione dei valori ----------

class Conteggi:
    def __init__(self):
        self.c = Counter()


def num(v):
    """Numero da JSON relaxed: {"$numberLong": "..."} diventa int."""
    if isinstance(v, dict):
        if "$numberLong" in v:
            return int(v["$numberLong"])
        if "$numberDouble" in v:
            return float(v["$numberDouble"])
    if isinstance(v, bool):
        return None
    return v


def dt(v, conteggi=None):
    """Data Extended JSON -> stringa ISO per il tipo datetime di Neo4j."""
    if not isinstance(v, dict) or "$date" not in v:
        return None
    d = v["$date"]
    if isinstance(d, str):
        return d
    # date prima del 1970 o dopo il 9999: mongoexport le scrive in millisecondi
    ms = int(d["$numberLong"])
    if conteggi is not None:
        conteggi["date in millisecondi convertite"] += 1
    return (EPOCA + timedelta(milliseconds=ms)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def punto(v):
    try:
        lon, lat = v["coordinates"]
        return f"{{latitude:{float(lat)},longitude:{float(lon)}}}"
    except (TypeError, KeyError, ValueError):
        return None


def booleano(v):
    return None if v is None else ("true" if v else "false")


def lista(v):
    if not v:
        return None
    return ";".join(str(x).replace(";", ",") for x in v)


def testo(v, conteggi):
    if v is None:
        return None
    if "\n" in v or "\r" in v:
        conteggi["testi con a capo sostituiti da spazio"] += 1
        v = v.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return v


def id_move(gk, seq):
    return f"{gk}-{seq}"


# ---------- stato e file ----------

class Stato:
    def __init__(self):
        self.fatte = []              # collezioni completate
        self.corrente = None
        self.offset = 0
        self.dimensioni = {}         # file -> byte scritti all'ultimo salvataggio
        self.righe = Counter()       # file -> righe scritte (senza intestazione)
        self.scarti = Counter()      # motivo -> numero di righe non scritte
        self.note = Counter()
        self.chiavi = {"users": set(), "gk_users": set(), "geokrety": set(), "caches": set()}
        self.mosse = []              # array numpy (gk_id, seq, secondi, cache) per NEXT e GK_HOP
        self.indice_cache = None     # codice cache -> intero, per GK_HOP
        self.osm = []                # documenti osm_links (pochi: si tengono in memoria)
        self.secondi = Counter()


def percorso_stato(cartella):
    return Path(cartella) / "stato_conversione.pkl"


def salva_stato(cartella, st):
    p = percorso_stato(cartella)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(st, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(p)


class Scrittori:
    """CSV della collezione corrente, aperti in aggiunta e riportati all'ultima lunghezza salvata."""

    def __init__(self, uscita, nomi, st, nuova):
        self.f, self.w = {}, {}
        for n in nomi:
            p = Path(uscita) / f"{n}.csv"
            if nuova:
                fh = open(p, "w", encoding="utf-8", newline="", buffering=BUFFER)
                csv.writer(fh).writerow(FILE[n][1])
            else:
                with open(p, "r+b") as fb:
                    fb.truncate(st.dimensioni[n])
                fh = open(p, "a", encoding="utf-8", newline="", buffering=BUFFER)
            self.f[n] = fh
            self.w[n] = csv.writer(fh)

    def scrivi(self, n, riga, st):
        self.w[n].writerow(riga)
        st.righe[n] += 1

    def salva_dimensioni(self, st):
        for n, fh in self.f.items():
            fh.flush()
            os.fsync(fh.fileno())
            st.dimensioni[n] = fh.tell()

    def chiudi(self):
        for fh in self.f.values():
            fh.close()


# ---------- una funzione per collezione ----------

def users(d, s, st):
    st.chiavi["users"].add(d["_id"])
    s.scrivi("oc_users", [d["_id"], d.get("node"), num(d.get("caches_owned")), num(d.get("logs_total")),
                          num(d.get("founds")), dt(d.get("first_log")), dt(d.get("last_log"))], st)


def gk_users(d, s, st):
    st.chiavi["gk_users"].add(d["user_id"])
    s.scrivi("gk_users", [d["user_id"], num(d.get("geokrety_owned")), num(d.get("geokrety_held")),
                          num(d.get("moves_total")), dt(d.get("first_move")), dt(d.get("last_move"))], st)


def geokrety(d, s, st):
    gk = d["gk_id"]
    st.chiavi["geokrety"].add(gk)
    s.scrivi("geokrety", [gk, gk, d.get("gk_code"), d.get("type"), num(d.get("type_id")), d.get("state"),
                          num(d.get("state_id")), booleano(d.get("missing")), booleano(d.get("collectible")),
                          booleano(d.get("parked")), num(d.get("distance_km")), num(d.get("places_count")),
                          num(d.get("moves_count")), booleano(d.get("has_path")), num(d.get("path_points_count")),
                          punto(d.get("location")), d.get("location_source"), testo(d.get("waypoint"), st.note),
                          dt(d.get("date_created")), dt(d.get("date_updated")), num(d.get("last_move_id")),
                          d.get("cache_code"), d.get("cache_link"), num(d.get("cache_distance_m")),
                          lista(d.get("quality_flags"))], st)
    for campo, file in (("owner_id", "gk_owns"), ("holder_id", "gk_holds")):
        u = d.get(campo)
        if u is None:
            if campo == "owner_id":
                st.scarti["OWNS (GkUser): GeoKret senza owner_id"] += 1
        elif u in st.chiavi["gk_users"]:
            s.scrivi(file, [u, gk], st)
        else:
            st.scarti[f"{TIPO[file]} (GkUser): {campo} senza utente"] += 1


def caches(d, s, st):
    c = d["_id"]
    st.chiavi["caches"].add(c)
    s.scrivi("caches", [c, testo(d.get("name"), st.note), d.get("node"), d.get("type"), d.get("status"),
                        d.get("size"), num(d.get("difficulty")), num(d.get("terrain")), d.get("country"),
                        d.get("country_raw"), d.get("state"), punto(d.get("location")),
                        dt(d.get("date_hidden"), st.note), dt(d.get("date_created")), dt(d.get("last_modified")),
                        dt(d.get("last_found")), num(d.get("founds")), num(d.get("notfounds")),
                        num(d.get("recommendations")), num(d.get("watchers")), num(d.get("willattends")),
                        num(d.get("rating")), num(d.get("rating_votes")), num(d.get("trip_time")),
                        num(d.get("trip_distance")), booleano(d.get("req_passwd")),
                        booleano(d.get("needs_maintenance")), d.get("gc_code"), lista(d.get("attributes")),
                        lista(d.get("languages")), num(d.get("images_count")), num(d.get("description_length")),
                        lista(d.get("quality_flags"))], st)
    o = d.get("owner_id")
    if o in st.chiavi["users"]:
        s.scrivi("oc_owns", [o, c], st)
    else:
        st.scarti["OWNS (OcUser): owner_id senza utente"] += 1
    for g in d.get("geokrety") or []:
        if g.get("gk_id") in st.chiavi["geokrety"]:
            s.scrivi("in_cache", [g["gk_id"], c], st)
        else:
            st.scarti["IN_CACHE: gk_id senza GeoKret"] += 1


def logs(d, s, st):
    u, c = d.get("user_id"), d.get("cache_code")
    if u not in st.chiavi["users"] or c not in st.chiavi["caches"]:
        st.scarti["LOGGED: utente o cache mancante"] += 1
        return
    s.scrivi("logged", [u, c, d["_id"], d.get("type"), dt(d.get("date")), dt(d.get("date_created")),
                        booleano(d.get("recommended")), num(d.get("comment_length")), num(d.get("images_count")),
                        booleano(d.get("needs_maintenance")), booleano(d.get("oc_team_entry")),
                        punto(d.get("location"))], st)


def gk_moves(d, s, st, buffer_mosse):
    gk, seq = d["gk_id"], d["seq"]
    m = id_move(gk, seq)
    data = dt(d.get("date"))
    s.scrivi("moves", [m, seq, num(d.get("move_id")), d.get("type"), num(d.get("type_id")), data,
                       punto(d.get("location")), d.get("location_origin"), num(d.get("elevation_m")),
                       num(d.get("distance_km")), testo(d.get("waypoint"), st.note),
                       lista(d.get("quality_flags"))], st)
    if gk in st.chiavi["geokrety"]:
        s.scrivi("of", [m, gk], st)
    else:
        st.scarti["OF: gk_id senza GeoKret"] += 1
    if seq > 1:
        s.scrivi("next", [id_move(gk, seq - 1), m], st)
    u = d.get("user_id")
    if u is not None:
        if u in st.chiavi["gk_users"]:
            s.scrivi("made", [u, m], st)
        else:
            st.scarti["MADE: user_id senza utente"] += 1
    c = d.get("cache_code")
    indice = -1
    if c is not None:
        if c in st.chiavi["caches"]:
            s.scrivi("at", [m, c, d.get("cache_link"), num(d.get("cache_distance_m"))], st)
            indice = st.indice_cache[c]
        else:
            st.scarti["AT: cache_code senza cache"] += 1
    secondi = int(datetime.fromisoformat(data.replace("Z", "+00:00")).timestamp()) if data else 0
    buffer_mosse.append((gk, seq, secondi, indice))


def osm_links(d, s, st):
    st.osm.append(d)


def chiudi_osm(s, st):
    """Nodi OsmFeature e relazioni NEAR dai collegamenti che hanno una cache.

    Negli export lo stesso osm_ref compare in più collegamenti con posizione e categoria
    diverse: la posizione è il punto dell'elemento usato per la distanza dal waypoint e la
    categoria è quella con cui l'elemento è stato cercato. Per questo stanno sulla
    relazione NEAR; il nodo tiene ciò che è dell'elemento OSM (tipo, id, nome, tag).
    Più waypoint possono corrispondere alla stessa cache: per ogni (cache, osm_ref,
    categoria) resta una sola NEAR, con la distanza minore.
    """
    vicini, elementi, categorie = {}, {}, {}
    for d in st.osm:
        c = d.get("cache_code")
        if c is None:
            st.scarti["NEAR: collegamento OSM senza cache"] += 1
            continue
        if c not in st.chiavi["caches"]:
            st.scarti["NEAR: cache_code senza cache"] += 1
            continue
        ref = d["osm_ref"]
        chiave = (c, ref, d.get("category"))
        if chiave in vicini:
            st.note["NEAR doppie (stessa cache, elemento e categoria): tenuta la distanza minore"] += 1
            if d["distance_m"] >= vicini[chiave]["distance_m"]:
                continue
        vicini[chiave] = d
        elementi.setdefault(ref, d)
        categorie.setdefault(ref, set()).add(d.get("category"))
    for ref, d in elementi.items():
        tag = d.get("tags") or {}
        s.scrivi("osm_features", [ref, d.get("osm_type"), num(d.get("osm_id")), testo(tag.get("name"), st.note),
                                  lista(sorted(c for c in categorie[ref] if c)), d.get("country"),
                                  json.dumps(tag, ensure_ascii=False, sort_keys=True)], st)
    for (c, ref, cat), d in vicini.items():
        s.scrivi("near", [c, ref, cat, num(d.get("distance_m")), punto(d.get("location")), d.get("cache_link"),
                          num(d.get("cache_distance_m")), testo(d.get("waypoint"), st.note)], st)
    st.osm = []


def scrivi_gk_hop(s, st):
    """Relazione materializzata GK_HOP tra cache visitate una dopo l'altra dallo stesso GeoKret.

    Lungo la catena dei movimenti di ogni GeoKret (ordinata per seq) si tengono solo i
    movimenti collegati a una cache; due tappe consecutive in cache diverse danno un
    passaggio c1 -> c2. Una sola relazione per coppia ordinata di cache, con il numero di
    GeoKrety distinti, il numero di passaggi e la data del primo e dell'ultimo arrivo.
    """
    a = np.concatenate(st.mosse)
    a = a[np.lexsort((a[:, 1], a[:, 0]))]
    b = a[a[:, 3] >= 0]
    sel = (b[1:, 0] == b[:-1, 0]) & (b[1:, 3] != b[:-1, 3])
    c1, c2 = b[:-1, 3][sel], b[1:, 3][sel]
    gk, t = b[1:, 0][sel], b[1:, 2][sel]
    n = len(st.indice_cache)
    chiave = c1 * n + c2
    coppie, inv, passaggi = np.unique(chiave, return_inverse=True, return_counts=True)
    gk_distinti = np.unique(np.stack([chiave, gk], axis=1), axis=0)[:, 0]
    _, n_gk = np.unique(gk_distinti, return_counts=True)
    primo = np.full(len(coppie), np.iinfo(np.int64).max)
    ultimo = np.full(len(coppie), np.iinfo(np.int64).min)
    np.minimum.at(primo, inv, t)
    np.maximum.at(ultimo, inv, t)
    codici = sorted(st.indice_cache, key=st.indice_cache.get)
    iso = lambda x: (EPOCA + timedelta(seconds=int(x))).isoformat().replace("+00:00", "Z")
    for k, g, p, t1, t2 in zip(coppie, n_gk, passaggi, primo, ultimo):
        s.scrivi("gk_hop", [codici[k // n], codici[k % n], int(g), int(p), iso(t1), iso(t2)], st)
    st.note["passaggi tra cache diverse (prima di unire le coppie)"] = int(sel.sum())


# ---------- controlli finali sulla catena dei movimenti ----------

def controlla_next(st):
    a = np.concatenate(st.mosse) if st.mosse else np.zeros((0, 4), dtype=np.int64)
    ordine = np.lexsort((a[:, 1], a[:, 0]))
    a = a[ordine]
    gk, seq, sec = a[:, 0], a[:, 1], a[:, 2]
    nuovo = np.ones(len(a), dtype=bool)
    nuovo[1:] = gk[1:] != gk[:-1]
    # posizione attesa: 1 al primo movimento di ogni GeoKret, poi +1
    inizio = np.maximum.accumulate(np.where(nuovo, np.arange(len(a)), 0))
    atteso = np.arange(len(a)) - inizio + 1
    stesso = ~nuovo
    indietro = stesso & (sec < np.roll(sec, 1))
    return {
        "movimenti": int(len(a)),
        "geokret_con_movimenti": int(nuovo.sum()),
        "seq_diversi_da_1_n": int((seq != atteso).sum()),
        "relazioni_next_attese": int(len(a) - nuovo.sum()),
        "next_con_data_precedente": int(indietro.sum()),
    }


# ---------- programma ----------

def comando(cartella):
    """Comando neo4j-admin su una riga, per il terminale dell'istanza in Neo4j Desktop.

    Ogni argomento è tra virgolette per intero, perché il percorso può contenere spazi.
    Su Windows i percorsi restano con la barra rovesciata: Neo4j 2026 legge "C:/..." come
    un URI con schema "C" e rifiuta il file.
    """
    cartella = str(cartella)
    windows = len(cartella) > 1 and cartella[1] == ":"
    if windows:
        sep, eseguibile = "\\", "bin\\neo4j-admin"
        cartella = cartella.replace("/", "\\").rstrip("\\")
    else:
        sep, eseguibile = "/", "bin/neo4j-admin"
        cartella = cartella.rstrip("/")
    parti = [f"{eseguibile} database import full neo4j --overwrite-destination=true"]
    for n in FILE:
        opzione = "--nodes" if n in NODI else "--relationships"
        parti.append(f'"{opzione}={TIPO[n]}={cartella}{sep}{n}.csv"')
    parti.append(f'"--report-file={cartella}{sep}import.report"')
    return " ".join(parti)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dati", required=True, help="cartella con group_A/ e group_B/")
    ap.add_argument("--uscita", required=True, help="cartella dei CSV")
    ap.add_argument("--stato", default=None, help="cartella per lo stato intermedio (predefinita: --uscita)")
    ap.add_argument("--tempo", type=float, default=0, help="secondi massimi per esecuzione (0 = nessun limite)")
    ap.add_argument("--solo-comando", action="store_true",
                    help="scrive solo comando_import.txt per --cartella-comando, senza convertire")
    ap.add_argument("--rifai", nargs="*", default=[], choices=[c for c, _ in COLLEZIONI],
                    help="collezioni da convertire di nuovo (per esempio dopo una modifica allo script)")
    ap.add_argument("--cartella-comando", default=None,
                    help="percorso dei CSV sul computer che esegue neo4j-admin (predefinito: --uscita)")
    ap.add_argument("--accetta-anomalie", action="store_true",
                    help="scrive il comando di import anche se i controlli sulla catena dei movimenti falliscono")
    a = ap.parse_args()

    Path(a.uscita).mkdir(parents=True, exist_ok=True)
    if a.solo_comando:
        report = Path(a.uscita) / "report_conversione.json"
        anomalie = json.loads(report.read_text(encoding="utf-8")).get("anomalie") if report.exists() else None
        if anomalie and not a.accetta_anomalie:
            sys.exit("ERRORE: la conversione ha segnalato anomalie (" + "; ".join(anomalie) + "): comando non scritto")
        with open(Path(a.uscita) / "comando_import.txt", "w", encoding="utf-8") as f:
            f.write(comando(a.cartella_comando or Path(a.uscita).resolve()) + "\n")
        print((Path(a.uscita) / "comando_import.txt").read_text(encoding="utf-8"))
        return
    cart_stato = a.stato or a.uscita
    Path(cart_stato).mkdir(parents=True, exist_ok=True)
    p = percorso_stato(cart_stato)
    st = pickle.load(open(p, "rb")) if p.exists() else Stato()
    if not hasattr(st, "indice_cache"):   # stato salvato da una versione precedente dello script
        st.indice_cache = None
    for nome in a.rifai:
        if nome in st.fatte:
            st.fatte.remove(nome)
        for n, (coll, _) in FILE.items():
            if coll == nome:
                st.righe[n] = 0
                st.scarti = Counter({k: v for k, v in st.scarti.items()
                                     if not k.startswith((TIPO[n] + ":", TIPO[n] + " ("))})
        if nome == "gk_moves":
            st.mosse = []
            st.indice_cache = None
        if nome == "osm_links":
            st.osm = []
            st.note = Counter({k: v for k, v in st.note.items() if "NEAR" not in k and "osm" not in k})
    t0 = time.time()
    funzioni = {"users": users, "gk_users": gk_users, "geokrety": geokrety, "caches": caches,
                "logs": logs, "osm_links": osm_links}

    for nome, rel in COLLEZIONI:
        if nome in st.fatte:
            continue
        file_coll = [n for n, (coll, _) in FILE.items() if coll == nome]
        nuova = st.corrente != nome
        if nuova:
            st.corrente, st.offset = nome, 0
        if nome == "gk_moves" and st.indice_cache is None:
            st.indice_cache = {c: i for i, c in enumerate(sorted(st.chiavi["caches"]))}
        s = Scrittori(a.uscita, file_coll, st, nuova)
        print(f"{nome}: da byte {st.offset:,}", flush=True)
        t1 = time.time()
        for offset, docs in leggi_blocchi(Path(a.dati) / rel, st.offset):
            if nome == "gk_moves":
                buf = []
                for d in docs:
                    gk_moves(d, s, st, buf)
                st.mosse.append(np.array(buf, dtype=np.int64).reshape(-1, 4))
            else:
                f = funzioni[nome]
                for d in docs:
                    f(d, s, st)
            st.offset = offset
            if a.tempo and time.time() - t0 > a.tempo and nome != "osm_links":
                # stato e lunghezza dei CSV si salvano insieme: alla ripresa i CSV si
                # riportano a questa lunghezza e la lettura riparte da questo byte
                s.salva_dimensioni(st)
                st.secondi[nome] += time.time() - t1
                salva_stato(cart_stato, st)
                s.chiudi()
                print(f"{nome}: fermo al byte {offset:,}; rilanciare per continuare")
                sys.exit(3)
        if nome == "osm_links":
            chiudi_osm(s, st)
        if nome == "gk_moves":
            scrivi_gk_hop(s, st)
        s.salva_dimensioni(st)
        s.chiudi()
        st.secondi[nome] += time.time() - t1
        st.fatte.append(nome)
        st.corrente = None
        salva_stato(cart_stato, st)
        print(f"{nome}: fatto", flush=True)

    controlli = controlla_next(st)
    report = {
        "righe_per_file": {f"{n}.csv ({TIPO[n]})": st.righe[n] for n in FILE},
        "nodi": sum(st.righe[n] for n in NODI),
        "relazioni": sum(st.righe[n] for n in FILE if n not in NODI),
        "righe_non_scritte": dict(st.scarti),
        "note": dict(st.note),
        "catena_dei_movimenti": controlli,
        "secondi_per_collezione": {k: round(v, 1) for k, v in st.secondi.items()},
    }
    anomalie = []
    if controlli["seq_diversi_da_1_n"]:
        anomalie.append(f"{controlli['seq_diversi_da_1_n']} movimenti con seq fuori dalla sequenza 1..n del GeoKret")
    if controlli["next_con_data_precedente"]:
        anomalie.append(f"{controlli['next_con_data_precedente']} relazioni NEXT verso una data precedente")
    if st.righe["next"] != controlli["relazioni_next_attese"]:
        anomalie.append(f"relazioni NEXT scritte {st.righe['next']}, attese {controlli['relazioni_next_attese']}")
    report["anomalie"] = anomalie
    with open(Path(a.uscita) / "report_conversione.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    file_comando = Path(a.uscita) / "comando_import.txt"
    if anomalie and not a.accetta_anomalie:
        if file_comando.exists():
            file_comando.unlink()     # un comando rimasto da una conversione precedente non va usato
        print("ERRORE: " + "; ".join(anomalie), file=sys.stderr)
        print("Le relazioni NEXT non sono affidabili: comando di import non scritto.", file=sys.stderr)
        sys.exit(2)
    with open(file_comando, "w", encoding="utf-8") as f:
        f.write(comando(a.cartella_comando or Path(a.uscita).resolve()) + "\n")


if __name__ == "__main__":
    main()
