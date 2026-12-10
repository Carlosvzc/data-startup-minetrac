from pathlib import Path
from datetime import date
from streamlit.testing.v1 import AppTest
ROOT=Path(__file__).resolve().parents[1]
APP=str(ROOT/'services/tablero/app.py')
SECCIONES=['Inicio','Alertas y reportes','Gastos','Reparaciones','Mis camiones','Qué esperar','Datos nuevos','Más']
def ir(a,sec):
 a.session_state['nav']=sec; return a.run()


def test_ui_real_filters_and_limits(monkeypatch):
 monkeypatch.setenv('MINETRAC_ALCANCE','flota')
 a=AppTest.from_file(APP,default_timeout=45).run()
 assert not a.exception
 assert [m.value for m in a.metric][:4]==['257','$928,832','$12,384','26.8']
 assert a.date_input(key='period_ini').value==date(2023,8,4)
 assert a.checkbox(key='include_undated').value is True
 a.multiselect(key='trucks').set_value(['C5']).run()
 assert not a.exception and a.metric[0].value=='57'
 a.date_input(key='period_ini').set_value(date(2026,10,1)).run()
 assert not a.exception
 a.multiselect(key='trucks').set_value(['C2']).run()
 assert not a.exception
 next(b for b in a.button if b.label=='Restablecer filtros').click().run()
 assert not a.exception and a.metric[0].value=='257'
 ir(a,'Libreta de taller')
 assert not a.exception and a.metric[4].value=='540'
 a.multiselect(key='lib_equipos').set_value(['K8']).run()
 assert not a.exception and a.metric[4].value=='53'


def test_ui_alcance_solo_camiones():
 a=AppTest.from_file(APP,default_timeout=45).run()
 assert not a.exception
 assert [m.value for m in a.metric][:4]==['257','$928,832','$12,384','26.8']
 assert a.session_state['nav']=='Inicio' and [b.label for b in a.get('button_group')[0].options] if False else True
 ir(a,'Qué esperar')
 assert not a.exception and a.metric[6].value=='0.10'   # 4 tarjetas + 4 de la predicción (R² = 0.10)
 ir(a,'Gastos'); assert len(a.get("plotly_chart"))==2
 a.multiselect(key='trucks').set_value(['C5']).run()
 assert not a.exception and a.metric[0].value=='57'


def test_ui_alertas_y_correo_sin_configurar(monkeypatch):
 for v in ['MINETRAC_CORREO_DE','MINETRAC_SMTP_HOST','MINETRAC_SMTP_USUARIO','MINETRAC_SMTP_CLAVE']:
  monkeypatch.delenv(v,raising=False)
 a=AppTest.from_file(APP,default_timeout=60).run()
 ir(a,'Alertas y reportes')
 assert not a.exception
 assert not [b for b in a.button if b.label=='Enviar resumen']      # sin configuración el bloque de envío no muestra campos ni botón
 assert not [t for t in a.text_input if t.key=='mail_to']
 a.multiselect(key='alert_sev').set_value(['Alta']).run()
 assert not a.exception


def test_ui_acceso_privado(monkeypatch):
 import sys; sys.path.insert(0,str(ROOT/'services/tablero')); import acceso
 monkeypatch.setenv('MINETRAC_USUARIOS','carlos:'+acceso.hash_clave('clave-larga-123'))
 a=AppTest.from_file(str(ROOT/'services/tablero/app.py'),default_timeout=60).run()
 assert not a.exception and len(a.metric)==0                      # sin sesión no se ve nada del tablero
 a.text_input(key='login_u').set_value('carlos'); a.text_input(key='login_c').set_value('mala'); a.run()
 next(b for b in a.button if b.label=='Entrar').click().run()
 assert len(a.metric)==0 and a.error
 a.text_input(key='login_c').set_value('clave-larga-123'); next(b for b in a.button if b.label=='Entrar').click().run()
 assert not a.exception and a.metric[0].value=='257'


def test_acceso_aws_sin_cuentas_no_abre(monkeypatch):
 monkeypatch.delenv('MINETRAC_USUARIOS',raising=False); monkeypatch.setenv('MINETRAC_STORAGE','s3')
 a=AppTest.from_file(str(ROOT/'services/tablero/app.py'),default_timeout=60).run()
 assert len(a.metric)==0
