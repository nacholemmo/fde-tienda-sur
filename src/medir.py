"""Corre el motor sobre las 5 consultas de datos/consultas.json e imprime la tabla de medición.
"""

from __future__ import annotations

import json
import logging
import math
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from modelos import Entrada
from motor import motor
from precios import ModeloSinPrecio
from proveedores import crear_proveedor

RAIZ = Path(__file__).resolve().parent.parent
META_COSTO_USD = 0.05  # KPI técnico de la PE1: menos de USD 0,05 por consulta
# Criterio de la H1: la respuesta aparece en 3 s o menos en el 95 % de las consultas.
META_LATENCIA_MS = 3000
META_PORCENTAJE = 95


def percentil(valores: list[float], p: float) -> float:
    """Percentil por rango más cercano: el menor valor que deja al menos p % de los datos por debajo o igual.

    Con 5 consultas, el percentil 95 es la más lenta: hace falta una muestra más grande para
    que se separe del máximo.
    """
    ordenados = sorted(valores)
    return ordenados[max(math.ceil(p / 100 * len(ordenados)), 1) - 1]


def porcentaje_hasta(valores: list[float], limite: float) -> float:
    """Porcentaje de valores menores o iguales al límite."""
    return 100 * sum(1 for v in valores if v <= limite) / len(valores)



def main() -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    casos = json.loads((RAIZ / "datos" / "consultas.json").read_text(encoding="utf-8"))
    try:
        proveedor = crear_proveedor()
    except ModeloSinPrecio as e:
        print(f"Error de configuración: {e}")
        return 2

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

    latencias = [f["latencia"] for f in filas if f["intentos"]]  # sin las que fallaron antes de llamar
    if latencias:
        bajo_meta = porcentaje_hasta(latencias, META_LATENCIA_MS)
        p95 = percentil(latencias, META_PORCENTAJE)
        estado = "cumple" if bajo_meta >= META_PORCENTAJE else "NO cumple"
        print(
            f"Latencia: {bajo_meta:.0f} % de las consultas en {META_LATENCIA_MS / 1000:.0f} s o menos "
            f"(meta {META_PORCENTAJE} %); percentil {META_PORCENTAJE}: {p95:.0f} ms. {estado.capitalize()}."
        )

    salida = RAIZ / "resultados" / f"medicion_{datetime.now():%Y%m%d_%H%M%S}.json"
    salida.parent.mkdir(exist_ok=True)
    salida.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Detalle guardado en {salida.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
