"""
Arricchimento dei waypoint GeoKrety con OpenStreetMap (Spatial Join).

Per ogni waypoint cerca, entro un raggio di 500 metri, l'elemento OSM più 
vicino per specifiche categorie (bosco, parco, sentiero, attrazione),
preservando integralmente tag e metadati.

Uso: 
    python scripts/04_estrai_osm_waypoint.py polonia
    
Input:
    - data/processed/osm_<paese>_waypoints_tutti.csv
    - data/raw/osm_<paese>_tutti_tag.osm.pbf
Output:
    - data/processed/osm_<paese>_completo.jsonl
"""

import csv
import json
import math
import sys
from pathlib import Path

import osmium
import shapely.wkb
from shapely.affinity import scale
from shapely.geometry import Point, box
from shapely.strtree import STRtree

# Configurazione Strutturale
BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

PAESI = {"polonia": "Poland", "germania": "Germany", "francia": "France"}
CATEGORIE = ("bosco", "parco", "sentiero", "attrazione")
RAGGIO_M = 500

def categorie_osm(tags):
    """Classifica un elemento OSM nelle categorie di interesse del dominio."""
    result = []
    if tags.get("natural") == "wood" or tags.get("landuse") == "forest":
        result.append("bosco")
    if tags.get("leisure") == "park":
        result.append("parco")
    if tags.get("highway") in ("path", "pedestrian"):
        result.append("sentiero")
    if tags.get("tourism") == "attraction":
        result.append("attrazione")
    return result

def metadati_osm(elemento):
    """Estrae i metadati standard dell'elemento OSM."""
    return {
        "version": getattr(elemento, "version", None),
        "changeset": getattr(elemento, "changeset", None),
        "uid": getattr(elemento, "uid", None),
        "user": getattr(elemento, "user", None),
        "timestamp": str(getattr(elemento, "timestamp", "")),
    }

class EstraiOSM(osmium.SimpleHandler):
    def __init__(self, waypoint):
        super().__init__()
        self.waypoint = waypoint
        self.punti = [Point(float(w["lon"]), float(w["lat"])) for w in waypoint]
        self.indice = STRtree(self.punti)
        self.migliori = [{} for _ in waypoint]
        self.wkb = osmium.geom.WKBFactory()
        self.errori = 0
        self.way_esaminati = 0

    def considera(self, geom, tipo, osm_id, tags, meta, categorie):
        if geom.is_empty:
            return

        minx, miny, maxx, maxy = geom.bounds
        candidati = self.indice.query(box(minx - .009, miny - .005, maxx + .009, maxy + .005))

        for indice in candidati:
            i = int(indice)
            punto = self.punti[i]
            if geom.distance(punto) > .009:
                continue

            lat = float(self.waypoint[i]["lat"])
            geom_m = scale(geom,
                           xfact=111320 * math.cos(math.radians(lat)),
                           yfact=111195,
                           origin=(punto.x, punto.y))
            
            distanza = geom_m.distance(punto)
            if distanza > RAGGIO_M:
                continue

            for categoria in categorie:
                precedente = self.migliori[i].get(categoria)
                if precedente is None or distanza < precedente["distanza_m"]:
                    self.migliori[i][categoria] = {
                        "categoria": categoria,
                        "osm_tipo": tipo,
                        "osm_id": osm_id,
                        "distanza_m": round(distanza, 2),
                        "tags": tags,
                        "osm_metadata": meta,
                    }

    def node(self, n):
        tags = dict(n.tags)
        cats = categorie_osm(tags)
        if cats and n.location.valid():
            self.considera(Point(n.location.lon, n.location.lat), "node", n.id, tags, metadati_osm(n), cats)

    def way(self, w):
        tags = dict(w.tags)
        cats = categorie_osm(tags)
        if w.is_closed():
            cats = [c for c in cats if c == "sentiero"]
        if cats:
            try:
                geom = shapely.wkb.loads(self.wkb.create_linestring(w.nodes), hex=True)
                self.considera(geom, "way", w.id, tags, metadati_osm(w), cats)
            except Exception:
                self.errori += 1
        self.way_esaminati += 1
        if self.way_esaminati % 100000 == 0:
            print(f"Way letti: {self.way_esaminati:,}", flush=True)

    def area(self, a):
        tags = dict(a.tags)
        cats = [c for c in categorie_osm(tags) if c != "sentiero"]
        if cats:
            try:
                geom = shapely.wkb.loads(self.wkb.create_multipolygon(a), hex=True)
                tipo = "way" if a.from_way() else "relation"
                self.considera(geom, tipo, a.orig_id(), tags, metadati_osm(a), cats)
            except Exception:
                self.errori += 1

def main():
    if len(sys.argv) != 2 or sys.argv[1].lower() not in PAESI:
        sys.exit("Uso: python scripts/04_estrai_osm_waypoint.py [polonia|germania|francia]")

    paese = sys.argv[1].lower()
    
    # Costruzione dinamica dei percorsi nella cartella /data/
    csv_input = PROCESSED_DIR / f"osm_{paese}_waypoints_tutti.csv"
    pbf_input = RAW_DIR / f"osm_{paese}_tutti_tag.osm.pbf"
    output = PROCESSED_DIR / f"osm_{paese}_completo.jsonl"

    for file in (csv_input, pbf_input):
        if not file.is_file():
            sys.exit(f"ERRORE: File mancante -> {file}")

    with csv_input.open(encoding="utf-8") as f:
        waypoint = list(csv.DictReader(f))

    print(f"Paese: {PAESI[paese]} | Waypoint analizzati: {len(waypoint):,}", flush=True)
    
    handler = EstraiOSM(waypoint)
    handler.apply_file(str(pbf_input), locations=True, idx="flex_mem")

    waypoint_arricchiti = 0
    associazioni = 0
    output.parent.mkdir(exist_ok=True, parents=True)
    
    with output.open("w", encoding="utf-8") as f:
        for i, wp in enumerate(waypoint):
            if handler.migliori[i]:
                waypoint_arricchiti += 1
            for categoria in CATEGORIE:
                elemento = handler.migliori[i].get(categoria)
                if elemento is None:
                    continue
                record = {
                    "paese": PAESI[paese],
                    "waypoint": wp["waypoint"],
                    "lat": float(wp["lat"]),
                    "lon": float(wp["lon"]),
                    "geokrety_n": int(wp["geokrety_n"]),
                    "coordinate_diverse": int(wp["coordinate_diverse"]),
                    "max_scostamento_m": float(wp["max_scostamento_m"]),
                    **elemento,
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                associazioni += 1

    print("\n--- RISULTATI JOIN SPAZIALE ---")
    print(f"Waypoint arricchiti: {waypoint_arricchiti:,} su {len(waypoint):,}")
    print(f"Associazioni OSM (Archi potenziali): {associazioni:,}")
    print(f"Geometrie saltate/corrotte: {handler.errori:,}")
    print(f"File JSONL prodotto: {output.name}")

if __name__ == "__main__":
    main()