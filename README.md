# API REST · Estaciones de calidad del aire (demo)

API REST pública escrita en **Python**, desplegada en **Cloudflare Workers** y con datos guardados en **Cloudflare D1** (SQL). Ejemplo de referencia para la Solemne 3 de *Taller de Programación II* (Universidad San Sebastián).

> Datos ficticios con fines docentes. No son mediciones oficiales.

| | Enlace |
|---|---|
| API (URL base) | https://solemne3-api-demo.guillermo-f1990.workers.dev |
| Formulario web que consume la API | https://djwillichile.github.io/solemne3-api-demo/ |
| Código | este repositorio |

## Recurso: `estaciones`

Cada estación tiene: `id` (lo asigna la base), `nombre` y `comuna` (texto de 1 a 60 caracteres), `tipo` (`Urbana` o `Rural`) y `pm25` (número entre 0 y 1000, en µg/m³). La API agrega el campo calculado `episodio` (`Sin episodio`, `Alerta`, `Preemergencia` o `Emergencia`).

## Endpoints

| Método | Ruta | Qué hace | Respuesta correcta |
|---|---|---|---|
| GET | `/` | Presenta la API y lista sus rutas | 200 |
| GET | `/estaciones` | Lista todas (filtro opcional `?tipo=Urbana`) | 200 |
| GET | `/estaciones/{id}` | Obtiene una estación | 200 |
| POST | `/estaciones` | Crea una estación (JSON con los 4 campos) | 201 |
| PUT | `/estaciones/{id}` | Reemplaza una estación completa | 200 |
| PATCH | `/estaciones/{id}` | Modifica solo los campos enviados | 200 |
| DELETE | `/estaciones/{id}` | Elimina una estación | 200 |

Errores: `400` datos inválidos · `404` no existe · `405` método no permitido · `409` se alcanzó el máximo de estaciones · `413` cuerpo demasiado grande · `429` demasiadas peticiones · `500` error interno.

## Ejemplos (PowerShell)

```powershell
$api = "https://solemne3-api-demo.guillermo-f1990.workers.dev"

# GET: listar
Invoke-RestMethod "$api/estaciones"

# POST: crear
$nueva = @{ nombre = "Valdivia Centro"; comuna = "Valdivia"; tipo = "Urbana"; pm25 = 85 } | ConvertTo-Json
Invoke-RestMethod "$api/estaciones" -Method Post -Body $nueva -ContentType "application/json"

# PATCH: cambiar solo el PM2.5 de la estacion 1
Invoke-RestMethod "$api/estaciones/1" -Method Patch -Body '{"pm25": 120}' -ContentType "application/json"

# DELETE: eliminar la estacion 1
Invoke-RestMethod "$api/estaciones/1" -Method Delete
```

Con `curl` (Linux, macOS o Git Bash):

```bash
curl -X POST "$API/estaciones" -H "Content-Type: application/json" \
     -d '{"nombre":"Valdivia Centro","comuna":"Valdivia","tipo":"Urbana","pm25":85}'
```

## Seguridad

- **Límite de peticiones:** 25 cada 10 segundos por IP (≈ 2,5 por segundo). Si se supera, la API responde `429` con la cabecera `Retry-After: 10`. Se configura en `wrangler.toml` (`[[ratelimits]]`).
- **Topes de datos:** como máximo 100 estaciones (`409` al intentar crear la 101), textos de 60 caracteres, PM2.5 entre 0 y 1000, cuerpo JSON de 2 KB (`413` si es mayor) y lecturas de hasta 100 filas. Así la base no puede crecer sin control.
- **Por qué importa:** en el plan gratuito de Cloudflare las cuotas diarias (100.000 peticiones a Workers, 100.000 filas escritas y 5 millones leídas en D1) son de **toda la cuenta**. Si alguien abusa de una API, pueden dejar de funcionar todos los proyectos de esa cuenta hasta medianoche UTC.
- **SQL con parámetros:** todas las consultas usan `?` y `.bind()`, nunca texto concatenado (evita inyección SQL).
- **Validación:** se rechazan campos desconocidos, tipos incorrectos, valores fuera de rango y `NaN`/`Infinity`.
- **Errores sin detalles internos:** un `500` solo dice «Error interno del servidor»; el detalle queda en el registro del Worker.
- **CORS abierto:** cualquier página web puede consumir la API (necesario para el formulario en GitHub Pages).

## Estructura del repositorio

```
src/entry.py      código de la API (Python)
wrangler.toml     configuración: nombre del Worker, base D1 y límite de peticiones
docs/index.html   formulario web que consume la API (publicado con GitHub Pages)
README.md         esta documentación
```

## Despliegue

Cloudflare está conectado a este repositorio (Workers Builds). **Cada commit en `main` vuelve a desplegar la API automáticamente** con `npx wrangler deploy`. El estado de cada despliegue aparece como ✔ o ✖ junto al commit en GitHub.
