// AGG2 / B-OP3 - Ultimi 5 movimenti di un utente GeoKrety con i dati del GeoKret
// (pipeline AGG2 dell'homework 1 del Gruppo B: $match -> $sort -> $limit -> $lookup -> $unwind -> $project).
// Confronta solo questa parte di B-OP3: i GeoKrety detenuti non sono inclusi.
// A parità di data decidono GeoKret e seq, come nella versione MongoDB.
// Parametri: $user_id
MATCH (:GkUser {user_id: $user_id})-[:MADE]->(m:Move)-[:OF]->(g:GeoKret)
RETURN m.date AS date, m.type AS type, m.waypoint AS waypoint, g.gk_id AS gk_id, m.seq AS seq,
       g.gk_code AS gk_code, g.type AS gk_type, g.state AS stato_attuale
ORDER BY date DESC, gk_id, seq DESC
LIMIT 5;
