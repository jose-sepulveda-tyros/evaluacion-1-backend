# Modelo de datos PostgreSQL

Este esquema corresponde a los modelos de `infrastructure/models/` y a las migraciones `0001_crear_tablas.py` (negocio), `0002_cuentas.py` (cuentas e intentos de login) y `0003_sesiones_recuperacion.py` (sesiones refresh y recuperación). Los endpoints usan estas tablas mediante repositorios SQLAlchemy y sesiones por solicitud.

```mermaid
erDiagram
    salas ||--o{ reservas : recibe
    estudiantes ||--o{ reservas : realiza
    salas ||--o{ incidencias : registra
    estudiantes |o--o| cuentas : perfil
    cuentas ||--o{ sesiones_refresh : sesiones
    cuentas ||--o{ recuperaciones : permisos
    salas {
        integer id PK
        varchar nombre
        integer capacidad
        varchar ubicacion
        json equipamiento
    }
    estudiantes {
        integer id PK
        varchar nombre
        varchar carrera
        varchar correo
        boolean activo
    }
    reservas {
        integer id PK
        integer sala_id FK
        integer estudiante_id FK
        date fecha
        time hora_inicio
        time hora_fin
        integer cantidad_personas
        varchar estado
    }
    incidencias {
        integer id PK
        integer sala_id FK
        varchar reporte
        date fecha
        boolean resuelto
    }
    cuentas {
        integer id PK
        varchar correo UK
        varchar password_hash
        varchar rol
        integer estudiante_id FK, UK
        boolean activo
        integer credential_version
    }
    intentos_login {
        varchar clave PK
        integer inicio
        integer cantidad
    }
    sesiones_refresh {
        varchar id PK
        integer cuenta_id FK
        varchar family_id
        varchar token_hash UK
        varchar csrf_hash
        bigint created_at
        bigint expires_at
        bigint used_at
        bigint revoked_at
        integer credential_version
    }
    recuperaciones {
        varchar jti PK
        integer cuenta_id FK
        bigint created_at
        bigint expires_at
        integer credential_version
        bigint consumed_at
    }
```

- Todas las tablas tienen un ID entero generado por la base y columnas obligatorias (`NOT NULL`).
- Sala tiene nombre de hasta 80 caracteres, ubicación de hasta 120 y equipamiento como lista JSON.
- Estudiante tiene nombre y carrera de hasta 80 caracteres y correo de hasta 254. No se añade una restricción de correo único porque el contrato actual permite repetirlo.
- Reserva utiliza fechas y horas sin zona horaria; `estado` se guarda como texto de hasta 9 caracteres. Pydantic restringe sus valores a `activa` y `cancelada`.
- Incidencia tiene un reporte de hasta 500 caracteres y una referencia obligatoria a la sala.
- Las tres claves foráneas tienen índices. Impiden guardar referencias inexistentes y eliminar registros padres mientras tengan referencias; no se borra información relacionada en cascada.
- Las validaciones de entrada siguen en Pydantic y las reglas de capacidad, horarios, superposición y límite diario siguen en los servicios. Las FK refuerzan la integridad de las relaciones en la base.

## Tablas de acceso (migraciones 0002 y 0003)

Las tablas de acceso no reemplazan las cuatro del negocio: se agregan con migraciones que solo crean tablas nuevas, así que pueden aplicarse sobre una base con datos sin modificarlos.

- `cuentas` (0002): `correo` único. `estudiante_id` es opcional y único (un estudiante, una cuenta; un admin no necesita perfil). Los `CHECK` limitan `rol` a `estudiante` o `admin`, exigen perfil a quien no es admin y impiden una versión negativa. Guarda solo `password_hash` (Argon2id). `credential_version` sube al cambiar credenciales y debe coincidir con el claim `ver` del access token.
- `intentos_login` (0002): contadores de intentos; la clave es un SHA-256 de agrupación y no se guardan contraseñas ni tokens.
- `sesiones_refresh` (0003): una fila por refresh token; solo se guarda `token_hash` (el token nunca) y `csrf_hash`. `family_id` agrupa las rotaciones de una sesión: `used_at` marca un token ya rotado y su reutilización revoca la familia (`revoked_at`). `token_hash` es único.
- `recuperaciones` (0003): una fila por permiso de recuperación, identificada por el `jti` del JWT. `consumed_at` nulo significa permiso sin usar; al restablecer la contraseña se consume y se anulan los demás pendientes de la cuenta.
- Las fechas de estas tablas son enteros (`bigint`) en segundos Unix. Las claves foráneas a `cuentas` usan `ON DELETE CASCADE` y tienen índice.
- Rotación, cierre de sesión y restablecimiento se ejecutan en una transacción con bloqueo, de modo que un mismo refresh o permiso no se consuma dos veces.

## Preparación y reversión

Ejecuta `python -m alembic upgrade head` para crear las tablas. El comando usa las variables DB_* de `.env`, sin guardar credenciales en `alembic.ini`. Las tablas se crean mediante migración, nunca al arrancar la API.

En una base desechable de pruebas, `python -m alembic downgrade base` revierte las migraciones y elimina todas las tablas y sus datos; `downgrade 0001` elimina solo las tablas de acceso y conserva las del negocio. No ejecutar sobre una base con datos que quieras conservar. Después puede repetirse `upgrade head`.

El ciclo completo se verificó en PostgreSQL mediante `tests_manual/verificar_postgres.py`: migraciones, 63 casos de API, persistencia tras reiniciar y dos reservas simultáneas. Los seeders se ejecutan con `python -m infrastructure.seeders.run` y solo cargan si las cuatro tablas están vacías. El listado de reservas ejecuta filtros, orden y paginación en SQL; calcula el total filtrado mediante COUNT sin LIMIT ni OFFSET.
