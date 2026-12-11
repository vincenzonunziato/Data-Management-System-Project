// A2 - Paesi con più ritrovamenti nel 2025 (pipeline A2 dell'homework 1 del Gruppo A)
// MongoDB: $match -> $group per cache -> $lookup caches -> $unwind -> $group per paese.
// Nel grafo il paese si legge dalla cache in fondo alla relazione, senza join.
// Parametri: $da, $a (stringhe ISO)
MATCH ()-[l:LOGGED]->(c:Cache)
WHERE l.type = 'Found it' AND l.date >= datetime($da) AND l.date < datetime($a)
WITH c.country AS paese, count(l) AS trovate, count(DISTINCT c) AS cache_trovate
RETURN paese, trovate, cache_trovate
ORDER BY trovate DESC, paese
LIMIT 10;
