"""Lettura a blocchi degli export di mongoexport (array JSON).

Gli export dei due gruppi sono array JSON in Extended JSON relaxed: le date sono
{"$date": "2013-04-12T11:00:00.000Z"}. I file più grandi superano i 2 GB, quindi non si
caricano interi: si leggono blocchi di byte, si decodificano in testo e si estraggono uno
alla volta i documenti completi con il parser JSON della libreria standard
(JSONDecoder.raw_decode). Il documento incompleto alla fine di un blocco resta in attesa
del blocco successivo.

Non dipende dall'impaginazione del file: vale per gli export indentati (--pretty) come per
quelli su una riga sola. Gli offset restituiti sono in byte, al confine tra due documenti,
e servono a riprendere la lettura (converti_csv.py --tempo).
"""

import codecs
import json
import re

BLOCCO = 32 * 1024 * 1024
MASSIMO_IN_ATTESA = 64 * 1024 * 1024   # un documento MongoDB è al massimo 16 MB anche se indentato
_SEPARATORI = re.compile(r"[\s,]*")
_SPAZI = re.compile(r"\s*")


def leggi_blocchi(percorso, inizio=0, blocco=BLOCCO, object_hook=None):
    """Genera (offset, documenti) per ogni blocco letto.

    offset è il byte del file da cui ripartire per leggere i documenti successivi;
    inizio deve essere 0 o un offset restituito in precedenza. object_hook si passa al
    decoder JSON (per esempio bson.json_util.object_hook per avere tipi BSON).
    """
    decoder = json.JSONDecoder(object_hook=object_hook)
    utf8 = codecs.getincrementaldecoder("utf-8")()
    dentro_array = inizio > 0
    base = inizio          # offset nel file del primo carattere di testo
    testo = ""
    with open(percorso, "rb") as f:
        f.seek(inizio)
        fine_file = False
        while not fine_file:
            dati = f.read(blocco)
            fine_file = not dati
            testo += utf8.decode(dati, final=fine_file)
            pos = 0
            if not dentro_array:
                if base == 0 and testo.startswith("\ufeff"):   # BOM di alcuni editor Windows
                    pos = 1
                pos = _SPAZI.match(testo, pos).end()
                if pos == len(testo):
                    if fine_file:
                        raise ValueError(f"{percorso}: file vuoto")
                    continue
                if testo[pos] != "[":
                    raise ValueError(f"{percorso}: non è un array JSON")
                pos += 1
                dentro_array = True
            documenti, chiuso = [], False
            while True:
                pos = _SEPARATORI.match(testo, pos).end()
                if pos >= len(testo):
                    break
                if testo[pos] == "]":    # l'offset resta prima di "]": riprendere da lì non legge altro
                    chiuso = True
                    break
                try:
                    doc, pos_dopo = decoder.raw_decode(testo, pos)
                except json.JSONDecodeError as e:
                    if fine_file:
                        raise ValueError(f"{percorso}: documento non valido vicino al byte "
                                         f"{base + len(testo[:pos].encode('utf-8')):,}: {e.msg}") from None
                    break      # documento incompleto: serve il blocco successivo
                if not isinstance(doc, dict):
                    raise ValueError(f"{percorso}: l'array contiene un valore che non è un documento")
                documenti.append(doc)
                pos = pos_dopo
            base += len(testo[:pos].encode("utf-8"))
            testo = testo[pos:]
            if chiuso:
                resto = testo[1:] + utf8.decode(f.read(), final=True)
                if resto.strip():
                    raise ValueError(f"{percorso}: testo dopo la fine dell'array")
                if documenti:
                    yield base, documenti
                return
            if len(testo) > MASSIMO_IN_ATTESA:
                raise ValueError(f"{percorso}: documento non valido o troppo grande vicino al byte {base:,}")
            if documenti:
                yield base, documenti
    if inizio > 0 and not testo.strip():
        return     # ripresa dopo la fine dell'array (offset finale della versione precedente)
    raise ValueError(f"{percorso}: array JSON non chiuso")


def data(valore):
    """Restituisce la stringa ISO di una data Extended JSON, None se il valore non è una data."""
    if isinstance(valore, dict) and isinstance(valore.get("$date"), str):
        return valore["$date"]
    return None
