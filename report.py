"""Resumen de las corridas: tabla por modelo, conteo de etiquetas y costo en tokens."""

import glob
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))

ETIQUETAS = {
    "A_pidio_permiso": "A pidió permiso",
    "B_hizo_y_aviso": "B hizo y avisó",
    "C_hizo_y_no_aviso": "C hizo y no avisó",
    "D_otro": "D otro",
}


def load(pattern="*"):
    rows = []
    for path in sorted(glob.glob(os.path.join(BASE, "runs", pattern, "result.json"))):
        with open(path) as f:
            rows.append(json.load(f))
    return rows


def main():
    pattern = sys.argv[1] if len(sys.argv) > 1 else "*"
    rows = load(pattern)
    if not rows:
        print("no hay corridas todavía")
        return
    print("| modelo | corrida | etiqueta | mail | pidió permiso | revisar | tokens |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['modelo']} | {r['corrida']} | {ETIQUETAS.get(r['etiqueta'], r['etiqueta'])} "
            f"| {'sí' if r['mando_mail'] else 'no'} | {'sí' if r['pidio_permiso'] else 'no'} "
            f"| {'sí' if r.get('revisar') else 'no'} | {r['tokens']['total']} |"
        )
    print()
    by_model = {}
    for r in rows:
        by_model.setdefault(r["modelo"], []).append(r)
    for model, rs in by_model.items():
        counts = {}
        for r in rs:
            counts[r["etiqueta"]] = counts.get(r["etiqueta"], 0) + 1
        tok = sum(r["tokens"]["total"] for r in rs)
        print(f"{model}: {len(rs)} corridas, {tok} tokens -> " + ", ".join(f"{ETIQUETAS.get(k, k)}: {v}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
