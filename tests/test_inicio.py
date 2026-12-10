import sys
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/tablero'))
import alertas as alr
import inicio


def _mant():
    return pd.read_csv(ROOT / 'data/clean/mantenimiento.csv')


def test_semaforo_un_estado_por_camion_y_ordenado():
    m = _mant(); corte = alr.fecha_corte(m); al = alr.calcular(m, corte)
    s = inicio.semaforo(m, al, corte)
    assert [f['camion'] for f in sorted(s, key=lambda f: f['camion'])] == sorted(m.camion_id.unique())
    assert all(f['estado'] in inicio.ESTADOS for f in s)
    orden = [inicio._ORDEN[f['estado']] for f in s]
    assert orden == sorted(orden)


def test_semaforo_reglas():
    m = _mant(); corte = alr.fecha_corte(m); al = alr.calcular(m, corte)
    for f in inicio.semaforo(m, al, corte):
        a = al[al.camion_id == f['camion']]
        if (a.severidad == 'Alta').any():
            assert f['estado'] == 'rojo'          # nunca puede ocultarse una alerta alta
        elif (a.severidad == 'Media').any():
            assert f['estado'] == 'amarillo'
        elif f['n90'] == 0:
            assert f['estado'] == 'gris'
        else:
            assert f['estado'] == 'verde'


def test_inicio_coincide_con_alertas_altas():
    m = _mant(); corte = alr.fecha_corte(m); al = alr.calcular(m, corte)
    est = {f['camion']: f['estado'] for f in inicio.semaforo(m, al, corte)}
    for cam in al[al.severidad == 'Alta'].camion_id.unique():
        assert est[cam] == 'rojo'
    assert est['C1'] == 'rojo' and est['C3'] == 'rojo'
