import pytest

from medir import percentil, porcentaje_hasta

# Latencias reales de la medición de la PE2 (ms)
LATENCIAS = [3050, 2501, 3369, 6151, 1638]


def test_porcentaje_bajo_la_meta():
    assert porcentaje_hasta(LATENCIAS, 3000) == 40


def test_percentil_95_con_5_consultas_es_la_mas_lenta():
    assert percentil(LATENCIAS, 95) == 6151


@pytest.mark.parametrize("p, esperado", [(20, 1638), (50, 3050), (80, 3369), (100, 6151)])
def test_percentil_rango_mas_cercano(p, esperado):
    assert percentil(LATENCIAS, p) == esperado
