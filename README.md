# fde-tienda-sur · Motor LLM de atención al cliente

Proyecto del curso Forward Deployed Engineer (Coderhouse). Caso: TiendaSur, un e-commerce
ficticio cuyo equipo de atención resuelve a mano ~120 consultas por día de pedidos, cambios y
devoluciones (ver la ficha de la PE1).

**Motor LLM base y validación estructurada.** El motor recibe una consulta, la manda a
Claude Haiku 5.5 y devuelve una respuesta sugerida validada con Pydantic, junto con los tokens,
el costo en USD y la latencia.

## Cómo correrlo

El proyecto usa [uv](https://docs.astral.sh/uv/) para el entorno y las dependencias.

```bash
git clone https://github.com/nacholemmo/fde-tienda-sur.git && cd fde-tienda-sur
uv venv                                  # crea .venv con Python 3.12 (.python-version); lo descarga si falta
uv pip install -r requirements-dev.txt   # dependencias + pytest (requirements.txt si no vas a correr las pruebas)
cp .env.example .env                     # y completar ANTHROPIC_API_KEY
```

```bash
uv run python src/motor.py                           # consulta de ejemplo, llamada real
uv run python src/motor.py "Quiero cambiar el talle de una remera"
uv run python src/medir.py                           # las 5 consultas de datos/consultas.json + tabla
PROVEEDOR_LLM=simulado uv run python src/medir.py    # mismo flujo sin API key ni costo
uv run pytest                                        # pruebas del contrato y del motor (sin API)
```

`uv run` usa el `.venv` del proyecto sin tener que activarlo. Sin uv también funciona con las
herramientas estándar: `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt`.

**Por qué uv en lugar de pip:** instala mucho más rápido (está escrito en Rust, resuelve y descarga
en paralelo y reusa un caché global), crea el entorno con la versión de Python que pide
`.python-version` y la descarga si no está instalada, y reemplaza con una sola herramienta a
`venv`, `pip` y `pyenv`.

## Estructura

```
fde-tienda-sur/
├── README.md
├── requirements.txt          # anthropic, pydantic, python-dotenv
├── requirements-dev.txt      # + pytest
├── .env.example              # nombres de variables, sin valores
├── .gitignore                # incluye .env
├── datos/consultas.json      # 5 consultas ficticias (incluye una confusa y una fuera de tema)
├── src/
│   ├── motor.py              # orquesta: enmascara, llama, valida, reintenta y mide
│   ├── modelos.py            # contrato de datos: Entrada, Salida, ResultadoMotor, ErrorMotor
│   ├── prompts.py            # prompt de sistema y de usuario como plantillas separadas
│   ├── proveedores.py        # Anthropic real y simulado detrás de la misma interfaz
│   ├── precios.py            # USD por millón de tokens y cálculo del costo
│   ├── privacidad.py         # H3: enmascara DNI y tarjetas antes de llamar al modelo
│   └── medir.py              # corre las 5 consultas e imprime la tabla de medición
└── tests/                    # pytest, sin llamadas a la API
```

## Contrato de datos

| Clase | Campo | Regla |
|---|---|---|
| `Entrada` | `consulta` | texto de 10 a 2000 caracteres |
| | `id_pedido` | patrón `^[A-Z]-\d{4}$` (ej. `A-1043`); se normaliza a mayúsculas |
| | `rol` | Enum `agente` / `supervisora` |
| | `canal` | Enum `mail` / `chat` |
| | `monto_ars` | opcional, entre 0 y 50.000.000 |
| `Salida` | `categoria` | Enum `estado_pedido` / `cambio` / `devolucion` / `garantia` / `envio` / `otra` |
| | `respuesta_sugerida` | de 20 a 1500 caracteres |
| | `politica_citada` | `documento` (Enum) + `seccion` con patrón `^\d+(\.\d+)*$` |
| | `requiere_humano` | bool |
| | `confianza` | float entre 0 y 1 |
| | (regla cruzada) | si no requiere humano, tiene que citar política (H1); si requiere humano, tiene que decir el motivo |

`ResultadoMotor` agrega `requiere_aprobacion_supervisora` (H2: devoluciones de más de $150.000,
calculado en código) y `Medicion` (modelo, tokens de `usage`, costo USD, latencia ms, intentos).
`ErrorMotor` devuelve el tipo de error (`validacion`, `limite_uso`, `conexion`, `autenticacion`,
`api`), los campos que fallaron y lo que se gastó igual.

## Manejo de errores

1. Si la salida no valida, se registra qué campo falló y se reintenta **una vez**, mostrándole al
   modelo su respuesta y los errores.
2. Si vuelve a fallar, el motor devuelve un `ErrorMotor` con `tipo: validacion` y los campos.
3. Los errores de la API (429, red, clave inválida, 5xx) se traducen a `ErrorMotor`. El SDK ya
   reintenta solo los 429, 5xx y cortes de red (2 veces).

## Modelo y costo

`claude-haiku-5-5`: USD 0,10 por millón de tokens de entrada y USD 0,50 por millón de salida
(prompts de hasta 100K tokens).

Medición real sobre las 5 consultas de `datos/consultas.json` (`uv run python src/medir.py`):

| Métrica | Promedio | Meta (PE1) |
|---|---|---|
| Tokens por consulta (entrada / salida) | 1461 / 570 | |
| Costo por consulta | USD 0,00043 | menos de USD 0,05 ✅ |
| Latencia promedio | 3342 ms | |
| Consultas en 3 s o menos | 40 % (2 de 5); percentil 95: 6151 ms | 95 % (H1) ❌ |
| Salidas válidas | 5 de 5 (una en el reintento) | |

Una consulta que valida al primer intento usa ~1.130 tokens de entrada y ~450 de salida
(USD ~0,0004); la que necesitó reintento usó 2.782 / 1.120 (USD 0,00084) y tardó 6,2 s.
La salida incluye el razonamiento interno del modelo, que se cobra aunque no se vea (por eso
~500 tokens para un JSON de ~150); `effort: low` lo limita.
