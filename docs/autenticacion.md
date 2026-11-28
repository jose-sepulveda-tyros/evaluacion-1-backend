# Registro, login y permisos

Este bloque conecta los componentes Argon2id y JWT con una cuenta persistente,
los endpoints HTTP y las reglas de acceso. El soporte mínimo de datos de cuentas
se agregó para permitir ejecutar el flujo completo; Benjamín puede ampliar ese
contrato de cuentas, sesiones y recuperación. No reemplaza las cuatro
entidades del negocio ni sus datos.

## Preparación local

1. Actualizar dependencias: `python -m pip install -r requirements-dev.txt`.
2. Configurar `DB_*` en `.env` y generar una clave JWT propia:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   Copiar el resultado en `JWT_SECRET_KEY` dentro de `.env`. No pegarlo en Git,
   capturas, mensajes ni documentación. La clave debe ser aleatoria, de al menos
   32 bytes y estable entre reinicios y réplicas. `JWT_ISSUER` y `JWT_AUDIENCE`
   valen `reservas-api` salvo que se configure otra identidad de despliegue.

3. Aplicar `python -m alembic upgrade head`. La revisión vigente es `0003 (head)`.
   Agrega `cuentas`, `intentos_login`, `sesiones_refresh` y `recuperaciones` sin borrar salas, perfiles, reservas o
   incidencias existentes. Una cuenta de estudiante exige un perfil asociado;
   un administrador puede no tener perfil académico. El ID de la cuenta
   persistida siempre existe.
4. Iniciar `uvicorn app.main:app --reload`. La aplicación rechaza el arranque
   si no tiene una clave JWT válida o la configuración de cookies/correo es inválida.

También configurar las variables de cookies y SMTP descritas en
[sesiones y recuperación](sesiones-recuperacion.md). La plantilla `.env.example`
usa desarrollo local explícito; el despliegue institucional debe usar HTTPS,
cookies Secure y SMTP con TLS.

Con Docker se ejecuta `docker compose up -d --build`; la imagen aplica las
migraciones al iniciar. No usar `down -v`: eliminaría el volumen de datos.
La API y PostgreSQL conservan contenedores separados. En Kubero, la API usará
la base institucional por sus variables `DB_*` y la clave JWT como secreto del
entorno, sin incluir la base ni la clave en la imagen.

## Primer administrador

Desde la raíz, con el entorno virtual activado y las migraciones aplicadas:

```bash
python -m presentation.commands.crear_admin
```

En Docker:

```bash
docker compose exec api python -m presentation.commands.crear_admin
```

El comando pide correo y contraseña dos veces. La contraseña no se muestra ni
se pasa como argumento de terminal. Exige la misma política de 12 a 1024
caracteres y guarda Argon2id. No existe un endpoint público para crear admins,
un administrador predeterminado ni una contraseña compartida en el repositorio.

## Uso en Swagger

1. Abrir `/docs` y usar `POST /auth/registro`:

   ```json
   {
     "nombre": "Estudiante de prueba",
     "carrera": "Informática",
     "correo": "estudiante@example.com",
     "password": "Una contraseña de ejemplo 2026!"
   }
   ```

   Esta contraseña es solo un ejemplo: elegir una propia en el entorno real.
   Se crea una cuenta con rol `estudiante` y un perfil nuevo en una única
   transacción. No acepta `id`, `rol`, `activo` ni `estudiante_id` del cliente.
   Si el correo ya corresponde a un perfil anterior, no se adjudica ese perfil:
   devuelve 409. Vincular perfiles antiguos requiere un proceso administrativo
   verificado; no se ha implementado una vinculación pública automática.
2. Usar `POST /auth/login` con `correo` y `password`. La respuesta contiene
   `access_token`, `token_type: bearer`, `expires_in: 900` y `csrf_token`.
   El refresh se guarda automáticamente en una cookie HttpOnly y no aparece en el JSON.
3. Copiar solo `access_token` en el botón **Authorize**, esquema **BearerAuth**.
   Swagger añade `Authorization: Bearer <token>` a las solicitudes.
4. Ejecutar `GET /auth/me`: muestra la identidad autenticada, sin contraseña,
   hash ni versión interna de credenciales.
5. Para reservar, usar el `estudiante_id` de esa cuenta. Una cuenta de estudiante
   no puede enviar el ID de otro perfil ni acceder a sus reservas por URL.

El access JWT se devuelve en JSON; el refresh opaco se guarda en una cookie
HttpOnly con SameSite Strict y Secure en producción. El consumidor debe proteger
el access y usar HTTPS en el despliegue. No se permite CORS entre orígenes; solo
se aceptan los orígenes configurados para las operaciones de autenticación.
El login devuelve `Cache-Control: no-store`.

## Permisos

| Operación | Estudiante | Administrador |
|---|---|---|
| Consultar salas | Sí | Sí |
| Crear o actualizar salas | No | Sí |
| Crear, listar, consultar, actualizar o borrar reservas | Solo propias | Todas |
| Listar reservas sin filtro de estudiante | Solo las propias | Todas |
| Filtrar explícitamente por otro estudiante | 403 | Sí |
| Crear o listar perfiles de estudiantes | No | Sí |
| Consultar un perfil por ID | Solo el propio | Todos |
| Reportar una incidencia | Sí | Sí |
| Listar incidencias o cambiar su estado | No | Sí |

Las comprobaciones de propiedad y reglas viven en servicios. La cuenta se
obtiene del JWT y se consulta en PostgreSQL en cada solicitud. Cambiar un ID en
la URL, el cuerpo o un filtro no cambia quién está autenticado. Las escrituras
de reservas autorizan y modifican bajo el mismo bloqueo transaccional que las
reglas, para evitar una reasignación entre ambas comprobaciones.

## Seguridad implementada

- Contraseñas con Argon2id y sal aleatoria; `SecretStr` en DTO, `EmailStr`, campos
  acotados y campos adicionales prohibidos. Las respuestas filtran los secretos.
- JWT HS256 con algoritmo permitido fijo, firma, `sub`, `iat`, `exp`, `iss`,
  `aud`, `purpose`, `jti` y `ver` obligatorios. Vigencia máxima: 15 minutos.
- `ver` debe coincidir con `credential_version` vigente en la cuenta. Esto
  invalida el acceso al completar la recuperación de contraseña. Las cuentas o perfiles inactivos y cuentas
  eliminadas son rechazados aunque la firma del token siga siendo válida.
- Login con el mismo 401 genérico para cuenta desconocida, contraseña incorrecta
  o cuenta inactiva. Se verifica un hash ficticio con el mismo algoritmo cuando
  el correo no existe, sin prometer tiempos de red idénticos.
- Contadores persistentes: 5 intentos por combinación correo+IP cada 15 minutos
  y 30 por IP cada minuto. Incluyen intentos exitosos. Se reinician al concluir
  la ventana, sin bloqueo permanente de cuentas. Una respuesta 429 incluye
  `Retry-After`. En PostgreSQL se actualizan bajo bloqueo transaccional compartido.
  La tabla conserva claves de agrupación SHA-256; no guarda contraseñas o tokens.
- La IP se toma del cliente de la conexión. Si hay proxy, configurar únicamente
  proxies confiables en Uvicorn/Kubero; no confiar ciegamente en encabezados
  `X-Forwarded-For` enviados por el público. Los límites por IP pueden agrupar
  usuarios de una misma red y deben ajustarse al volumen real del despliegue.
- 401 significa credencial ausente o inválida; incluye `WWW-Authenticate: Bearer`.
  403 significa cuenta autenticada sin permiso. Todos conservan el contrato JSON
  de errores del proyecto.

## Pruebas y continuidad

```bash
python -m unittest discover -s tests -v
python tests_manual/verificar_postgres.py
```

La suite local usa una base SQLite temporal para el flujo HTTP en proceso. El
segundo comando crea una base PostgreSQL temporal, aplica y revierte migraciones,
prepara un administrador aleatorio, ejecuta las 70 pruebas de negocio por HTTP
real y verifica autenticación, propiedad de reservas y persistencia al reiniciar
Uvicorn. Finalmente elimina solo esa base temporal. No necesita borrar ni
detener la API habitual. El usuario PostgreSQL de pruebas requiere crear bases.

Para ejecutar la colección histórica de negocio por separado, configurar
`API_TEST_TOKEN` con acceso de administrador. El verificador envía ese Bearer y
cubre las 15 operaciones de negocio; `/auth/*` se comprueba en la suite específica
y en la verificación PostgreSQL. Nunca guardar ese token en archivos versionados.

Refresh rotativo, logout y recuperación de uso único ya están implementados.
Los tres escenarios E2E con PostgreSQL y SMTP reales se ejecutan mediante
`python tests_manual/verificar_sesiones.py`; consultar [sesiones y recuperación](sesiones-recuperacion.md).
Siguen pendientes la cobertura global del 85 %, CI/CD y despliegue institucional.

Referencias: [seguridad JWT de FastAPI](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/),
[API de PyJWT](https://pyjwt.readthedocs.io/en/stable/api.html) y
[transacciones de SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/session_basics.html).
