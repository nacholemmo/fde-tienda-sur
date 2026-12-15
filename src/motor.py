"""Motor LLM de TiendaSur: consulta -> modelo -> salida validada + medición.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time

from dotenv import load_dotenv
from pydantic import ValidationError

from modelos import (
    UMBRAL_APROBACION,
    CampoFallido,
    Categoria,
    Entrada,
    ErrorMotor,
    Medicion,
    ResultadoMotor,
    Salida,
    TipoError,
)
from precios import ModeloSinPrecio, calcular_costo
from privacidad import enmascarar
from prompts import REINTENTO_PROMPT, armar_system_prompt, armar_user
from proveedores import ErrorProveedor, Proveedor, crear_proveedor

log = logging.getLogger("motor")

MAX_INTENTOS = 2  # un intento + un reintento


def _limpiar_json(texto: str) -> str:
    """Quita un bloque ```json ... ``` si el modelo lo agregó igual."""
    texto = texto.strip()
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", texto, flags=re.DOTALL)
    return m.group(1) if m else texto


def _campos_fallidos(error: ValidationError) -> list[CampoFallido]:
    return [
        CampoFallido(
            campo=".".join(str(p) for p in err["loc"]) or "(objeto completo)",
            error=err["msg"],
        )
        for err in error.errors()
    ]


def _requiere_aprobacion(entrada: Entrada, salida: Salida) -> bool:
    """H2: la regla del monto se aplica en código, no se le pide al modelo."""
    return (
        salida.categoria == Categoria.devolucion
        and entrada.monto_ars is not None
        and entrada.monto_ars > UMBRAL_APROBACION
    )


def motor(entrada: Entrada, proveedor: Proveedor | None = None) -> ResultadoMotor | ErrorMotor:
    proveedor = proveedor or crear_proveedor()
    system = armar_system_prompt()
    mensajes: list[dict] = [
        {
            "role": "user",
            "content": armar_user(
                consulta=enmascarar(entrada.consulta),  # H3
                id_pedido=entrada.id_pedido,
                canal=entrada.canal.value,
            ),
        }
    ]

    tokens_entrada = tokens_salida = 0
    # El costo se calcula con el modelo que se validó al crear el proveedor; el nombre que
    # devuelve la API (`modelo`) solo se informa en la medición.
    modelo_precio = modelo = proveedor.modelo
    inicio = time.perf_counter()

    def medicion(intentos: int) -> Medicion:
        return Medicion(
            modelo=modelo,
            tokens_entrada=tokens_entrada,
            tokens_salida=tokens_salida,
            costo_usd=round(calcular_costo(modelo_precio, tokens_entrada, tokens_salida), 8),
            latencia_ms=round((time.perf_counter() - inicio) * 1000, 1),
            intentos=intentos,
        )

    fallidos: list[CampoFallido] = []
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            respuesta = proveedor.completar(system, mensajes)
        except ErrorProveedor as e:
            log.error("Error de la API (intento %d): %s", intento, e.mensaje)
            return ErrorMotor(
                tipo=e.tipo,
                mensaje=e.mensaje,
                medicion=medicion(intento) if tokens_entrada else None,
            )

        modelo = respuesta.modelo
        tokens_entrada += respuesta.tokens_entrada
        tokens_salida += respuesta.tokens_salida

        try:
            salida = Salida.model_validate_json(_limpiar_json(respuesta.texto))
        except ValidationError as e:
            fallidos = _campos_fallidos(e)
            log.warning(
                "Salida inválida (intento %d/%d): %s",
                intento,
                MAX_INTENTOS,
                "; ".join(f"{f.campo}: {f.error}" for f in fallidos),
            )
            # Para el reintento se le muestra al modelo su respuesta y qué falló.
            mensajes += [
                {"role": "assistant", "content": respuesta.texto or "(vacío)"},
                {
                    "role": "user",
                    "content": REINTENTO_PROMPT.format(
                        errores="\n".join(f"- {f.campo}: {f.error}" for f in fallidos)
                    ),
                },
            ]
            continue

        return ResultadoMotor(
            salida=salida,
            requiere_aprobacion_supervisora=_requiere_aprobacion(entrada, salida),
            medicion=medicion(intento),
        )

    return ErrorMotor(
        tipo=TipoError.validacion,
        mensaje=f"La salida del modelo no se pudo validar después de {MAX_INTENTOS} intentos",
        campos_fallidos=fallidos,
        medicion=medicion(MAX_INTENTOS),
    )


def main() -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    consulta = " ".join(sys.argv[1:]) or (
        "Hola, me llegó la heladera hace 40 días y quiero devolverla porque no entra en la cocina."
    )
    try:
        entrada = Entrada(consulta=consulta, id_pedido="A-1043", monto_ars=890000)
    except ValidationError as e:
        print(json.dumps({"ok": False, "tipo": "entrada_invalida", "errores": e.errors()}, default=str, indent=2))
        return 2

    try:
        proveedor = crear_proveedor()
    except ModeloSinPrecio as e:
        print(json.dumps({"ok": False, "tipo": "configuracion", "mensaje": str(e)}, ensure_ascii=False, indent=2))
        return 2

    resultado = motor(entrada, proveedor)
    print(resultado.model_dump_json(indent=2))
    return 0 if resultado.ok else 1


if __name__ == "__main__":
    sys.exit(main())
