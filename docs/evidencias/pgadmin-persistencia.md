# Evidencia: pgAdmin y persistencia de datos

> **Estado: procedimiento por ejecutar.** Las filas de resultado están vacías a propósito: se completan con lo que realmente se observe, junto con el commit probado. No se adjuntan contraseñas, tokens ni capturas con credenciales.

Commit probado: `________`  ·  Fecha: `________`  ·  Quién lo ejecutó: `________`

## 0. Preparación

El archivo `.env` debe tener los valores de `.env.example` y, como mínimo, `DB_PASSWORD`, `PGADMIN_DEFAULT_PASSWORD` y una `JWT_SECRET_KEY` propia (ver `docs/autenticacion.md`).

```bash
docker compose up --build -d
docker compose ps                       # api, postgres, pgadmin y mailpit en estado healthy/running
docker compose exec api python -m infrastructure.seeders.run
docker compose exec \
  -e SEED_ADMIN_PASSWORD='<contraseña de al menos 12 caracteres>' \
  -e SEED_ESTUDIANTE_PASSWORD='<contraseña de al menos 12 caracteres>' \
  api python -m infrastructure.seeders.run_cuentas
```

Crear salas exige un administrador: se inicia sesión con `admin.demo@example.com` y se guarda el access token en una variable, sin mostrarlo.

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/login -H 'Content-Type: application/json' \
  -d '{"correo":"admin.demo@example.com","password":"<la misma contraseña de SEED_ADMIN_PASSWORD>"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
```

## 1. Registro creado por la API visible en pgAdmin

```bash
curl -s -X POST http://127.0.0.1:8000/salas \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"nombre":"Sala Evidencia","capacidad":4,"ubicacion":"Biblioteca, piso 2","equipamiento":["Pizarra"]}'
```

En pgAdmin: *reservas → Schemas → public → Tables → salas → View/Edit Data → All Rows*. Debe aparecer la fila con el mismo `id` que devolvió la API.

| Comprobación | Esperado | Observado |
|---|---|---|
| ID devuelto por la API | Entero, no nulo | |
| Fila en la tabla `salas` (pgAdmin) | Mismos `id`, `nombre`, `capacidad`, `ubicacion`, `equipamiento` | |
| Relación: reserva con `sala_id` válido en `reservas` | La fila referencia una sala existente | |

## 2. Los datos sobreviven al recrear la API

```bash
docker compose up -d --force-recreate --no-deps api
docker compose ps
curl -s http://127.0.0.1:8000/salas -H "Authorization: Bearer $TOKEN"   # sigue mostrando la sala creada
```

El access token vale 15 minutos y mientras `JWT_SECRET_KEY` no cambie; si venció, repite el login del paso 0.

| Comprobación | Esperado | Observado |
|---|---|---|
| ID del contenedor `api` antes y después | Distinto (se recreó) | |
| `GET /salas` tras recrear | Incluye la sala creada | |
| Fila en pgAdmin tras recrear (refrescar) | Sigue presente | |
| Migraciones al reiniciar | `alembic upgrade head` sin errores ni pérdida de datos | |

## 3. Cuentas y sesiones en la base

| Comprobación | Esperado | Observado |
|---|---|---|
| `run_cuentas` primera vez | `admin.demo@example.com: creada` y `camila.rojas@example.com: creada` | |
| `run_cuentas` segunda vez | Ambas `existente`, sin duplicados | |
| Tabla `cuentas` en pgAdmin | `password_hash` empieza con `$argon2id$`; ninguna contraseña en claro | |
| Tabla `sesiones_refresh` tras el login | Una fila nueva con `token_hash` de 64 caracteres hexadecimales; el refresh token en sí no aparece en ninguna columna | |
| Tabla `recuperaciones` | Existe; se llena al solicitar una recuperación | |

## 4. Limpieza

`docker compose down` conserva los datos. `docker compose down -v` borra el volumen de PostgreSQL y el de pgAdmin: no usarlo en una base con datos que se quieran conservar.
