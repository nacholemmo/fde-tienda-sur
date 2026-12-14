# fde-tienda-sur · Motor LLM de atención al cliente

Proyecto del curso Forward Deployed Engineer (Coderhouse). Caso: TiendaSur, un e-commerce
ficticio cuyo equipo de atención resuelve a mano ~120 consultas por día de pedidos, cambios y
devoluciones (ver la ficha de la PE1).

**Motor LLM base y validación estructurada.** El motor recibe una consulta, la manda a
Claude Haiku 5.5 y devuelve una respuesta sugerida validada con Pydantic, junto con los tokens,
el costo en USD y la latencia.

## Cómo correrlo

```bash
git clone <url-del-repo> fde-tienda-sur && cd fde-tienda-sur
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # o requirements-dev.txt para correr las pruebas
cp .env.example .env                     # y completar ANTHROPIC_API_KEY
```

```bash
python src/motor.py                                  # consulta de ejemplo, llamada real
python src/motor.py "Quiero cambiar el talle de una remera"
python src/medir.py                                  # las 5 consultas de datos/consultas.json + tabla
PROVEEDOR_LLM=simulado python src/medir.py           # mismo flujo sin API key ni costo
pytest                                               # pruebas del contrato y del motor (sin API)
```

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
(prompts de hasta 100K tokens). Con ~650 tokens de entrada y ~300 de salida por consulta, cada
consulta cuesta del orden de USD 0,0002, muy por debajo de la meta de la PE1 (USD 0,05).
`effort: low` limita el razonamiento interno del modelo, que cuenta como tokens de salida.
