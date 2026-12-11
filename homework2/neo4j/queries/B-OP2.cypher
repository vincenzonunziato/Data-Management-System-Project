// B-OP2 - Passaggi di GeoKrety entro un raggio, ad almeno 100 m di quota,
// escluse le posizioni copiate dall'evento precedente (Q2 del Gruppo B).
// I 5 passaggi più recenti; a parità di data decidono GeoKret e seq, così il risultato
// è lo stesso a ogni esecuzione e in MongoDB (la Q2 originale prendeva 5 passaggi qualsiasi).
// Parametri: $lon, $lat, $raggio_m
WITH point({longitude: $lon, latitude: $lat}) AS centro
MATCH (m:Move)-[:OF]->(g:GeoKret)
WHERE point.distance(m.location, centro) <= $raggio_m
  AND m.elevation_m >= 100
  AND coalesce(m.location_origin, '') <> 'previous_event'
RETURN g.gk_id AS gk_id, m.seq AS seq, m.date AS date, m.type AS type, m.elevation_m AS elevation_m,
       m.location_origin AS location_origin, m.location AS location
ORDER BY date DESC, gk_id, seq
LIMIT 5;
