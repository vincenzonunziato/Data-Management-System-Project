// Ricerca di un log per identificativo: misura l'indice del vincolo logged_log_id (su una relazione).
// Lo stesso indice controlla l'unicità di log_id a ogni log registrato da A-OP3.
// Parametri: $log_id
MATCH (u:OcUser)-[l:LOGGED {log_id: $log_id}]->(c:Cache)
RETURN u.user_id AS user_id, c.code AS cache, l.type AS type, l.date AS date;
