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


def test_semaforo_coherente_con_alertas():
    m = _mant(); corte = alr.fecha_corte(m); al = alr.calcular(m, corte)
    for f in inicio.semaforo(m, al, corte):
        sev = set(al[al.camion_id == f['camion']].severidad)
        assert (f['estado'] == 'rojo') == ('Alta' in sev)
        assert (f['estado'] == 'amarillo') == ('Alta' not in sev and 'Media' in sev)
        assert (f['estado'] == 'verde') == (not ({'Alta', 'Media'} & sev))
