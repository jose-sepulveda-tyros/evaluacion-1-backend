# Sistema de Reservas de Salas de Estudio

Proyecto grupal de Desarrollo de Backend (ICINF1108). API REST para registrar salas, estudiantes, reservas e incidencias del campus. Usa Python, FastAPI, Pydantic y Uvicorn, con almacenamiento en PostgreSQL mediante SQLAlchemy y migraciones Alembic.

## Equipo y responsabilidades

El líder del grupo es **José Sepúlveda**, quien también asume el rol de API y lógica de negocio.

| Integrante | Rol | Cuenta de GitHub | Responsabilidad principal |
|---|---|---|---|
| Lissete Delgado | 1. Coordinación y documentación | `aloliss-17` | Planificación, README, P1–P7, revisión de Swagger, coordinación de integración y presentación. |
| Benjamín Leal | 2. Dominio y datos | `benjamin-leal` | Entidades, atributos, relaciones, schemas/DTO, validaciones, modelos persistentes, migraciones y seeders. |
| José Sepúlveda | 3. API y lógica de negocio; líder del grupo | `jose-sepulveda-tyros` | Liderazgo del grupo, endpoints, servicios, CRUD, reglas de negocio y manejo de errores. |
| Elías Gutiérrez | 4. Calidad y pruebas | `rosbosman` | Casos exitosos y de error, colección de pruebas y revisión de filtros, ordenamiento y paginación. |

Todos deben comprender y poder explicar el funcionamiento completo. Las responsabilidades no impiden colaborar en correcciones e integración.

## Instalación y ejecución

Usa Python 3.12, la versión verificada en desarrollo y utilizada por la imagen Docker. Las dependencias actuales no son compatibles con Python 3.10. Desde la carpeta raíz del proyecto, en macOS o Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Edita .env con la configuración local antes de continuar.
docker compose up -d postgres
python -m alembic upgrade head
uvicorn app.main:app --reload
```

La continuación incorpora PostgreSQL. Para preparar la configuración local, copia `.env.example` como `.env`, cambia `DB_PASSWORD` y configura una clave aleatoria `JWT_SECRET_KEY` siguiendo [autenticación](docs/autenticacion.md). Puedes iniciar PostgreSQL con `docker compose up -d postgres` o usar una instalación local configurada con las mismas variables `DB_*`. No subas el archivo `.env` al repositorio.

Comprueba la versión con `python3.12 --version`. En Windows, crea el entorno con `py -3.12 -m venv .venv` y actívalo en PowerShell con `.venv\Scripts\Activate.ps1`; para copiar la plantilla usa `Copy-Item .env.example .env`. Si prefieres ejecutar todo con Docker, sigue [docker.md](docker.md), sin instalar Python localmente.

- [Swagger UI](http://127.0.0.1:8000/docs): permite consultar los modelos y ejecutar solicitudes con **Try it out**.
- [OpenAPI JSON](http://127.0.0.1:8000/openapi.json): contrato generado por FastAPI.
- `requirements.txt` fija FastAPI, Uvicorn y `email-validator`; Pydantic se instala como dependencia de FastAPI.

En una base nueva, crea el administrador mediante `python -m presentation.commands.crear_admin`, inicia sesión y autoriza Swagger con el Bearer para gestionar salas. El registro público crea una cuenta de estudiante y su perfil; usa ese `estudiante_id` para reservar. Consulta los [pasos de registro, login y permisos](docs/autenticacion.md). Los registros y sus IDs se conservan al reiniciar Uvicorn. La carga inicial está disponible con `python -m infrastructure.seeders.run`, después de aplicar las migraciones y antes de crear datos del negocio. El volumen de Docker conserva PostgreSQL al detener el contenedor; no elimines ese volumen si necesitas conservar sus datos.

## Problemática y alcance: P1–P7

### P1. Situación actual

Los estudiantes reservan salas de estudio presencialmente o mediante mensajes informales. No existe una consulta centralizada que permita conocer las reservas registradas y sus horarios.

### P2. Actores

- **Estudiante:** registra y consulta sus reservas.
- **Administrador del campus:** administra salas y consulta, registra o resuelve incidencias.

Estos actores tienen cuentas autenticadas y permisos diferenciados. El estudiante gestiona sus propias reservas; el administrador gestiona todas y administra salas y perfiles.

### P3. Consecuencias

Se producen reservas duplicadas o superpuestas, estudiantes encuentran ocupadas salas que creían disponibles y los administradores pierden tiempo resolviendo conflictos manualmente.

### P4. Información administrada

| Entidad | Atributos |
|---|---|
| Sala | `id`, `nombre`, `capacidad`, `ubicacion`, `equipamiento` |
| Estudiante | `id`, `nombre`, `carrera`, `correo`, `activo` |
| Reserva | `id`, `sala_id`, `estudiante_id`, `fecha`, `hora_inicio`, `hora_fin`, `cantidad_personas`, `estado` |
| IncidenciaSala | `id`, `sala_id`, `reporte`, `fecha`, `resuelto` |

Cada sala puede tener muchas reservas e incidencias. Cada estudiante puede tener muchas reservas. Los servicios comprueban la existencia de los recursos relacionados antes de registrar los datos.

Consulta el [diagrama de clases y relaciones del dominio](docs/modelo-dominio.md), con las cuatro entidades, sus atributos y multiplicidades.

### P5. Acciones que permite la API

1. El sistema debe permitir registrar una reserva.
2. El sistema debe permitir listar y consultar una reserva por ID.
3. El sistema debe permitir actualizar una reserva.
4. El sistema debe permitir eliminar una reserva.
5. El sistema debe permitir registrar una sala.
6. El sistema debe permitir listar, consultar y actualizar salas.
7. El sistema debe permitir registrar estudiantes.
8. El sistema debe permitir listar y consultar estudiantes por ID.
9. El sistema debe permitir registrar incidencias para una sala.
10. El sistema debe permitir listar incidencias y cambiar su estado de resolución.
11. El sistema debe permitir filtrar, ordenar y paginar las reservas.

### P6. Fuera de alcance

No incluye frontend ni aplicación móvil. Incluye autenticación JWT, permisos, refresh rotativo, logout y recuperación por correo, además de PostgreSQL. El despliegue institucional y CI/CD siguen pendientes.

### P7. Criterios de aceptación

- Una reserva válida para recursos existentes se crea con HTTP 201.
- Si `hora_fin <= hora_inicio`, la reserva se rechaza con 400.
- Una reserva activa superpuesta en la misma sala y fecha se rechaza con 409.
- Una tercera reserva activa del estudiante durante el mismo día se rechaza con 400.
- Si la cantidad de personas supera la capacidad de la sala, se rechaza con 400.
- Consultar un recurso inexistente devuelve 404; los datos que incumplen el schema devuelven 422.
- La colección de reservas filtra, ordena y pagina, en ese orden, devolviendo sus metadatos.
- Una operación rechazada no modifica el registro existente ni crea uno nuevo.

## Arquitectura

```text
app/
  main.py                   # Ensambla FastAPI, routers y manejadores.
  errors.py                 # Traduce errores de servicios/validación a HTTP.
  openapi_examples.py       # Ejemplos del contrato OpenAPI.
presentation/
  routers/                  # Entrada HTTP y respuestas.
  schemas/dtos/             # Pydantic: creación, actualización, consulta y salida.
  dependencies.py           # Sesión e inyección de servicios por solicitud.
application/services/       # Casos de uso y reglas actuales.
domain/                     # Sala, Estudiante, Reserva e IncidenciaSala independientes.
infrastructure/
  database.py               # Configuración PostgreSQL y sesiones.
  models/                   # Tablas SQLAlchemy con PK, FK y relaciones.
  mappers/                  # Conversiones entre entidades y modelos ORM.
  repositories/             # CRUD SQL, commit y rollback.
  seeders/                  # Datos iniciales; carga completa solo sobre base vacía.
migrations/                 # Alembic: negocio 0001, cuentas 0002 y sesiones/recuperación 0003.
tests/                      # Pruebas automatizadas: unit, integration y e2e.
tests_manual/               # Colección de 70 solicitudes y verificación PostgreSQL/HTTP.
docs/                       # Diagramas de clases y datos.
```

Flujo activo: solicitud → router + DTO Pydantic → entidad de dominio → servicio → repositorio + mapper → modelo ORM → PostgreSQL. La respuesta pasa por el modelo Pydantic de salida. Los servicios no importan Pydantic ni SQLAlchemy; reciben repositorios y trabajan con entidades.

Cada solicitud recibe una sesión. Las escrituras confirman la transacción; ante errores se hace rollback y la sesión siempre se cierra. Los conflictos de integridad se devuelven como HTTP 409 con código `PERSISTENCE_CONFLICT`, sin exponer mensajes internos de SQL.

Para evitar que dos solicitudes validen simultáneamente el mismo horario o cupo, los cambios de reservas y capacidad usan un bloqueo transaccional compartido de PostgreSQL (`pg_advisory_xact_lock`). Se adquiere antes de leer las reglas y se libera al confirmar o revertir. Esta solución serializa esas escrituras, apropiada para el alcance académico; no está pensada para un sistema de gran volumen.

El listado de reservas delega al repositorio los filtros (`WHERE`), el orden (`ORDER BY`) y la paginación (`OFFSET`/`LIMIT`). SQLAlchemy envía estas operaciones a PostgreSQL y solo devuelve los registros de la página solicitada. Una consulta `COUNT` con los mismos filtros obtiene el total sin aplicar el límite; el servicio calcula `total_paginas` y arma la respuesta. Pydantic sigue validando los parámetros de entrada.

### Preparar las tablas PostgreSQL

Con PostgreSQL en ejecución y una base vacía creada, configura `.env` a partir de `.env.example`. Si usas Docker Compose, `docker compose up -d postgres` prepara el servicio y la base configurada. Desde la raíz, con el entorno virtual activado:

```bash
python -m alembic upgrade head
python -m alembic current
```

La migración `0001` crea las cuatro tablas de negocio, `0002` agrega cuentas e intentos de login y `0003` incorpora refresh y recuperación, sin borrar datos previos. Ninguna carga datos. Las tablas no se crean al iniciar FastAPI; se preparan con Alembic (la imagen aplica las migraciones antes de arrancar). El [diagrama de datos](docs/modelo-datos.md) describe las entidades del negocio y la [guía de autenticación](docs/autenticacion.md) explica las nuevas tablas.

Para ejecutar solo las pruebas unitarias, sin conectarse a PostgreSQL:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/unit
```

Las pruebas de modelos y migración usan SQLite temporal únicamente para verificar conversiones, referencias y creación/reversión del esquema. No acreditan la ejecución en PostgreSQL; eso lo comprueban `tests/integration/test_postgres_alembic.py` y las [pruebas automatizadas](#pruebas-automatizadas) E2E. Se puede revisar el SQL PostgreSQL sin conexión con `python -m alembic upgrade head --sql`. La comprobación real de migraciones, CRUD, reinicio y solicitudes simultáneas se puede repetir con el script indicado abajo.

## Reglas y validaciones

**Pydantic** rechaza el carácter NUL (U+0000) en textos de salas, estudiantes e incidencias, incluido el equipamiento. Capacidad y cantidad de personas admiten hasta 2.147.483.647, el máximo de INTEGER en PostgreSQL; valores mayores devuelven 422. También comprueba IDs y cantidades positivas, longitudes, fechas, horas y correos (`EmailStr`). Los estados de reserva son `activa` y `cancelada`. Los modelos de entrada rechazan campos adicionales. Las horas representan la hora local del campus, sin zona horaria.

**Los servicios** aplican las siguientes reglas:

1. La hora final debe ser estrictamente posterior a la inicial. Una reserva no cruza la medianoche.
2. No se admiten reservas activas superpuestas de una sala en la misma fecha. Los horarios contiguos, como 10:00–11:00 y 11:00–12:00, son compatibles.
3. Un estudiante puede tener como máximo dos reservas activas por fecha.
4. La cantidad de personas no puede superar la capacidad de la sala.
5. La sala y el estudiante deben existir al crear o actualizar una reserva; la sala debe existir al registrar una incidencia.
6. Actualizar la capacidad de una sala no puede dejar una reserva activa con más personas que la nueva capacidad: devuelve 409.

Al actualizar una reserva se excluye su propio ID de las comparaciones de superposición y límite diario. Las canceladas no ocupan horario ni consumen el límite, pero deben tener recursos existentes, un horario válido y una cantidad compatible con la capacidad. El campo `activo` del estudiante es informativo: no existe una regla que impida reservar por estar inactivo.

## Contrato de los 15 endpoints

Los schemas completos de entrada y salida se consultan en Swagger. Los IDs de las rutas deben ser enteros positivos.

| Método | Ruta | Entrada JSON | Respuesta exitosa | Errores controlados |
|---|---|---|---|---|
| POST | `/reservas` | `ReservaCrear` | 201, `ReservaRespuesta` | 400, 404, 409, 422 |
| GET | `/reservas` | Parámetros de consulta | 200, `ReservaPagina` | 422 |
| GET | `/reservas/{reserva_id}` | — | 200, `ReservaRespuesta` | 404, 422 |
| PUT | `/reservas/{reserva_id}` | `ReservaActualizar` | 200, `ReservaRespuesta` | 400, 404, 409, 422 |
| DELETE | `/reservas/{reserva_id}` | — | 204, sin cuerpo | 404, 422 |
| POST | `/salas` | `SalaCrear` | 201, `SalaRespuesta` | 422 |
| GET | `/salas` | — | 200, lista de `SalaRespuesta` | — |
| GET | `/salas/{sala_id}` | — | 200, `SalaRespuesta` | 404, 422 |
| PUT | `/salas/{sala_id}` | `SalaActualizar` | 200, `SalaRespuesta` | 404, 409, 422 |
| POST | `/estudiantes` | `EstudianteCrear` | 201, `EstudianteRespuesta` | 422 |
| GET | `/estudiantes` | — | 200, lista de `EstudianteRespuesta` | — |
| GET | `/estudiantes/{estudiante_id}` | — | 200, `EstudianteRespuesta` | 404, 422 |
| POST | `/incidencias` | `IncidenciaSalaCrear` | 201, `IncidenciaSalaRespuesta` | 404, 422 |
| GET | `/incidencias` | — | 200, lista de `IncidenciaSalaRespuesta` | — |
| PUT | `/incidencias/{incidencia_id}` | `IncidenciaSalaActualizar` | 200, `IncidenciaSalaRespuesta` | 404, 422 |

- La API genera los IDs; no deben enviarse en el cuerpo.
- Los POST de reservas, salas y estudiantes incluyen `Location` con la ruta de consulta del nuevo recurso.
- `PUT /reservas/{id}` exige todos los campos editables, incluido `estado`. No se implementa PATCH.
- `PUT /salas/{id}` sustituye sus datos. Omitir `equipamiento` lo deja como lista vacía.
- `equipamiento` es una lista de textos, por ejemplo `["Pizarra"]`.
- Según el DTO del equipo, `PUT /incidencias/{id}` acepta únicamente `{"resuelto": true}` o `{"resuelto": false}`. Conserva sala, reporte y fecha.

### Filtros, ordenamiento y paginación

```http
GET /reservas?sala_id=1&estado=activa&ordenar_por=fecha&direccion=asc&pagina=1&limite=10
```

| Parámetro | Valores / comportamiento |
|---|---|
| `fecha` | Fecha `AAAA-MM-DD`, opcional. |
| `sala_id`, `estudiante_id` | ID positivo, opcional. |
| `estado` | `activa` o `cancelada`, opcional. |
| `ordenar_por` | `fecha`, `hora_inicio`, `hora_fin` o `id`; predeterminado `id`. |
| `direccion` | `asc` o `desc`; predeterminado `asc`. |
| `pagina` | Entero desde 1; predeterminado 1. |
| `limite` | Entero entre 1 y 100; predeterminado 10. |

Los filtros se combinan. El ID desempata el orden. `total` se calcula después de filtrar y antes de paginar. Una página fuera de rango devuelve `items: []` y conserva los totales. Sin coincidencias, `total_paginas` es 0.

Ejemplo de respuesta sin coincidencias:

```json
{"items": [], "total": 0, "pagina": 1, "limite": 10, "total_paginas": 0}
```

### Errores

Los errores controlados de negocio, recursos y validación conservan esta estructura:

```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "No existe una reserva con el ID 999",
    "details": []
  }
}
```

| HTTP | Situación / códigos de error |
|---|---|
| 400 | `INVALID_TIME_RANGE`, `DAILY_RESERVATION_LIMIT`, `ROOM_CAPACITY_EXCEEDED`. |
| 404 | `RESOURCE_NOT_FOUND`. |
| 409 | `RESERVATION_OVERLAP`, `ROOM_CAPACITY_CONFLICT`. |
| 422 | `VALIDATION_ERROR`; `details` contiene `campo`, `mensaje` y `tipo`. |

Las rutas o métodos no implementados conservan los errores predeterminados de FastAPI/Starlette (por ejemplo, `{"detail": "Method Not Allowed"}` para PATCH).

## Pruebas reproducibles

La colección [tests_manual/pruebas.http](tests_manual/pruebas.http) amplía el archivo inicial del rol 4. Contiene 70 casos con resultados esperados, cobertura de los 15 endpoints, reglas de negocio, validaciones y paginación con varios registros.

1. Para la colección manual, inicia Uvicorn conectado a una base de pruebas recién creada y migrada, sin registros y con secuencias nuevas. No uses una base con datos que quieras conservar.
2. En otra terminal, desde la raíz del proyecto y con `.venv` activado, ejecuta:

```bash
python tests_manual/verificar_coleccion.py
```

Para otro puerto:

```bash
python tests_manual/verificar_coleccion.py --base-url http://127.0.0.1:8001
```

El verificador comprueba códigos HTTP, campos esperados, headers declarados, errores uniformes, cuerpo vacío en 204 y cobertura de las operaciones publicadas en OpenAPI. Se detiene en el primer fallo con código de salida 1. Las primeras cuatro consultas exigen una API sin datos; no borra datos para preparar el entorno.

Reiniciar Uvicorn ya no vacía los datos. Para repetir sin borrar tu base normal, usa `python tests_manual/verificar_postgres.py`. No ejecutes solicitudes manuales entre los casos de la colección. Los IDs de ejemplo dependen de una base nueva y de ejecutar la secuencia completa.

También puede ejecutarse manualmente en VS Code con la extensión REST Client, usando **Send Request** en cada bloque de `pruebas.http`, de arriba hacia abajo. Las líneas `# expect` indican qué respuesta revisar; solo el verificador Python las comprueba automáticamente.

### Verificación aislada con PostgreSQL

Con el servicio PostgreSQL disponible y `.env` configurado:

```bash
python tests_manual/verificar_postgres.py
```

El script requiere que el usuario PostgreSQL pueda crear bases (el usuario inicial de Docker tiene ese permiso). Crea una base temporal con nombre aleatorio terminado en `_test`, migra, revierte y vuelve a migrar, ejecuta los 70 casos sobre un Uvicorn temporal, reinicia ese servidor y comprueba los datos. También comprueba dos reservas simultáneas: una debe responder 201 y la otra 409. Al terminar elimina exclusivamente la base temporal que acaba de crear, nunca la base normal del `.env`. No requiere que detengas tu API habitual.

Resultados del bloque actual: [evidencia de persistencia](tests_manual/evidencia-postgresql.md).

### Datos iniciales (seeders)

La carga inicial fue aportada por Benjamín en la rama `2-dominio-datos` (commit `0c0c488`); se incorporó conservando sus datos y ajustando la protección ante bases parcialmente pobladas.

Después de aplicar las migraciones, antes de iniciar la API:

```bash
python -m infrastructure.seeders.run
```

Con la API construida en Docker también puede ejecutarse `docker compose exec api python -m infrastructure.seeders.run`. La imagen debe incluir estos archivos; reconstruirla si fue creada antes de incorporarlos.

El comando carga 3 salas, 3 estudiantes, 5 reservas y 2 incidencias, con relaciones y horarios coherentes. Solo escribe si las cuatro tablas están vacías. Si alguna tiene registros, omite toda la carga y lo informa, sin borrar ni completar tablas parcialmente. Ejecutarlo otra vez no duplica datos. Toda la carga ocurre en una transacción; un error revierte todos los registros de esa ejecución.

Las pruebas HTTP de `pruebas.http` esperan una base vacía, por lo que no deben ejecutarse sobre la base de demostración después de sembrarla. `python tests_manual/verificar_postgres.py` prepara su propia base temporal aislada.

### Cuentas de demostración (no interactivo)

El comando `presentation.commands.crear_admin` crea el primer administrador de forma interactiva. Para preparar cuentas de prueba sin teclear contraseñas (demostración, pruebas E2E, entorno desplegado), `infrastructure.seeders.run_cuentas` crea un administrador (`admin.demo@example.com`) y una cuenta de estudiante (`camila.rojas@example.com`, vinculada al estudiante de ejemplo del mismo correo). **Las contraseñas no están en el repositorio**: se pasan al ejecutar el comando, con al menos 12 caracteres, y solo se guardan como hash Argon2id. No se imprimen ni se escriben en archivos.

```bash
docker compose exec \
  -e SEED_ADMIN_PASSWORD='<contraseña de al menos 12 caracteres>' \
  -e SEED_ESTUDIANTE_PASSWORD='<contraseña de al menos 12 caracteres>' \
  api python -m infrastructure.seeders.run_cuentas
```

Es independiente de la carga de datos de negocio y repetible: crea solo las cuentas que faltan, no cambia las contraseñas de las existentes y funciona aunque las demás tablas ya tengan datos (por ejemplo, en el entorno desplegado). Si falta una variable o es demasiado corta, no crea nada. El estudiante de demostración se crea con `python -m infrastructure.seeders.run`; sin él, solo se crea el administrador. Las contraseñas de demostración se entregan al docente por el canal privado autorizado, nunca en capturas ni en Git.

### Contraseñas: primer avance de autenticación

`infrastructure/security/passwords.py` contiene `Argon2PasswordHasher`, que genera
hashes Argon2id y verifica contraseñas. La librería administra una sal aleatoria
por cada hash. Una contraseña incorrecta o un hash inválido devuelve `False`.
El hash se verifica; no se descifra para recuperar la contraseña original.

Este componente ya se utiliza en registro, login y alta administrativa. Los DTO
de registro y alta administrativa exigen entre 12 y 1024 caracteres; la futura
recuperación reutiliza esta política.

Después de actualizar las dependencias con `python -m pip install -r requirements.txt`,
las pruebas del componente se ejecutan desde la raíz del proyecto:

```bash
python -m unittest tests.unit.test_passwords -v
```

### JWT de acceso: segundo avance de autenticación

`infrastructure/security/access_tokens.py` contiene `AccessTokenManager`, que
emite tokens firmados con HS256 y una vigencia de 15 minutos. Cada token incluye
el ID de la cuenta (`sub`), emisión (`iat`), vencimiento (`exp`), emisor (`iss`),
audiencia (`aud`), propósito `access` e identificador único (`jti`). No incluye
contraseñas ni datos del perfil. Un JWT firmado puede leerse: no debe contener
secretos.

La validación usa exclusivamente HS256 y comprueba firma, vencimiento, emisión,
emisor y audiencia. Los claims son obligatorios y se validan con un modelo
Pydantic estricto. Tokens alterados, sin firma, vencidos, de otro propósito o
con identificadores inválidos producen `InvalidAccessTokenError` con un mensaje
genérico. La vigencia aceptada no puede superar los 15 minutos.

El constructor exige una clave privada del entorno, aleatoria y de al menos
32 bytes; no hay clave predeterminada. La misma clave debe mantenerse entre
reinicios y réplicas. Nunca debe guardarse en Git. Emisor y audiencia pueden
configurarse en el constructor para identificar el despliegue.

Los tokens ya se entregan en login y se exigen mediante Bearer en las rutas de
negocio. Además de la firma se consulta la cuenta y su perfil vigentes en
PostgreSQL y se compara `ver` con la versión actual de credenciales. Los servicios
aplican permisos de administrador y propiedad de las reservas. El login entrega
refresh mediante cookie HttpOnly; existen rotación, logout y recuperación por
SMTP de uso único. Consultar la [guía de sesiones y recuperación](docs/sesiones-recuperacion.md).

Después de instalar las dependencias actualizadas:

```bash
python -m unittest tests.unit.test_access_tokens -v
```

Referencia de implementación: [API oficial de PyJWT](https://pyjwt.readthedocs.io/en/stable/api.html).

## Pruebas automatizadas

Requisitos:

- Entorno virtual activado y Docker en ejecución.
- Archivo `.env` configurado a partir de `.env.example`. Docker Compose lo necesita. Las pruebas leen `DB_HOST`, `DB_PORT`, `DB_USER` y `DB_PASSWORD`; las variables de entorno tienen prioridad sobre `.env`.
- El usuario de PostgreSQL debe poder crear bases (el usuario inicial de Docker puede).

Instala las dependencias y levanta PostgreSQL y Mailpit. No necesitas levantar la API: las pruebas E2E inician la suya en un puerto libre.

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
docker compose up -d postgres mailpit
```

Ejecutar por nivel:

```powershell
python -m pytest tests/unit
python -m pytest tests/integration
python -m pytest tests/e2e
```

Ejecutar todas con cobertura (mínimo 85 %). El primer comando falla si falla una prueba y el segundo si la cobertura no alcanza el mínimo; en una automatización (CI) cualquiera de los dos fallos debe detenerla.

```powershell
python -m coverage run -m pytest
python -m coverage report --omit="tests/*,tests_manual/*,.venv/*" --fail-under=85
```

### Qué cubre cada nivel

| Nivel | Qué comprueba | Servicios |
|---|---|---|
| `tests/unit` | Componentes aislados: configuración, entidades, contraseñas, tokens y SMTP. | Ninguno |
| `tests/integration` | Colaboración entre capas. La mayoría usa SQLite temporal o no usa base. `test_postgres_alembic.py` usa PostgreSQL real: migraciones, restricciones, seeders, registro, rotación de refresh y recuperación, incluidas dos confirmaciones simultáneas. `test_errores_404.py` comprueba que los recursos inexistentes devuelvan 404. | PostgreSQL (solo `test_postgres_alembic.py`) |
| `tests/e2e` | Tres flujos por HTTP contra la API en ejecución: (1) acceso, reserva y logout con rechazo posterior del refresh; (2) recuperación por correo de uso único e invalidación de sesiones; (3) permisos 401, 403 y acceso autorizado según rol y propiedad. | PostgreSQL y Mailpit |

Las pruebas de PostgreSQL y E2E crean bases temporales cuyo nombre termina en `_test`, aplican las migraciones y al terminar eliminan solo esas bases; no usan la base indicada en `DB_NAME`. Si falta un servicio que necesitan, **fallan**: no se omiten.

La prueba de confirmaciones simultáneas depende de cómo se intercalen las solicitudes: ayuda a detectar errores de concurrencia, pero que pase no demuestra que no existan.

Última ejecución registrada (29-11-2026, Windows, Python 3.12.10): 111 pruebas aprobadas, 1 advertencia de recolección de pytest (`TestMailbox`) y 94 % de cobertura. Los resultados se deben volver a comprobar después de cambiar el código.

