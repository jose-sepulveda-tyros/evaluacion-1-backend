# Refresh, logout y recuperación

El access JWT dura 15 minutos. El login también entrega una cookie `refresh_token`
de hasta 7 días y un `csrf_token` en JSON. El refresh es aleatorio, no es un JWT,
no aparece en el cuerpo JSON y en PostgreSQL solo se guarda su hash SHA-256.
Las contraseñas humanas siguen usando Argon2id.

## Ejecutar y probar en Swagger

1. Revisar `.env` y ejecutar `docker compose up -d --build`. La migración
   `0003 (head)` agrega sesiones y permisos de recuperación sin borrar datos
   anteriores. SMTP y PostgreSQL permanecen separados de la API.
2. Abrir `http://127.0.0.1:8000/docs` y hacer login. El navegador guarda la
   cookie HttpOnly automáticamente. Autorizar el access mediante **Authorize**.
3. Copiar `csrf_token` del login. En `POST /auth/refresh`, pegarlo en el campo
   `X-CSRF-Token` y ejecutar. La cookie se renueva automáticamente; la respuesta
   contiene otro access y otro `csrf_token`. Conservar siempre el último CSRF.
4. En `POST /auth/logout`, usar el último `X-CSRF-Token`. Devuelve 204 y elimina
   la cookie. Ese refresh y sus descendientes quedan revocados en la base.

El navegador no permite leer la cookie HttpOnly desde JavaScript ni desde el
JSON de Swagger. No hay que copiar el refresh manualmente. Un cliente de consola
debe conservar cookies y enviar el CSRF correspondiente.

Logout revoca la renovación de esa sesión. Un access ya emitido puede seguir
vigente durante sus 15 minutos; no se promete revocación inmediata de ese JWT
al cerrar sesión. La recuperación de contraseña sí invalida todos los access
y refresh anteriores, incluso los de otros dispositivos.

## Recuperar contraseña desde el correo

1. Usar `POST /auth/recuperacion/solicitar` con `{"correo":"tu-cuenta@example.com"}`.
   Tanto si existe como si no, devuelve el mismo 202 y mensaje genérico.
2. En desarrollo, abrir `http://127.0.0.1:8025` y entrar al correo recibido en
   Mailpit. El token aparece únicamente en el correo. No hay un endpoint que
   devuelva el token de recuperación.
3. Copiar el token en `POST /auth/recuperacion/confirmar`, junto con `password`:

   ```json
   {
     "token": "COPIAR_AQUI_EL_TOKEN_DEL_CORREO",
     "password": "Elegir una nueva contraseña propia de 12 caracteres o más"
   }
   ```

4. La confirmación correcta devuelve 204. Un segundo uso devuelve 400, y la
   contraseña anterior deja de permitir login. Iniciar sesión con la nueva y
   actualizar **Authorize** en Swagger: el access anterior ya no es válido.

El backend no incluye una pantalla web de recuperación. El correo entrega las
instrucciones y el permiso para el endpoint; no se presenta un enlace a una
página inexistente. La contraseña nueva usa la misma política que el registro:
entre 12 y 1024 caracteres, validada con Pydantic antes de consumir el permiso.

## Protección y persistencia

- Refresh: 48 bytes aleatorios, hash en base, expiración absoluta de 7 días.
  Renovarlo no prolonga esa fecha. Cada renovación consume el registro anterior
  y emite uno nuevo en la misma familia. La cookie tiene HttpOnly, Path `/auth`,
  SameSite Strict, no tiene Domain y usa Secure en producción.
- CSRF: comprobante aleatorio ligado al registro de la sesión. Se entrega en
  JSON y se exige en `X-CSRF-Token` para renovar/cerrar. Su hash se compara en
  tiempo constante. También se verifican Origin y Fetch Metadata. No se habilita
  CORS entre orígenes. Este cliente debe operar desde el mismo origen que la API.
- Replay: reutilizar un refresh consumido, con su CSRF correcto, confirma la
  revocación de toda la familia antes de responder 401. El descendiente recién
  emitido tampoco podrá renovar. Los clientes deben serializar renovaciones;
  dos renovaciones concurrentes del mismo refresh activan esa protección.
- Recuperación: JWT HS256 de 10 minutos, clave derivada independiente del access,
  audiencia y propósito `password_reset`, ID de cuenta, versión y `jti` únicos.
  Un access no sirve para recuperar y un permiso de recuperación no sirve para
  acceder a rutas. En la base se guarda `jti` y su estado; no el JWT completo.
- Consumo único: una transacción verifica el permiso, cambia el hash Argon2id,
  incrementa `credential_version`, revoca todos los refresh y consume todos los
  permisos pendientes de esa cuenta. Los access anteriores fallan por su versión.
- Concurrencia: login, rotación, revocación y confirmación comparten el bloqueo
  transaccional 4 de PostgreSQL. Dos confirmaciones simultáneas producen 204 y
  400; no pueden cambiar la contraseña dos veces con el mismo permiso.
- Solicitudes limitadas: recuperación admite 3 por correo+IP/15 minutos y 10
  por IP/minuto. Confirmación tiene límites separados. No se bloquea la cuenta
  ni se comparte el contador con login; pedir recuperación no impide acceder
  con la contraseña todavía válida. El correo se envía después de responder.
- Un fallo SMTP solo registra un error genérico sin destinatario, token ni
  contraseña. La API mantiene el 202 genérico. No existe una cola duradera de
  reintentos: revisar el servicio SMTP y volver a solicitar si el envío falla.

## Variables y producción

La plantilla `.env.example` distingue desarrollo explícitamente:

| Variable | Desarrollo local | Producción/Kubero |
|---|---|---|
| `APP_ENV` | `development` | `production` |
| `AUTH_COOKIE_SECURE` | `false` para HTTP local | `true` obligatorio |
| `AUTH_TRUSTED_ORIGINS` | Origen exacto de Swagger, sin barra final | Origen HTTPS institucional exacto |
| `SMTP_HOST` | `localhost` para Uvicorn local | Host SMTP real |
| `SMTP_HOST_DOCKER` | `mailpit` en Compose local | Solo aplica a Compose; usar host SMTP real si se usa allí |
| `SMTP_PORT` | `1025` | Puerto del proveedor, normalmente `587` |
| `SMTP_STARTTLS` | `false` para Mailpit | `true` obligatorio |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | Vacíos para Mailpit | Secretos del proveedor cuando exige autenticación |

La aplicación usa valores seguros de producción por defecto y rechaza cookies
inseguras, orígenes HTTP o SMTP sin STARTTLS en producción. No inventar una URL
institucional ni publicar el buzón de pruebas. En Kubero se publica la imagen
de la API y se configura PostgreSQL institucional por `DB_*`; Mailpit es un
servicio local de pruebas, no la base de datos ni el correo de producción.

## Pruebas reproducibles

```bash
python -m unittest discover -s tests -q
python tests_manual/verificar_postgres.py
python tests_manual/verificar_sesiones.py
```

Las pruebas locales usan SQLite aislado y cubren rechazo, expiración y políticas
sin esperas manuales. El verificador PostgreSQL conserva las 70 pruebas de
negocio. El verificador de sesiones inicia una API y un Mailpit temporales y
crea su propia base PostgreSQL. Comprueba tres escenarios HTTP completos, lee
el token desde el correo SMTP real y comprueba rotación/consumo concurrentes.
Después elimina solo esos recursos temporales.

También se verifica la imagen final:

```bash
docker build -t reservas-sesiones-review:local .
python tests_manual/verificar_sesiones.py --docker-image reservas-sesiones-review:local
```

Este modo requiere el contenedor local `reservas-postgres`; API y correo de la
prueba se conectan a su red pero usan exclusivamente una base temporal propia.
No detiene la API habitual ni cambia sus registros.

Referencias: [cookies de FastAPI](https://fastapi.tiangolo.com/advanced/response-cookies/),
[recuperación OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html),
[CSRF OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
y [Mailpit en Docker](https://mailpit.axllent.org/docs/install/docker/).
