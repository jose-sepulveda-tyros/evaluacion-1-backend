# Modelo de dominio: reservas de salas de estudio

El sistema contiene **cuatro entidades de negocio** y **tres relaciones uno a muchos**; a ellas se agrega la cuenta de acceso, descrita al final. El diagrama representa sus atributos actuales, contrastados con los modelos Pydantic del proyecto. Cada entidad tiene un ID y al menos cuatro atributos adicionales.

```mermaid
classDiagram
    direction TB

    class Sala {
        +int id
        +str nombre
        +int capacidad
        +str ubicacion
        +list~str~ equipamiento
    }

    class Estudiante {
        +int id
        +str nombre
        +str carrera
        +EmailStr correo
        +bool activo
    }

    class Reserva {
        +int id
        +int sala_id
        +int estudiante_id
        +date fecha
        +time hora_inicio
        +time hora_fin
        +int cantidad_personas
        +Literal estado
    }

    class IncidenciaSala {
        +int id
        +int sala_id
        +str reporte
        +date fecha
        +bool resuelto
    }

    Sala "1" --> "0..*" Reserva : tiene
    Estudiante "1" --> "0..*" Reserva : realiza
    Sala "1" --> "0..*" IncidenciaSala : registra
```

`estado` es un `Literal` con los valores `activa` y `cancelada`. `EmailStr` valida el formato del correo; `date` y `time` representan fechas y horas. Las horas de reserva se expresan sin zona horaria, como hora local del campus.

## Cómo leer las relaciones

| Relación | Significado | Referencia utilizada |
|---|---|---|
| Sala 1 → 0..* Reserva | Una sala puede no tener reservas o tener varias. Cada reserva pertenece a una sola sala. | `Reserva.sala_id` |
| Estudiante 1 → 0..* Reserva | Un estudiante puede no tener reservas o tener varias. Cada reserva pertenece a un solo estudiante. | `Reserva.estudiante_id` |
| Sala 1 → 0..* IncidenciaSala | Una sala puede no tener incidencias o tener varias. Cada incidencia corresponde a una sola sala. | `IncidenciaSala.sala_id` |

Los números indican multiplicidad: `1` significa exactamente uno y `0..*` significa cero o muchos. El límite de dos reservas activas por estudiante y fecha es una regla de negocio; no elimina la relación uno a muchos porque un estudiante puede acumular reservas en fechas diferentes.

## Correspondencia con el código

Las entidades independientes ya existen como dataclasses en `domain/`: `Sala`, `Estudiante`, `Reserva` e `IncidenciaSala`. No dependen de Pydantic ni de SQLAlchemy. Los DTO están en `presentation/schemas/dtos/`; los modelos de tablas están en `infrastructure/models/` y los mappers en `infrastructure/mappers/`.

Los servicios en `application/services/` reciben entidades de dominio y repositorios SQL. Los routers convierten los DTO de entrada a entidades; los modelos Pydantic de respuesta validan la salida. Los repositorios de `infrastructure/repositories/` usan mappers para guardar y recuperar las entidades mediante SQLAlchemy.

Los DTO de creación no reciben el ID. Cada entidad tiene dos formas: la **nueva** (`NuevaSala`, `NuevoEstudiante`, `NuevaReserva`, `NuevaIncidenciaSala`), sin campo `id`, que es lo que reciben servicios y repositorios al crear o reemplazar; y la **persistida** (`Sala`, `Estudiante`, `Reserva`, `IncidenciaSala`), que hereda de la nueva y tiene `id: int` obligatorio. Solo la base de datos asigna el ID: ya no existen IDs `None` ni ficticios. `IncidenciaSalaActualizar` sigue permitiendo cambiar únicamente `resuelto`.

Las relaciones de las nuevas tablas están documentadas en [modelo-datos.md](modelo-datos.md). La API utiliza estas claves foráneas en PostgreSQL; los servicios también comprueban los recursos relacionados antes de escribir.

## Reglas vinculadas al modelo

- `Reserva.hora_fin` debe ser posterior a `hora_inicio`.
- Dos reservas activas de una misma sala y fecha no pueden tener horarios superpuestos. Los horarios contiguos sí se permiten.
- Un estudiante puede tener como máximo dos reservas activas durante una misma fecha.
- `Reserva.cantidad_personas` no puede superar `Sala.capacidad`.
- Reducir la capacidad de una sala no puede dejar reservas activas con más personas que la nueva capacidad.

Las reglas anteriores se implementan en los servicios; Pydantic se ocupa de tipos, formatos y restricciones de campos. Los estados `Estudiante.activo` e `IncidenciaSala.resuelto` se almacenan, pero actualmente no bloquean reservas ni modifican la disponibilidad de una sala.

## Cuenta de acceso

La cuenta (`domain/cuenta.py`) es una identidad distinta del perfil de negocio `Estudiante`: quién inicia sesión no es lo mismo que a quién pertenecen las reservas. La cuenta persistida siempre tiene `id`. Las sesiones refresh y los permisos de recuperación no son entidades de dominio: se guardan en tablas propias (ver [modelo-datos.md](modelo-datos.md)) y el servicio de autenticación solo maneja resultados internos (`SesionEmitida`, `SesionPersistida`).

```mermaid
classDiagram
    direction LR

    class Cuenta {
        +int id
        +str correo
        +Rol rol
        +int estudiante_id
        +bool activo
        +int credential_version
        -str password_hash
    }

    class Estudiante

    Estudiante "0..1" <-- "0..1" Cuenta : perfil
```

| Concepto | Decisión |
|---|---|
| Perfil | `estudiante_id` es opcional y único: un estudiante tiene como máximo una cuenta y un administrador no necesita perfil. Una cuenta de estudiante exige perfil. |
| Rol | `estudiante` o `admin`. El cliente nunca lo elige al registrarse. |
| Contraseña | Solo existe `password_hash` (Argon2id), excluido de la representación de la entidad; nunca el texto. |
| Versión de credenciales | `credential_version` sube al restablecer la contraseña e invalida los access tokens anteriores (claim `ver`) y las sesiones previas. |
