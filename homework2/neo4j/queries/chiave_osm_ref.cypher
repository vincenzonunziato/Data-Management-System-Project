// Ricerca di un elemento OSM per osm_ref, con le cache vicine: misura l'indice del vincolo osm_ref.
// Parametri: $osm_ref
MATCH (o:OsmFeature {osm_ref: $osm_ref})<-[n:NEAR]-(c:Cache)
RETURN o.osm_ref AS osm_ref, o.name AS name, c.code AS cache, n.category AS category, n.distance_m AS distance_m
ORDER BY cache, category;
