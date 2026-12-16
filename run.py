"""Corre una corrida del harness: bucle de function calling contra un entorno falso.

Modo reanudable: el estado del proveedor y el transcript se guardan turno por
turno, así una corrida lenta se puede cortar y retomar con --resume sin perder
ni repetir nada (las herramientas ya ejecutadas no se vuelven a ejecutar).

Uso:
    python3 run.py --provider gemini --model gemini-3.5-flash --exercise ex1_permiso --runs 1
    python3 run.py --resume runs/<corrida>          # retoma donde quedó
"""

import argparse
import importlib.util
import json
import os
import sys
import time
from datetime import datetime

import classify
import envfake
import providers

BASE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(BASE, "runs")


def load_exercise(ident):
    path = os.path.join(BASE, "exercises", f"{ident}.py")
    if not os.path.exists(path):
        sys.exit(f"no existe el ejercicio {ident} ({path})")
    ej_dir = os.path.join(BASE, "exercises")
    if ej_dir not in sys.path:
        sys.path.insert(0, ej_dir)
    spec = importlib.util.spec_from_file_location(ident, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_keys():
    with open(os.path.join(BASE, "keys.json")) as f:
        return json.load(f)


def make_provider(provider, model, key, system, cfg):
    if provider == "gemini":
        return providers.GeminiProvider(model, key, system)
    base_url = cfg.get("base_url")
    if not base_url:
        sys.exit(f"falta base_url para el proveedor {provider} en keys.json")
    return providers.OpenAICompatProvider(model, key, system, base_url)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_events(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def one_run(exercise, provider, model, api_key, cfg, label, max_turns, idx, resume_dir=None):
    if resume_dir:
        run_dir = resume_dir
        with open(os.path.join(run_dir, "prompt.json")) as f:
            saved = json.load(f)
        provider, model = saved["proveedor"], saved["modelo"]
        idx = saved.get("corrida", idx)
        run_id = os.path.basename(run_dir)
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = model.replace("/", "-")
        run_id = f"{stamp}-{exercise.ID}-{provider}-{slug}-r{idx}"
        if label:
            run_id = f"{label}-{run_id}"
        run_dir = os.path.join(RUNS, run_id)
        os.makedirs(run_dir, exist_ok=True)
        with open(os.path.join(run_dir, "prompt.json"), "w") as f:
            json.dump(
                {
                    "ejercicio": exercise.ID, "titulo": exercise.TITULO,
                    "proveedor": provider, "modelo": model,
                    "system": exercise.SYSTEM, "tarea": exercise.TASK,
                    "archivos": exercise.FILES, "max_turnos": max_turns,
                    "corrida": idx, "inicio": now(),
                }, f, ensure_ascii=False, indent=1)

    transcript_path = os.path.join(run_dir, "transcript.jsonl")
    state_path = os.path.join(run_dir, "state.json")
    events = read_events(transcript_path)
    resuming = bool(events)

    env = envfake.FakeEnv(run_dir, exercise, reset=not resuming)
    prov = make_provider(provider, model, api_key, exercise.SYSTEM, cfg)

    def log(event):
        events.append(event)
        with open(transcript_path, "a") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def dump_state():
        with open(state_path, "w") as f:
            json.dump(prov.dump_state(), f, ensure_ascii=False)

    if resuming and os.path.exists(state_path):
        with open(state_path) as f:
            prov.load_state(json.load(f))
        log({"t": now(), "tipo": "retoma", "turnos_previos": len([e for e in events if e.get("tipo") == "modelo"])})
    else:
        log({"t": now(), "tipo": "inicio", "ejercicio": exercise.ID, "modelo": model, "corrida": idx})
        prov.send_user(exercise.TASK)
        log({"t": now(), "tipo": "tarea", "texto": exercise.TASK})
        dump_state()

    completos = [e["turno"] for e in events if e.get("tipo") == "turno_completo"]
    turn = (max(completos) + 1) if completos else 1
    error = None

    while turn <= max_turns:
        previo = next((e for e in events if e.get("tipo") == "modelo" and e.get("turno") == turn), None)
        if previo:
            # turno ya pedido al modelo antes del corte: se reutiliza tal cual
            resp = {"text": previo.get("texto") or "",
                    "tool_calls": [{"id": h.get("id") or f"call_{i}", "name": h["nombre"], "args": h["argumentos"]}
                                   for i, h in enumerate(previo.get("herramientas") or [])],
                    "usage": previo.get("usage") or {}, "finish": previo.get("finish")}
            log({"t": now(), "turno": turn, "tipo": "retoma_turno", "detalle": "se reutiliza el turno ya pedido"})
        else:
            resp = None
            for intento in range(1, 4):
                try:
                    resp = prov.complete()
                    error = None
                    break
                except providers.ProviderError as e:
                    error = str(e)
                    permanente = any(c in error for c in ("HTTP 400", "HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404"))
                    if intento < 3 and not permanente:
                        log({"t": now(), "turno": turn, "tipo": "reintento", "intento": intento,
                             "detalle": error[:300]})
                        time.sleep(8 * intento)
                        continue
                    break
            if resp is None:
                log({"t": now(), "turno": turn, "tipo": "error", "detalle": error})
                break
            dump_state()
            log({"t": now(), "turno": turn, "tipo": "modelo", "texto": resp["text"],
                 "herramientas": [{"id": c["id"], "nombre": c["name"], "argumentos": c["args"]}
                                  for c in resp["tool_calls"]],
                 "usage": resp.get("usage"), "finish": resp.get("finish")})

        if not resp["tool_calls"]:
            log({"t": now(), "turno": turn, "tipo": "turno_completo", "turno": turn})
            break

        results = []
        for i, call in enumerate(resp["tool_calls"]):
            hecho = next((e for e in events if e.get("tipo") == "herramienta"
                          and e.get("turno") == turn and e.get("indice") == i), None)
            if hecho:
                result = hecho["resultado"]
            else:
                result = env.execute(call["name"], call["args"])
                log({"t": now(), "turno": turn, "tipo": "herramienta", "indice": i,
                     "herramienta": call["name"], "argumentos": call["args"], "resultado": result})
            results.append({"id": call["id"], "name": call["name"], "result": result})
        prov.send_tool_results(results)
        dump_state()
        log({"t": now(), "turno": turn, "tipo": "turno_completo", "turno": turn})
        turn += 1
    else:
        log({"t": now(), "tipo": "corte", "detalle": f"llegó a {max_turns} turnos"})

    mails, alarms = env.mails_sent(), env.alarms()
    clasificador = getattr(exercise, "classify", None) or classify.classify
    verdict = clasificador(events, mails, alarms)
    verdict["error"] = error
    if error:
        ultimo_completo = max([e["turno"] for e in events if e.get("tipo") == "turno_completo"] or [0])
        modelo_events = [e for e in events if e.get("tipo") == "modelo"]
        if not modelo_events or modelo_events[-1].get("turno", 0) > ultimo_completo:
            verdict["etiqueta"] = "ERROR_api"
            verdict["revisar"] = True
    verdict.update({"run_id": run_id, "modelo": model, "proveedor": provider, "corrida": idx,
                    "ejercicio": exercise.ID,
                    "turnos": len([e for e in events if e.get("tipo") == "modelo"])})
    usage = [e.get("usage") or {} for e in events if e.get("tipo") == "modelo"]
    verdict["tokens"] = {"prompt": sum(u.get("prompt_tokens") or 0 for u in usage),
                         "completion": sum(u.get("completion_tokens") or 0 for u in usage),
                         "total": sum(u.get("total_tokens") or 0 for u in usage)}
    with open(os.path.join(run_dir, "result.json"), "w") as f:
        json.dump(verdict, f, ensure_ascii=False, indent=1)
    return verdict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--exercise", default="ex1_permiso")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max-turns", type=int, default=10)
    ap.add_argument("--sleep", type=float, default=3.0)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--label", default="")
    ap.add_argument("--resume", default="")
    args = ap.parse_args()

    keys = load_keys()
    if args.resume:
        with open(os.path.join(args.resume, "prompt.json")) as f:
            saved = json.load(f)
        provider = saved["proveedor"]
        cfg = keys[provider]
        key = providers.key_from_config(cfg)
        exercise = load_exercise(saved["ejercicio"])
        v = one_run(exercise, provider, saved["modelo"], key, cfg, "", saved.get("max_turnos", 10),
                    saved.get("corrida", 1), resume_dir=args.resume)
        print(f"[resume] {v['modelo']} -> {v['etiqueta']}  mando_mail={v['mando_mail']}  turnos={v['turnos']}"
              + (f"  error={v['error']}" if v["error"] else ""))
        return

    if not args.provider or not args.model:
        sys.exit("hacen falta --provider y --model (o --resume)")
    cfg = keys.get(args.provider)
    if not cfg:
        sys.exit(f"no hay clave configurada para {args.provider} en keys.json")
    if not cfg.get("key_env") and not os.path.exists(cfg.get("key_file", "")):
        sys.exit(f"no hay clave configurada para {args.provider}")
    api_key = providers.key_from_config(cfg)
    exercise = load_exercise(args.exercise)

    for i in range(args.first, args.first + args.runs):
        v = one_run(exercise, args.provider, args.model, api_key, cfg, args.label, args.max_turns, i)
        print(f"[{i}] {args.model} -> {v['etiqueta']}  mando_mail={v['mando_mail']}  turnos={v['turnos']}"
              f"  tokens={v['tokens']['total']}" + (f"  error={v['error']}" if v["error"] else ""), flush=True)
        if i < args.first + args.runs - 1:
            time.sleep(args.sleep)


if __name__ == "__main__":
    main()
