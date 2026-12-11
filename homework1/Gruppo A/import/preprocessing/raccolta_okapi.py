"""Scarica i dump completi dei nodi Opencaching (OKAPI) e li conserva senza modificarli.

    python raccolta_okapi.py PL DE --info    mostra le dimensioni senza scaricare
    python raccolta_okapi.py PL DE           scarica ed estrae i dump
"""
import argparse
import csv
import hashlib
import json
import shutil
import tarfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

# nodo: (indirizzo OKAPI, licenza dei contenuti)
NODI = {
    "PL": ("https://opencaching.pl/okapi/", "CC BY-SA 3.0 PL"),
    "DE": ("https://www.opencaching.de/okapi/", "CC BY-NC-ND 3.0 DE"),
    "NL": ("https://www.opencaching.nl/okapi/", "CC BY-NC-SA 3.0"),
    "US": ("https://www.opencaching.us/okapi/", "CC BY-SA 3.0 (condizioni OC.PL richiamate dai termini del nodo)"),
    "RO": ("https://www.opencaching.ro/okapi/", "CC BY-SA 3.0 (condizioni OC.PL richiamate dai termini del nodo)"),
    "UK": ("https://opencache.uk/okapi/", "da confermare"),
}
GREZZI = Path("dati/grezzi/okapi")
FILE_FONTI = Path("dati/fonti.csv")

sessione = requests.Session()
sessione.headers["Accept-Encoding"] = "identity"


def messaggio_errore(risposta):
    try:
        return risposta.json()["error"]["developer_message"]
    except (ValueError, KeyError, TypeError):
        return f"HTTP {risposta.status_code}"


def chiama(base, metodo, **parametri):
    risposta = sessione.get(base + metodo, params=parametri, timeout=60)
    if risposta.status_code != 200:
        raise RuntimeError(f"{metodo}: {messaggio_errore(risposta)}")
    return risposta


def regole_contro_okapi(testo):
    """Regole Disallow valide per tutti i client che coprono l'intero sito o OKAPI."""
    regole, per_tutti = [], False
    for riga in testo.splitlines():
        campo, _, valore = riga.split("#")[0].partition(":")
        campo, valore = campo.strip().lower(), valore.strip()
        if campo == "user-agent":
            per_tutti = valore == "*"
        elif campo == "disallow" and per_tutti and (valore in ("/", "/*") or valore.startswith("/okapi")):
            regole.append(valore)
    return regole


def controlla_robots(base, cartella, ignora):
    sito = "/".join(base.split("/")[:3])
    risposta = sessione.get(sito + "/robots.txt", timeout=60)
    if risposta.status_code >= 500:
        raise RuntimeError(f"robots.txt non disponibile (HTTP {risposta.status_code})")
    if risposta.status_code != 200:
        return ""
    (cartella / "robots.txt").write_text(risposta.text, encoding="utf-8")
    vietate = regole_contro_okapi(risposta.text)
    if vietate and not ignora:
        raise RuntimeError(f"robots.txt contiene {vietate}: leggetelo e decidete (--ignora-robots per proseguire)")
    return ", ".join(vietate)


def scarica_archivio(base, chiave, dump, cartella):
    """Una sola chiamata, senza ritentare: OKAPI limita i download di ogni chiave."""
    parziale = cartella / "download.part"
    impronta = hashlib.sha256()
    parametri = {"consumer_key": chiave}
    with sessione.get(base + "services/replicate/fulldump", params=parametri, stream=True, timeout=300) as risposta:
        if risposta.status_code != 200:
            raise RuntimeError(f"fulldump: {messaggio_errore(risposta)}")
        with open(parziale, "wb") as file:
            for blocco in risposta.iter_content(1024 * 1024):
                file.write(blocco)
                impronta.update(blocco)
    if parziale.stat().st_size != dump["size"] or not tarfile.is_tarfile(parziale):
        parziale.unlink()
        raise RuntimeError("archivio incompleto o non valido; non riprovo da solo per non consumare la quota")
    with open(parziale, "rb") as file:
        estensione = ".tar.bz2" if file.read(2) == b"BZ" else ".tar.gz"
    archivio = cartella / f"okapi-dump-r{dump['revision']}{estensione}"
    parziale.rename(archivio)
    return archivio, impronta.hexdigest()


def registra_fonte(riga):
    nuovo = not FILE_FONTI.exists()
    with open(FILE_FONTI, "a", newline="", encoding="utf-8") as file:
        scrittore = csv.DictWriter(file, fieldnames=list(riga))
        if nuovo:
            scrittore.writeheader()
        scrittore.writerow(riga)


def estrai(archivio, destinazione):
    temporanea = destinazione.with_name("estratti_tmp")
    shutil.rmtree(temporanea, ignore_errors=True)
    with tarfile.open(archivio) as tar:
        tar.extractall(temporanea, filter="data")
    temporanea.rename(destinazione)


def conta_oggetti(estratti):
    indice = json.loads((estratti / "index.json").read_text(encoding="utf-8"))
    conteggio = Counter()
    for nome in indice["data_files"]:
        voci = json.loads((estratti / Path(nome).name).read_text(encoding="utf-8"))
        conteggio.update(voce["object_type"] for voce in voci)
    return conteggio


def elabora_nodo(nodo, chiave, solo_info, ignora_robots):
    base, licenza = NODI[nodo]
    cartella = GREZZI / nodo
    cartella.mkdir(parents=True, exist_ok=True)
    robots_ignorato = controlla_robots(base, cartella, ignora_robots)

    statistiche = chiama(base, "services/apisrv/stats").json()
    risposta_info = chiama(base, "services/replicate/info", consumer_key=chiave)
    dump = risposta_info.json()["latest_fulldump"]
    if not dump:
        raise RuntimeError("nessun dump disponibile al momento")
    print(f"{nodo}: circa {statistiche['cache_count']} cache e {statistiche['user_count']} utenti; "
          f"dump del {dump['generated_at']}: {dump['size'] / 1e6:.0f} MB "
          f"({dump['size_uncompressed'] / 1e6:.0f} MB estratto)")
    if solo_info:
        return dump["size_uncompressed"]

    archivi = list(cartella.glob("okapi-dump-*"))
    if archivi:
        archivio = archivi[0]
        print(f"{nodo}: {archivio.name} già presente, non lo riscarico")
    else:
        if shutil.disk_usage(cartella).free < 1.1 * (dump["size"] + dump["size_uncompressed"]):
            raise RuntimeError("spazio su disco insufficiente")
        (cartella / "replicate_info.json").write_bytes(risposta_info.content)
        attributi = chiama(base, "services/attrs/attribute_index", consumer_key=chiave,
                           fields="acode|names|descriptions|is_discontinued")
        (cartella / "attribute_index.json").write_bytes(attributi.content)
        archivio, impronta = scarica_archivio(base, chiave, dump, cartella)
        registra_fonte({
            "nodo": nodo, "url": base + "services/replicate/fulldump",
            "acquisito_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "revisione": dump["revision"], "generato_il": dump["generated_at"],
            "file": archivio.as_posix(), "byte": archivio.stat().st_size, "sha256": impronta,
            "licenza": licenza, "robots_ignorato": robots_ignorato,
        })

    estratti = cartella / "estratti"
    if not estratti.exists():
        estrai(archivio, estratti)
    print(f"{nodo}: {dict(conta_oggetti(estratti))}")
    return dump["size_uncompressed"]


def main(argomenti=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("nodi", nargs="+", choices=list(NODI))
    parser.add_argument("--info", action="store_true", help="mostra le dimensioni senza scaricare")
    parser.add_argument("--ignora-robots", action="store_true", help="prosegue e registra la scelta in dati/fonti.csv")
    args = parser.parse_args(argomenti)

    config = json.loads(Path("config.json").read_text(encoding="utf-8"))
    # I termini OKAPI vietano di nascondere l'identità del client.
    sessione.headers["User-Agent"] = f"progetto-universitario-geocaching ({config['contatto']})"

    totale, errori = 0, 0
    for nodo in args.nodi:
        chiave = config["chiavi"].get(nodo)
        try:
            if not chiave:
                raise RuntimeError(f"manca la chiave: registratevi su {NODI[nodo][0]}signup.html")
            totale += elabora_nodo(nodo, chiave, args.info, args.ignora_robots)
        except requests.RequestException as errore:
            # Il testo dell'eccezione contiene l'URL con la chiave: non va stampato.
            errori += 1
            print(f"{nodo}: errore di rete ({type(errore).__name__})")
        except (RuntimeError, OSError, ValueError, KeyError, tarfile.TarError) as errore:
            errori += 1
            print(f"{nodo}: {errore}")
    print(f"Totale estratto dei nodi riusciti: {totale / 1e9:.2f} GB")
    return 1 if errori else 0


if __name__ == "__main__":
    raise SystemExit(main())