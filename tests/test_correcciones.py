"""Pruebas de las correcciones de revisión (cifras que ya cuadraban, filtros, sesión y textos)."""
import re, sys, time
from pathlib import Path
from datetime import date
import pandas as pd
from streamlit.testing.v1 import AppTest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services/tablero'))
import acceso, core, figures
APP = str(ROOT / 'services/tablero/app.py')
M = pd.read_csv(ROOT / 'data/clean/mantenimiento.csv')


def ir(a, sec):
    a.session_state['nav'] = sec
    return a.run()


def test_cifras_por_defecto():
    k = core.resumen(M)
    assert (k['intervenciones'], k['con_monto'], round(k['gasto_mxn']), round(k['promedio_mxn']), k['reincidencias']) == (257, 75, 928832, 12384, 69)
    assert round(k['pct_reincidencia'], 1) == 26.8 and round(k['pct_con_monto']) == 29
    comp = figures.views(M)[1]['componentes']
    assert comp.iloc[0].componente.startswith('Cabeza') and round(comp.iloc[0].costo_mxn) == 281538
    assert round(100 * comp.iloc[0].costo_mxn / comp.costo_mxn.sum()) == 30


def test_cifras_c5():
    m = M[M.camion_id == 'C5']
    k = core.resumen(m)
    assert (k['intervenciones'], k['con_monto'], round(k['gasto_mxn']), round(k['promedio_mxn']), k['reincidencias']) == (57, 23, 294758, 12816, 20)
    assert round(k['pct_reincidencia'], 1) == 35.1
    comp = figures.views(m)[1]['componentes']
    assert round(comp.iloc[0].costo_mxn) == 170188 and round(100 * comp.iloc[0].costo_mxn / comp.costo_mxn.sum()) == 58


def test_filtro_sistema_misma_base():
    for sistema in ['Llantas', 'Motor', 'A/C y eléctrico']:
        m = M[M.sistema == sistema]
        k = core.resumen(m)
        aux = figures.views(m)[1]
        comp = aux['componentes']
        assert abs(comp.costo_mxn.sum() - k['gasto_mxn']) < 0.01          # gráfica = "Gasto registrado"
        if len(comp):
            assert abs(k['promedio_mxn'] - k['gasto_mxn'] / k['con_monto']) < 0.01
            pct = 100 * comp.iloc[0].costo_mxn / k['gasto_mxn']            # el texto usa la misma base
            assert 0 < pct <= 100


def test_formato_montos_chicos():
    assert figures.fmt_monto(0) == '$0' and figures.fmt_monto(233.33) == '$233' and figures.fmt_monto(281538) == '$282 mil'


def test_token_de_sesion():
    t = {'carlos': acceso.hash_clave('clave-larga-123')}
    tok = acceso.emitir('Carlos', t)
    assert acceso.validar(tok, t) == 'carlos'
    assert acceso.validar(tok, t, ahora=time.time() + (acceso.HORAS_SESION + 1) * 3600) is None   # vence al cumplirse la vigencia
    assert acceso.validar(tok[:-1] + ('0' if tok[-1] != '0' else '1'), t) is None   # firma alterada
    assert acceso.validar(tok.replace('carlos', 'admin', 1), t) is None
    assert acceso.validar(None, t) is None and acceso.validar('basura', t) is None
    assert acceso.validar(tok, {'otro': t['carlos']}) is None                       # la cuenta ya no existe
    assert 'clave-larga-123' not in tok


def test_login_campos_vacios(monkeypatch):
    monkeypatch.setenv('MINETRAC_USUARIOS', 'carlos:' + acceso.hash_clave('clave-larga-123'))
    a = AppTest.from_file(APP, default_timeout=60).run()
    next(b for b in a.button if b.label == 'Entrar').click().run()
    assert any('Escribe tu usuario y contraseña' in e.value for e in a.error)
    assert len(a.metric) == 0


def test_restablecer_filtros_y_alertas():
    a = AppTest.from_file(APP, default_timeout=60).run()
    a.multiselect(key='trucks').set_value(['C5']).run()
    assert a.session_state['alert_trucks'] == ['C5']                   # el filtro lateral alimenta Alertas
    a.selectbox(key='system').set_value('Llantas').run()
    a.date_input(key='period_ini').set_value(date(2025, 1, 1)).run()
    a.date_input(key='period_fin').set_value(date(2025, 6, 30)).run()
    a.checkbox(key='include_undated').set_value(False).run()
    ir(a, 'Alertas y reportes')
    a.multiselect(key='alert_sev').set_value(['Info']).run()
    assert a.session_state['nav'] == 'Alertas y reportes'
    next(b for b in a.button if b.label == 'Restablecer filtros').click().run()
    assert a.multiselect(key='trucks').value == [] and a.selectbox(key='system').value == 'Todos los sistemas'
    assert a.checkbox(key='include_undated').value is True
    assert (a.date_input(key='period_ini').value, a.date_input(key='period_fin').value) == (date(2023, 8, 4), date(2026, 10, 14))
    assert a.multiselect(key='alert_sev').value == ['Alta', 'Media'] and a.multiselect(key='alert_trucks').value == []
    assert any('Flota completa' in m.value for m in a.markdown)
    assert a.session_state['nav'] == 'Alertas y reportes'              # no salta a otra sección


def test_sigue_en_la_seccion_al_cambiar_controles():
    a = AppTest.from_file(APP, default_timeout=60).run()
    ir(a, 'Alertas y reportes')
    a.multiselect(key='alert_trucks').set_value(['C3']).run()
    assert a.session_state['nav'] == 'Alertas y reportes' and not a.exception
    ir(a, 'Qué esperar')
    a.select_slider(key='suavizado').set_value(8).run()
    assert a.session_state['nav'] == 'Qué esperar' and not a.exception
    a.slider(key='horizonte').set_value(1).run()
    assert not a.exception
    ir(a, 'Alertas y reportes')
    assert a.multiselect(key='alert_trucks').value == ['C3']           # el filtro se conserva al volver


def test_un_camion_textos_en_singular_y_contadores():
    a = AppTest.from_file(APP, default_timeout=60).run()
    a.multiselect(key='trucks').set_value(['C5']).run()
    txt = ' '.join(m.value for m in a.markdown)
    assert 'C5</b> tiene 57 intervenciones' in txt and 'en 1 camión' in txt and '1 camiones' not in txt
    ir(a, 'Gastos')
    txt = ' '.join(m.value for m in a.markdown)
    assert 'En C5, 20 repeticiones' in txt
    ir(a, 'Alertas y reportes')
    cont = [m.value for m in a.markdown if m.value.startswith('<div class="mt-sev ')]
    assert 'estos camiones: C5' in ' '.join(c.value for c in a.caption)
    assert [int(re.search(r'<b>(\d+)</b>', c).group(1)) for c in cont] == [1, 2, 0]   # C5: 1 alta, 2 medias (la flota: 7, 8, 3)


def test_periodo_invertido():
    a = AppTest.from_file(APP, default_timeout=60).run()
    a.date_input(key='period_ini').set_value(date(2026, 1, 1)).run()
    a.date_input(key='period_fin').set_value(date(2025, 1, 1)).run()
    assert any('posterior a la fecha final' in w.value for w in a.warning)
    assert a.metric[0].value not in ('0', '')      # se aplican las fechas intercambiadas


def test_prediccion_total_y_promedio_coherentes():
    a = AppTest.from_file(APP, default_timeout=60).run()
    ir(a, 'Qué esperar')
    tot = float(next(m for m in a.metric if m.label == 'Intervenciones esperadas').value)
    prom = float(next(m for m in a.metric if m.label == 'Promedio por semana').value)
    assert abs(tot / a.slider(key='horizonte').value - prom) < 0.01


def test_tabla_condicion_legible_y_flota():
    a = AppTest.from_file(APP, default_timeout=60).run()
    ir(a, 'Más'); a.session_state['nav2'] = 'Tabla de datos'; a.run()
    df = a.dataframe[0].value
    assert set(df['Condición'].dropna()) <= {'No especificada', 'Reparada', 'Nueva'}
    ir(a, 'Mis camiones')
    f = a.dataframe[0].value
    assert list(f['Camión']) == [f'C{i}' for i in range(1, 8)] and 'Modelo' in f.columns


def test_recarga_avisa(monkeypatch):
    a = AppTest.from_file(APP, default_timeout=60).run()
    next(b for b in a.button if b.label == 'Recargar datos').click().run()
    assert any('Datos actualizados:' in t.value for t in a.toast)


def test_tabla_monto_sin_none_y_texto_reparaciones():
    a = AppTest.from_file(APP, default_timeout=60).run()
    a.multiselect(key='trucks').set_value(['C5']).run()
    ir(a, 'Reparaciones')
    assert any('del camión C5' in c.value for c in a.caption)
    assert not any('; Nos falta' in c.value for c in a.caption)


def test_ejes_de_fecha_en_espanol():
    fig = figures.views(M)[0][3][1]
    textos = list(fig.layout.xaxis.ticktext)
    assert textos and all(t.split()[0] in figures.MESES_ES for t in textos)
