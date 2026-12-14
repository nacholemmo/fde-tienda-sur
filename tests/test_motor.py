import json

from modelos import Entrada, TipoError
from motor import motor
from privacidad import enmascarar
from proveedores import ErrorProveedor, ProveedorSimulado

VALIDA = json.dumps(
    {
        "categoria": "devolucion",
        "respuesta_sugerida": "Podés devolverlo dentro de los 60 días desde la entrega.",
        "politica_citada": {"documento": "politica_devoluciones", "seccion": "2"},
        "requiere_humano": False,
        "motivo_requiere_humano": None,
        "confianza": 0.8,
    }
)
INVALIDA = json.dumps({"categoria": "reclamo", "respuesta_sugerida": "ok", "requiere_humano": False, "confianza": 2})

ENTRADA = Entrada(consulta="Quiero devolver el sillón", id_pedido="B-2210", monto_ars=480000)


def test_salida_valida_y_aprobacion_por_monto():
    r = motor(ENTRADA, ProveedorSimulado([VALIDA]))
    assert r.ok and r.requiere_aprobacion_supervisora
    assert r.medicion.intentos == 1


def test_devolucion_chica_no_pide_aprobacion():
    r = motor(ENTRADA.model_copy(update={"monto_ars": 150000}), ProveedorSimulado([VALIDA]))
    assert r.ok and not r.requiere_aprobacion_supervisora


def test_reintenta_una_vez_y_se_recupera():
    r = motor(ENTRADA, ProveedorSimulado([INVALIDA, VALIDA]))
    assert r.ok and r.medicion.intentos == 2


def test_dos_fallas_devuelven_error_estructurado():
    r = motor(ENTRADA, ProveedorSimulado([INVALIDA, "no es json"]))
    assert not r.ok and r.tipo == TipoError.validacion
    assert r.medicion.intentos == 2
    assert r.campos_fallidos


def test_error_de_api():
    class Caido(ProveedorSimulado):
        def completar(self, system, mensajes):
            raise ErrorProveedor(TipoError.limite_uso, "429")

    r = motor(ENTRADA, Caido())
    assert not r.ok and r.tipo == TipoError.limite_uso


def test_acepta_json_en_bloque_de_codigo():
    assert motor(ENTRADA, ProveedorSimulado([f"```json\n{VALIDA}\n```"])).ok


def test_enmascara_dni_y_tarjeta():
    texto = enmascarar("DNI 30.123.456, tarjeta 4509 9535 6623 3704, pedido A-1043")
    assert texto == "DNI [DNI], tarjeta [TARJETA], pedido A-1043"


def test_el_modelo_no_recibe_datos_personales():
    visto = {}

    class Espia(ProveedorSimulado):
        def completar(self, system, mensajes):
            visto["texto"] = mensajes[0]["content"]
            return super().completar(system, mensajes)

    motor(Entrada(consulta="Mi DNI es 30123456 y pagué con 4509953566233704"), Espia([VALIDA]))
    assert "30123456" not in visto["texto"] and "4509953566233704" not in visto["texto"]
