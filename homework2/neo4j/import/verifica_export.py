#!/usr/bin/env python3
"""Verifica degli export dei Gruppi A e B prima dell'import (homework 2, Indiana Json).

Per ogni collezione esportata con mongoexport controlla:
  - numero di documenti, da confrontare con l'homework 1;
  - tipo di ogni campo, in particolare che tutte le date siano date ($date) e non testo;
  - valori dei campi con pochi valori distinti (tipi di log, di movimento, collegamenti);
  - unicità delle chiavi e chiavi di unione che non trovano il documento collegato;
  - gradi dei futuri nodi (log per cache e per utente, movimenti per GeoKret, ...),
    per riconoscere i supernodi.

I file più grandi richiedono minuti: con --tempo lo script si ferma dopo quel numero di
secondi, salva lo stato in --stato e alla volta successiva riparte da dove era arrivato.
Quando tutte le collezioni sono lette scrive il riepilogo in --uscita.

Uso:
    python verifica_export.py --dati "FULL DATA" --uscita verifica_export.json
"""

import argparse
import json
import pickle
import sys
import time
from array import array
from collections import Counter, defaultdict
from pathlib import Path

from leggi_export import leggi_blocchi

COLLEZIONI = [
    ("users", "group_A/opencaching.users.json"),
    ("caches", "group_A/opencaching.caches.json"),
    ("logs", "group_A/opencaching.logs.json"),
    ("gk_users", "group_B/gk_users.json"),
    ("geokrety", "group_B/geokrety.json"),
    ("gk_moves", "group_B/gk_moves.json"),
    ("osm_links", "group_B/osm_links.json"),
]

ATTESI_HW1 = {"users": 143130, "caches": 199096, "logs": 6403814, "gk_users": 28385,
              "geokrety": 111106, "gk_moves": 3190978, "osm_links": 44059}

# Campi con chiavi libere: se ne registra il tipo senza scendere nelle chiavi.
NON_ESPLORARE = {"osm_links": {"tags"}}
MAX_VALORI = 40


def tipo(v):
    if isinstance(v, str):
        return "string"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "double"
    if v is None:
        return "null"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        if len(v) == 1:
            k = next(iter(v))
            if k == "$date":
                return "date" if isinstance(v[k], str) else "date (non ISO)"
            if k == "$oid":
                return "objectId"
            if k.startswith("$"):
                return k
        return "object"
    return type(v).__name__


def sembra_data(s):
    return len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit()


class Profilo:
    """Tipi, valori e intervalli di ogni campo di una collezione."""

    def __init__(self, non_esplorare=()):
        self.non_esplorare = set(non_esplorare)
        self.tipi = defaultdict(Counter)
        self.valori = {}
        self.minmax = {}
        self.date_testo = Counter()

    def _intervallo(self, p, v):
        mm = self.minmax.get(p)
        if mm is None:
            self.minmax[p] = [v, v]
        elif v < mm[0]:
            mm[0] = v
        elif v > mm[1]:
            mm[1] = v

    def _valore(self, p, v):
        c = self.valori.get(p, 0)
        if c is None:
            return
        if c == 0:
            c = self.valori[p] = Counter()
        c[v] += 1
        if len(c) > MAX_VALORI:
            self.valori[p] = None

    def aggiungi(self, doc, prefisso=""):
        for k, v in doc.items():
            p = prefisso + k
            t = tipo(v)
            self.tipi[p][t] += 1
            if t == "string":
                self._valore(p, v)
                if sembra_data(v):
                    self.date_testo[p] += 1
            elif t in ("int", "double"):
                self._intervallo(p, v)
            elif t == "bool":
                self._valore(p, v)
            elif t == "date":
                self._intervallo(p, v["$date"])
            elif t == "object" and p not in self.non_esplorare:
                self.aggiungi(v, p + ".")
            elif t == "array":
                for e in v:
                    te = tipo(e)
                    self.tipi[p + "[]"][te] += 1
                    if te == "object":
                        self.aggiungi(e, p + "[].")
                    elif te == "string":
                        self._valore(p + "[]", e)
                    elif te in ("int", "double"):
                        self._intervallo(p + "[]", e)

    def riepilogo(self, n):
        campi = {}
        for p in sorted(self.tipi):
            voce = {"tipi": dict(self.tipi[p])}
            if not p.endswith("[]"):
                voce["presente_in"] = sum(self.tipi[p].values())
                voce["assente_in"] = n - voce["presente_in"] if "." not in p else None
            if p in self.minmax:
                voce["min"], voce["max"] = self.minmax[p]
            if self.valori.get(p):
                voce["valori"] = dict(self.valori[p].most_common())
            elif p in self.valori:
                voce["valori"] = f"più di {MAX_VALORI} valori distinti"
            if self.date_testo.get(p):
                voce["stringhe_che_sembrano_date"] = self.date_testo[p]
            campi[p] = voce
        return campi


class Stato:
    """Stato di lettura di una collezione: si salva e si riprende tra un'esecuzione e l'altra."""

    def __init__(self, nome):
        self.nome = nome
        self.offset = 0
        self.finito = False
        self.n = 0
        self.secondi = 0.0
        self.profilo = Profilo(NON_ESPLORARE.get(nome, ()))
        self.chiavi = set()            # chiavi delle collezioni piccole
        self.chiavi_num = array("Q")   # chiavi delle collezioni grandi, per l'unicità
        self.rif = defaultdict(Counter)  # riferimenti ad altre collezioni = gradi
        self.extra = defaultdict(Counter)


def hex64(s):
    try:
        return int(s[:16], 16)
    except (TypeError, ValueError):
        return 0


def esamina(st, d):
    """Controlli specifici di ogni collezione su un documento."""
    nome, rif, ex = st.nome, st.rif, st.extra
    if nome == "users":
        st.chiavi.add(d["_id"])
    elif nome == "caches":
        st.chiavi.add(d["_id"])
        rif["owner_id -> users"][d.get("owner_id")] += 1
        for g in d.get("geokrety") or []:
            rif["geokrety[].gk_id -> geokrety"][g.get("gk_id")] += 1
            ex["IN_CACHE per cache"][d["_id"]] += 1
        ex["status"][d.get("status")] += 1
    elif nome == "logs":
        st.chiavi_num.append(hex64(d["_id"]))
        c, u = d.get("cache_code"), d.get("user_id")
        rif["cache_code -> caches"][c] += 1
        rif["user_id -> users"][u] += 1
        if d.get("type") == "Found it":
            ex["Found it per cache"][c] += 1
            ex["Found it per utente"][u] += 1
    elif nome == "gk_users":
        st.chiavi.add(d.get("user_id"))
    elif nome == "geokrety":
        st.chiavi.add(d.get("gk_id"))
        ex["gk_code"][d.get("gk_code")] += 1
        rif["owner_id -> gk_users"][d.get("owner_id")] += 1
        if "holder_id" in d:
            rif["holder_id -> gk_users"][d.get("holder_id")] += 1
        if "cache_code" in d:
            rif["cache_code -> caches"][d["cache_code"]] += 1
    elif nome == "gk_moves":
        gk = d.get("gk_id")
        rif["gk_id -> geokrety"][gk] += 1
        ha_move = "move_id" in d
        ex["move_id presente / location_origin"][f"{ha_move} / {d.get('location_origin')}"] += 1
        if ha_move:
            st.chiavi_num.append(d["move_id"])
        seq = d.get("seq")
        if isinstance(gk, int) and isinstance(seq, int):
            ex["seq max per GeoKret"][gk] = max(ex["seq max per GeoKret"][gk], seq)
            ex["seq min per GeoKret"][gk] = min(ex["seq min per GeoKret"].get(gk, seq), seq)
        if "user_id" in d:
            rif["user_id -> gk_users"][d["user_id"]] += 1
        if "cache_code" in d:
            rif[f"cache_code ({d.get('cache_link')}) -> caches"][d["cache_code"]] += 1
            ex["tipo dei movimenti con cache_code"][f"{d.get('type')} / {d.get('cache_link')}"] += 1
    elif nome == "osm_links":
        ex["osm_ref"][d.get("osm_ref")] += 1
        if "cache_code" in d:
            rif["cache_code -> caches"][d["cache_code"]] += 1


def percorso_stato(cartella, nome):
    return Path(cartella) / f"stato_{nome}.pkl"


def carica(cartella, nome):
    p = percorso_stato(cartella, nome)
    if p.exists():
        with open(p, "rb") as f:
            return pickle.load(f)
    return Stato(nome)


def salva(cartella, st):
    p = percorso_stato(cartella, st.nome)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(st, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(p)


def distribuzione(conteggi):
    """Percentili e massimo di un Counter di gradi (solo valori > 0)."""
    v = sorted(conteggi.values())
    if not v:
        return {}
    def perc(q):
        return v[min(len(v) - 1, (len(v) * q) // 1000)]
    return {"nodi": len(v), "totale": sum(v), "p50": perc(500), "p90": perc(900),
            "p99": perc(990), "p999": perc(999), "max": v[-1],
            "primi_5": [[k, c] for k, c in conteggi.most_common(5)]}


def duplicati(a):
    import numpy as np
    x = np.frombuffer(a, dtype=np.uint64) if a.typecode == "Q" else np.frombuffer(a, dtype=np.int64)
    x = np.sort(x)
    return int((x[1:] == x[:-1]).sum())


def riepilogo(stati, file):
    chiavi = {n: stati[n].chiavi for n in ("users", "caches", "gk_users", "geokrety")}
    r = {"collezioni": {}}
    for nome, rel in COLLEZIONI:
        st = stati[nome]
        voce = {"file": rel, "byte": Path(file[nome]).stat().st_size, "documenti": st.n,
                "attesi_homework_1": ATTESI_HW1[nome], "uguali": st.n == ATTESI_HW1[nome],
                "secondi_di_lettura": round(st.secondi, 1)}
        if st.chiavi:
            voce["chiavi_distinte"] = len(st.chiavi)
        if len(st.chiavi_num):
            voce["chiavi_numeriche"] = len(st.chiavi_num)
            voce["chiavi_duplicate"] = duplicati(st.chiavi_num)
        riferimenti = {}
        for nome_rif, cnt in st.rif.items():
            dest = nome_rif.split("-> ")[1]
            mancanti = {k: c for k, c in cnt.items() if k not in chiavi[dest]}
            riferimenti[nome_rif] = {
                "riferimenti": sum(cnt.values()), "valori_distinti": len(cnt),
                "senza_documento": sum(mancanti.values()),
                "valori_senza_documento": len(mancanti),
                "esempi_senza_documento": sorted(map(str, mancanti))[:5],
                "grado": distribuzione(Counter({k: c for k, c in cnt.items() if k is not None})),
            }
        voce["riferimenti"] = riferimenti
        extra = {}
        for k, cnt in st.extra.items():
            if k in ("seq max per GeoKret", "seq min per GeoKret", "move_id"):
                continue
            if k in ("IN_CACHE per cache", "Found it per cache", "Found it per utente", "osm_ref", "gk_code"):
                extra[k] = distribuzione(cnt)
            else:
                extra[k] = dict(cnt.most_common())
        if nome == "gk_moves":
            mx, mn = st.extra["seq max per GeoKret"], st.extra["seq min per GeoKret"]
            mosse = st.rif["gk_id -> geokrety"]
            extra["seq"] = {
                "geokret_con_seq_da_1_senza_buchi": sum(1 for g in mx if mn[g] == 1 and mx[g] == mosse[g]),
                "geokret_con_movimenti": len(mx),
            }
        voce["controlli"] = extra
        voce["campi"] = st.profilo.riepilogo(st.n)
        r["collezioni"][nome] = voce
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dati", required=True, help="cartella con group_A/ e group_B/")
    ap.add_argument("--uscita", default="verifica_export.json")
    ap.add_argument("--stato", default="stato_verifica", help="cartella per lo stato intermedio")
    ap.add_argument("--tempo", type=float, default=0, help="secondi massimi per esecuzione (0 = nessun limite)")
    a = ap.parse_args()

    Path(a.stato).mkdir(parents=True, exist_ok=True)
    file = {nome: str(Path(a.dati) / rel) for nome, rel in COLLEZIONI}
    t0 = time.time()
    stati = {}
    for nome, _ in COLLEZIONI:
        st = carica(a.stato, nome)
        stati[nome] = st
        if st.finito:
            continue
        print(f"{nome}: da byte {st.offset:,}", flush=True)
        t1 = time.time()
        for offset, docs in leggi_blocchi(file[nome], st.offset):
            for d in docs:
                st.profilo.aggiungi(d)
                esamina(st, d)
            st.n += len(docs)
            st.offset = offset
            if a.tempo and time.time() - t0 > a.tempo:
                st.secondi += time.time() - t1
                salva(a.stato, st)
                print(f"{nome}: fermo a {st.n:,} documenti, byte {offset:,}; rilanciare per continuare")
                sys.exit(3)
        st.finito = True
        st.secondi += time.time() - t1
        salva(a.stato, st)
        print(f"{nome}: {st.n:,} documenti", flush=True)

    with open(a.uscita, "w", encoding="utf-8") as f:
        json.dump(riepilogo(stati, file), f, ensure_ascii=False, indent=1, default=str)
    print(f"riepilogo scritto in {a.uscita}")


if __name__ == "__main__":
    main()
