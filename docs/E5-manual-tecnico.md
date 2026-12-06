# E5 · Manual técnico, costos y margen

MineTrac · Máquinas Centella S.A. de C.V. · Proyecto Integrador DATA STARTUP · TecNM Colima
Equipo: Carlos Alejandro Vizcaino Anguiano (Cloud Lead) y Diego Reyes Natilla (Data Lead)

## 1. Qué es MineTrac y qué entrega hoy

MineTrac convierte la bitácora de reparaciones de los camiones de Máquinas Centella en un tablero que muestra qué cuesta, qué se repite y qué conviene atender primero. El alcance actual son los 7 camiones (257 intervenciones, $928,832 MXN con monto anotado); la empresa pidió centrarse ahí y dejar preparado el resto de la flota para después. No usamos datos simulados y los montos son parciales, porque 182 de las 257 intervenciones (71 %) no traen monto.

El producto es un micro-SaaS: el cliente sube sus registros, el sistema los limpia, los modelos calculan alertas y pronósticos y el tablero lo muestra con acceso privado.

## 2. Arquitectura final

![Arquitectura](arquitectura_e2.png)

| Capa | Servicio | Tecnología | Dónde corre |
|---|---|---|---|
| Ingesta | `services/ingesta` | FastAPI, validación Pydantic, clave en `X-API-Key` | EC2 (contenedor) |
| Cola | Amazon SQS con cola de mensajes muertos | boto3 | AWS |
| Worker | `services/worker` | Python, pandas, pruebas pytest | EC2 (contenedor) |
| Base de datos | PostgreSQL 16 | SQLAlchemy | EC2 (contenedor) |
| Modelos | `services/modelos` | FastAPI: `/pronostico` (ARIMA(0,1,1)) y `/clasificar` (cuatro clasificadores) | EC2 y ECS Fargate (App Runner no estaba habilitado en la cuenta); el clasificador también corre en Lambda |
| Tablero | `services/tablero` | Streamlit, Plotly; acceso con usuario y contraseña | EC2 detrás de nginx |
| Almacenamiento | Amazon S3 | Bucket privado cifrado con KMS | AWS |
| Seguridad | KMS, Secrets Manager, grupo de seguridad | Solo puerto 443; TLS autofirmado | AWS |

**Flujo de datos.** Un archivo CSV llega por `POST /ingesta` (la API lo valida y responde 202) → se encola en SQS → el worker toma el mensaje, aplica las reglas de limpieza y guarda los eventos limpios y los rechazados con su motivo en PostgreSQL → la pestaña **Ingesta en vivo** del tablero lee esa base y se actualiza cada 5 segundos. Los indicadores históricos del tablero (vista general, alertas, predicción) salen de las tablas limpias en S3.

## 3. Despliegue

### 3.1 En la computadora (sin costo)
```
python -m pip install -r requirements-dev.txt
docker compose up --build        # PostgreSQL, ElasticMQ, ingesta, worker y tablero
python scripts/demo_e2e.py http://localhost:8000 data/sample/ejemplo_ingesta.csv
python -m pytest -q
```
El tablero local queda en `http://localhost:8501` y la API de ingesta en `http://localhost:8000/docs`.

### 3.2 En AWS (región us-east-1)
Todo se ejecuta en CloudShell con un usuario IAM, nunca con la cuenta raíz. El orden fue:

| Paso | Qué hace | Archivo |
|---|---|---|
| 1 | Bucket S3 privado, rol de lectura e instancia EC2 con el tablero | `infra/minetrac-reales.json` (CloudFormation) |
| 2 | Cola SQS, permisos y contenedores de ingesta, worker y PostgreSQL | `infra/e2_aws.sh` |
| 3 | Imagen de modelos en CodeBuild y ECR; API en EC2 y ECS Fargate (App Runner no estaba habilitado en la cuenta); el clasificador también corre en Lambda | `infra/e3_aws.sh`, `infra/e3_ecs.sh` |
| 4 | Llave KMS, secretos, HTTPS en el puerto 443 y cierre de los demás puertos | `infra/e4_seguridad.sh` (`kms`, `secretos`, `tls`, `cerrar`, `estado`) |
| 5 | Conecta el tablero a la base de ingesta para la demo en vivo | `infra/e5_demo_vivo.sh` |

Para actualizar solo el tablero: `infra/actualizar_tablero.sh`. Los scripts de AWS no pueden probarse desde el entorno de desarrollo; los validamos ejecutándolos en la cuenta y guardamos las capturas en `docs/evidencias`.

### 3.3 Configuración y secretos
| Variable | Para qué sirve |
|---|---|
| `MINETRAC_STORAGE` (`local` o `s3`) y `MINETRAC_BUCKET` | De dónde lee el tablero las tablas limpias |
| `MINETRAC_USUARIOS` | Cuentas del tablero (`python scripts/crear_acceso.py usuario1 usuario2`) |
| `DATABASE_URL` | Conexión a PostgreSQL (tablero, API de ingesta y worker) |
| `INGESTA_API_KEY` | Clave de la API de ingesta |
| `MINETRAC_ENTORNO=aws` | La API se niega a operar sin clave configurada |
| `MINETRAC_CORREO`, `MINETRAC_SMTP_*` | Envío manual del resumen por correo |

En el repositorio no hay llaves ni contraseñas: la contraseña de PostgreSQL y la clave de la API viven en Secrets Manager, cifradas con nuestra llave KMS, y la instancia las lee con su rol.

### 3.4 Operación
- **Salud:** `GET /salud` en ingesta y modelos; `GET /_stcore/health` en el tablero.
- **Reiniciar el tablero:** `sudo systemctl restart minetrac` (por SSM).
- **Apagar para no gastar:** detener la instancia EC2 (la IP pública cambia al volver a encenderla).
- **Datos nuevos del cliente:** subir el CSV a `POST /ingesta` con la clave; revisar `GET /jobs/<id>`.

## 4. Modelos y validación honesta

| Tema | Resultado |
|---|---|
| Pronóstico | ARIMA(0,1,1) elegido por ACF/PACF, AIC y residuos (Ljung-Box p = 0.11). A 7 días: 2.01 intervenciones, banda al 95 % de 0 a 5.4. |
| Backtesting walk-forward | ARIMA mejora al ingenuo (lag 7) entre 16 % y 21 % en MAE, con 77 a 80 ventanas. Diebold-Mariano: significativo a 4 semanas (p = 0.022), en el límite a 1 semana (p = 0.052). |
| Red recurrente | La GRU quedó peor que ARIMA (MAE 2.06 contra 1.59; p = 0.004) y peor que los ingenuos. Con 132 semanas no hay datos para que una red aprenda más que un modelo simple. Lo reportamos tal cual. |
| Clasificador de repetición | Cuatro modelos con corte temporal 80/20 sobre 284 registros. Naive Bayes sale primero (F1 0.85) pero marca casi todo como repetición; sirve para ordenar casos por probabilidad, no para decidir solo. |
| Cadenas de Markov | La actividad viene en racimos: un camión en mes intensivo repite como intensivo con probabilidad 0.55, contra 0.06 si venía de un mes sin intervenciones (χ² = 161.5, p < 0.001). |
| Prueba de carga | 50 usuarios, 60 s, 1,214 peticiones, mediana 400 ms. Corregimos dos causas de fallos (reajuste de ARIMA por petición y carga de modelos al arrancar). |

## 5. Seguridad
- Solo el puerto 443 abierto; TLS con certificado autofirmado (con dominio propio se cambia por ACM).
- Cifrado en reposo con llave KMS propia (rotación anual) en S3, SQS y discos nuevos; el bucket niega peticiones sin HTTPS.
- API protegida con clave comparada en tiempo constante; falla cerrada en AWS.
- Escaneo: Bandit (un hallazgo bajo), pip-audit (Streamlit, Pillow y PyArrow con actualizaciones pendientes) y Trivy sobre el repositorio y las cuatro imágenes. No corregimos todos los hallazgos y están en la matriz de riesgos de `docs/E4-auditoria.md` con su plan.

## 6. Costos en la nube y margen del negocio SaaS

**Fórmula (guía del proyecto):** Margen por cliente = Precio mensual − (Costo de nube mensual ÷ Número de clientes).

**Supuestos.** Tarifas de lista de AWS en us-east-1 (por ejemplo, t3.micro a $0.0104 por hora, unos $7.59 al mes), 730 horas al mes, tipo de cambio de $18.50 MXN por dólar y precios sin IVA. Las tarifas distintas a la instancia t3.micro son las públicas de lista y conviene confirmarlas en la calculadora de AWS antes de contratar. `scripts/costos_saas.py` regenera todo con otros supuestos.

**Escenarios.** Con 1 cliente basta lo que ya tenemos (una t3.micro). Con 10 pasamos a una t3.medium. Con 100 separamos la base en RDS Multi-AZ, ponemos dos servidores detrás de un balanceador y damos una llave KMS por cliente. Una llave por cliente aísla sus datos y es el rubro que más pesa a gran escala ($100 de $409).

**1 cliente**

| Concepto | USD al mes |
|---|---|
| EC2 t3.micro (tablero, ingesta, worker y PostgreSQL en contenedor) | 7.59 |
| Disco EBS 20 GB | 1.60 |
| IPv4 pública | 3.65 |
| Llave KMS | 1.00 |
| Secretos (2) | 0.80 |
| S3 (1 GB) | 0.02 |
| SQS (dentro del nivel gratuito) | 0.00 |
| **Total** | **14.66** (≈ $271 MXN) |

**10 clientes**

| Concepto | USD al mes |
|---|---|
| EC2 t3.medium (todo el sistema) | 30.37 |
| Disco EBS 60 GB | 4.80 |
| IPv4 pública | 3.65 |
| Llaves KMS (1 por cliente) | 10.00 |
| Secretos (2) | 0.80 |
| S3 (10 GB) | 0.23 |
| SQS (1 millón de mensajes) | 0.40 |
| **Total** | **50.25** (≈ $930 MXN) |

**100 clientes**

| Concepto | USD al mes |
|---|---|
| EC2 t3.large × 2 (tablero y workers) | 121.47 |
| Balanceador de carga (ALB) | 22.43 |
| RDS PostgreSQL db.t3.medium Multi-AZ | 99.28 |
| Almacenamiento RDS 200 GB | 46.00 |
| Disco EBS 2 × 30 GB | 4.80 |
| IPv4 públicas (2) | 7.30 |
| Llaves KMS (1 por cliente) | 100.00 |
| Secretos (4) | 1.60 |
| S3 (100 GB) | 2.30 |
| SQS (10 millones de mensajes) | 4.00 |
| **Total** | **409.18** (≈ $7,570 MXN) |

![Costos por escenario](evidencias/e5/costos.png)

**Precio propuesto.** Tres planes por cliente al mes, sin IVA: Esencial $990, Estándar $1,990 y Pro $2,990. Recomendamos arrancar con el **Estándar ($1,990)**: para Máquinas Centella equivale a una fracción pequeña de lo que ya anota en reparaciones (unos $24 mil MXN al mes con monto anotado, en promedio, desde agosto de 2023) y deja un margen amplio. Es una propuesta nuestra; el precio definitivo se negocia con el cliente.

| Clientes | Costo de nube (MXN/mes) | Costo por cliente | Margen Esencial ($990) | Margen Estándar ($1,990) | Margen Pro ($2,990) |
|---|---|---|---|---|---|
| 1 | $271 | $271 | $719 (73 %) | $1,719 (86 %) | $2,719 (91 %) |
| 10 | $930 | $93 | $897 (91 %) | $1,897 (95 %) | $2,897 (97 %) |
| 100 | $7,570 | $76 | $914 (92 %) | $1,914 (96 %) | $2,914 (98 %) |

**Punto de equilibrio de la nube:** con el plan Estándar, un solo cliente cubre 0.14 veces el costo de la infraestructura mínima; basta 0.27 de cliente con el Esencial.

**Lectura honesta.** La fórmula de la guía solo resta la nube. No incluye nuestro tiempo de soporte y de captura de datos (en este negocio la libreta es manuscrita y alguien tiene que transcribirla), ni facturación, impuestos o soporte de AWS. Por eso los márgenes de 86 % a 96 % del plan Estándar no son utilidad final. La parte difícil del negocio no es la nube, sino conseguir y limpiar los datos del cliente.

## 7. Validación con el cliente y negocio real
- Usamos datos reales de una empresa real, con carta de la empresa del 25 de octubre de 2026 (parte del bono de negocio real).
- La empresa pidió centrar el proyecto en camiones y los profesores lo autorizaron.
- Para el bono de validación del cliente falta una evidencia escrita de la empresa tras ver el tablero (ver `docs/E5-pitch-demo.md`).

## 8. Limitaciones y mejoras
- Serie corta (132 semanas) y 71 % de intervenciones sin monto: los pronósticos son referencia de ritmo, no promesas.
- Certificado autofirmado y una sola instancia sin alta disponibilidad: aceptable para una demostración, no para producción.
- PostgreSQL corre en un contenedor de la misma instancia; en producción pasaría a RDS.
- Hallazgos de Trivy y actualizaciones de Streamlit, Pillow y PyArrow pendientes de aplicar con prueba de interfaz.
- Kubernetes: los manifiestos están escritos pero no se desplegaron en un clúster.
- Horas trabajadas, toneladas, tarifas e ingresos: la empresa los lleva a mano; cuando se capturen se agregan el balance y el margen por equipo.
