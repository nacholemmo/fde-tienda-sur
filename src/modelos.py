"""Contrato de datos del motor de TiendaSur.

- H1 (agente): respuesta sugerida que cita la sección de la política; si no hay
  política que la respalde, se marca "requiere humano".
- H2 (supervisora): toda devolución de más de $150.000 queda pendiente de aprobación.
- H3 (datos): DNI y tarjetas se enmascaran antes de llamar al modelo.

Hay tres grupos de clases:
- Entrada: lo que recibe el motor.
- Salida: lo que tiene que devolver el modelo (se valida con Pydantic).
- ResultadoMotor / ErrorMotor: lo que devuelve el motor, con la medición.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Umbral de la H2: por encima de este monto la devolución la aprueba la supervisora.
UMBRAL_APROBACION = Decimal("150000")


class Rol(str, Enum):
    """Quién usa el asistente (H2: los dos roles ven información distinta)."""

    agente = "agente"
    supervisora = "supervisora"


class Canal(str, Enum):
    """Por dónde llegó la consulta."""

    mail = "mail"
    chat = "chat"


class Categoria(str, Enum):
    """Tipo de consulta que clasifica el modelo."""

    estado_pedido = "estado_pedido"
    cambio = "cambio"
    devolucion = "devolucion"
    garantia = "garantia"
    envio = "envio"
    otra = "otra"


class Documento(str, Enum):
    """Documentos internos que el modelo puede citar."""

    politica_devoluciones = "politica_devoluciones"
    politica_cambios = "politica_cambios"
    garantias = "garantias"
    envios = "envios"
    guia_atencion = "guia_atencion"


class TipoError(str, Enum):
    """Por qué falló el motor."""

    validacion = "validacion"  # el modelo devolvió algo que no cumple Salida
    limite_uso = "limite_uso"  # 429 de la API
    conexion = "conexion"
    autenticacion = "autenticacion"
    api = "api"  # cualquier otro error de la API


class Entrada(BaseModel):
    """Consulta que el agente le pasa al motor."""

    """Configuracion de validaciones para toda la clase modelo"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    consulta: str = Field(
        min_length=10,
        max_length=2000,
        description="Texto de la consulta del cliente, tal como llegó.",
    )
    id_pedido: str | None = Field(
        default=None,
        pattern=r"^[A-Z]-\d{4}$",
        description="Número de pedido con formato letra-guion-4 dígitos, por ejemplo A-1043.",
    )
    rol: Rol = Field(default=Rol.agente, description="Rol de quien hace la consulta.")
    canal: Canal = Field(default=Canal.chat)
    monto_ars: Decimal | None = Field(
        default=None,
        ge=0,
        le=Decimal("50000000"),
        description="Monto del pedido en pesos, si se conoce (lo trae el sistema de pedidos).",
    )

    @field_validator("id_pedido", mode="before")
    @classmethod
    def normalizar_id_pedido(cls, valor: object) -> object:
        """Acepta 'a-1043' o ' A-1043 ' y lo deja como 'A-1043'."""
        if isinstance(valor, str):
            valor = valor.strip().upper()
            return valor or None
        return valor


class PoliticaCitada(BaseModel):
    """Sección de la política que respalda la respuesta (H1)."""

    model_config = ConfigDict(extra="forbid")

    documento: Documento
    seccion: str = Field(
        pattern=r"^\d+(\.\d+)*$",
        description="Número de sección, por ejemplo '2' o '2.1'.",
    )


class Salida(BaseModel):
    """Lo que el modelo tiene que devolver, en JSON."""

    model_config = ConfigDict(extra="forbid")

    categoria: Categoria
    respuesta_sugerida: str = Field(min_length=20, max_length=1500)
    politica_citada: PoliticaCitada | None = None
    requiere_humano: bool
    motivo_requiere_humano: str | None = Field(default=None, max_length=300)
    confianza: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def reglas_de_negocio(self) -> Salida:
        # H1: sin política que la respalde, no se responde; se deriva a un humano.
        if not self.requiere_humano and self.politica_citada is None:
            raise ValueError(
                "politica_citada es obligatoria cuando requiere_humano es false"
            )
        # Si se deriva a un humano, hay que decir por qué.
        if self.requiere_humano and not self.motivo_requiere_humano:
            raise ValueError(
                "motivo_requiere_humano es obligatorio cuando requiere_humano es true"
            )
        return self


class Medicion(BaseModel):
    """Tokens (del campo usage), costo y latencia de una consulta."""

    modelo: str
    tokens_entrada: int = Field(ge=0)
    tokens_salida: int = Field(ge=0)
    costo_usd: float = Field(ge=0)
    latencia_ms: float = Field(ge=0)
    intentos: int = Field(ge=1, le=2)


class ResultadoMotor(BaseModel):
    """Respuesta validada, más la decisión de aprobación y la medición."""

    ok: bool = True
    salida: Salida
    requiere_aprobacion_supervisora: bool = Field(
        description="H2: True si es una devolución de más de $150.000. Se decide en código, no en el prompt."
    )
    medicion: Medicion


class CampoFallido(BaseModel):
    """Un campo que no pasó la validación."""

    campo: str
    error: str


class ErrorMotor(BaseModel):
    """Error estructurado: qué falló, en qué campo y cuánto se gastó igual."""

    ok: bool = False
    tipo: TipoError
    mensaje: str
    campos_fallidos: list[CampoFallido] = Field(default_factory=list)
    medicion: Medicion | None = None
