// B-OP4 / A-OP6 - Registrare un drop: il GeoKret viene lasciato in una cache.
// Crea il Move, lo aggancia in fondo alla catena NEXT, all'utente e alla cache,
// e sposta IN_CACHE dalla cache precedente a quella nuova.
// GK_HOP non si aggiorna: è ricavata dai movimenti all'import e va ricalcolata dopo le
// scritture, come la collezione gk_hops in MongoDB.
// Parametri: $gk_code, $user_id, $code, $move_id, $date
MATCH (g:GeoKret {gk_code: $gk_code}), (u:GkUser {user_id: $user_id}), (c:Cache {code: $code})
OPTIONAL MATCH (g)<-[:OF]-(ultimo:Move)
WHERE NOT EXISTS { (ultimo)-[:NEXT]->() }
WITH g, u, c, ultimo
CREATE (m:Move {move_id: $move_id, seq: coalesce(ultimo.seq, 0) + 1, type: 'drop', type_id: 0,
                date: datetime($date), location: c.location})
CREATE (m)-[:OF]->(g), (u)-[:MADE]->(m), (m)-[:AT {link: 'code', distance_m: 0.0}]->(c)
FOREACH (x IN CASE WHEN ultimo IS NULL THEN [] ELSE [ultimo] END | CREATE (x)-[:NEXT]->(m))
WITH g, c, m
OPTIONAL MATCH (g)-[vecchia:IN_CACHE]->(:Cache)
DELETE vecchia
CREATE (g)-[:IN_CACHE]->(c)
SET g.state = 'drop', g.state_id = 0, g.moves_count = g.moves_count + 1, g.last_move_id = $move_id
RETURN g.gk_code AS gk_code, m.seq AS seq, c.code AS cache;
