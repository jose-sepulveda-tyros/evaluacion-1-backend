# Evidencia de refresh, logout y recuperación

Fecha: 28/11/2026. Rama `3-api-logica`. Bloque preparado sobre `8ec21c0`, sin
commit ni push automáticos. Asociar esta evidencia al SHA cuando se registre
el commit de este bloque.

| Verificación ejecutada | Resultado |
|---|---|
| `python -m unittest discover -s tests -q` | 88 pruebas correctas; salida 0 |
| `python tests_manual/verificar_postgres.py` | Salida 0; 70 casos y 15 operaciones de negocio con PostgreSQL |
| Migraciones PostgreSQL | Upgrade, downgrade y upgrade; esquema ORM coincidente; head `0003` |
| `python tests_manual/verificar_sesiones.py` | 3 escenarios E2E correctos con API, PostgreSQL y Mailpit reales |
| Imagen `reservas-sesiones-review:local` | Construcción correcta |
| `python tests_manual/verificar_sesiones.py --docker-image reservas-sesiones-review:local` | 3 escenarios E2E correctos ejecutando la API dentro de la imagen |
| `docker compose config --quiet` | Configuración válida sin imprimir variables privadas |
| `python -m pip check` | Sin dependencias incompatibles |
| `git diff --check` | Sin errores de espacios |

Imagen final verificada:
`sha256:65499523071b5f804bdee60d94242efe1d2a9a1354edc0c693225e21ece7592f`.

## Escenarios reales

1. Registro y login, operación de negocio protegida, renovación rotativa,
   reinicio de API conservando la sesión y logout que impide renovar.
2. Solicitud de recuperación, token extraído del correo SMTP recibido por
   Mailpit, cambio de contraseña, segundo uso rechazado, invalidación de otro
   permiso pendiente, de los access y refresh de dos sesiones anteriores, y
   login exitoso solo con la nueva contraseña.
3. Acceso sin credencial 401, cuenta sin permiso 403 y administrador autorizado;
   dos refresh simultáneos devuelven 200/401 y revocan el descendiente; dos
   confirmaciones simultáneas del mismo permiso devuelven 204/400.

Las pruebas locales adicionales comprueban expiraciones sin esperar, propósito
y clave de JWT separados, claims obligatorios, contraseña mínima reutilizada,
CSRF ausente/incorrecto, origen ajeno, cookies de producción Secure y límites
de recuperación independientes del login.

La revisión de seguridad independiente detectó que un error de configuración
SMTP podía mostrar su contraseña. Se reprodujo con una clave ficticia y una
prueba fallida; se corrigió ocultando la entrada de errores Pydantic y pasando
la contraseña como `SecretStr` antes de validar. La prueba final y la suite
completa pasaron. Los hosts y opciones SMTP de Compose ahora son explícitos.

Las bases, API y buzones utilizados para los E2E eran temporales y se eliminaron
al terminar. La API habitual y sus datos no se reiniciaron ni modificaron. La
imagen de revisión queda local; no se publicó en GHCR ni se desplegó en Kubero.

## Límites

La suite local no sustituye pruebas en PostgreSQL: por eso se ejecutaron además
los verificadores reales. Esta evidencia no certifica cobertura global del 85 %,
CI/CD, permisos de la plataforma institucional ni HTTPS público. SMTP real de
producción requiere configuración y credenciales del entorno. El envío usa
tareas después de responder y no tiene una cola duradera de reintentos.

La guía de uso está en [sesiones-recuperacion.md](sesiones-recuperacion.md).
