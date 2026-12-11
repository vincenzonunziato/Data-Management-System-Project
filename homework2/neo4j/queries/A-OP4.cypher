// A-OP4 - Profilo di un utente OpenCaching e prima pagina (20 log) del suo storico
// Parametri: $user_id
MATCH (u:OcUser {user_id: $user_id})
OPTIONAL MATCH (u)-[l:LOGGED]->(c:Cache)
WITH u, l, c
ORDER BY l.date DESC, l.log_id DESC
LIMIT 20
RETURN u.user_id AS user_id, u.logs_total AS logs_total, u.founds AS founds,
       u.first_log AS first_log, u.last_log AS last_log,
       collect({log_id: l.log_id, date: l.date, type: l.type, cache: c.code}) AS storico;
