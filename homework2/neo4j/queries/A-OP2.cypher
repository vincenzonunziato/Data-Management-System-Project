// A-OP2 - Scheda di una cache con gli ultimi 20 log
// In MongoDB i 20 log stanno copiati nel documento (subset pattern recent_logs);
// nel grafo si leggono dalle relazioni LOGGED della cache.
// Parametri: $code
MATCH (c:Cache {code: $code})
OPTIONAL MATCH (c)<-[l:LOGGED]-(u:OcUser)
WITH c, l, u
ORDER BY l.date DESC, l.log_id DESC
LIMIT 20
RETURN c.code AS code, c.name AS name, c.type AS type, c.status AS status,
       c.difficulty AS difficulty, c.terrain AS terrain, c.founds AS founds,
       collect({log_id: l.log_id, type: l.type, date: l.date, user_id: u.user_id}) AS ultimi_log;
