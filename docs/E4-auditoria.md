# E4. Blindaje y validación honesta

## Contexto y alcance

Esta es la entrega E4 del Proyecto Integrador Data Startup de MineTrac, para Máquinas Centella S.A. de C.V. (TecNM campus Colima). En E3 dejamos los modelos funcionando en la nube. Aquí hacemos dos cosas: revisar con honestidad si esos modelos sirven de verdad frente a una regla sencilla, y blindar el sistema para que sea seguro de operar.

Seguimos con los 7 camiones y con la bitácora real. No usamos datos simulados. Todos los números de este documento salen del cuaderno notebooks/04_backtesting_lstm_markov.ipynb, que se puede volver a ejecutar, y de los resultados guardados en docs/e4_resultados.json.

Antes de entrar al detalle, el estado real de la entrega, sin adornos:

| Requisito | Estado |
|---|---|
| Backtesting walk-forward contra el ingenuo | Hecho y ejecutado con datos reales |
| Red recurrente (GRU) contra ARIMA | Hecho y ejecutado con datos reales |
| Cadenas de Markov | Hecho y ejecutado con datos reales |
| Validación de datos con Pydantic | Hecho, con 12 pruebas en verde |
| API protegida con clave | Hecho, con pruebas |
| Auditoría de dependencias y de código | Hecha (pip-audit y Bandit), resultados abajo |
| Trivy | Ejecutado en GitHub Actions (corrida verde), reportes en docs/evidencias/e4/ y resumen en la sección 5 |
| Cifrado KMS, TLS 443, secretos y cierre de puertos en AWS | Ejecutado en AWS con evidencia (sección 5): solo el 443 abierto, bucket con SSE-KMS y rotación de llave activa |
| Matriz de 10 riesgos | Hecha |

## 1. Backtesting walk-forward contra el modelo ingenuo

La guía define el ingenuo como pronosticar lo mismo que el mismo día de la semana pasada. Nuestra serie es semanal, así que 7 días equivalen a una semana y el ingenuo es repetir la semana anterior. También comparamos contra el promedio de las últimas cuatro semanas, que fue el ingenuo que usamos en E3.

El método es el walk-forward: en cada semana se ajusta ARIMA(0,1,1), el orden que elegimos en E3, solo con lo que se sabía hasta ese momento, se pronostica hacia adelante y se compara con lo que pasó. Usamos al menos 52 semanas de entrenamiento antes del primer pronóstico y probamos dos horizontes (1 semana y 4 semanas, que equivalen a 7 y 30 días) y dos tipos de ventana (expansiva y móvil de 52 semanas). La serie tiene 132 semanas y 251 intervenciones.

| Horizonte | Ventanas | MAE ARIMA | MAE ingenuo lag 7 | MAE promedio 4 sem. | Mejora vs lag 7 | ARIMA gana en |
|---|---|---|---|---|---|---|
| 1 semana (expansiva) | 80 | 1.59 | 1.94 | 1.67 | 17.7 % | 57.5 % de las semanas |
| 1 semana (móvil) | 80 | 1.63 | 1.94 | 1.67 | 15.9 % | 56.3 % |
| 4 semanas (expansiva) | 77 | 1.66 | 2.06 | 1.84 | 19.5 % | 59.7 % |
| 4 semanas (móvil) | 77 | 1.63 | 2.06 | 1.84 | 20.9 % | 59.7 % |

![Walk-forward a 1 semana: ARIMA contra el ingenuo](evidencias/e4/walk_forward.png)

ARIMA supera al ingenuo en las cuatro configuraciones, pero hay que leerlo con cuidado. Con la prueba de Diebold-Mariano, la diferencia a 4 semanas es estadísticamente distinguible de cero (p de 0.022), mientras que a 1 semana queda justo en el límite (p de 0.052), así que ahí no podemos afirmar con 95 % de confianza que ARIMA sea mejor. Además, contra el promedio de cuatro semanas la ventaja a una semana es de apenas 4.3 % en MAE. La causa es que los conteos semanales son pequeños y ruidosos (media de 1.9 y varianza de 3.4): casi todo lo que hace ARIMA aquí es suavizar el ruido, y el promedio de cuatro semanas también lo hace. Nuestra conclusión es que ARIMA sí aporta frente a repetir la semana pasada, pero la mejora sobre un promedio sencillo es pequeña.

## 2. Red recurrente GRU contra ARIMA

Entrenamos una GRU de una capa con 16 unidades en PyTorch, con una ventana de 8 semanas. Se evalúa con el mismo esquema walk-forward a una semana: se reentrena cada 4 semanas usando solo el pasado y se promedian tres semillas, para que el resultado no dependa de la suerte de una inicialización.

| Modelo | MAE | RMSE |
|---|---|---|
| ARIMA(0,1,1) | 1.59 | 2.00 |
| Ingenuo promedio de 4 semanas | 1.67 | 2.03 |
| Ingenuo lag 7 | 1.94 | 2.52 |
| GRU | 2.06 | 2.61 |

![GRU contra ARIMA en el walk-forward](evidencias/e4/gru_vs_arima.png)

La GRU quedó peor que ARIMA y también peor que los dos ingenuos. La prueba de Diebold-Mariano confirma que ARIMA es mejor que la GRU (p de 0.004). No lo vemos como un error del código sino como un resultado esperado: una red recurrente necesita muchos más datos que 132 semanas de conteos pequeños para aprender algo que un modelo estadístico simple ya captura. Por eso el modelo que se queda en producción es ARIMA(0,1,1), y la GRU queda documentada como alternativa para cuando la empresa tenga más historia o se sume el resto de la flota.

## 3. Cadenas de Markov con datos reales

Hicimos dos cadenas con la bitácora de los camiones. La primera describe el ciclo de actividad de cada camión: cada mes, cada camión está en un estado sin intervenciones, normal (una intervención) o intensivo (dos o más). Contamos los cambios de un mes al siguiente en 399 transiciones.

| Mes actual | Sin | Normal | Intensivo |
|---|---|---|---|
| Sin | 0.87 | 0.07 | 0.06 |
| Normal | 0.34 | 0.39 | 0.27 |
| Intensivo | 0.22 | 0.22 | 0.55 |

![Matriz de transición mensual por camión](evidencias/e4/markov_estados.png)

La lectura útil para el taller es que la actividad viene en racimos: un camión que ya está en un mes intensivo repite como intensivo con probabilidad de 0.55, contra 0.06 si venía de un mes sin intervenciones. La prueba chi cuadrada rechaza que el mes siguiente sea independiente del actual (chi cuadrada de 161.5 con 4 grados de libertad, p menor a 0.001). La distribución de largo plazo es de 68 % de meses sin intervenciones, 14 % normales y 18 % intensivos. Una limitación: los meses sin intervención incluyen periodos en que la libreta pudo no registrar al camión, así que esa fila se inclina hacia cero.

La segunda cadena mira qué sistema se interviene en la siguiente visita del mismo camión. Hay 310 transiciones y la dependencia también es significativa (chi cuadrada de 111.6, p menor a 0.001), aunque con tantas celdas casi vacías la prueba debe tomarse como orientativa. Los patrones con al menos 5 casos más claros son: después de una intervención de motor, la siguiente vuelve a ser de motor en 55 % de las veces (50 casos), y después de aire acondicionado y eléctrico, la siguiente es de caja, frenos y suspensión neumática en 43 % (22 casos). Una intervención que toca varios sistemas a la vez aporta transiciones entre esos sistemas, lo cual puede inflar un poco estas probabilidades.

## 4. Validación de datos con Pydantic

La ingesta (services/ingesta/validacion.py) ahora valida cada fila con un modelo de Pydantic antes de encolar el archivo. Bloquea lo que lógicamente no puede ser verdad: fechas en el futuro o anteriores a 2015, fechas que no se reconocen, montos negativos, montos por encima de 5 millones de pesos, montos que no son números y textos desmedidos. Si encuentra algo, responde 422 con la fila, el campo y el motivo (hasta 20 errores) y no encola nada.

Lo que sí sabe corregir el worker de E2, como mayúsculas, sinónimos de sistema, duplicados o un identificador mal escrito, sigue pasando, porque ahí se reporta como fila rechazada con su motivo. Las 12 pruebas de tests/test_validacion_ingesta.py cubren cada regla, que lo corregible sí pase, el límite de 20 errores y la clave de la API. La suite completa quedó con 84 pruebas aprobadas; las dos que fallan en este entorno ya fallaban antes de los cambios, porque necesitan los archivos locales de data/clean, que no se versionan.

## 5. Seguridad en la nube

### API protegida

POST /ingesta y GET /jobs exigen el encabezado X-API-Key, que se compara en tiempo constante. En AWS, con la variable MINETRAC_ENTORNO en aws, la API se niega a operar si no hay clave configurada (responde 503), es decir, falla cerrado. /salud queda abierta para los chequeos de salud. El tablero ya tenía acceso con usuario y contraseña guardada con scrypt desde antes.

### Red: solo el puerto 443

Hoy el grupo de seguridad tiene abiertos los puertos 8000 (ingesta), 8010 (modelos) y 8501 (tablero) a todo internet, lo cual contradice lo que pide E4. El script infra/e4_seguridad.sh resuelve esto en dos pasos: el comando tls instala nginx en la instancia con un certificado autofirmado y lo deja escuchando en el 443, enviando el tráfico al tablero (ruta /), a la ingesta (/api/) y a los modelos (/modelos/); después el comando cerrar quita las reglas de los puertos 8000, 8010, 8501 y 80. Con esto el único puerto expuesto es el 443, y los servicios siguen funcionando por dentro de la instancia.

Hay dos limitaciones que declaramos. La primera es que el certificado es autofirmado, así que el navegador avisa; para un certificado de una autoridad real haría falta un dominio propio con ACM y un balanceador, que cuestan dinero y quedan como mejora. La segunda es que la instancia sigue en una subred pública de la VPC por defecto; una VPC realmente privada llevaría el servidor a una subred privada detrás de un balanceador y un NAT. Con presupuesto de 0 a 5 dólares no es viable, y el grupo de seguridad con un solo puerto es la mitigación equivalente a esta escala.

Ejecutamos el script en la cuenta de AWS el 30 de noviembre. Primero hubo que crear un archivo de intercambio (swap) de 1 GB, porque la instancia t3.micro tiene menos de 1 GB de RAM y se congelaba al instalar nginx. Con eso nginx quedó instalado y respondió 200 por HTTPS de forma local. Después corrimos cerrar y el grupo de seguridad quedó únicamente con el puerto TCP 443 abierto. Lo comprobamos desde el navegador: el tablero carga en https://98.93.132.212 (el navegador marca "no es seguro" por el certificado autofirmado, como declaramos) y el puerto 8501 ya no responde (ERR_CONNECTION_TIMED_OUT).

![nginx con TLS instalado en la instancia](evidencias/e4/aws_tls_nginx.png)

![Puertos cerrados y grupo de seguridad con solo el 443](evidencias/e4/aws_cerrar_puertos.png)

![Tablero cargando por HTTPS en el puerto 443](evidencias/e4/prueba_https_443.png)

![Puerto 8501 ya no accesible desde internet](evidencias/e4/prueba_8501_cerrado.png)

### Cifrado en reposo y en tránsito

El comando kms crea una llave propia (alias minetrac) con rotación anual activa y la usa para cifrar el bucket de S3 (SSE-KMS con bucket key), las colas de SQS y los discos EBS nuevos. También pone una política en el bucket que niega cualquier petición que no use HTTPS, y bloquea todo acceso público. Para el tránsito hacia el tablero se usa el TLS del nginx de arriba. El disco raíz actual de la instancia no está cifrado y solo se podría cifrar recreándola; queda como mejora declarada.

Comprobamos en AWS que el bucket usa SSE-KMS (algoritmo aws:kms) con nuestra llave propia, y que la rotación automática está activa cada 365 días, con próxima rotación el 30 de noviembre de 2027. En la primera ejecución el comando estado falló al consultar la rotación porque esa operación no acepta alias; corregimos el script para que use el identificador de la llave y verificamos el dato con el comando directo.

![Estado del bucket cifrado con KMS](evidencias/e4/aws_estado_bucket_kms.png)

![Rotación de la llave KMS activa](evidencias/e4/aws_rotacion_llave.png)

### Gestión de secretos

En el repositorio no hay llaves de AWS: buscamos patrones de llaves de acceso y llaves privadas en los archivos y en todo el historial de Git, y no apareció ninguno. Lo que sí había eran contraseñas de desarrollo en los archivos de docker-compose. En la versión para AWS (infra/docker-compose.aws.yml) ya quitamos la contraseña fija de PostgreSQL y la clave de la API: ahora el archivo las exige como variables de entorno y falla si no existen. El comando secretos de nuestro script crea los secretos minetrac/postgres y minetrac/api-key en Secrets Manager, cifrados con la llave KMS, y deja en la instancia un script que los baja a un archivo .env con permisos 600, que no se versiona. El docker-compose.yml local conserva credenciales de prueba que solo existen en la computadora de desarrollo.

### Auditoría de vulnerabilidades

Corrimos pip-audit sobre requirements.txt y Bandit sobre el código de los servicios. Bandit revisó 2,664 líneas y encontró un solo hallazgo de severidad baja (un try/except con continue en services/modelos/modelos.py), sin hallazgos medios ni altos. pip-audit reportó 48 vulnerabilidades conocidas en tres paquetes:

| Paquete | Versión actual | Vulnerabilidades | Corrige en |
|---|---|---|---|
| Streamlit | 1.51.0 | 4 | 1.54.0 |
| Pillow | 12.3.0 | 42 | 13.0.0 |
| PyArrow | 21.0.0 | 2 | 23.0.1 |

No actualizamos estas versiones hoy, a propósito: un salto de Streamlit cambia el HTML interno que usan nuestros estilos y pruebas de interfaz, y no queremos romper el tablero el día de la entrega. Queda en la matriz de riesgos con plan de actualización y prueba.

Trivy se ejecuta con el flujo de .github/workflows/trivy.yml en GitHub Actions: escanea las dependencias, los secretos y la configuración de infraestructura del repositorio, y construye y escanea las cuatro imágenes de Docker (ingesta, worker, modelos y tablero). Dos ajustes salieron al ejecutarlo: la versión 0.28.0 de la acción ya no existe en GitHub (en marzo de 2026 se comprometieron las etiquetas antiguas de esa acción), así que pasamos a la v0.36.0, y el Dockerfile del tablero copia la carpeta data/clean, que no se versiona por contener datos reales, por lo que el flujo la crea vacía para poder construir la imagen. Con eso la corrida terminó en verde y los cinco reportes quedaron en docs/evidencias/e4/ (trivy-repo.txt y un trivy-img por servicio).

Sobre el repositorio: No reportó secretos. Encontró una vulnerabilidad media en requirements.txt y 7 configuraciones inseguras: en cuatro Dockerfiles (el general, ingesta, tablero y worker) falta indicar un usuario sin privilegios (DS-0002, alta); en la plantilla de CloudFormation de la instancia no se exige token para el servicio de metadatos IMDS (AWS-0028, alta); y el despliegue de modelos en Kubernetes corre con el contexto de seguridad por defecto, con sistema de archivos escribible y sin perfil seccomp (KSV-0118 y KSV-0014, altas, y KSV-0104, media).

Sobre las imágenes: Ninguna tiene vulnerabilidades críticas en el sistema operativo. Las cuatro comparten la misma base (python:3.12-slim sobre Debian 13.8) y cada una reporta 54 vulnerabilidades altas del sistema, la mayoría en paquetes de Debian que todavía no tienen corrección publicada, así que dependen de que la imagen base se actualice. En paquetes de Python, las imágenes de ingesta y worker no reportan nada; la de modelos reporta 5 altas, y la del tablero 30 (25 altas y 5 críticas), casi todas de Pillow 12.3.0, que se corrige en la 13.0.0, y de PyArrow 21.0.0, que se corrige en la 23.0.1. Coincide con lo que ya había encontrado pip-audit.

No corregimos estos hallazgos antes de la entrega, y lo decimos tal cual. Los de Python (Pillow, PyArrow y Streamlit) quedan en el plan de actualización con prueba de interfaz, porque Streamlit cambia el HTML interno que usa nuestro estilo. Los de configuración tienen arreglos pequeños y conocidos: agregar USER sin privilegios en los Dockerfiles, exigir IMDSv2 en la plantilla de la instancia y endurecer el contexto de seguridad del despliegue de Kubernetes. Quedan en la matriz de riesgos con prioridad.

## 6. Matriz de riesgos

La probabilidad y el impacto van de 1 (bajo) a 3 (alto), y la prioridad es su producto.

| # | Riesgo | Prob. | Impacto | Prioridad | Mitigación |
|---|---|---|---|---|---|
| 1 | Puertos 8000, 8010 y 8501 abiertos a todo internet | 3 | 3 | 9 | Mitigado el 30 de nov: proxy en 443 y cierre de los demás puertos (e4_seguridad.sh tls y cerrar), con evidencia |
| 2 | Secretos en el código o en la imagen (contraseña de PostgreSQL, clave de la API) | 2 | 3 | 6 | Secrets Manager con KMS, variables obligatorias, .env con permisos 600 fuera de Git |
| 3 | Datos reales de la empresa expuestos en el bucket o en el repositorio | 2 | 3 | 6 | SSE-KMS, política solo TLS, bloqueo de acceso público, repositorio privado y solo una muestra versionada |
| 4 | Dependencias con vulnerabilidades conocidas (48 en Streamlit, Pillow y PyArrow; 5 críticas en la imagen del tablero) | 3 | 2 | 6 | Trivy y pip-audit en cada cambio; actualizar Pillow a 13.0, PyArrow a 23.0.1 y Streamlit a 1.54 o superior con pruebas de interfaz |
| 5 | Datos de entrada con errores lógicos que contaminan los modelos | 3 | 2 | 6 | Reglas Pydantic que bloquean el archivo y limpieza del worker con filas rechazadas y motivo |
| 6 | Caída o cambio de IP de la única instancia EC2 | 2 | 2 | 4 | Servicio con reinicio automático; mejora: IP elástica o balanceador |
| 7 | Decidir con un modelo que no supera a una regla simple | 2 | 3 | 6 | Backtesting contra el ingenuo, pruebas de significancia y reporte honesto; el clasificador se usa solo para ordenar casos |
| 8 | Gasto de nube fuera del presupuesto de 0 a 5 dólares | 1 | 2 | 2 | Alerta de presupuesto activa y recursos pequeños; apagar lo que no se use tras la calificación |
| 9 | Contenedores corriendo como root y plantilla de la instancia sin IMDSv2 (hallazgos de Trivy) | 2 | 2 | 4 | Agregar USER sin privilegios, exigir token IMDSv2 y endurecer el contexto de seguridad en Kubernetes |
| 10 | Paquetes del sistema de la imagen base con vulnerabilidades altas sin corrección publicada | 2 | 2 | 4 | Reconstruir las imágenes con la base actualizada cada semana y volver a correr Trivy |

## 7. Evidencia y pendientes

La evidencia de esta entrega está en docs/evidencias/e4/: las capturas de AWS (nginx con TLS, cierre de puertos, estado del bucket y de la llave, rotación y las pruebas desde el navegador) y los cinco reportes de Trivy. Lo que queda abierto, y que declaramos como tal: el certificado es autofirmado, el disco raíz de la instancia no está cifrado, y los hallazgos de Trivy y de pip-audit descritos arriba están documentados y priorizados pero todavía sin corregir. No aparece en este documento ningún resultado que no se haya ejecutado.
