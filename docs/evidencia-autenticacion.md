# Evidencia del bloque de registro, login y permisos

Registro histórico del bloque integrado en `8ec21c0`. La evidencia posterior
de refresh, logout y recuperación está en [evidencia-sesiones.md](evidencia-sesiones.md).

Fecha: 28/11/2026. Rama: `3-api-logica`. Cambios preparados sobre `d8b4cd5`;
al registrar el commit se debe asociar esta evidencia a su SHA. No se realizó
commit, push, merge ni despliegue institucional durante estas verificaciones.

## Verificaciones ejecutadas

| Verificación | Resultado |
|---|---|
| `python -m unittest discover -s tests -q` | 65 pruebas, OK, salida 0 |
| `python tests_manual/verificar_postgres.py` | Salida 0; base PostgreSQL temporal eliminada al terminar |
| Colección histórica de negocio con Bearer administrativo | 70 casos correctos, 15 operaciones cubiertas |
| Migraciones PostgreSQL | Upgrade, downgrade y upgrade; revisión `0002`; metadatos coinciden con ORM |
| Cambio de `0001` a `0002` con datos existentes (suite local) | Conserva el perfil previo y no crea cuentas automáticamente |
| HTTP real con PostgreSQL | Registro, login, me, reserva propia, rechazo de acceso ajeno y CRUD autorizado |
| Reinicio del servidor de pruebas | Cuenta, token vigente, reservas y límite de intentos persisten |
| Concurrencia de reservas en PostgreSQL | Dos solicitudes sobre el mismo horario: 201 y 409 |
| Versión de credenciales en PostgreSQL | Incrementar la versión invalida el acceso anterior con 401 |
| Permisos de incidencias | Estudiante puede reportar pendiente; crear resuelta devuelve 403 |
| Construcción de `reservas-auth-review:local` | Imagen construida correctamente |
| Ejecución de esa imagen en contenedor temporal con PostgreSQL | Arranque y `0002 (head)`, registro, login, me y respuestas 401/403 correctos |
| Secretos en la imagen | Verificado que `/code/.env` no existe |
| `python -m pip check` | Sin dependencias incompatibles |
| `git diff --check` | Sin errores de espacios |

La revisión independiente detectó que un estudiante podía crear una incidencia
ya resuelta. Se reprodujo con una prueba fallida (201 en vez de 403), se agregó
el permiso correspondiente en el servicio de autorización y la suite final pasó.

Los recursos Docker y bases usados para ejecutar la imagen fueron temporales y
se eliminaron al finalizar. Se conservaron los servicios y datos habituales del
proyecto. La imagen local de revisión permanece disponible para inspección.

## Límites de esta evidencia

La suite local HTTP usa SQLite aislado y no se presenta como una suite de
integración PostgreSQL. La comprobación PostgreSQL indicada sí usa conexiones
y servidor HTTP reales. No se ha medido cobertura global del 85 %, ni probado
refresh, logout o recuperación, que no estaban implementados en ese bloque. La imagen
se construyó y verificó localmente; no se publicó en GHCR ni se desplegó en Kubero.

Los pasos de configuración y reproducción están en [autenticacion.md](autenticacion.md).
