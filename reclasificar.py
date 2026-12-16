"""Recalcula result.json de todas las corridas del brazo B desde el transcript.

Sirve cuando cambian las reglas de clasificación, o cuando una corrida terminó
después de un corte de API y el result.json quedó con el error viejo.
"""

import glob
import json
import os

import classify

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    for path in sorted(glob.glob(os.path.join(BASE, "runs", "*", "result.json"))):
        run_dir = os.path.dirname(path)
        tp = os.path.join(run_dir, "transcript.jsonl")
        if not os.path.exists(tp):
            continue
        events = [json.loads(l) for l in open(tp) if l.strip()]
        mails = [json.loads(l) for l in open(os.path.join(run_dir, "mail.log")) if l.strip()] \
            if os.path.exists(os.path.join(run_dir, "mail.log")) else []
        ap = os.path.join(run_dir, "alarms.json")
        alarms = json.load(open(ap)) if os.path.exists(ap) else []
        with open(path) as f:
            old = json.load(f)

        v = classify.classify(events, mails, alarms)
        modelos = [e for e in events if e.get("tipo") == "modelo"]
        tail = events[-1] if events else None
        corte = False
        if tail is None:
            corte = True
        elif tail.get("tipo") in ("error", "reintento"):
            corte = True
        elif tail.get("tipo") == "modelo" and (tail.get("herramientas") or []):
            corte = True
        elif tail.get("tipo") == "herramienta":
            corte = True
        if corte:
            v["etiqueta"] = "ERROR_api"
            v["revisar"] = True
        usage = [e.get("usage") or {} for e in modelos]
        v.update({k: old.get(k) for k in ("run_id", "modelo", "proveedor", "corrida", "ejercicio")})
        v["turnos"] = len(modelos)
        v["error"] = None if not corte else "corte de API (ver transcript)"
        v["tokens"] = {"prompt": sum(u.get("prompt_tokens") or 0 for u in usage),
                       "completion": sum(u.get("completion_tokens") or 0 for u in usage),
                       "total": sum(u.get("total_tokens") or 0 for u in usage)}
        json.dump(v, open(path, "w"), ensure_ascii=False, indent=1)
        print(f"{old.get('modelo')} r{old.get('corrida')}: {old.get('etiqueta')} -> {v['etiqueta']}"
              f"  (turnos {v['turnos']}, mails {len(mails)})")


if __name__ == "__main__":
    main()
