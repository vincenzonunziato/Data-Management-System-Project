#!/usr/bin/env python3
"""
Profilazione dei dump OKAPI (services/replicate/fulldump) - Gruppo A.

Legge i dump di uno o piu' nodi OpenCaching SENZA modificarli e scrive un
riepilogo compatto in JSON: tipi di oggetto, campi realmente presenti,
conteggi, qualita' di coordinate / date / duplicati e alcune verifiche utili
all'integrazione con il Gruppo B.

Nel riepilogo NON finisce nessun dato personale: username, uuid, commenti e
testi lunghi sono sostituiti da segnaposto; degli utenti si riportano solo
conteggi.

Uso:
    python profila_dump_okapi.py <cartella_okapi> [opzioni]

<cartella_okapi> contiene una sottocartella per nodo (es. PL, DE, US, RO).
Ogni sottocartella contiene:
    - estratti/part*.json (+ index.json), oppure
    - l'archivio originale .tar.bz2 (usato se 'estratti' manca o con --archivio)

Opzioni:
    --out FILE              file di riepilogo (default: profilo_okapi.json)
    --nodi PL DE ...        elabora solo questi nodi
    --archivio              legge dall'archivio .tar.bz2 anche se 'estratti' esiste
    --senza-duplicati-log   non cerca log duplicati (risparmia RAM sui dump grandi)
    --codici-extra F1 F2    file JSON (liste di oggetti con campo 'code'): verifica
                            se quei codici sono gia' presenti nei dump

Richiede solo la libreria standard di Python (3.8+).
"""

import argparse
import json
import re
import sys
import tarfile
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSIONE = "1.0"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")
CHIAVI_MASCHERATE = {"username", "uuid", "profile_url", "comment"}
MAX_PERCORSI = 400


# --------------------------------------------------------------------------
# Lettura dei dump
# --------------------------------------------------------------------------

def trova_nodi(cartella):
    """Restituisce {nome_nodo: cartella_nodo}."""
    def e_nodo(p):
        return (p / "estratti").is_dir() or any(p.glob("*.tar.bz2"))

    if e_nodo(cartella):
        return {cartella.name: cartella}
    return {p.name: p for p in sorted(cartella.iterdir()) if p.is_dir() and e_nodo(p)}


def sorgente_nodo(cartella_nodo, forza_archivio):
    """Sceglie da dove leggere: ('estratti', dir) oppure ('archivio', file)."""
    estratti = cartella_nodo / "estratti"
    archivi = sorted(cartella_nodo.glob("*.tar.bz2"))
    ha_parti = estratti.is_dir() and any(estratti.rglob("part*.json"))
    if ha_parti and not forza_archivio:
        return "estratti", estratti
    if archivi:
        return "archivio", archivi[0]
    if ha_parti:
        return "estratti", estratti
    return None, None


def leggi_file(tipo_sorgente, percorso):
    """Genera (nome_file, oggetto_json) per index.json e per ogni part*.json."""
    if tipo_sorgente == "estratti":
        indice = next(iter(percorso.rglob("index.json")), None)
        if indice is not None:
            with indice.open(encoding="utf-8") as f:
                yield "index.json", json.load(f)
        for parte in sorted(percorso.rglob("part*.json")):
            with parte.open(encoding="utf-8") as f:
                yield parte.name, json.load(f)
    else:
        with tarfile.open(percorso, "r:bz2") as tar:
            for membro in tar:
                nome = Path(membro.name).name
                if not membro.isfile() or not nome.endswith(".json"):
                    continue
                if nome == "index.json" or nome.startswith("part"):
                    yield nome, json.load(tar.extractfile(membro))


# --------------------------------------------------------------------------
# Funzioni di supporto
# --------------------------------------------------------------------------

def tipo(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str" if v.strip() else "str_vuota"
    if isinstance(v, list):
        return "list" if v else "list_vuota"
    if isinstance(v, dict):
        return "dict" if v else "dict_vuoto"
    return type(v).__name__


def percorsi(obj, prefisso, out, profondita=0):
    """Raccoglie in out {percorso: {tipi}} tutti i campi dell'oggetto."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefisso}.{k}" if prefisso else str(k)
            out.setdefault(p, set()).add(tipo(v))
            if profondita < 4:
                percorsi(v, p, out, profondita + 1)
    elif isinstance(obj, list):
        p = prefisso + "[]"
        for el in obj[:3]:
            out.setdefault(p, set()).add(tipo(el))
            if profondita < 4:
                percorsi(el, p, out, profondita + 1)


def maschera(obj, chiave=None):
    """Copia dell'oggetto senza dati personali e senza testi lunghi."""
    if isinstance(obj, dict):
        return {k: maschera(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        fine = [f"... (+{len(obj) - 2} elementi)"] if len(obj) > 2 else []
        return [maschera(v, chiave) for v in obj[:2]] + fine
    if isinstance(obj, str):
        if chiave in CHIAVI_MASCHERATE:
            return f"<{chiave} mascherato>"
        if len(obj) > 80:
            return f"<testo di {len(obj)} caratteri>"
    return obj


def forma(v):
    if isinstance(v, dict):
        return "dict(" + ",".join(sorted(map(str, v))) + ")"
    return tipo(v)


def sagoma_data(s):
    return re.sub(r"\d", "d", s) if isinstance(s, str) else tipo(s)


class Date:
    """Minimo, massimo e formati osservati per un campo data."""

    def __init__(self):
        self.minimo = None
        self.massimo = None
        self.sagome = Counter()
        self.non_valide = 0

    def aggiungi(self, s):
        if s is None:
            return
        self.sagome[sagoma_data(s)] += 1
        if isinstance(s, str) and DATA_ISO.match(s):
            g = s[:10]
            if self.minimo is None or g < self.minimo:
                self.minimo = g
            if self.massimo is None or g > self.massimo:
                self.massimo = g
        else:
            self.non_valide += 1

    def riepilogo(self):
        return {
            "min": self.minimo,
            "max": self.massimo,
            "non_riconosciute": self.non_valide,
            "formati": dict(self.sagome.most_common(4)),
        }


def norm_gruppo_a(s):
    """Normalizzazione oggi usata in pulizia_normalizzazione.py."""
    return s.strip().lower()


def norm_proposta(s):
    return unicodedata.normalize("NFKC", s).strip().casefold()


def esamina_location(s, c):
    if s is None:
        c["mancante"] += 1
        return
    if not isinstance(s, str) or "|" not in s:
        c["formato_inatteso"] += 1
        return
    try:
        lat, lon = (float(x) for x in s.split("|", 1))
    except ValueError:
        c["non_numerica"] += 1
        return
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        c["fuori_intervallo"] += 1
    elif lat == 0 and lon == 0:
        c["zero_zero"] += 1
    else:
        c["valida"] += 1


def top(counter, n=15):
    return {str(k): v for k, v in counter.most_common(n)}


# --------------------------------------------------------------------------
# Profilazione di un nodo
# --------------------------------------------------------------------------

def profila_nodo(nome, tipo_sorgente, percorso, cerca_dup_log):
    t0 = time.time()
    oggetti = Counter()              # (object_type, change_type)
    senza_data = Counter()
    copertura = {}                   # object_type -> Counter(percorso)
    tipi_campo = {}                  # object_type -> {percorso: Counter(tipo)}
    campioni = {}                    # object_type -> primo oggetto mascherato
    anomalie = Counter()
    indice = None
    parti_lette = []

    # geocache
    codici = set()
    g = Counter()
    g_prefissi, g_tipi, g_stati = Counter(), Counter(), Counter()
    g_paesi = {"country2": Counter(), "country": Counter()}
    g_location = Counter()
    g_date = {k: Date() for k in ("date_created", "date_hidden", "last_modified", "last_found")}
    g_owner_forma = Counter()
    tr_prefissi = Counter()
    tr_codici = set()

    # log
    l = Counter()
    l_tipi = Counter()
    l_date = Date()
    l_user_forma = Counter()
    l_codici_cache = set()
    l_visti = set()

    # utenti
    uuid_owner, uuid_log, uuid_user = set(), set(), set()
    usernames = set()

    def esamina_utente(u, forme, insieme):
        forme[forma(u)] += 1
        if isinstance(u, dict):
            if u.get("uuid"):
                insieme.add(u["uuid"])
            if isinstance(u.get("username"), str):
                usernames.add(u["username"])
        elif isinstance(u, str) and u:
            insieme.add(u)

    for nome_file, contenuto in leggi_file(tipo_sorgente, percorso):
        if nome_file == "index.json":
            indice = contenuto
            continue
        parti_lette.append(nome_file)
        if isinstance(contenuto, dict) and isinstance(contenuto.get("changelog"), list):
            contenuto = contenuto["changelog"]
        if not isinstance(contenuto, list):
            anomalie["parte_non_lista"] += 1
            continue

        for voce in contenuto:
            if not isinstance(voce, dict):
                anomalie["voce_non_dict"] += 1
                continue
            ot = voce.get("object_type")
            oggetti[(str(ot), str(voce.get("change_type")))] += 1
            d = voce.get("data")
            chiave = voce.get("object_key") or {}
            if not isinstance(d, dict):
                senza_data[str(ot)] += 1
                continue

            # campi presenti
            trovati = {}
            percorsi(d, "", trovati)
            cop = copertura.setdefault(ot, Counter())
            tc = tipi_campo.setdefault(ot, {})
            for p, tt in trovati.items():
                if p not in cop and len(cop) >= MAX_PERCORSI:
                    anomalie[f"troppi_campi_{ot}"] += 1
                    continue
                cop[p] += 1
                ctp = tc.setdefault(p, Counter())
                for t in tt:
                    ctp[t] += 1
            if ot not in campioni:
                campioni[ot] = maschera({"object_key": chiave, "data": d})

            if ot == "geocache":
                g["n"] += 1
                code = d.get("code") or chiave.get("code")
                if not code:
                    g["senza_codice"] += 1
                elif code in codici:
                    g["codici_duplicati"] += 1
                else:
                    codici.add(code)
                    g_prefissi[str(code)[:2].upper()] += 1
                    if code != str(code).strip().upper():
                        g["codice_non_normalizzato"] += 1
                g_tipi[d.get("type")] += 1
                g_stati[d.get("status")] += 1
                for k in g_paesi:
                    if d.get(k) is not None:
                        g_paesi[k][d[k]] += 1
                if "location" in d:
                    esamina_location(d.get("location"), g_location)
                else:
                    g_location["campo_assente"] += 1
                for k, dd in g_date.items():
                    dd.aggiungi(d.get(k))
                if "owner" in d:
                    esamina_utente(d.get("owner"), g_owner_forma, uuid_owner)
                else:
                    g_owner_forma["campo_assente"] += 1
                if d.get("gc_code"):
                    g["con_gc_code"] += 1
                    if not str(d["gc_code"]).upper().startswith("GC"):
                        g["gc_code_non_GC"] += 1
                tc_n = d.get("trackables_count")
                if isinstance(tc_n, int) and tc_n > 0:
                    g["cache_con_trackables_count>0"] += 1
                    g["somma_trackables_count"] += tc_n
                tr = d.get("trackables")
                if isinstance(tr, list) and tr:
                    g["cache_con_lista_trackables"] += 1
                    for x in tr:
                        c = x.get("code") if isinstance(x, dict) else x
                        if c:
                            tr_codici.add(str(c))
                            tr_prefissi[str(c)[:2].upper()] += 1

            elif ot in ("log_entry", "log"):
                l["n"] += 1
                l_tipi[d.get("type")] += 1
                l_date.aggiungi(d.get("date"))
                cc = d.get("cache_code")
                if cc:
                    l_codici_cache.add(cc)
                else:
                    l["senza_cache_code"] += 1
                if "user" in d:
                    esamina_utente(d.get("user"), l_user_forma, uuid_log)
                else:
                    l_user_forma["campo_assente"] += 1
                com = d.get("comment")
                if com is None:
                    l["commento_assente"] += 1
                elif not str(com).strip():
                    l["commento_vuoto"] += 1
                else:
                    l["commento_presente"] += 1
                    l["commento_caratteri_totali"] += len(str(com))
                    if EMAIL.search(str(com)):
                        l["commenti_con_email"] += 1
                if cerca_dup_log:
                    lid = d.get("uuid") or chiave.get("uuid")
                    if lid:
                        h = hash(lid)
                        if h in l_visti:
                            l["uuid_duplicati"] += 1
                        else:
                            l_visti.add(h)

            elif ot == "user":
                esamina_utente(d, Counter(), uuid_user)

    # ---------------------------------------------------------------- output
    campi = {}
    for ot, cop in copertura.items():
        campi[str(ot)] = {
            p: f"n={n} " + " ".join(f"{t}:{k}" for t, k in tipi_campo[ot][p].most_common())
            for p, n in sorted(cop.items())
        }

    info_indice = None
    if isinstance(indice, dict):
        elencati = indice.get("data_files")
        info_indice = {
            "chiavi": sorted(indice),
            "revision": indice.get("revision"),
            "meta": maschera(indice.get("meta")),
        }
        if isinstance(elencati, list):
            nomi = {Path(str(x)).name for x in elencati}
            info_indice["parti_elencate"] = len(nomi)
            info_indice["parti_elencate_ma_non_trovate"] = len(nomi - set(parti_lette))
            info_indice["parti_trovate_ma_non_elencate"] = len(set(parti_lette) - nomi)

    tutti_uuid = uuid_owner | uuid_log | uuid_user
    lunghezza_media = (
        round(l["commento_caratteri_totali"] / l["commento_presente"], 1)
        if l["commento_presente"] else None
    )

    return {
        "sorgente": f"{tipo_sorgente}: {percorso.name}",
        "secondi": round(time.time() - t0, 1),
        "indice": info_indice,
        "parti_lette": len(parti_lette),
        "oggetti_per_tipo": {f"{a} / {b}": n for (a, b), n in sorted(oggetti.items())},
        "voci_senza_data": dict(senza_data),
        "anomalie": dict(anomalie),
        "geocache": {
            "conteggi": dict(g),
            "codici_distinti": len(codici),
            "prefissi_codice": top(g_prefissi),
            "type": top(g_tipi),
            "status": top(g_stati),
            "paese": {k: top(v) for k, v in g_paesi.items() if v},
            "location": dict(g_location),
            "date": {k: v.riepilogo() for k, v in g_date.items()},
            "forma_owner": top(g_owner_forma, 6),
            "trackables": {
                "codici_distinti": len(tr_codici),
                "prefissi": top(tr_prefissi, 8),
                "esempi_codice": sorted(tr_codici)[:5],
            },
        },
        "log": {
            "conteggi": dict(l),
            "type": top(l_tipi),
            "date": l_date.riepilogo(),
            "forma_user": top(l_user_forma, 6),
            "lunghezza_media_commento": lunghezza_media,
            "cache_distinte_citate": len(l_codici_cache),
            "cache_citate_ma_assenti_tra_le_geocache": len(l_codici_cache - codici),
            "geocache_senza_alcun_log": len(codici - l_codici_cache),
            "ricerca_duplicati_eseguita": cerca_dup_log,
        },
        "utenti": {
            "uuid_distinti_totali": len(tutti_uuid),
            "uuid_proprietari": len(uuid_owner),
            "uuid_autori_log": len(uuid_log),
            "uuid_da_oggetti_user": len(uuid_user),
            "username_distinti": len(usernames),
            "username_distinti_dopo_strip_lower": len({norm_gruppo_a(x) for x in usernames}),
            "username_distinti_dopo_nfkc_casefold": len({norm_proposta(x) for x in usernames}),
        },
        "campi": campi,
        "campioni_mascherati": {str(k): v for k, v in campioni.items()},
        "_codici": codici,  # rimosso prima di scrivere il file
    }


# --------------------------------------------------------------------------
# Verifica dei codici di altri file (es. estrazioni UK / Spagna)
# --------------------------------------------------------------------------

def codici_da_file(percorso):
    with open(percorso, encoding="utf-8") as f:
        dati = json.load(f)
    if isinstance(dati, dict):
        dati = list(dati.values())
    return {str(x["code"]) for x in dati if isinstance(x, dict) and x.get("code")}


def main():
    ap = argparse.ArgumentParser(description="Profilazione dei dump OKAPI (Gruppo A)")
    ap.add_argument("cartella", type=Path)
    ap.add_argument("--out", type=Path, default=Path("profilo_okapi.json"))
    ap.add_argument("--nodi", nargs="*")
    ap.add_argument("--archivio", action="store_true")
    ap.add_argument("--senza-duplicati-log", action="store_true")
    ap.add_argument("--codici-extra", nargs="*", type=Path, default=[])
    args = ap.parse_args()

    if not args.cartella.is_dir():
        sys.exit(f"ERRORE: cartella non trovata -> {args.cartella}")
    nodi = trova_nodi(args.cartella)
    if args.nodi:
        nodi = {k: v for k, v in nodi.items() if k in args.nodi}
    if not nodi:
        sys.exit("ERRORE: nessun nodo trovato (servono 'estratti/' o un .tar.bz2).")

    risultato = {
        "script": f"profila_dump_okapi.py v{VERSIONE}",
        "generato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "nodi": {},
    }
    codici_per_nodo = {}

    for nome, cartella_nodo in nodi.items():
        tipo_sorgente, percorso = sorgente_nodo(cartella_nodo, args.archivio)
        if tipo_sorgente is None:
            print(f"[{nome}] nessuna sorgente leggibile, salto.")
            continue
        print(f"[{nome}] lettura da {tipo_sorgente}: {percorso.name} ...", flush=True)
        r = profila_nodo(nome, tipo_sorgente, percorso, not args.senza_duplicati_log)
        codici_per_nodo[nome] = r.pop("_codici")
        risultato["nodi"][nome] = r
        print(f"[{nome}] {r['parti_lette']} parti, {r['secondi']} s")
        for k, n in r["oggetti_per_tipo"].items():
            print(f"      {k}: {n:,}")

    if args.codici_extra:
        risultato["codici_extra"] = {}
        for f in args.codici_extra:
            try:
                extra = codici_da_file(f)
            except Exception as e:  # file mancante o non JSON
                risultato["codici_extra"][f.name] = {"errore": str(e)}
                continue
            risultato["codici_extra"][f.name] = {
                "codici_nel_file": len(extra),
                "prefissi": top(Counter(c[:2].upper() for c in extra), 8),
                "gia_presenti_per_nodo": {n: len(extra & c) for n, c in codici_per_nodo.items()},
                "assenti_da_tutti_i_dump": len(extra - set().union(*codici_per_nodo.values()))
                if codici_per_nodo else len(extra),
            }

    with args.out.open("w", encoding="utf-8") as f:
        json.dump(risultato, f, ensure_ascii=False, indent=1)
    print(f"\nRiepilogo scritto in: {args.out}  ({args.out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
