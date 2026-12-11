"""
Scaricamento automatico dei dump XML di GeoKrety.

Lo script scarica i file sorgente ufficiali dal CDN di GeoKrety e li salva 
nella cartella 'data/raw'. Integra un controllo per evitare il download 
ripetuto se i file sono già presenti localmente.

Input: CDN geokrety.org
Output: data/raw/geokrety.xml, data/raw/geokrety-details.xml
"""

import shutil
from pathlib import Path
from urllib.request import Request, urlopen

# Definizione dinamica dei percorsi (indipendente dal sistema operativo)
BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

# URL dei dataset ufficiali
FILES = {
    "geokrety.xml": "https://cdn.geokrety.org/exports/geokrety.xml",
    "geokrety-details.xml": "https://cdn.geokrety.org/exports/geokrety-details.xml"
}

def main():
    for nome, url in FILES.items():
        destinazione = RAW_DIR / nome

        if destinazione.exists():
            print(f"GIÀ PRESENTE: {nome} (Scaricamento ignorato)")
            continue

        print(f"Scaricamento in corso: {nome}...")
        richiesta = Request(url, headers={"User-Agent": "DMS-University-Project/1.0"})
        temporaneo = destinazione.with_name(destinazione.name + ".part")

        try:
            with urlopen(richiesta, timeout=120) as risposta:
                with temporaneo.open("wb") as file:
                    shutil.copyfileobj(risposta, file)

            temporaneo.replace(destinazione)
            print(f"SALVATO: {destinazione}")

        except Exception as errore:
            temporaneo.unlink(missing_ok=True)
            print(f"ERRORE su {nome}: {errore}")

    print("\nOperazione di download terminata.")

if __name__ == "__main__":
    main()