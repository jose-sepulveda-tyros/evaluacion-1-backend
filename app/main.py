from fastapi import FastAPI
from contextlib import asynccontextmanager

from app.errors import registrar_manejadores
from presentation.routers.estudiantes import router as estudiantes_router
from presentation.routers.incidencias import router as incidencias_router
from presentation.routers.reservas import router as reservas_router
from presentation.routers.salas import router as salas_router
from presentation.routers.auth import router as auth_router
from presentation.auth_dependencies import get_token_manager, get_mailer
from infrastructure.security.auth_settings import load_auth_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fallar al arrancar si falta la clave; nunca funcionar con una clave común.
    get_token_manager()
    load_auth_settings()
    get_mailer()
    yield

app = FastAPI(
    title="API de Reservas",
    version="0.1.0",
    lifespan=lifespan,
)

registrar_manejadores(app)
app.include_router(auth_router)
app.include_router(reservas_router)
app.include_router(salas_router)
app.include_router(estudiantes_router)
app.include_router(incidencias_router)
