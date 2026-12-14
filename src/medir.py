"""Corre el motor sobre las 5 consultas de datos/consultas.json e imprime la tabla de medición.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from modelos import Entrada
from motor import motor
from proveedores import crear_proveedor

RAIZ = Path(__file__).resolve().parent.parent
META_COSTO_USD = 0.05  # KPI técnico de la PE1: menos de USD 0,05 por consulta


def main() -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    casos = json.loads((RAIZ / "datos" / "consultas.json").read_text(encoding="utf-8"))
    proveedor = crear_proveedor()

    filas, resultados = [], []
    for caso in casos:
        resultado = motor(Entrada(**caso["entrada"]), proveedor)
        resultados.append({"nombre": caso["nombre"], **resultado.model_dump(mode="json")})
        m = resultado.medicion
        filas.append(
            {
                "consulta": caso["nombre"],
                "valido": "sí" if resultado.ok else f"no ({resultado.tipo.value})",
                "tokens": f"{m.tokens_entrada} / {m.tokens_salida}" if m else "-",
                "costo": m.costo_usd if m else 0.0,
                "latencia": m.latencia_ms if m else 0.0,
                "intentos": m.intentos if m else 0,
            }
        )

    print("\n| Consulta | ¿Validó? | Tokens (entrada / salida) | Costo USD | Latencia ms | Intentos |")
    print("|---|---|---|---|---|---|")
    for f in filas:
        print(f"| {f['consulta']} | {f['valido']} | {f['tokens']} | {f['costo']:.6f} | {f['latencia']:.0f} | {f['intentos']} |")
    n = len(filas)
    costo_prom = sum(f["costo"] for f in filas) / n
    latencia_prom = sum(f["latencia"] for f in filas) / n
    validas = sum(1 for r in resultados if r["ok"])
    print(f"| **Promedio** | {validas}/{n} | | {costo_prom:.6f} | {latencia_prom:.0f} | |")
    estado = "cumple" if costo_prom < META_COSTO_USD else "NO cumple"
    print(f"\nCosto promedio USD {costo_prom:.6f} vs meta USD {META_COSTO_USD}: {estado}.")

    salida = RAIZ / "resultados" / f"medicion_{datetime.now():%Y%m%d_%H%M%S}.json"
    salida.parent.mkdir(exist_ok=True)
    salida.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Detalle guardado en {salida.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
