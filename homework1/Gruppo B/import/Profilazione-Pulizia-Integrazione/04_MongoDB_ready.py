#!/usr/bin/env python3
"""
Dati GeoKrety nel formato comune del contratto dati A-B - Gruppo B.

Parte dalle copie pseudonimizzate del Gruppo B (file 05, 06 e 07), che non
vengono modificate, e scrive quattro file JSON Lines:

    <out>/geokrety.jsonl     un GeoKret per riga                 (chiave gk_id)
    <out>/gk_moves.jsonl     un evento per riga                  (chiave gk_id + seq)
    <out>/gk_users.jsonl     un utente GeoKrety per riga         (chiave user_id)
    <out>/osm_links.jsonl    un'associazione luogo OSM per riga
    <out>/quality_report_geokrety.json   cosa e' stato letto, scritto e segnalato

Convenzioni (le stesse del Gruppo A): campi in inglese, campi senza valore
omessi, posizioni GeoJSON [longitudine, latitudine], date ISO 8601 in UTC
(+00:00), codici in maiuscolo, anomalie segnalate in quality_flags.

Un "evento" di gk_moves.jsonl e' un punto del percorso storico (file 06) oppure
un'azione recente (file 05: al massimo le ultime dieci per GeoKret), oppure
tutte e due le cose quando azione e punto cadono nello stesso secondo.

Collegamento con le cache del Gruppo A (campi cache_code, cache_link,
cache_distance_m):
    cache_link = "code"       il codice waypoint dichiarato e' una cache di A
    cache_link = "proximity"  la cache di A piu' vicina, entro 100 metri (dedotto)

Uso:
    python pulisci_geokrety.py <cartella_con_i_file_05_06_07> --a-puliti dati/puliti/okapi --out dati/puliti/geokrety

Opzioni:
    --a-puliti CARTELLA   dataset pulito del Gruppo A (default: dati/puliti/okapi)
    --senza-cache         non collega alle cache di A (se il dataset di A non c'e')
    --tag-osm FILE        elenco dei tag OSM da conservare (default: osm_tags.json accanto allo script)

Richiede Python 3.8+, solo libreria standard. Non serve la chiave: i file di
partenza contengono gia' i codici al posto degli identificativi degli utenti.
"""

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

VERSIONE = "1.0"
FILE_GEOKRETY = "05_geokrety_pseudonimizzati.jsonl"
FILE_STORICO = "06_storico_geokrety_privacy.jsonl"
FILE_OSM = "07_osm_privacy.jsonl"

SOGLIA_M = 100            # distanza massima per collegare una posizione a una cache di A
LONTANO_M = 500           # oltre questa distanza un collegamento per codice viene segnalato
CELLA = 0.002             # gradi: lato della griglia usata per cercare le cache vicine

# Codici dei tipi di movimento (guida dell'API GeoKrety; confermati dai valori dei file)
TIPI_MOVIMENTO = {0: "drop", 1: "grab", 2: "comment", 3: "met", 4: "archive", 5: "dip"}
# Codici dei tipi di GeoKret (valori presenti nei file; per il codice 1 la fonte usa due diciture)
TIPI_GEOKRET = {
    0: "Traditional", 1: "A book/CD/DVD", 2: "A human", 3: "A coin", 4: "KretyPost",
    5: "A Pebble", 6: "A car", 7: "A Playing Card", 8: "A dog", 9: "Jigsaw part", 10: "Easter Egg",
}
CATEGORIE_OSM = {"bosco": "forest", "sentiero": "trail", "parco": "park", "attrazione": "attraction"}
PAESI_OSM = {"Poland": "PL", "Germany": "DE", "France": "FR"}
VERO_FALSO = {"true": True, "false": False, "1": True, "0": False}


# --------------------------------------------------------------------------
# Trasformazioni elementari
# --------------------------------------------------------------------------

def intero(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return None


def decimale(v):
    try:
        x = float(str(v).strip())
    except (ValueError, TypeError):
        return None
    return x if math.isfinite(x) else None


def vero_falso(v):
    return VERO_FALSO.get(str(v).strip().lower()) if v is not None else None


def codice(v):
    """Codice waypoint: senza spazi e in maiuscolo; None se vuoto."""
    if not isinstance(v, str) or not v.strip():
        return None
    return v.strip().upper()


def data_utc(testo):
    """'2010-12-06 12:28:22', '...Z' o '...+00:00' -> 'AAAA-MM-GGThh:mm:ss+00:00'; None se illeggibile.

    Le date senza scostamento orario sono trattate come UTC: nei file di origine
    ogni data con un campo gemello ISO 8601 coincide con esso in UTC.
    """
    if not isinstance(testo, str) or not testo.strip():
        return None
    s = testo.strip().replace(" ", "T", 1)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    d = d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def punto(loc):
    """Punto GeoJSON -> (punto valido oppure None, segnalazione oppure None)."""
    if loc is None:
        return None, None
    try:
        lon, lat = float(loc["coordinates"][0]), float(loc["coordinates"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return None, "location_malformed"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, "location_out_of_range"
    if lat == 0 and lon == 0:
        return None, "location_zero"
    return {"type": "Point", "coordinates": [lon, lat]}, None


def prendi(obj, *chiavi):
    for k in chiavi:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


def leggi_jsonl(percorso):
    with percorso.open(encoding="utf-8") as f:
        for riga in f:
            if riga.strip():
                yield json.loads(riga)


def scrivi(file, oggetto):
    file.write(json.dumps(oggetto, ensure_ascii=False, separators=(",", ":")) + "\n")


def metri(lat1, lon1, lat2, lon2):
    """Distanza in metri con approssimazione piana locale (adatta a distanze brevi)."""
    k = math.cos(math.radians((lat1 + lat2) / 2)) * 111320
    return math.hypot((lon2 - lon1) * k, (lat2 - lat1) * 110540)


# --------------------------------------------------------------------------
# Cache del Gruppo A
# --------------------------------------------------------------------------

class CacheA:
    """Codici e posizioni delle cache del Gruppo A, con una griglia per la ricerca per vicinanza."""

    def __init__(self, cartella=None):
        self.posizioni = {}          # codice -> (lat, lon) oppure None se la cache non ha posizione
        self.griglia = {}
        self.file_letti = []
        if cartella is None:
            return
        for f in sorted(cartella.glob("*/geocaches.jsonl")):
            self.file_letti.append(f"{f.parent.name}/{f.name}")
            for c in leggi_jsonl(f):
                loc = c.get("location")
                if loc:
                    lon, lat = loc["coordinates"]
                    self.posizioni[c["code"]] = (lat, lon)
                    cella = (math.floor(lat / CELLA), math.floor(lon / CELLA))
                    self.griglia.setdefault(cella, []).append((lat, lon, c["code"]))
                else:
                    self.posizioni[c["code"]] = None

    def vicina(self, lat, lon):
        """(distanza in metri, codice) della cache piu' vicina nelle celle adiacenti, oppure None."""
        cy, cx = math.floor(lat / CELLA), math.floor(lon / CELLA)
        largo = 1 if abs(lat) < 60 else 3
        migliore = None
        for dy in (-1, 0, 1):
            for dx in range(-largo, largo + 1):
                for clat, clon, cod in self.griglia.get((cy + dy, cx + dx), ()):
                    d = metri(lat, lon, clat, clon)
                    if migliore is None or d < migliore[0]:
                        migliore = (d, cod)
        return migliore

    def collega(self, loc, waypoint=None):
        """Campi cache_* per una posizione GeoJSON e/o un codice waypoint dichiarato."""
        if not self.posizioni:
            return {}
        lat = lon = None
        if loc:
            lon, lat = loc["coordinates"]
        if waypoint and waypoint in self.posizioni:
            out = {"cache_code": waypoint, "cache_link": "code"}
            pc = self.posizioni[waypoint]
            if pc and lat is not None:
                out["cache_distance_m"] = round(metri(lat, lon, pc[0], pc[1]), 1)
            return out
        if lat is not None:
            v = self.vicina(lat, lon)
            if v and v[0] <= SOGLIA_M:
                return {"cache_code": v[1], "cache_link": "proximity", "cache_distance_m": round(v[0], 1)}
        return {}


# --------------------------------------------------------------------------
# Stato dell'elaborazione
# --------------------------------------------------------------------------

class Stato:
    def __init__(self, cache):
        self.cache = cache
        self.c = Counter()                       # conteggi generali
        self.flag = {k: Counter() for k in ("geokrety", "gk_moves", "osm_links")}
        self.link = {k: Counter() for k in ("geokrety", "gk_moves", "osm_links")}
        self.cache_toccate = {k: set() for k in ("geokrety", "gk_moves", "osm_links")}
        self.utenti = {}                         # user_id -> conteggi
        self.verifiche = {
            "stato_e_tipo_dell_ultimo_movimento": Counter(),
            "waypoint_nei_due_campi": Counter(),
            "diciture_del_tipo_per_codice": Counter(),
            "eventi_per_origine_della_posizione": Counter(),
            "azioni_per_tipo": Counter(),
        }

    def utente(self, uid):
        u = self.utenti.get(uid)
        if u is None:
            u = self.utenti[uid] = {"geokrety_owned": 0, "geokrety_held": 0, "moves_total": 0,
                                    "first": None, "last": None}
        return u

    def collegamento(self, quale, riga, loc, waypoint):
        """Aggiunge a 'riga' i campi cache_*; restituisce la segnalazione eventuale."""
        if not self.cache.posizioni:          # collegamento disattivato
            return None
        campi = self.cache.collega(loc, waypoint)
        if not campi:
            self.link[quale]["nessun collegamento" if (loc or waypoint) else "senza posizione ne' codice"] += 1
            return None
        riga.update(campi)
        self.link[quale][campi["cache_link"]] += 1
        self.cache_toccate[quale].add(campi["cache_code"])
        if campi["cache_link"] == "code" and campi.get("cache_distance_m", 0) > LONTANO_M:
            return "waypoint_far_from_cache"
        return None


# --------------------------------------------------------------------------
# Passo 1: GeoKrety e azioni recenti (file 05)
# --------------------------------------------------------------------------

def leggi_geokrety(percorso, st):
    """Restituisce {gk_id: voce}; ogni voce ha la riga di geokrety.jsonl e le azioni recenti."""
    geokrety = {}
    c = st.c
    for r in leggi_jsonl(percorso):
        c["geokrety_letti"] += 1
        gk_id = intero(r.get("id"))
        if gk_id is None:
            c["geokrety_senza_id_scartati"] += 1
            continue
        if gk_id in geokrety:
            c["geokrety_duplicati_scartati"] += 1
            continue
        det = r.get("dettagli") if isinstance(r.get("dettagli"), dict) else {}
        flags = []
        out = {"gk_id": gk_id, "gk_code": f"GK{gk_id:04X}"}

        tipo_id = intero(prendi(det, "type", "@id"))
        if tipo_id is None:
            tipo_id = intero(r.get("type"))
        if tipo_id is not None:
            out["type_id"] = tipo_id
            st.verifiche["diciture_del_tipo_per_codice"][f"{tipo_id} = {prendi(det, 'type', '#text')}"] += 1
            if tipo_id in TIPI_GEOKRET:
                out["type"] = TIPI_GEOKRET[tipo_id]
            else:
                flags.append("type_unknown")

        stato_id = intero(prendi(det, "state", "#text"))
        if stato_id is None:
            stato_id = intero(r.get("state"))
        if stato_id is not None:
            out["state_id"] = stato_id
            if stato_id in TIPI_MOVIMENTO:
                out["state"] = TIPI_MOVIMENTO[stato_id]
            else:
                flags.append("state_unknown")

        for campo, valore in (("missing", det.get("missing")), ("collectible", det.get("collectible")),
                              ("parked", det.get("parked"))):
            b = vero_falso(valore)
            if b is not None:
                out[campo] = b
        d = decimale(prendi(det, "distancetraveled", "#text"))
        if d is not None:
            out["distance_km"] = d
        n = intero(det.get("places"))
        if n is not None:
            out["places_count"] = n

        for ruolo, campo in (("owner_id", "geokrety_owned"), ("holder_id", "geokrety_held")):
            uid = r.get(ruolo)
            if isinstance(uid, str) and uid:
                out[ruolo] = sys.intern(uid)
                st.utente(out[ruolo])[campo] += 1
        if "owner_id" not in out:
            flags.append("owner_missing")

        # Waypoint dichiarato: prima il campo di geokrety.xml, poi quello del file dettagliato
        wp_base = codice(r.get("waypoint"))
        lista = prendi(det, "waypoints", "waypoint")
        if isinstance(lista, str):
            lista = [lista]
        wp_dettagli = codice(lista[0]) if isinstance(lista, list) and lista else None
        if wp_base and wp_dettagli:
            st.verifiche["waypoint_nei_due_campi"]["uguali" if wp_base == wp_dettagli else "diversi"] += 1
        elif wp_base or wp_dettagli:
            st.verifiche["waypoint_nei_due_campi"]["solo geokrety.xml" if wp_base else "solo file dettagliato"] += 1
        else:
            st.verifiche["waypoint_nei_due_campi"]["assenti"] += 1
        waypoint = wp_base or wp_dettagli
        if waypoint:
            out["waypoint"] = waypoint
            out["waypoint_source"] = "geokrety.xml" if wp_base else "geokrety-details.xml"

        loc, flag = punto(r.get("location"))
        if loc:
            out["location"] = loc
            if isinstance(r.get("location_source"), str):
                out["location_source"] = r["location_source"]
        elif flag:
            flags.append(flag)

        for campo, origine in (("date_created", "datecreated"), ("date_updated", "dateupdated")):
            if det.get(origine) is not None:
                d = data_utc(det[origine])
                if d:
                    out[campo] = d
                else:
                    flags.append(f"{campo}_invalid")

        ultimo = intero(prendi(det, "state", "@last_log_id"))
        if ultimo is None:
            ultimo = intero(r.get("last_log_id"))
        ultima_pos = intero(prendi(det, "state", "@last_pos_id"))
        if ultima_pos is None:
            ultima_pos = intero(r.get("last_pos_id"))
        if ultimo is not None:
            out["last_move_id"] = ultimo
        if ultima_pos is not None:
            out["last_position_move_id"] = ultima_pos

        # Azioni recenti: tuple (move_id, data, type_id, type, distance_km, user_id)
        grezze = prendi(det, "moves", "move") or []
        if isinstance(grezze, dict):
            grezze = [grezze]
        azioni = []
        tipo_per_id = {}
        for m in grezze:
            if not isinstance(m, dict):
                continue
            c["azioni_lette"] += 1
            t_id = intero(prendi(m, "logtype", "@id"))
            tipo = TIPI_MOVIMENTO.get(t_id)
            uid = m.get("user_id")
            uid = sys.intern(uid) if isinstance(uid, str) and uid else None
            mid = intero(m.get("id"))
            azioni.append((mid, data_utc(prendi(m, "date", "@moved_Iso8601") or prendi(m, "date", "@moved")),
                           t_id, tipo, decimale(prendi(m, "distancetraveled", "#text")), uid))
            tipo_per_id[mid] = tipo or f"codice {t_id}"
        if stato_id is not None and ultimo is not None:
            st.verifiche["stato_e_tipo_dell_ultimo_movimento"][
                f"state_id {stato_id} | ultimo movimento {tipo_per_id.get(ultimo, 'non tra le ultime dieci azioni')}"] += 1

        segnalazione = st.collegamento("geokrety", out, loc, waypoint)
        if segnalazione:
            flags.append(segnalazione)
        geokrety[gk_id] = {"riga": out, "flags": flags, "azioni": azioni, "ultima_pos": ultima_pos,
                           "posizione": loc, "waypoint": waypoint, "punti": 0, "fatto": False}
    return geokrety


# --------------------------------------------------------------------------
# Passo 2: eventi di un GeoKret (percorso del file 06 + azioni del file 05)
# --------------------------------------------------------------------------

def completa(evento, azione):
    mid, _, t_id, tipo, dist, uid = azione
    if mid is not None:
        evento["move_id"] = mid
    if t_id is not None:
        evento["type_id"] = t_id
    if tipo:
        evento["type"] = tipo
    if uid:
        evento["user_id"] = uid
    if dist is not None:
        evento["distance_km"] = dist
    evento["_azione"] = True


def eventi_del_geokret(gk_id, voce, punti_grezzi, st, uscita):
    c = st.c
    eventi = []
    punti_per_secondo = defaultdict(list)
    for p in punti_grezzi:
        if not isinstance(p, dict):
            continue
        c["punti_del_percorso_letti"] += 1
        ev = {"_ordine": 0, "_flags": []}
        d = data_utc(p.get("date"))
        if d:
            ev["date"] = d
            punti_per_secondo[d].append(ev)
        else:
            ev["_flags"].append("date_invalid")
        loc, flag = punto(p.get("location"))
        if loc:
            ev["location"] = loc
            ev["location_origin"] = "path"
        elif flag:
            ev["_flags"].append(flag)
        quota = decimale(p.get("elevation"))
        if quota is not None:
            ev["elevation_m"] = quota
        eventi.append(ev)
    voce["punti"] = len(eventi)

    # Abbinamento: una sola azione e un solo punto nello stesso secondo
    azioni_per_secondo = defaultdict(list)
    for a in voce["azioni"]:
        if a[1]:
            azioni_per_secondo[a[1]].append(a)
    abbinate = set()
    for secondo, lista in azioni_per_secondo.items():
        punti = punti_per_secondo.get(secondo, ())
        if len(lista) == 1 and len(punti) == 1:
            completa(punti[0], lista[0])
            abbinate.add(id(lista[0]))
            c["azioni_abbinate_a_un_punto"] += 1
        elif punti:
            c["secondi_con_abbinamento_ambiguo"] += 1

    # Azioni senza punto: diventano eventi a se'
    for a in voce["azioni"]:
        if id(a) in abbinate:
            continue
        ev = {"_ordine": 1, "_flags": []}
        if a[1]:
            ev["date"] = a[1]
        else:
            ev["_flags"].append("date_invalid")
        completa(ev, a)
        # L'azione indicata come ultima posizione si trova nella posizione attuale del GeoKret
        if a[0] is not None and a[0] == voce["ultima_pos"] and voce["posizione"]:
            ev["location"] = voce["posizione"]
            ev["location_origin"] = "current_position"
        eventi.append(ev)
        c["azioni_senza_punto"] += 1

    eventi.sort(key=lambda e: (e.get("date") or "9999", e["_ordine"]))

    ultima_posizione = None
    for seq, ev in enumerate(eventi, start=1):
        flags = ev.pop("_flags")
        azione = ev.pop("_azione", False)
        ev.pop("_ordine")
        if "location" in ev:
            ultima_posizione = ev["location"]
        elif ev.get("type") == "grab":
            # Un prelievo avviene dove il GeoKret si trovava: eredita l'ultima posizione nota
            if ultima_posizione is not None:
                ev["location"] = ultima_posizione
                ev["location_origin"] = "previous_event"
                c["prelievi_con_posizione_ereditata"] += 1
            else:
                c["prelievi_senza_posizione_precedente"] += 1

        waypoint = None
        if azione and ev.get("move_id") is not None and ev["move_id"] == voce["ultima_pos"] and voce["waypoint"]:
            waypoint = ev["waypoint"] = voce["waypoint"]
        segnalazione = st.collegamento("gk_moves", ev, ev.get("location"), waypoint)
        if segnalazione:
            flags.append(segnalazione)

        if azione:
            st.verifiche["azioni_per_tipo"][ev.get("type", "senza tipo")] += 1
            if "user_id" in ev:
                u = st.utente(ev["user_id"])
                u["moves_total"] += 1
                if "date" in ev:
                    if u["first"] is None or ev["date"] < u["first"]:
                        u["first"] = ev["date"]
                    if u["last"] is None or ev["date"] > u["last"]:
                        u["last"] = ev["date"]
            else:
                flags.append("user_missing")
        st.verifiche["eventi_per_origine_della_posizione"][ev.get("location_origin", "senza posizione")] += 1

        riga = {"gk_id": gk_id, "seq": seq}
        for campo in ("date", "move_id", "type_id", "type", "user_id", "distance_km", "location",
                      "location_origin", "elevation_m", "waypoint", "cache_code", "cache_link", "cache_distance_m"):
            if campo in ev:
                riga[campo] = ev[campo]
        if flags:
            riga["quality_flags"] = flags
            st.flag["gk_moves"].update(flags)
        scrivi(uscita, riga)
        c["eventi_scritti"] += 1
    voce["eventi"] = len(eventi)
    voce["fatto"] = True


# --------------------------------------------------------------------------
# Passo 4: associazioni OpenStreetMap (file 07)
# --------------------------------------------------------------------------

def elabora_osm(percorso, tag_ammessi, st, uscita):
    c = st.c
    tenuti, scartati = Counter(), Counter()
    for r in leggi_jsonl(percorso):
        c["associazioni_osm_lette"] += 1
        flags = []
        out = {}
        waypoint = codice(r.get("waypoint"))
        if waypoint:
            out["waypoint"] = waypoint
        else:
            flags.append("waypoint_missing")
        paese = r.get("paese")
        if isinstance(paese, str) and paese.strip():
            if paese.strip() in PAESI_OSM:
                out["country"] = PAESI_OSM[paese.strip()]
            else:
                out["country_raw"] = paese.strip()
                flags.append("country_unmapped")
        categoria = r.get("categoria")
        if categoria in CATEGORIE_OSM:
            out["category"] = CATEGORIE_OSM[categoria]
        elif isinstance(categoria, str) and categoria.strip():
            out["category"] = categoria.strip()
            flags.append("category_unknown")
        for campo, origine in (("osm_ref", "osm_ref"), ("osm_type", "osm_tipo")):
            if isinstance(r.get(origine), str) and r[origine].strip():
                out[campo] = r[origine].strip()
        n = intero(r.get("osm_id"))
        if n is not None:
            out["osm_id"] = n
        d = decimale(r.get("distanza_m"))
        if d is not None:
            out["distance_m"] = d
        loc, flag = punto(r.get("waypoint_location"))
        if loc:
            out["location"] = loc
        elif flag:
            flags.append(flag)
        segnalazione = st.collegamento("osm_links", out, loc, waypoint)
        if segnalazione:
            flags.append(segnalazione)
        for campo, origine, converti in (("waypoint_geokrety_count", "geokrety_n", intero),
                                         ("waypoint_coordinates_count", "coordinate_diverse", intero),
                                         ("waypoint_max_deviation_m", "max_scostamento_m", decimale)):
            v = converti(r.get(origine))
            if v is not None:
                out[campo] = v
        tags = {}
        for k, v in (r.get("tags") or {}).items():
            if k in tag_ammessi and isinstance(v, str) and v.strip():
                tags[k] = v.strip()
                tenuti[k] += 1
            else:
                scartati[k] += 1
        if tags:
            out["tags"] = tags
        else:
            flags.append("tags_missing")
        if flags:
            out["quality_flags"] = flags
            st.flag["osm_links"].update(flags)
        scrivi(uscita, out)
        c["associazioni_osm_scritte"] += 1
    return {
        "tag_conservati": dict(tenuti.most_common()),
        "tag_scartati_occorrenze": sum(scartati.values()),
        "tag_scartati_chiavi_distinte": len(scartati),
        "tag_scartati_piu_frequenti": dict(scartati.most_common(30)),
    }


# --------------------------------------------------------------------------
# Programma principale
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Dati GeoKrety nel formato comune (Gruppo B)")
    ap.add_argument("cartella", type=Path, help="cartella con i file 05, 06 e 07")
    ap.add_argument("--out", type=Path, default=Path("dati/puliti/geokrety"))
    ap.add_argument("--a-puliti", type=Path, default=Path("dati/puliti/okapi"))
    ap.add_argument("--senza-cache", action="store_true")
    ap.add_argument("--tag-osm", type=Path, default=Path(__file__).with_name("osm_tags.json"))
    args = ap.parse_args()

    sorgenti = {n: args.cartella / n for n in (FILE_GEOKRETY, FILE_STORICO, FILE_OSM)}
    for p in sorgenti.values():
        if not p.is_file():
            sys.exit(f"ERRORE: file non trovato -> {p}")
    if not args.tag_osm.is_file():
        sys.exit(f"ERRORE: elenco dei tag OSM non trovato -> {args.tag_osm}")
    tag_ammessi = set(json.loads(args.tag_osm.read_text(encoding="utf-8"))["tag"])

    t0 = time.time()
    if args.senza_cache:
        cache = CacheA()
        print("Collegamento alle cache del Gruppo A: disattivato (--senza-cache).")
    else:
        if not any(args.a_puliti.glob("*/geocaches.jsonl")):
            sys.exit(f"ERRORE: nessun file <NODO>/geocaches.jsonl in {args.a_puliti} "
                     "(indicare la cartella con --a-puliti oppure usare --senza-cache)")
        print(f"Lettura delle cache del Gruppo A da {args.a_puliti} ...", flush=True)
        cache = CacheA(args.a_puliti)
        print(f" -> {len(cache.posizioni):,} cache")
    st = Stato(cache)
    c = st.c

    args.out.mkdir(parents=True, exist_ok=True)
    nomi = {k: args.out / f"{k}.jsonl" for k in ("geokrety", "gk_moves", "gk_users", "osm_links")}
    temporanei = {k: p.with_suffix(".jsonl.tmp") for k, p in nomi.items()}

    print(f"Passo 1/4 - {FILE_GEOKRETY}: GeoKrety e azioni recenti ...", flush=True)
    geokrety = leggi_geokrety(sorgenti[FILE_GEOKRETY], st)
    print(f" -> {len(geokrety):,} GeoKrety, {c['azioni_lette']:,} azioni")

    print(f"Passo 2/4 - {FILE_STORICO}: percorsi ed eventi -> gk_moves.jsonl ...", flush=True)
    with temporanei["gk_moves"].open("w", encoding="utf-8", newline="\n") as f_eventi:
        for r in leggi_jsonl(sorgenti[FILE_STORICO]):
            c["percorsi_letti"] += 1
            gk_id = intero(r.get("id"))
            voce = geokrety.get(gk_id)
            if voce is None:
                c["percorsi_di_geokrety_assenti_dal_file_05"] += 1
                continue
            if voce["fatto"]:
                c["percorsi_duplicati_scartati"] += 1
                continue
            eventi_del_geokret(gk_id, voce, r.get("percorso_storico") or [], st, f_eventi)
        for gk_id, voce in geokrety.items():          # GeoKrety senza percorso: solo le azioni
            if not voce["fatto"]:
                eventi_del_geokret(gk_id, voce, [], st, f_eventi)
    print(f" -> {c['eventi_scritti']:,} eventi; azioni abbinate a un punto: {c['azioni_abbinate_a_un_punto']:,}; "
          f"prelievi con posizione ereditata: {c['prelievi_con_posizione_ereditata']:,}")

    print("Passo 3/4 - geokrety.jsonl e gk_users.jsonl ...", flush=True)
    with temporanei["geokrety"].open("w", encoding="utf-8", newline="\n") as f:
        for voce in geokrety.values():
            riga = voce["riga"]
            riga["moves_count"] = len(voce["azioni"])
            riga["has_path"] = voce["punti"] > 0
            if voce["punti"]:
                riga["path_points_count"] = voce["punti"]
            if voce["flags"]:
                riga["quality_flags"] = voce["flags"]
                st.flag["geokrety"].update(voce["flags"])
            scrivi(f, riga)
            c["geokrety_scritti"] += 1
    with temporanei["gk_users"].open("w", encoding="utf-8", newline="\n") as f:
        for uid, u in st.utenti.items():
            riga = {"user_id": uid, "geokrety_owned": u["geokrety_owned"], "geokrety_held": u["geokrety_held"],
                    "moves_total": u["moves_total"]}
            if u["first"]:
                riga["first_move"], riga["last_move"] = u["first"], u["last"]
            scrivi(f, riga)
            c["utenti_scritti"] += 1

    print(f"Passo 4/4 - {FILE_OSM}: associazioni OpenStreetMap -> osm_links.jsonl ...", flush=True)
    with temporanei["osm_links"].open("w", encoding="utf-8", newline="\n") as f:
        riepilogo_tag = elabora_osm(sorgenti[FILE_OSM], tag_ammessi, st, f)

    for k in nomi:
        temporanei[k].replace(nomi[k])

    righe = {"geokrety": c["geokrety_scritti"], "gk_moves": c["eventi_scritti"],
             "gk_users": c["utenti_scritti"], "osm_links": c["associazioni_osm_scritte"]}
    rapporto = {
        "script": f"pulisci_geokrety.py v{VERSIONE}",
        "generato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "secondi": round(time.time() - t0, 1),
        "sorgenti": {n: {"MB": round(p.stat().st_size / 1e6, 1)} for n, p in sorgenti.items()},
        "cache_del_gruppo_a": {
            "collegamento": "disattivato" if args.senza_cache else "attivo",
            "file_letti": cache.file_letti,
            "cache": len(cache.posizioni),
            "soglia_di_vicinanza_m": SOGLIA_M,
            "soglia_di_segnalazione_per_codice_m": LONTANO_M,
        },
        "conteggi": dict(sorted(c.items())),
        "collegamenti_alle_cache": {
            k: {"per_tipo": dict(v.most_common()), "cache_distinte": len(st.cache_toccate[k])}
            for k, v in st.link.items()
        },
        "segnalazioni": {k: dict(v.most_common()) for k, v in st.flag.items()},
        "verifiche": {k: dict(v.most_common(60)) for k, v in st.verifiche.items()},
        "tag_osm": dict(elenco=str(args.tag_osm.name), tag_ammessi=len(tag_ammessi), **riepilogo_tag),
        "file": {k: {"righe": righe[k], "MB": round(nomi[k].stat().st_size / 1e6, 1)} for k in nomi},
    }
    file_rapporto = args.out / "quality_report_geokrety.json"
    file_rapporto.write_text(json.dumps(rapporto, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\nFatto in {rapporto['secondi']} s.")
    for k in nomi:
        print(f"  {nomi[k].name}: {righe[k]:,} righe, {rapporto['file'][k]['MB']} MB")
    print(f"Rapporto di qualita': {file_rapporto}")


if __name__ == "__main__":
    main()
