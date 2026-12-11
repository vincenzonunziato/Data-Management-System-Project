#!/usr/bin/env python3
"""
Pulizia e pseudonimizzazione dei dump OKAPI - Gruppo A.

Legge i dump (una parte alla volta, senza caricarli in memoria) e scrive,
per ogni nodo, tre file JSON Lines secondo il contratto dati A-B:

    <out>/<NODO>/geocaches.jsonl   una cache per riga
    <out>/<NODO>/logs.jsonl        un log per riga
    <out>/<NODO>/users.jsonl       un utente per riga (solo codice e conteggi)
    <out>/quality_report.json      cosa e' stato letto, scritto e segnalato

I dati grezzi non vengono toccati. Nei file puliti non restano username,
identificativi originali, indirizzi di profilo, commenti o descrizioni lunghe.
Dalla versione 1.1 il file degli utenti non contiene piu' username_hash: il
collegamento per nome con gli utenti GeoKrety e' stato abbandonato.

Uso:
    python pulisci_okapi.py <cartella_okapi> --out dati/puliti/okapi

Opzioni:
    --config FILE           file con 'chiave_hmac' (default: config.json)
    --nodi PL DE ...        elabora solo questi nodi
    --archivio              legge dal .tar.bz2 anche se 'estratti' esiste
    --mappa-paesi FILE      nome paese -> codice ISO (default: country_map.json accanto allo script)
    --senza-duplicati-log   non cerca log duplicati (risparmia RAM)

Richiede Python 3.8+ e, nella stessa cartella, pseudonimizza.py.
"""

import argparse
import json
import re
import sys
import tarfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pseudonimizza import carica_chiave, impronta_chiave, normalizza_username, pseudo_id

VERSIONE = "1.1"
DATA_MINIMA = "2000-01-01"          # il geocaching nasce nel 2000: date precedenti sono segnalate
TOLLERANZA = timedelta(days=1)       # margine sulla data di generazione del dump
GC_CODE = re.compile(r"^GC[0-9A-Z]{1,8}$")
GK_CODE = re.compile(r"^GK[0-9A-F]+$")
GIORNO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VERO_FALSO = {"true": True, "false": False}


# --------------------------------------------------------------------------
# Lettura dei dump (stessa logica di profila_dump_okapi.py)
# --------------------------------------------------------------------------

def trova_nodi(cartella):
    def e_nodo(p):
        return (p / "estratti").is_dir() or any(p.glob("*.tar.bz2"))

    if e_nodo(cartella):
        return {cartella.name: cartella}
    return {p.name: p for p in sorted(cartella.iterdir()) if p.is_dir() and e_nodo(p)}


def sorgente_nodo(cartella_nodo, forza_archivio):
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


def leggi_parti(tipo_sorgente, percorso):
    """Genera (nome_file, lista_di_voci) per ogni part*.json."""
    if tipo_sorgente == "estratti":
        for parte in sorted(percorso.rglob("part*.json")):
            with parte.open(encoding="utf-8") as f:
                yield parte.name, json.load(f)
    else:
        with tarfile.open(percorso, "r:bz2") as tar:
            for membro in tar:
                nome = Path(membro.name).name
                if membro.isfile() and nome.startswith("part") and nome.endswith(".json"):
                    yield nome, json.load(tar.extractfile(membro))


def leggi_data(testo):
    return datetime.fromisoformat(testo[:-1] + "+00:00" if testo.endswith("Z") else testo)


def data_del_dump(cartella_nodo):
    """Data di generazione del dump: index.json, poi replicate_info.json, poi adesso."""
    candidati = [
        (cartella_nodo / "estratti" / "index.json", ("meta", "generated_at")),
        (cartella_nodo / "replicate_info.json", ("latest_fulldump", "generated_at")),
    ]
    for file, chiavi in candidati:
        try:
            valore = json.loads(file.read_text(encoding="utf-8"))
            for k in chiavi:
                valore = valore[k]
            return leggi_data(valore), file.name
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return datetime.now(timezone.utc), "data di esecuzione"


# --------------------------------------------------------------------------
# Trasformazioni elementari
# --------------------------------------------------------------------------

def punto(testo):
    """'lat|lon' -> (GeoJSON Point oppure None, segnalazione oppure None)."""
    if testo is None:
        return None, None
    if not isinstance(testo, str) or "|" not in testo:
        return None, "location_malformed"
    try:
        lat, lon = (float(x) for x in testo.split("|", 1))
    except ValueError:
        return None, "location_malformed"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, "location_out_of_range"
    if lat == 0 and lon == 0:
        return None, "location_zero"
    return {"type": "Point", "coordinates": [lon, lat]}, None


def esamina_data(testo, limite):
    """Restituisce (valore da scrivere, segnalazione, datetime se la data e' plausibile)."""
    if testo is None:
        return None, None, None
    if not isinstance(testo, str):
        return None, "invalid", None
    try:
        d = leggi_data(testo)
    except ValueError:
        return None, "invalid", None   # non rappresentabile: il campo non viene scritto
    if d.tzinfo is None:
        return testo, "without_offset", None
    if testo[:10] < DATA_MINIMA:
        return testo, "before_2000", None
    if d > limite:
        return testo, "after_dump", None
    return testo, None, d


def primo_testo(dizionario, preferita=None):
    """Da {lingua: testo} restituisce (lingua, testo) del primo testo non vuoto."""
    if not isinstance(dizionario, dict):
        return None, None
    if preferita and isinstance(dizionario.get(preferita), str) and dizionario[preferita].strip():
        return preferita, dizionario[preferita].strip()
    for lingua, testo in dizionario.items():
        if isinstance(testo, str) and testo.strip():
            return lingua, testo.strip()
    return None, None


def numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def testo_pieno(v):
    return isinstance(v, str) and bool(v.strip())


# --------------------------------------------------------------------------
# Pulizia di un nodo
# --------------------------------------------------------------------------

class Nodo:
    def __init__(self, nome, chiave, mappa_paesi, limite, cerca_dup_log):
        self.nome = nome
        self.chiave = chiave
        self.mappa_paesi = mappa_paesi
        self.limite = limite
        self.cerca_dup_log = cerca_dup_log
        self.utenti = {}                 # uuid -> record (lo username resta solo in memoria)
        self.codici = set()
        self.codici_nei_log = set()
        self.log_visti = set()
        self.conteggi = Counter()
        self.flag_cache = Counter()
        self.flag_log = Counter()
        self.paesi_non_mappati = Counter()
        self.intervalli = {}             # campo -> [giorno minimo, giorno massimo] delle date plausibili

    # ------------------------------------------------------------ utenti
    def utente(self, u):
        if not isinstance(u, dict) or not u.get("uuid"):
            return None
        rec = self.utenti.get(u["uuid"])
        nome = u.get("username") if testo_pieno(u.get("username")) else None
        if rec is None:
            rec = self.utenti[u["uuid"]] = {
                "user_id": pseudo_id(self.chiave, f"oc:{self.nome}:user", u["uuid"]),
                "username": nome, "caches_owned": 0, "logs_total": 0, "founds": 0,
                "first": None, "last": None,
            }
        elif nome and rec["username"] is None:
            rec["username"] = nome
        elif nome and nome != rec["username"]:
            self.conteggi["utenti_con_username_diversi_nel_dump"] += 1
        return rec

    def data(self, valore, campo, flags, uscita, chiave_uscita=None):
        scritto, flag, d = esamina_data(valore, self.limite)
        if scritto is not None:
            uscita[chiave_uscita or campo] = scritto
        if flag:
            flags.append(f"{campo}_{flag}")
        elif d is not None:
            giorno = scritto[:10]
            lim = self.intervalli.setdefault(campo, [giorno, giorno])
            lim[0], lim[1] = min(lim[0], giorno), max(lim[1], giorno)
        return d

    # ------------------------------------------------------------- cache
    def cache(self, d, chiave_voce):
        flags = []
        code = str(d.get("code") or chiave_voce.get("code") or "").strip().upper()
        if not code:
            self.conteggi["cache_senza_codice_scartate"] += 1
            return None
        if code in self.codici:
            self.conteggi["cache_duplicate_scartate"] += 1
            return None
        self.codici.add(code)

        out = {"code": code, "node": self.nome}
        lingua, nome = primo_testo(d.get("names"))
        if nome:
            out["name"] = nome
        else:
            flags.append("name_missing")
        for k in ("type", "status"):
            if testo_pieno(d.get(k)):
                out[k] = d[k].strip()
        if testo_pieno(d.get("size2")):
            out["size"] = d["size2"].strip()
        for k in ("difficulty", "terrain"):
            if numero(d.get(k)):
                out[k] = float(d[k])
        for k in ("rating", "rating_votes", "recommendations", "founds", "notfounds",
                  "watchers", "willattends", "trip_time", "trip_distance"):
            if numero(d.get(k)):
                out[k] = d[k]
        for k in ("req_passwd", "needs_maintenance"):
            if isinstance(d.get(k), bool):
                out[k] = d[k]

        loc, flag = punto(d.get("location"))
        if loc:
            out["location"] = loc
        else:
            flags.append(flag or "location_missing")

        if testo_pieno(d.get("country")):
            grezzo = d["country"].strip()
            out["country_raw"] = grezzo
            iso = self.mappa_paesi.get(grezzo)
            if iso:
                out["country"] = iso
            else:
                self.paesi_non_mappati[grezzo] += 1
                flags.append("country_unmapped")
        else:
            flags.append("country_missing")
        if testo_pieno(d.get("state")):
            out["state"] = d["state"].strip()

        for k in ("date_hidden", "date_created", "last_modified", "last_found"):
            self.data(d.get(k), k, flags, out)

        proprietario = self.utente(d.get("owner"))
        if proprietario:
            out["owner_id"] = proprietario["user_id"]
            proprietario["caches_owned"] += 1
        else:
            flags.append("owner_missing")

        if testo_pieno(d.get("gc_code")):
            gc = d["gc_code"].strip().upper()
            if GC_CODE.match(gc):
                out["gc_code"] = gc
            else:
                flags.append("gc_code_invalid")

        if isinstance(d.get("attr_acodes"), list) and d["attr_acodes"]:
            out["attributes"] = [a for a in d["attr_acodes"] if testo_pieno(a)]

        descrizioni = d.get("descriptions")
        if isinstance(descrizioni, dict):
            piene = {l: t for l, t in descrizioni.items() if testo_pieno(l) and testo_pieno(t)}
            if piene:
                out["languages"] = sorted(piene)
                out["description_length"] = max(len(t) for t in piene.values())
        _, breve = primo_testo(d.get("short_descriptions"), lingua)
        if breve:
            out["short_description"] = breve
        if isinstance(d.get("images"), list) and d["images"]:
            out["images_count"] = len(d["images"])

        aree = [
            {k: a[k].strip() for k in ("type", "name") if testo_pieno(a.get(k))}
            for a in d.get("protection_areas") or [] if isinstance(a, dict)
        ]
        aree = [a for a in aree if a]
        if aree:
            out["protection_areas"] = aree

        aggiuntivi = []
        for w in d.get("alt_wpts") or []:
            if not isinstance(w, dict):
                continue
            el = {"type": w["type"].strip()} if testo_pieno(w.get("type")) else {}
            p, _ = punto(w.get("location"))
            if p:
                el["location"] = p
            if el:
                aggiuntivi.append(el)
        if aggiuntivi:
            out["alt_waypoints"] = aggiuntivi

        geokrety = []
        for t in d.get("trackables") or []:
            c = str((t.get("code") if isinstance(t, dict) else t) or "").strip().upper()
            if not c:
                continue
            el = {"gk_code": c}
            if GK_CODE.match(c):
                el["gk_id"] = int(c[2:], 16)
            elif "trackable_code_unexpected" not in flags:
                flags.append("trackable_code_unexpected")
            geokrety.append(el)
        if geokrety:
            out["geokrety"] = geokrety
            self.conteggi["geokrety_nelle_cache"] += len(geokrety)

        if testo_pieno(d.get("url")):
            out["url"] = d["url"].strip()
        if flags:
            out["quality_flags"] = flags
            self.flag_cache.update(flags)
        return out

    # --------------------------------------------------------------- log
    def log(self, d, chiave_voce):
        flags = []
        uuid = d.get("uuid") or chiave_voce.get("uuid")
        if not uuid:
            self.conteggi["log_senza_identificativo_scartati"] += 1
            return None
        if self.cerca_dup_log:
            h = hash(uuid)
            if h in self.log_visti:
                self.conteggi["log_duplicati_scartati"] += 1
                return None
            self.log_visti.add(h)

        out = {"log_id": pseudo_id(self.chiave, f"oc:{self.nome}:log", uuid), "node": self.nome}
        codice = str(d.get("cache_code") or "").strip().upper()
        if codice:
            out["cache_code"] = codice
            self.codici_nei_log.add(codice)
        else:
            flags.append("cache_code_missing")
        autore = self.utente(d.get("user"))
        if autore:
            out["user_id"] = autore["user_id"]
        else:
            flags.append("user_missing")
        if testo_pieno(d.get("type")):
            out["type"] = d["type"].strip()

        quando = self.data(d.get("date"), "date", flags, out)
        if isinstance(d.get("date_created"), str) and GIORNO.match(d["date_created"]):
            out["date_created"] = d["date_created"]
        if isinstance(d.get("was_recommended"), bool):
            out["recommended"] = d["was_recommended"]
        commento = d.get("comment")
        out["comment_length"] = len(commento.strip()) if isinstance(commento, str) else 0
        if isinstance(d.get("images"), list) and d["images"]:
            out["images_count"] = len(d["images"])
        if d.get("needs_maintenance2") in VERO_FALSO:
            out["needs_maintenance"] = VERO_FALSO[d["needs_maintenance2"]]
        if d.get("oc_team_entry") is True:
            out["oc_team_entry"] = True
        loc, flag = punto(d.get("location"))
        if loc:
            out["location"] = loc
        elif flag:
            flags.append(flag)

        if autore:
            autore["logs_total"] += 1
            if out.get("type") == "Found it":
                autore["founds"] += 1
            if quando is not None:
                if autore["first"] is None or quando < autore["first"][0]:
                    autore["first"] = (quando, out["date"])
                if autore["last"] is None or quando > autore["last"][0]:
                    autore["last"] = (quando, out["date"])
        if flags:
            out["quality_flags"] = flags
            self.flag_log.update(flags)
        return out

    # ------------------------------------------------------------ utenti
    def righe_utenti(self):
        for rec in self.utenti.values():
            riga = {"user_id": rec["user_id"], "node": self.nome}
            riga.update(caches_owned=rec["caches_owned"], logs_total=rec["logs_total"], founds=rec["founds"])
            if rec["first"]:
                riga["first_log"] = rec["first"][1]
                riga["last_log"] = rec["last"][1]
            yield riga


def scrivi(file, oggetto):
    file.write(json.dumps(oggetto, ensure_ascii=False, separators=(",", ":")) + "\n")


def elabora_nodo(nome, cartella_nodo, cartella_out, chiave, mappa_paesi, args):
    tipo_sorgente, percorso = sorgente_nodo(cartella_nodo, args.archivio)
    if tipo_sorgente is None:
        print(f"[{nome}] nessuna sorgente leggibile, salto.")
        return None
    t0 = time.time()
    generato, origine_data = data_del_dump(cartella_nodo)
    nodo = Nodo(nome, chiave, mappa_paesi, generato + TOLLERANZA, not args.senza_duplicati_log)
    destinazione = cartella_out / nome
    destinazione.mkdir(parents=True, exist_ok=True)
    nomi = {k: destinazione / f"{k}.jsonl" for k in ("geocaches", "logs", "users")}
    temporanei = {k: p.with_suffix(".jsonl.tmp") for k, p in nomi.items()}
    print(f"[{nome}] lettura da {tipo_sorgente}: {percorso.name} ...", flush=True)

    c = nodo.conteggi
    with temporanei["geocaches"].open("w", encoding="utf-8", newline="\n") as f_cache, \
            temporanei["logs"].open("w", encoding="utf-8", newline="\n") as f_log:
        for nome_file, voci in leggi_parti(tipo_sorgente, percorso):
            c["parti_lette"] += 1
            if isinstance(voci, dict) and isinstance(voci.get("changelog"), list):
                voci = voci["changelog"]
            if not isinstance(voci, list):
                c["parti_non_lista"] += 1
                continue
            for voce in voci:
                if not isinstance(voce, dict) or not isinstance(voce.get("data"), dict):
                    c["voci_illeggibili"] += 1
                    continue
                if voce.get("change_type") != "replace":
                    c["voci_non_replace"] += 1
                    continue
                tipo = voce.get("object_type")
                chiave_voce = voce.get("object_key") if isinstance(voce.get("object_key"), dict) else {}
                if tipo == "geocache":
                    c["cache_lette"] += 1
                    riga = nodo.cache(voce["data"], chiave_voce)
                    if riga:
                        scrivi(f_cache, riga)
                        c["cache_scritte"] += 1
                elif tipo in ("log", "log_entry"):
                    c["log_letti"] += 1
                    riga = nodo.log(voce["data"], chiave_voce)
                    if riga:
                        scrivi(f_log, riga)
                        c["log_scritti"] += 1
                else:
                    c[f"tipo_ignorato_{tipo}"] += 1

    with temporanei["users"].open("w", encoding="utf-8", newline="\n") as f_utenti:
        for riga in nodo.righe_utenti():
            scrivi(f_utenti, riga)
            c["utenti_scritti"] += 1
    # Nomi uguali dopo la normalizzazione: contati in memoria, mai scritti
    nomi_utente = Counter()
    for rec in nodo.utenti.values():
        if rec["username"]:
            nomi_utente[normalizza_username(rec["username"])] += 1
        else:
            c["utenti_senza_username"] += 1
    for k in nomi:
        temporanei[k].replace(nomi[k])

    rapporto = {
        "sorgente": f"{tipo_sorgente}: {percorso.name}",
        "limite_superiore_date": f"{nodo.limite.isoformat()} (da {origine_data} + 1 giorno)",
        "secondi": round(time.time() - t0, 1),
        "conteggi": dict(sorted(c.items())),
        "segnalazioni_cache": dict(nodo.flag_cache.most_common()),
        "segnalazioni_log": dict(nodo.flag_log.most_common()),
        "date_plausibili_min_max": nodo.intervalli,
        "paesi_non_mappati": dict(nodo.paesi_non_mappati.most_common()),
        "codici_cache_nei_log_assenti_tra_le_cache": len(nodo.codici_nei_log - nodo.codici),
        "utenti": {
            "nomi_distinti_dopo_la_normalizzazione": len(nomi_utente),
            "nomi_condivisi_da_piu_utenti": sum(1 for n in nomi_utente.values() if n > 1),
        },
        "file": {k: {"righe": c[v], "MB": round(nomi[k].stat().st_size / 1e6, 1)}
                 for k, v in (("geocaches", "cache_scritte"), ("logs", "log_scritti"), ("users", "utenti_scritti"))},
    }
    print(f"[{nome}] cache {c['cache_scritte']:,} | log {c['log_scritti']:,} | utenti {c['utenti_scritti']:,} "
          f"| {rapporto['secondi']} s")
    return rapporto


def main():
    ap = argparse.ArgumentParser(description="Pulizia e pseudonimizzazione dei dump OKAPI (Gruppo A)")
    ap.add_argument("cartella", type=Path)
    ap.add_argument("--out", type=Path, default=Path("dati/puliti/okapi"))
    ap.add_argument("--config", type=Path, default=Path("config.json"))
    ap.add_argument("--nodi", nargs="*")
    ap.add_argument("--archivio", action="store_true")
    ap.add_argument("--mappa-paesi", type=Path, default=Path(__file__).with_name("country_map.json"))
    ap.add_argument("--senza-duplicati-log", action="store_true")
    args = ap.parse_args()

    if not args.cartella.is_dir():
        sys.exit(f"ERRORE: cartella non trovata -> {args.cartella}")
    chiave = carica_chiave(args.config)
    mappa_paesi = {}
    if args.mappa_paesi.is_file():
        mappa_paesi = {k: v for k, v in json.loads(args.mappa_paesi.read_text(encoding="utf-8")).items()
                       if not k.startswith("_")}
    else:
        print(f"ATTENZIONE: mappa dei paesi non trovata ({args.mappa_paesi}); 'country' non verra' scritto.")

    nodi = trova_nodi(args.cartella)
    if args.nodi:
        nodi = {k: v for k, v in nodi.items() if k in args.nodi}
    if not nodi:
        sys.exit("ERRORE: nessun nodo trovato (servono 'estratti/' o un .tar.bz2).")

    args.out.mkdir(parents=True, exist_ok=True)
    file_rapporto = args.out / "quality_report.json"
    rapporto = {"nodi": {}}
    if file_rapporto.is_file():          # una riesecuzione parziale non cancella gli altri nodi
        try:
            rapporto["nodi"] = json.loads(file_rapporto.read_text(encoding="utf-8")).get("nodi", {})
        except ValueError:
            pass
    rapporto.update(
        script=f"pulisci_okapi.py v{VERSIONE}",
        generato_il=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        impronta_chiave=impronta_chiave(chiave),
        voci_mappa_paesi=len(mappa_paesi),
    )
    for nome, cartella_nodo in nodi.items():
        r = elabora_nodo(nome, cartella_nodo, args.out, chiave, mappa_paesi, args)
        if r:
            rapporto["nodi"][nome] = r

    file_rapporto.write_text(json.dumps(rapporto, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRapporto di qualita': {file_rapporto}")


if __name__ == "__main__":
    main()
