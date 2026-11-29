# Ejecución con Docker

Docker Compose de desarrollo levanta `api` (FastAPI), `postgres` (PostgreSQL 16), `pgadmin` (visor de la base de datos) y `mailpit` (correo de pruebas). Los datos PostgreSQL se guardan en un volumen de Docker, por lo que sobreviven a reinicios y a `docker compose down`. No hace falta instalar Python ni PostgreSQL.

## Requisitos

- Docker y Docker Compose instalados y en ejecución. En Windows y macOS vienen incluidos en Docker Desktop.
- Puertos libres: `8000` (API) y `5432` (PostgreSQL). Si ya usas un PostgreSQL local, cambia `DB_PORT` en `.env`.
- Correo local: `1025` (SMTP) y `8025` (buzón Mailpit), publicados solo en `127.0.0.1`.
- pgAdmin: `5050`, publicado solo en `127.0.0.1` (cámbialo con `PGADMIN_PORT`).

## Primera ejecución

Desde la raíz del repositorio:

```bash
cp .env.example .env
# Edita .env: configura DB_PASSWORD, PGADMIN_DEFAULT_PASSWORD (obligatorias: sin ellas Compose no inicia) y una JWT_SECRET_KEY aleatoria de al menos 32 bytes.
docker compose up --build -d
```

Al iniciar, el contenedor de la API espera a que PostgreSQL esté listo, aplica las migraciones de Alembic (`alembic upgrade head`) y arranca Uvicorn. No necesitas ejecutar las migraciones a mano.

La clave JWT no tiene valor predeterminado. Ver [configuración y autenticación](docs/autenticacion.md) para generarla, crear el primer administrador y autorizar Swagger. Conservar la misma clave al reiniciar; nunca incluirla en la imagen ni en Git.

## Comprobar que funciona

```bash
docker compose ps
```

API y PostgreSQL deben aparecer en estado `healthy`; Mailpit debe estar en ejecución. La API puede tardar unos segundos. Luego abre:

- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json
- Correo local Mailpit: http://127.0.0.1:8025 (recuperación de contraseña).

La plantilla local usa `APP_ENV=development`, cookies sin Secure solo para HTTP
local y Mailpit sin TLS. La imagen, fuera de esa configuración, exige modo de
producción seguro. En Kubero usar `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`,
el origen HTTPS institucional y SMTP real con STARTTLS. La base se configura
por separado mediante `DB_*`. No publicar Mailpit ni su buzón en Internet.

Swagger muestra Autenticación, Reservas, Salas, Estudiantes e Incidencias. Sin credencial, `GET /salas` devuelve 401. Después de iniciar sesión en `/auth/login` y usar **Authorize** con el token, devuelve 200 si la API y la base de datos están conectadas.

## Ver la base de datos con pgAdmin

pgAdmin es un servicio aparte, pensado solo para uso local: se publica únicamente en `127.0.0.1` y no forma parte de la imagen de la API.

1. Abre http://127.0.0.1:5050 e inicia sesión con `PGADMIN_DEFAULT_EMAIL` y `PGADMIN_DEFAULT_PASSWORD` de tu `.env`.
2. El servidor **Reservas (PostgreSQL del compose)** ya está registrado (`docker/pgadmin/servers.json`). Al abrirlo, pgAdmin pide la contraseña: es `DB_PASSWORD`. Si cambiaste `DB_NAME` o `DB_USER`, edita ese archivo antes de la primera ejecución o modifica el registro en pgAdmin.
3. Las tablas están en *Databases → reservas → Schemas → public → Tables*. Clic derecho en una tabla → *View/Edit Data → All Rows*.

Los datos de pgAdmin (sesión y servidores) se guardan en el volumen `pgadmin_data`. Los datos del proyecto, en el volumen de PostgreSQL; recrear el contenedor de la API no los borra.

## Datos iniciales (opcional)

Con la API en ejecución y la base vacía:

```bash
docker compose exec api python -m infrastructure.seeders.run
```

Carga 3 salas, 3 estudiantes, 5 reservas y 2 incidencias. Si la base ya tiene datos, omite la carga sin modificar nada.

### Cuentas de demostración

Crea un administrador (`admin.demo@example.com`) y una cuenta de estudiante (`camila.rojas@example.com`). Las contraseñas no se guardan en el repositorio: pásalas al ejecutar el comando (mínimo 12 caracteres); solo se almacena su hash.

```bash
docker compose exec \
  -e SEED_ADMIN_PASSWORD='<contraseña de al menos 12 caracteres>' \
  -e SEED_ESTUDIANTE_PASSWORD='<contraseña de al menos 12 caracteres>' \
  api python -m infrastructure.seeders.run_cuentas
```

Se puede repetir sin duplicar cuentas y funciona aunque la base ya tenga datos. El estudiante de ejemplo debe existir (`python -m infrastructure.seeders.run`); si no, solo se crea el administrador.

## Datos y pruebas

- Los datos **persisten** en el volumen `reservas_postgres_data`. `docker compose down` conserva los datos; `docker compose down -v` **los elimina**.
- La colección `tests_manual/pruebas.http` y su verificador esperan una base **vacía**, con secuencias nuevas y sin seeders. Para repetir las pruebas, se recomienda `python tests_manual/verificar_postgres.py`: crea y elimina exclusivamente su propia base temporal y conserva los datos del proyecto.
- `python tests_manual/verificar_postgres.py` prepara su propia base temporal y no modifica la base normal; requiere el servicio `postgres` en ejecución y `.env` configurado.

## Detener

```bash
docker compose down        # detiene y conserva los datos
```

### Reinicio de una base desechable

Solo si trabajas con datos de prueba que puedes perder, `docker compose down -v` elimina el volumen y todos sus registros. Después, `docker compose up --build -d` crea una base nueva. No uses esta opción para repetir las pruebas sobre una base con datos que quieras conservar.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `Copia .env.example a .env y configura DB_PASSWORD` | Falta el archivo `.env` o la variable `DB_PASSWORD`. Ejecuta `cp .env.example .env` y define la contraseña. |
| Falta `JWT_SECRET_KEY` o la clave es demasiado corta | Genera una clave privada aleatoria según `docs/autenticacion.md`, guárdala solo en `.env` y reconstruye/recrea la API. |
| `port is already allocated` o `address already in use` | El puerto 8000 o 5432 está ocupado. Detén el otro proceso, o cambia `DB_PORT` en `.env` (PostgreSQL) o el mapeo `8000:8000` en `docker-compose.yml` (API). |
| `GET /salas` responde 500 y el log dice `relation "salas" does not exist` | Las migraciones no se aplicaron. Ejecuta `docker compose exec api python -m alembic upgrade head` y revisa `docker compose logs api`. |
| `Cannot connect to the Docker daemon` | Docker no está en ejecución. En Linux: `sudo systemctl start docker`. En Windows y macOS, abre Docker Desktop. |
| `permission denied ... docker.sock` (Linux) | Tu usuario no pertenece al grupo `docker`. Usa `sudo` delante del comando o agrégate con `sudo usermod -aG docker $USER` y reinicia la sesión. |
| `unknown command: docker compose` | Falta el plugin de Compose. Instálalo con el gestor de paquetes de tu distribución. |
| Cambié el código y no veo los cambios | La imagen copia el código al construirse. Reconstruye con `docker compose up --build -d`. |

## Archivos relacionados

- `Dockerfile`: define la imagen de la API (aplica migraciones y arranca Uvicorn).
- `docker-compose.yml`: levanta la API, PostgreSQL, pgAdmin y Mailpit, con volúmenes persistentes y credenciales por variables de entorno.
- `docker/pgadmin/servers.json`: registra el servidor PostgreSQL en pgAdmin (sin contraseñas).
- `.env.example`: plantilla de variables `DB_*`, JWT, correo y pgAdmin; el archivo `.env` real no se sube al repositorio.
- `.dockerignore`: excluye `.venv`, `.git`, caches, `.env` y `tests_manual/` de la imagen.
- `migrations/` y `alembic.ini`: migraciones de la base de datos.
