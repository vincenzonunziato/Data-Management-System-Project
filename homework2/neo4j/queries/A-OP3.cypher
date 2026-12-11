// A-OP3 - Registrare un log (scrittura). Nel grafo il log è una relazione nuova;
// i contatori si aggiornano nella stessa transazione. Non serve mantenere recent_logs.
// Parametri: $user_id, $code, $log_id, $type, $date, $recommended
MATCH (u:OcUser {user_id: $user_id}), (c:Cache {code: $code})
CREATE (u)-[l:LOGGED {log_id: $log_id, type: $type, date: datetime($date), recommended: $recommended}]->(c)
SET c.founds = c.founds + CASE WHEN $type IN ['Found it', 'Attended'] THEN 1 ELSE 0 END,
    c.notfounds = c.notfounds + CASE WHEN $type = "Didn't find it" THEN 1 ELSE 0 END,
    c.recommendations = c.recommendations + CASE WHEN $recommended THEN 1 ELSE 0 END,
    c.last_found = CASE WHEN $type = 'Found it' AND (c.last_found IS NULL OR l.date > c.last_found)
                        THEN l.date ELSE c.last_found END,
    u.logs_total = u.logs_total + 1,
    u.founds = u.founds + CASE WHEN $type IN ['Found it', 'Attended'] THEN 1 ELSE 0 END,
    u.first_log = CASE WHEN u.first_log IS NULL OR l.date < u.first_log THEN l.date ELSE u.first_log END,
    u.last_log = CASE WHEN u.last_log IS NULL OR l.date > u.last_log THEN l.date ELSE u.last_log END
RETURN l.log_id AS log_id, c.founds AS founds, u.logs_total AS logs_total;
