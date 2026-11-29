# Publicar la imagen de la API para Kubero UCT

El workflow `.github/workflows/docker-build.yml` prueba la API con PostgreSQL y
Mailpit temporales y exige una cobertura global mínima del 85 %. Si algo falla,
no construye ni publica la imagen. En PR y en `3-api-logica` comprueba también
la construcción; publica en GHCR únicamente desde `main`.

## Pasos

1. Crear el commit y hacer push desde GitHub Desktop en `3-api-logica`.
2. Revisar en Actions que pase `Pruebas e imagen Docker` y abrir un PR a `main`.
3. Después del merge, esperar que termine el workflow de `main`.
4. En el paquete de GitHub, abrir Package settings y cambiar su visibilidad a
   Public. Kubero UCT necesita imágenes públicas. Esta acción se hace una sola vez.
5. En Kubero usar Container Image con:
   - Imagen: `ghcr.io/jose-sepulveda-tyros/evaluacion-1-backend`
   - Etiqueta: `sha-<SHA completo del commit publicado>` (permite repetir o revertir
     el despliegue). También se publica `latest`.
   - Puerto: `8000`.
   - Una réplica inicialmente: la imagen ejecuta las migraciones antes de arrancar.
   - Comprobación HTTP: `/docs`, que no necesita autenticación.

El workflow usa el `GITHUB_TOKEN` automático: no necesita contraseñas personales
ni las claves de la base de datos de la universidad. La contraseña de CI solo
pertenece al PostgreSQL temporal del runner; no sirve para ningún entorno real.
La imagen se construye para Linux amd64.

## Configuración en Kubero

Importar un `.env` preparado para ese entorno, por fuera de Git y de la imagen.
La API lee `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` y `DB_PASSWORD`; no lee
`DATABASE_URL`. Usar el host interno mostrado por el complemento PostgreSQL,
puerto 5432 y sus credenciales. No usar localhost como host de la base.

Configurar también `JWT_SECRET_KEY` propia del servidor, `JWT_ISSUER`,
`JWT_AUDIENCE`, `APP_ENV=production`, `AUTH_COOKIE_SECURE=true` y
`AUTH_TRUSTED_ORIGINS` con el origen HTTPS real, sin ruta ni barra final.

El correo de recuperación requiere `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`,
`SMTP_STARTTLS=true`, y las credenciales `SMTP_USERNAME` / `SMTP_PASSWORD` del
servicio elegido. Mailpit local no envía correos de producción. Esta configuración
queda pendiente hasta disponer de un proveedor SMTP.

Publicar una imagen no despliega nada automáticamente en Kubero. Antes de crear
recursos, confirmar el pipeline del equipo ICINF1108-S1-G4, dominio y configuración.
Este workflow aún no implementa lint, formato ni autodeploy del resto de la rúbrica.

Referencias:
- https://github.com/BenjaminEspinozaFK/kubero-uct-docs/blob/main/docs/despliegue.md
- https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images
