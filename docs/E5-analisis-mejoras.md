# Análisis de mejoras del tablero MineTrac

Alcance: los 7 camiones de Máquinas Centella, datos reales. Fecha del análisis: 9 de diciembre de 2026. Se revisó el código del tablero, las alertas, los datos limpios y lo que pide la guía del proyecto. Las cifras salen de `data/clean/`.

## 1. Resumen

El tablero cumple lo que pide la rúbrica y tiene una demo en vivo funcionando. Los puntos débiles no son de estética: son de **confianza en la señal** (qué tan creíble es lo que marca), de **conexión entre piezas** (la ingesta y los modelos no alimentan el tablero) y de **captura de datos** (la empresa no registra montos ni horas).

## 2. Hallazgos con evidencia

### 2.1 El semáforo se satura: 5 de 7 camiones en rojo
Con la bitácora actual: 5 camiones en rojo, 2 en amarillo, 0 en verde. Si casi todo es rojo, el trabajador deja de distinguir lo urgente. Causas:
- **Servicio preventivo:** en 3 años solo hay 18 servicios preventivos registrados para 7 camiones. La regla «más de 240 días sin servicio» se dispara por falta de captura, no necesariamente por descuido (C1: 408 días, C3: 455, C6: 737).
- **Camiones sin datos recientes:** C1 termina en dic 2025, C2 en mar 2026 y C4 en may 2026. Una alerta alta por «servicio vencido» en un camión que quizá no se captura es ruido.
- **Repetición reciente:** 4 alertas altas por el mismo componente en menos de 30 días; es la señal más útil, pero queda mezclada con las anteriores.

### 2.2 La ingesta en vivo no alimenta el tablero
Los datos que entran por la API quedan en PostgreSQL y solo se ven en «Datos nuevos». Las gráficas, alertas y el semáforo leen archivos limpios de S3. Un trabajador puede subir un trabajo y no ver cambiar su camión a rojo o verde.

### 2.3 El tablero no usa los modelos de E3
La pestaña «Qué esperar» muestra la **regresión lineal a mano de E2** (R² = 0.10). El ARIMA(0,1,1) con banda al 95 % y el clasificador viven en la API de modelos (puerto 8010) y el tablero no los consume. Es una inconsistencia con lo que se presenta.

### 2.4 Datos incompletos
- Entre 60 % y 88 % de las intervenciones de cada camión no tiene monto (C4 88 %, C2 84 %, C1 83 %). El gasto es siempre parcial.
- 28 de 317 fechas son derivadas (18 heredadas de la fila anterior, 6 interpretadas, 3 con año corregido, 1 solo con año).
- No hay horas trabajadas, toneladas ni ingresos: no existe rentabilidad por camión.

### 2.5 Los trabajadores no pueden registrar un trabajo desde el tablero
Solo se sube un CSV. No hay formulario de un trabajo, ni edición, ni forma de corregir una fila rechazada.

### 2.6 Operación y seguridad
- IP pública cambia al apagar la instancia; certificado autofirmado (aviso en el navegador).
- Una sola cuenta de acceso y sin roles (ver / registrar / administrar).
- Una sola instancia pequeña (t3.micro) con PostgreSQL en contenedor, sin respaldos ni alarmas.
- Hallazgos de Trivy sin corregir (documentados en E4).

## 3. Mejoras propuestas

| # | Mejora | Qué resuelve | Esfuerzo | Riesgo | Cuándo |
|---|---|---|---|---|---|
| 1 | Separar «mantenimiento atrasado» de «sin datos recientes» en el semáforo, con un cuarto estado gris | 2.1 | Bajo | Bajo | Antes de presentar |
| 2 | Ordenar por prioridad y mostrar «los 3 primeros» en Inicio, no los 7 | 2.1 | Bajo | Bajo | Antes de presentar |
| 3 | Conectar «Qué esperar» a `/pronostico` (ARIMA con banda al 95 %) y mostrar el clasificador por sistema | 2.3 | Medio | Medio | Antes de presentar si hay tiempo; si no, declararlo |
| 4 | Alimentar el tablero con los eventos de PostgreSQL (unir con la bitácora) | 2.2 | Medio | Medio | Después |
| 5 | Formulario «Registrar un trabajo» (camión, fecha, sistema, monto) que valida y manda a la API | 2.5 | Medio | Bajo | Después |
| 6 | Mostrar en pantalla las filas rechazadas y por qué, con descarga | 2.5 | Bajo | Bajo | Después |
| 7 | Campos nuevos en la captura: horas, toneladas, tarifa, pieza original o genérica, proveedor | 2.4 | Medio | Bajo | Con la empresa |
| 8 | Roles (ver / registrar / admin) y una cuenta por persona | 2.6 | Medio | Bajo | Después |
| 9 | IP elástica y dominio con certificado ACM | 2.6 | Medio | Bajo | Después (costo) |
| 10 | Respaldo de PostgreSQL a S3 y alarma de CloudWatch | 2.6 | Bajo | Bajo | Después |
| 11 | Vista adaptada al celular para el taller | usabilidad | Medio | Bajo | Después |

## 4. Recomendación

**Antes de presentar (1 y 2):** son cambios pequeños y de bajo riesgo que vuelven creíble el semáforo.
**Punto 3:** es la mejora con más valor para la rúbrica, porque alinea el tablero con los modelos de E3. Si no alcanza el tiempo, hay que decir en la defensa que el tablero usa la regresión de E2 y que los modelos de E3 se sirven por API.
**Lo demás:** se presenta como hoja de ruta. La conexión de la ingesta con el tablero (punto 4) y los campos de captura (punto 7) son el siguiente paso real del negocio.

## 5. Qué decir si preguntan
- «¿Por qué hay tantos camiones en rojo?» Las reglas de servicio preventivo dependen de que se capture cada servicio; con 18 registrados en 3 años, la regla se dispara más de lo que debería. Lo separaremos de la falta de datos.
- «¿Los modelos de E3 están en el tablero?» Se sirven por API; el tablero muestra la regresión de E2 y conectarlo es el siguiente paso.
