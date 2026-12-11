// B-OP1 - Timeline paginata degli spostamenti fisici di un GeoKret (Q1 del Gruppo B):
// seconda pagina (elementi 6-10) di drop, grab e dip in un intervallo di date.
// A parità di data decide seq, perché la paginazione sia la stessa a ogni esecuzione.
// Parametri: $gk_id, $da, $a
MATCH (g:GeoKret {gk_id: $gk_id})<-[:OF]-(m:Move)
WHERE m.date >= datetime($da) AND m.date <= datetime($a) AND m.type IN ['drop', 'grab', 'dip']
RETURN m.seq AS seq, m.date AS date, m.type AS type, m.waypoint AS waypoint, m.distance_km AS distance_km
ORDER BY date, seq
SKIP 5 LIMIT 5;
