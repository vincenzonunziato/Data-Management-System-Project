// G2 - Viaggio di un GeoKret: le cache toccate, in ordine, seguendo la catena NEXT
// dal primo movimento (lunghezza variabile)
// Parametri: $gk_id
MATCH (g:GeoKret {gk_id: $gk_id})<-[:OF]-(primo:Move {seq: 1})
MATCH (primo)-[:NEXT*0..]->(m:Move)-[:AT]->(c:Cache)
RETURN m.seq AS seq, m.date AS date, m.type AS type, c.code AS cache, c.name AS name
ORDER BY seq;
