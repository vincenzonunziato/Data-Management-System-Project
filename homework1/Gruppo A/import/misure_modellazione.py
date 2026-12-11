#!/usr/bin/env python3
"""
Misure sui file puliti OpenCaching, utili alla progettazione del database - Gruppo A.

Legge, senza modificarli, i file prodotti da pulisci_okapi.py:

    <cartella>/<NODO>/geocaches.jsonl
    <cartella>/<NODO>/logs.jsonl
    <cartella>/<NODO>/users.jsonl

e scrive un solo file di riepilogo (misure_modellazione.json) con:

  - per ogni campo: quante volte e' presente, di che tipo e', minimo e massimo,
    valori ammessi dei campi a elenco chiuso (type, status, size, ...);
  - quanti log ha una cache e quanto pesano tutti insieme (limite di 16 MB);
  - quanti log scrive un utente e quante cache possiede;
  - quanti GeoKrety, attributi e punti aggiuntivi ha una cache;
  - quanti log vengono scritti per anno e per giorno;
  - se i contatori scritti nella cache (founds, notfounds) coincidono con i log.

Nel riepilogo ci sono solo quantita' aggregate e, per le cinque cache con piu'
log, il codice della cache. Non compare nessun codice di utente o di log.

Uso:
    python misure_modellazione.py dati/puliti/okapi --out misure_modellazione.json

Opzioni:
    --nodi PL DE ...   legge solo questi nodi
    --senza-coppie     non cerca le coppie utente-cache con piu' di un "Found it"
                       (risparmia circa 400 MB di RAM)

Richiede Python 3.8+, nessuna libreria esterna.
"""

import argparse
import json
import sys
import time
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

VERSIONE = "1.0"
LIMITE_DOCUMENTO = 16 * 1024 * 1024      # dimensione massima di un documento MongoDB
MAX_VALORI = 300                         # oltre questa soglia i valori di un campo non vengono elencati
FASCE_LOG = [0, 10, 50, 100, 500, 1000, 5000]
TIPI = {bool: "bool", int: "int", float: "double", str: "string",
        list: "array", dict: "object", type(None): "null"}

# Campi di cui vengono elencati i valori: solo campi a elenco chiuso, mai identificativi
ELENCABILI = {
    "geocaches": {"node", "type", "status", "size", "country", "difficulty", "terrain", "rating",
                  "attributes[]", "languages[]", "quality_flags[]", "location.type",
                  "alt_waypoints[].type", "alt_waypoints[].location.type", "protection_areas[].type"},
    "logs": {"node", "type", "quality_flags[]", "location.type"},
    "users": {"node"},
}
CAMPI_DATA = {"date_hidden", "date_created", "last_modified", "last_found", "date", "first_log", "last_log"}


# --------------------------------------------------------------------------
# Riepiloghi numerici
# --------------------------------------------------------------------------

def distribuzione(conteggi, fasce=None):
    """Da {valore: quante volte} a n, minimo, media, percentili e massimo."""
    n = sum(conteggi.values())
    if n == 0:
        return {"n": 0}
    valori = sorted(conteggi)
    cumulate, totale = [], 0
    for v in valori:
        totale += conteggi[v]
        cumulate.append(totale)

    def percentile(per_mille):            # metodo del rango piu' vicino, con soli interi
        return valori[bisect_left(cumulate, max(1, (per_mille * n + 999) // 1000))]

    out = {"n": n, "min": valori[0],
           "media": round(sum(v * c for v, c in conteggi.items()) / n, 2)}
    for nome, per_mille in (("p50", 500), ("p75", 750), ("p90", 900), ("p95", 950), ("p99", 990), ("p99_9", 999)):
        out[nome] = percentile(per_mille)
    out["max"] = valori[-1]
    if fasce:
        etichette = [str(fasce[0])] + [f"{a + 1}-{b}" for a, b in zip(fasce, fasce[1:])] + [f">{fasce[-1]}"]
        per_fascia = Counter()
        for v, c in conteggi.items():
            per_fascia[etichette[bisect_left(fasce, v)]] += c
        out["fasce"] = {e: per_fascia.get(e, 0) for e in etichette}
    return out


def scostamento(testo):
    """Parte finale di una data: scostamento orario, 'Z', oppure solo giorno."""
    if len(testo) == 10:
        return "solo_giorno"
    if testo.endswith("Z"):
        return "Z"
    if len(testo) >= 6 and testo[-6] in "+-" and testo[-3] == ":":
        return testo[-6:]
    return "senza_scostamento"


# --------------------------------------------------------------------------
# Profilo dei campi di una collezione
# --------------------------------------------------------------------------

class Profilo:
    def __init__(self, nome):
        self.elencabili = ELENCABILI[nome]
        self.documenti = 0
        self.byte = Counter()             # dimensione della riga JSON -> quante righe
        self.campi = {}

    def campo(self, nome):
        c = self.campi.get(nome)
        if c is None:
            c = self.campi[nome] = {"n": 0, "tipi": Counter(), "numeri": None, "testo": None,
                                    "valori": Counter() if nome in self.elencabili else None,
                                    "lunghezze": None, "date": None, "coordinate": None}
        return c

    def esamina(self, nome, v, ultimo=None):
        c = self.campo(nome)
        c["n"] += 1
        t = type(v)
        c["tipi"][TIPI.get(t, t.__name__)] += 1
        if t is str:
            if (ultimo or nome) in CAMPI_DATA:
                d = c["date"]
                if d is None:
                    d = c["date"] = {"min": v, "max": v, "scostamenti": Counter()}
                if v < d["min"]:
                    d["min"] = v
                elif v > d["max"]:
                    d["max"] = v
                d["scostamenti"][scostamento(v)] += 1
            else:
                lung = len(v)
                s = c["testo"]
                if s is None:
                    c["testo"] = [lung, lung]
                elif lung < s[0]:
                    s[0] = lung
                elif lung > s[1]:
                    s[1] = lung
        elif t is int or t is float:
            if c["numeri"] is None:
                c["numeri"] = Counter()
            c["numeri"][v] += 1
        elif t is list:
            if c["lunghezze"] is None:
                c["lunghezze"] = Counter()
            c["lunghezze"][len(v)] += 1
            if nome.endswith("coordinates"):
                k = c["coordinate"]
                if k is None:
                    k = c["coordinate"] = {"non_di_due_numeri": 0, "lon": [None, None], "lat": [None, None]}
                if len(v) == 2 and all(type(x) in (int, float) for x in v):
                    for asse, x in (("lon", v[0]), ("lat", v[1])):
                        m = k[asse]
                        m[0] = x if m[0] is None or x < m[0] else m[0]
                        m[1] = x if m[1] is None or x > m[1] else m[1]
                else:
                    k["non_di_due_numeri"] += 1
                return
            for el in v:
                if type(el) is dict:
                    for k2, v2 in el.items():
                        self.esamina(f"{nome}[].{k2}", v2, k2)
                else:
                    self.esamina(f"{nome}[]", el)
            return
        elif t is dict:
            for k2, v2 in v.items():
                self.esamina(f"{nome}.{k2}", v2, k2)
            return
        if c["valori"] is not None:
            c["valori"][v] += 1
            if len(c["valori"]) > MAX_VALORI:
                c["valori"] = None
                c["troppi_valori"] = True

    def riga(self, n_byte, rec):
        self.documenti += 1
        self.byte[n_byte] += 1
        for k, v in rec.items():
            self.esamina(k, v)

    def riepilogo(self):
        campi = {}
        for nome in sorted(self.campi):
            c = self.campi[nome]
            r = {"presente": c["n"], "tipi": dict(c["tipi"])}
            if "[]" not in nome and "." not in nome:
                r["percentuale_dei_documenti"] = round(100 * c["n"] / self.documenti, 3) if self.documenti else 0
            if c["numeri"]:
                r["numeri"] = distribuzione(c["numeri"])
            if c["testo"]:
                r["lunghezza_testo_min_max"] = c["testo"]
            if c["lunghezze"]:
                r["elementi_nell_array"] = distribuzione(c["lunghezze"])
            if c["date"]:
                r["date"] = {"min": c["date"]["min"], "max": c["date"]["max"],
                             "scostamenti": dict(c["date"]["scostamenti"].most_common())}
            if c["coordinate"]:
                r["coordinate"] = c["coordinate"]
            if c["valori"] is not None:
                r["valori"] = {str(k): n for k, n in c["valori"].most_common()}
            elif c.get("troppi_valori"):
                r["valori"] = f"piu' di {MAX_VALORI} valori distinti: non elencati"
            campi[nome] = r
        return {"documenti": self.documenti,
                "byte_per_riga_json": distribuzione(self.byte),
                "campi": campi}


# --------------------------------------------------------------------------
# Lettura
# --------------------------------------------------------------------------

def righe(file):
    """Genera (numero di byte della riga, oggetto) per ogni riga non vuota."""
    with file.open("rb") as f:
        for riga in f:
            riga = riga.strip()
            if riga:
                yield len(riga), json.loads(riga)


def trova_nodi(cartella):
    return {p.name: p for p in sorted(cartella.iterdir())
            if p.is_dir() and (p / "geocaches.jsonl").is_file()}


def giorni_dell_anno(anno, fino_a=None):
    g, fine = date(anno, 1, 1), fino_a or date(anno, 12, 31)
    while g <= fine:
        yield g.isoformat()
        g += timedelta(days=1)


def main():
    ap = argparse.ArgumentParser(description="Misure sui file puliti OpenCaching (Gruppo A)")
    ap.add_argument("cartella", type=Path, help="cartella con una sottocartella per nodo")
    ap.add_argument("--out", type=Path, default=Path("misure_modellazione.json"))
    ap.add_argument("--nodi", nargs="*")
    ap.add_argument("--senza-coppie", action="store_true")
    args = ap.parse_args()

    if not args.cartella.is_dir():
        sys.exit(f"ERRORE: cartella non trovata -> {args.cartella}")
    nodi = trova_nodi(args.cartella)
    if args.nodi:
        nodi = {k: v for k, v in nodi.items() if k in args.nodi}
    if not nodi:
        sys.exit("ERRORE: nessun nodo trovato (serve <NODO>/geocaches.jsonl).")

    t0 = time.time()
    profili = {k: Profilo(k) for k in ("geocaches", "logs", "users")}
    per_nodo = {}

    # per ogni cache: [log, byte dei log, Found it, Attended, Didn't find it, byte della cache]
    per_cache = {}
    dichiarati = {}                       # codice -> (founds, notfounds) scritti nella cache
    tipo_cache = {}
    combinazioni = Counter()              # (country, type, status)
    disponibili_per_paese = Counter()
    geokrety_visti = Counter()

    log_senza_cache = log_cache_assente = log_senza_utente = 0
    giorni = Counter()                    # giorno -> log con data plausibile
    trovate_per_anno = Counter()
    log_con_data_segnalata = log_senza_data = 0
    coppie = {"coppie_con_piu_found": 0, "found_oltre_il_primo": 0, "per_tipo_di_cache": Counter()}

    log_per_utente = Counter()
    found_per_utente = Counter()
    cache_per_proprietario = Counter()
    utenti_senza_log = utenti_proprietari = 0

    for nome, cartella in nodi.items():
        t_nodo = time.time()
        n = Counter()
        print(f"[{nome}] cache ...", flush=True)
        for n_byte, rec in righe(cartella / "geocaches.jsonl"):
            n["cache"] += 1
            profili["geocaches"].riga(n_byte, rec)
            codice = rec.get("code")
            per_cache[codice] = [0, 0, 0, 0, 0, n_byte]
            dichiarati[codice] = (rec.get("founds"), rec.get("notfounds"))
            tipo_cache[codice] = rec.get("type")
            combinazioni[(rec.get("country"), rec.get("type"), rec.get("status"))] += 1
            if rec.get("status") == "Available":
                disponibili_per_paese[rec.get("country")] += 1
            for g in rec.get("geokrety") or []:
                geokrety_visti[g.get("gk_code")] += 1

        print(f"[{nome}] log ...", flush=True)
        file_log = cartella / "logs.jsonl"
        viste, ripetute = set(), Counter()
        if file_log.is_file():
            for n_byte, rec in righe(file_log):
                n["log"] += 1
                profili["logs"].riga(n_byte, rec)
                codice, utente, tipo = rec.get("cache_code"), rec.get("user_id"), rec.get("type")
                if utente is None:
                    log_senza_utente += 1
                c = per_cache.get(codice)
                if codice is None:
                    log_senza_cache += 1
                elif c is None:
                    log_cache_assente += 1
                else:
                    c[0] += 1
                    c[1] += n_byte
                    if tipo == "Found it":
                        c[2] += 1
                    elif tipo == "Attended":
                        c[3] += 1
                    elif tipo == "Didn't find it":
                        c[4] += 1
                quando = rec.get("date")
                segnalata = any(f.startswith("date_") for f in rec.get("quality_flags") or ())
                if quando is None:
                    log_senza_data += 1
                elif segnalata:
                    log_con_data_segnalata += 1
                else:
                    giorni[quando[:10]] += 1
                    if tipo == "Found it":
                        trovate_per_anno[quando[:4]] += 1
                if tipo == "Found it" and not args.senza_coppie and utente and codice:
                    h = hash((utente, codice))
                    if h in viste:
                        ripetute[h] += 1
                        coppie["per_tipo_di_cache"][tipo_cache.get(codice) or "sconosciuto"] += 1
                    else:
                        viste.add(h)
                if n["log"] % 1_000_000 == 0:
                    print(f"[{nome}]   {n['log']:,} log letti", flush=True)
        coppie["coppie_con_piu_found"] += len(ripetute)
        coppie["found_oltre_il_primo"] += sum(ripetute.values())
        del viste, ripetute

        file_utenti = cartella / "users.jsonl"
        if file_utenti.is_file():
            for n_byte, rec in righe(file_utenti):
                n["utenti"] += 1
                profili["users"].riga(n_byte, rec)
                log_per_utente[rec.get("logs_total") or 0] += 1
                found_per_utente[rec.get("founds") or 0] += 1
                if not rec.get("logs_total"):
                    utenti_senza_log += 1
                if rec.get("caches_owned"):
                    utenti_proprietari += 1
                    cache_per_proprietario[rec["caches_owned"]] += 1
        per_nodo[nome] = {"cache": n["cache"], "log": n["log"], "utenti": n["utenti"],
                          "secondi": round(time.time() - t_nodo, 1)}
        print(f"[{nome}] cache {n['cache']:,} | log {n['log']:,} | utenti {n['utenti']:,} "
              f"| {per_nodo[nome]['secondi']} s", flush=True)

    # ------------------------------------------------------------ relazioni
    log_cache, byte_log_cache, byte_insieme = Counter(), Counter(), Counter()
    confronto_found, confronto_notfound = Counter(), Counter()
    for codice, c in per_cache.items():
        log_cache[c[0]] += 1
        byte_log_cache[c[1]] += 1
        byte_insieme[c[1] + c[5]] += 1
        founds, notfounds = dichiarati[codice]
        if founds is None:
            confronto_found["founds_assente_nella_cache"] += 1
        elif founds == c[2] + c[3]:
            confronto_found["uguale_a_found_piu_attended"] += 1
        elif founds > c[2] + c[3]:
            confronto_found["maggiore_dei_log"] += 1
        else:
            confronto_found["minore_dei_log"] += 1
        if notfounds is None:
            confronto_notfound["notfounds_assente_nella_cache"] += 1
        elif notfounds == c[4]:
            confronto_notfound["uguale_ai_log"] += 1
        elif notfounds > c[4]:
            confronto_notfound["maggiore_dei_log"] += 1
        else:
            confronto_notfound["minore_dei_log"] += 1
    piu_log = sorted(per_cache.items(), key=lambda kv: kv[1][0], reverse=True)[:5]
    massimo_insieme = max(byte_insieme) if byte_insieme else 0

    # ----------------------------------------------------------------- tempo
    per_anno = Counter()
    for giorno, quanti in giorni.items():
        per_anno[giorno[:4]] += quanti
    ritmo = {}
    if giorni:
        ultimo_giorno = max(giorni)
        ultimo_anno = int(ultimo_giorno[:4])
        for anno in (ultimo_anno - 2, ultimo_anno - 1, ultimo_anno):
            fino_a = date.fromisoformat(ultimo_giorno) if anno == ultimo_anno else None
            valori = Counter(giorni.get(g, 0) for g in giorni_dell_anno(anno, fino_a))
            r = distribuzione(valori)
            r["log_nell_anno"] = per_anno.get(str(anno), 0)
            r["anno_completo"] = anno != ultimo_anno
            if anno == ultimo_anno:
                r["fino_al"] = ultimo_giorno
            if anno == ultimo_anno - 1:
                r["per_mese"] = {f"{m:02d}": sum(q for g, q in giorni.items() if g[:7] == f"{anno}-{m:02d}")
                                 for m in range(1, 13)}
            ritmo[str(anno)] = r

    rapporto = {
        "script": f"misure_modellazione.py v{VERSIONE}",
        "generato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "secondi": round(time.time() - t0, 1),
        "nota_sulle_dimensioni": "i byte sono quelli della riga JSON nel file pulito; "
                                 "in MongoDB (BSON) la dimensione e' simile ma non identica",
        "nodi": per_nodo,
        "geocaches": profili["geocaches"].riepilogo(),
        "logs": profili["logs"].riepilogo(),
        "users": profili["users"].riepilogo(),
        "cache_e_log": {
            "log_per_cache": distribuzione(log_cache, FASCE_LOG),
            "byte_dei_log_di_una_cache": distribuzione(byte_log_cache),
            "byte_di_cache_piu_tutti_i_suoi_log": distribuzione(byte_insieme),
            "limite_documento_byte": LIMITE_DOCUMENTO,
            "massimo_in_percentuale_del_limite": round(100 * massimo_insieme / LIMITE_DOCUMENTO, 3),
            "cache_con_piu_log": [{"code": k, "type": tipo_cache.get(k), "log": c[0], "byte_dei_log": c[1]}
                                  for k, c in piu_log],
            "log_senza_codice_cache": log_senza_cache,
            "log_di_cache_assenti": log_cache_assente,
            "contatore_founds_rispetto_ai_log": dict(confronto_found),
            "contatore_notfounds_rispetto_ai_log": dict(confronto_notfound),
        },
        "utenti_e_log": {
            "log_per_utente": distribuzione(log_per_utente, FASCE_LOG),
            "found_per_utente": distribuzione(found_per_utente, FASCE_LOG),
            "utenti_senza_log": utenti_senza_log,
            "log_senza_utente": log_senza_utente,
            "coppie_utente_cache_con_piu_found": (
                "non cercate (--senza-coppie)" if args.senza_coppie else
                {**{k: v for k, v in coppie.items() if k != "per_tipo_di_cache"},
                 "found_oltre_il_primo_per_tipo_di_cache": dict(coppie["per_tipo_di_cache"].most_common())}),
        },
        "utenti_e_cache": {
            "proprietari": utenti_proprietari,
            "cache_per_proprietario": distribuzione(cache_per_proprietario, FASCE_LOG),
        },
        "cache_e_geokrety": {
            "geokrety_distinti": len(geokrety_visti),
            "geokrety_presenti_in_piu_cache": sum(1 for q in geokrety_visti.values() if q > 1),
        },
        "ricerca_per_caratteristiche": {
            "combinazioni_paese_tipo_stato_distinte": len(combinazioni),
            "combinazioni_piu_frequenti": [
                {"country": k[0], "type": k[1], "status": k[2], "cache": q}
                for k, q in combinazioni.most_common(20)],
            "cache_disponibili_per_paese": {str(k): q for k, q in disponibili_per_paese.most_common(20)},
        },
        "log_nel_tempo": {
            "log_senza_data": log_senza_data,
            "log_con_data_segnalata_esclusi": log_con_data_segnalata,
            "log_per_anno": {a: per_anno[a] for a in sorted(per_anno)},
            "found_it_per_anno": {a: trovate_per_anno[a] for a in sorted(trovate_per_anno)},
            "log_al_giorno_negli_ultimi_anni": ritmo,
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rapporto, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nMisure scritte in: {args.out}  ({rapporto['secondi']} s)")


if __name__ == "__main__":
    main()
