#!/usr/bin/env python3
"""
Pseudonimizzazione condivisa tra Gruppo A (OpenCaching) e Gruppo B (GeoKrety).

Entrambi i gruppi importano QUESTO file, senza modificarlo: e' l'unico modo
per ottenere lo stesso codice a partire dallo stesso utente.

Regole
    codice = primi 32 caratteri esadecimali di HMAC-SHA256(chiave, messaggio)

    pseudo_id(chiave, spazio, valore)     messaggio = "<spazio>|<valore>"
        spazi concordati:
            oc:<NODO>:user   identificativo utente OKAPI (uuid)   es. oc:PL:user
            oc:<NODO>:log    identificativo del log OKAPI (uuid)
            gk:user          identificativo numerico utente GeoKrety

    username_hash(chiave, username)       messaggio = "username|<username normalizzato>"
        normalizzazione: Unicode NFKC, spazi iniziali/finali rimossi, casefold
        (serve SOLO a confrontare gli utenti delle due piattaforme)

Chiave
    Una stringa casuale di almeno 32 caratteri nel campo "chiave_hmac" di
    config.json. Non va caricata sul Drive ne' consegnata: si scambia in
    privato tra i due gruppi. Per generarla:
        python -c "import secrets; print(secrets.token_hex(32))"

Verifica
    python pseudonimizza.py      stampa i vettori di prova (chiave pubblica di test):
                                 devono coincidere con quelli del contratto dati.
"""

import hashlib
import hmac
import json
import unicodedata
from pathlib import Path

LUNGHEZZA = 32
CHIAVE_DI_PROVA = b"chiave-pubblica-di-prova-non-usare-sui-dati"


def carica_chiave(percorso_config="config.json"):
    """Legge la chiave da config.json e la restituisce come bytes."""
    percorso = Path(percorso_config)
    if not percorso.is_file():
        raise SystemExit(f"ERRORE: manca {percorso} (serve il campo 'chiave_hmac').")
    chiave = json.loads(percorso.read_text(encoding="utf-8")).get("chiave_hmac")
    if not isinstance(chiave, str) or len(chiave) < 32:
        raise SystemExit("ERRORE: 'chiave_hmac' assente o piu' corta di 32 caratteri in config.json.")
    return chiave.encode("utf-8")


def _codice(chiave, messaggio):
    return hmac.new(chiave, messaggio.encode("utf-8"), hashlib.sha256).hexdigest()[:LUNGHEZZA]


def pseudo_id(chiave, spazio, valore):
    """Codice stabile per un identificativo interno a una piattaforma."""
    if valore is None or str(valore) == "":
        return None
    return _codice(chiave, f"{spazio}|{valore}")


def normalizza_username(username):
    return unicodedata.normalize("NFKC", username).strip().casefold()


def username_hash(chiave, username):
    """Codice dello username, uguale sulle due piattaforme per lo stesso nome."""
    if not isinstance(username, str):
        return None
    normalizzato = normalizza_username(username)
    if not normalizzato:
        return None
    return _codice(chiave, f"username|{normalizzato}")


def impronta_chiave(chiave):
    """8 caratteri per controllare che i due gruppi usino la stessa chiave, senza rivelarla."""
    return _codice(chiave, "impronta|chiave")[:8]


VETTORI = [
    ("pseudo_id", "oc:PL:user", "0A1B2C3D-0000-1111-2222-333344445555"),
    ("pseudo_id", "gk:user", "12345"),
    ("username_hash", None, "Mario Rossi"),
    ("username_hash", None, "  MARIO rossi "),
    ("username_hash", None, "Straße_Ｇｅｏ"),
]


def vettori_di_prova():
    righe = []
    for funzione, spazio, valore in VETTORI:
        if funzione == "pseudo_id":
            risultato = pseudo_id(CHIAVE_DI_PROVA, spazio, valore)
            descrizione = f'pseudo_id("{spazio}", "{valore}")'
        else:
            risultato = username_hash(CHIAVE_DI_PROVA, valore)
            descrizione = f'username_hash("{valore}")'
        righe.append((descrizione, risultato))
    return righe


if __name__ == "__main__":
    print("Chiave di prova:", CHIAVE_DI_PROVA.decode())
    for descrizione, risultato in vettori_di_prova():
        print(f"{descrizione:62} -> {risultato}")
