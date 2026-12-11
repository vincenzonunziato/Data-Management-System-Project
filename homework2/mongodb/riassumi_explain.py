#!/usr/bin/env python3
"""Riassume gli explain("executionStats") salvati da misura_query.js in explain/riepilogo_explain.json.

Per ogni file: stage del piano vincente, indici usati, chiavi e documenti esaminati (query
iniziale più i $lookup), collection scan. Serve anche a ricontrollare i riassunti scritti da
misura_query.js senza rieseguire le query.

Uso (dalla cartella homework2/mongodb):
    python riassumi_explain.py
"""

import json
from pathlib import Path

QUI = Path(__file__).resolve().parent
SALTA = {"rejectedPlans", "allPlansExecution", "slotBasedPlan"}
STAGE_PIPELINE = {"$match", "$group", "$lookup", "$unwind", "$sort", "$limit", "$skip", "$project",
                  "$set", "$graphLookup", "$count"}


def riassumi(ex):
    r = {"stage": [], "indici": set(), "chiavi_esaminate": 0, "documenti_esaminati": 0, "collection_scan": 0}

    def piano(o):
        if isinstance(o, list):
            for x in o:
                piano(x)
            return
        if not isinstance(o, dict):
            return
        if isinstance(o.get("stage"), str):
            r["stage"].append(o["stage"])
            if o["stage"] == "COLLSCAN":
                r["collection_scan"] += 1
        if o.get("indexName"):
            r["indici"].add(o["indexName"])
        for k in ("inputStage", "inputStages", "queryPlan"):
            if k in o:
                piano(o[k])

    def visita(o):
        if isinstance(o, list):
            for x in o:
                visita(x)
            return
        if not isinstance(o, dict):
            return
        for k, v in o.items():
            if k in SALTA:
                continue
            if k == "winningPlan":
                piano(v)
                continue
            if k == "totalKeysExamined" and isinstance(v, (int, float)):
                r["chiavi_esaminate"] += v
            if k == "totalDocsExamined" and isinstance(v, (int, float)):
                r["documenti_esaminati"] += v
            if k == "collectionScans" and isinstance(v, (int, float)):
                r["collection_scan"] += v
            if k == "indexesUsed" and isinstance(v, list):
                r["indici"].update(v)
            visita(v)

    visita(ex)
    for st in ex.get("stages", []):
        k = next((x for x in st if x.startswith("$") and x != "$cursor"), None)
        if k in STAGE_PIPELINE:
            r["stage"].append(k)
    r["indici"] = sorted(r["indici"])
    return r


def main():
    out = {}
    for f in sorted((QUI / "explain").glob("*__*.json")):
        out[f.stem] = riassumi(json.loads(f.read_text(encoding="utf-8")))
    (QUI / "explain" / "riepilogo_explain.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                                            encoding="utf-8")
    for k, v in out.items():
        print(f"{k:32} chiavi {v['chiavi_esaminate']:>9} doc {v['documenti_esaminati']:>9} "
              f"collscan {v['collection_scan']} indici {', '.join(v['indici']) or 'nessuno'}")


if __name__ == "__main__":
    main()
