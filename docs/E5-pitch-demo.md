# E5 · Pitch, demo en vivo, Plan B y preguntas

MineTrac · Máquinas Centella · Equipo: Carlos Alejandro Vizcaino Anguiano y Diego Reyes Natilla

Este documento es el guion de trabajo del Demo Day: pitch de 7 minutos, flujo de la demo, plan B en video y preguntas probables del jurado. Los números salen de `docs/E5-manual-tecnico.md`, `docs/E3-modelos.md` y `docs/E4-auditoria.md`.

## 1. Pitch de 7 minutos

| Tiempo | Quién | Qué se dice |
|---|---|---|
| 0:00 a 1:30 | Diego | **Problema.** «Máquinas Centella renta y opera maquinaria para minería. Sus 7 camiones se reparan todo el año y el registro vive en una libreta a mano. Nadie sabe con certeza qué componente se lleva el gasto, qué camión se repite ni cuándo toca el siguiente servicio. Capturamos lo que sí existe: 257 intervenciones y $928,832 pesos con monto anotado, y 182 intervenciones sin monto. Lo que cuesta no es solo la refacción: es el camión parado.» |
| 1:30 a 3:30 | Carlos | **Demo en vivo** (sección 2). Se sube un archivo con eventos nuevos, el sistema rechaza lo que viene mal y el tablero lo muestra en segundos. Después se abre la vista general y se toca una barra para filtrar. |
| 3:30 a 4:30 | Carlos | **Arquitectura y modelos.** «La API recibe el archivo y lo manda a una cola; un worker lo limpia con reglas con pruebas automáticas y lo guarda en PostgreSQL. Un modelo ARIMA(0,1,1) pronostica las intervenciones por semana y cuatro clasificadores estiman si un sistema vuelve a fallar en 30 días. Todo corre en AWS.» |
| 4:30 a 5:30 | Diego | **Seguridad y validación honesta.** «Solo el puerto 443 está abierto, el cifrado usa una llave KMS propia, y no hay contraseñas en Git. En validación, ARIMA mejora al modelo ingenuo entre 16 % y 21 %; la red recurrente salió peor y lo reportamos tal cual, porque 132 semanas no alcanzan para una red. Y Trivy nos dejó hallazgos que declaramos con su plan.» |
| 5:30 a 7:00 | Carlos | **Costos y margen.** «Con 1 cliente la nube cuesta unos $271 al mes; con 10, $930; con 100, $7,570, es decir, unos $76 por cliente. A $1,990 mensuales por cliente el margen sobre la nube va de 86 % a 96 %. No incluye soporte ni captura de datos, y ahí está el trabajo real del negocio.» Cierre: «Lo que sigue es capturar las horas trabajadas y sumar el resto de la flota.» |

Consejos: ensayar con cronómetro; si se va a pasar de 7:00, recortar la parte de arquitectura, no la de costos (vale 20 pts).

## 2. Demo en vivo: paso a paso

**Antes (30 minutos antes).**
1. Encender la instancia `i-081fa473088bece22` y comprobar la IP pública (cambia si estuvo apagada). Abrir `https://<IP>` e iniciar sesión; aceptar el aviso del certificado autofirmado.
2. Ejecutar una vez en CloudShell `bash e5_demo_vivo.sh` (paquete `minetrac_e5.zip`): conecta el tablero a la base de ingesta y agrega la pestaña **Ingesta en vivo**. Si la pestaña dice que no hay base conectada, ese paso no se hizo.
3. Subir `demo_en_vivo.csv` a CloudShell (Actions > Upload file) y probar el flujo completo una vez.

**En vivo.**
1. En el navegador, abrir la pestaña **Ingesta en vivo**: debe mostrar el número actual de eventos.
2. En CloudShell:
```
KEY=$(aws secretsmanager get-secret-value --secret-id minetrac/api-key --query SecretString --output text)
IP=<IP pública>
curl -sk -H "X-API-Key: $KEY" -F "archivo=@demo_en_vivo.csv" https://$IP/api/ingesta
curl -sk -H "X-API-Key: $KEY" https://$IP/api/jobs/<id que regresó el comando anterior>
```
3. El archivo trae 11 filas: 8 entran y 3 se rechazan (un equipo inválido, una fecha futura y un duplicado). En la pestaña, en 5 segundos suben los contadores y aparece el archivo con sus filas limpias y rechazadas.
4. Abrir **Vista general** y tocar una barra de la gráfica para filtrar. Mostrar **Predicción**.

**Qué decir si algo falla.** Pasar al video del Plan B sin disculparse de más. Con el Plan B se pierde la mitad del puntaje de la demo, pero evita un cero.

## 3. Plan B: video pregrabado (lo graba Carlos)

Alta resolución, 3 a 4 minutos, con voz. Escenas:
1. Pantalla de inicio de sesión y entrada al tablero por HTTPS.
2. Pestaña **Ingesta en vivo** con los contadores antes de subir.
3. CloudShell: el `curl` de subida y la consulta del job (`listo`, 8 limpias y 3 rechazadas).
4. De vuelta en el tablero: contadores actualizados.
5. Vista general (filtro), Alertas, Predicción.
6. Consola de AWS: grupo de seguridad con solo el 443 y el bucket con cifrado KMS.

Sugerencia: grabarlo con la grabadora de pantalla de Windows (Win + Alt + R) y guardarlo en el drive del equipo.

## 4. Preguntas probables del jurado (ambos deben poder responder)

1. **¿Por qué ARIMA(0,1,1)?** Probamos 32 combinaciones; tiene AIC a un punto del mejor, el BIC más bajo y residuos sin autocorrelación. Es el más simple.
2. **¿Su modelo de verdad supera al ingenuo?** Sí, entre 16 % y 21 % en MAE con walk-forward. A 4 semanas la diferencia es significativa (p = 0.022); a 1 semana está en el límite (p = 0.052), y contra el promedio de 4 semanas la ventaja es menor.
3. **¿Por qué la GRU salió peor?** Pocos datos: 132 semanas de conteos pequeños. Un modelo estadístico simple aprovecha mejor ese tamaño. Lo reportamos sin esconderlo.
4. **¿Qué significa R² de 0.10 en la regresión?** El modelo explica poco de la variación semanal; sirve para ver la tendencia (+0.012 intervenciones por semana), no para predecir con precisión.
5. **¿Por qué semanal y no diario?** Con 257 intervenciones, los días con cero dominan. Semanal da una serie más estable.
6. **¿Qué hace el worker si falla?** Reintenta hasta 3 veces y manda el mensaje a la cola de mensajes muertos; el procesamiento es idempotente, no duplica.
7. **¿Cómo protegen la API?** Encabezado `X-API-Key` comparado en tiempo constante; en AWS, si no hay clave configurada, responde 503. Solo el puerto 443 está abierto.
8. **¿Cómo manejan los secretos?** Secrets Manager con nuestra llave KMS; el rol de la instancia los lee. Buscamos llaves en todo el historial de Git y no hay.
9. **¿Qué encontró Trivy?** Sin secretos; configuraciones sin usuario no-root en los Dockerfiles y vulnerabilidades de la imagen base y de Pillow, PyArrow y Streamlit. No las corregimos antes de entregar y están en la matriz con plan.
10. **¿Por qué el certificado es autofirmado?** Un certificado real pide dominio propio, ACM y balanceador, que cuestan. Es una mejora declarada.
11. **¿Cuánto cuesta la nube y cuánto cobrarían?** Ver sección de costos del manual: $271, $930 y $7,570 MXN al mes para 1, 10 y 100 clientes; precio propuesto $1,990 por cliente al mes.
12. **¿Por qué una llave KMS por cliente?** Aísla los datos de cada cliente. A 100 clientes es el rubro más caro ($100 de $409 USD); se podría compartir una por grupo si el riesgo lo permite.
13. **¿Qué pasa con 100 clientes?** Se separa PostgreSQL en RDS Multi-AZ, dos servidores detrás de un balanceador y colas por lote.
14. **¿Qué limitaciones tienen los datos?** 71 % de las intervenciones sin monto, 15 fechas heredadas de la fila anterior, libreta manuscrita pendiente de validar. Los declaramos y no inventamos montos.
15. **¿Qué sigue?** Capturar horas, toneladas y tarifas para calcular el margen por equipo, sumar el resto de la flota y pasar PostgreSQL a RDS.

## 5. Evidencia para los bonos

- **Negocio real (+5):** carta de la empresa del 25 de octubre de 2026, datos reales y el alcance acordado con la empresa (camiones).
- **Validación del cliente (+5):** tras presentar el tablero a Máquinas Centella, pedir un mensaje corto por escrito (correo o WhatsApp) que diga qué les pareció y si lo usarían. Guardar la captura en `docs/evidencias/e5/validacion_cliente.png` y citarla en el manual. Texto sugerido para pedirlo: «Gracias por la reunión. ¿Nos pueden confirmar por escrito qué les pareció el tablero y si les serviría para llevar el mantenimiento de los camiones?»
