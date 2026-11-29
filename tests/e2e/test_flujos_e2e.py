"""Pruebas E2E: cliente HTTP externo contra la API en ejecución.

Cada ejecución crea una base temporal, aplica las migraciones y levanta su propia
API en un puerto libre. Nunca usa DB_NAME: la base normal del proyecto no se toca.

Requiere PostgreSQL y Mailpit en ejecución:
    docker compose up -d postgres mailpit
Si falta un servicio, las pruebas FALLAN (no se omiten).

No importa módulos de la aplicación: la API se usa solo como proceso y por HTTP.
"""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from uuid import uuid4

import httpx2
import psycopg2
from dotenv import dotenv_values
from psycopg2 import sql

ROOT = Path(__file__).resolve().parents[2]
# Correo del administrador que crea infrastructure.seeders.run_cuentas.
CORREO_ADMIN = "admin.demo@example.com"


def _configuracion() -> dict:
    """Las variables del entorno tienen prioridad sobre .env (útil en CI)."""
    valores = {**dotenv_values(ROOT / ".env"), **os.environ}
    config = {
        "DB_HOST": valores.get("DB_HOST") or "localhost",
        "DB_PORT": valores.get("DB_PORT") or "5432",
        "DB_USER": valores.get("DB_USER") or "",
        "DB_PASSWORD": valores.get("DB_PASSWORD") or "",
        "MAILPIT_URL": valores.get("E2E_MAILPIT_URL") or "http://127.0.0.1:8025",
        "SMTP_HOST": valores.get("E2E_SMTP_HOST") or "localhost",
        "SMTP_PORT": valores.get("E2E_SMTP_PORT") or "1025",
    }
    if not config["DB_USER"] or not config["DB_PASSWORD"]:
        raise RuntimeError("E2E: define DB_USER y DB_PASSWORD en el entorno o en .env")
    return config


def _puerto_libre() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _clave() -> str:
    """Contraseña aleatoria en cada ejecución: ninguna queda escrita en Git."""
    return "E2e-" + secrets.token_urlsafe(24)


class FlujosEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # addClassCleanup limpia aunque la preparación falle a mitad de camino.
        config = _configuracion()
        cls._verificar_mailpit(config)
        base_temporal = cls._crear_base(config)

        puerto = _puerto_libre()
        cls.api_url = f"http://127.0.0.1:{puerto}"
        cls.mailpit_url = config["MAILPIT_URL"]
        entorno = {
            **os.environ,
            "DB_HOST": config["DB_HOST"],
            "DB_PORT": config["DB_PORT"],
            "DB_USER": config["DB_USER"],
            "DB_PASSWORD": config["DB_PASSWORD"],
            "DB_NAME": base_temporal,
            "JWT_SECRET_KEY": secrets.token_urlsafe(48),
            "JWT_ISSUER": "reservas-api",
            "JWT_AUDIENCE": "reservas-api",
            "APP_ENV": "development",
            "AUTH_COOKIE_SECURE": "false",
            "AUTH_TRUSTED_ORIGINS": cls.api_url,
            "SMTP_HOST": config["SMTP_HOST"],
            "SMTP_PORT": config["SMTP_PORT"],
            "SMTP_FROM": "reservas@example.com",
            "SMTP_STARTTLS": "false",
            "SMTP_USERNAME": "",
            "SMTP_PASSWORD": "",
        }
        cls._ejecutar(["-m", "alembic", "upgrade", "head"], entorno)

        clave_admin = _clave()
        cls._ejecutar(
            ["-m", "infrastructure.seeders.run_cuentas"],
            {**entorno, "SEED_ADMIN_PASSWORD": clave_admin, "SEED_ESTUDIANTE_PASSWORD": _clave()},
        )
        cls._iniciar_api(entorno, puerto)

        with httpx2.Client(base_url=cls.api_url, timeout=10.0) as api:
            respuesta = api.post("/auth/login", json={"correo": CORREO_ADMIN, "password": clave_admin})
        if respuesta.status_code != 200:
            raise RuntimeError(f"E2E: el administrador de prueba no pudo ingresar: {respuesta.status_code}")
        cls.admin = {"Authorization": f"Bearer {respuesta.json()['access_token']}"}

    # ---------- Preparación del entorno ----------

    @staticmethod
    def _verificar_mailpit(config) -> None:
        try:
            httpx2.get(f"{config['MAILPIT_URL']}/api/v1/messages", timeout=3.0).raise_for_status()
        except httpx2.HTTPError as error:
            raise RuntimeError(
                "E2E: Mailpit no responde. Ejecuta: docker compose up -d postgres mailpit"
            ) from error

    @classmethod
    def _crear_base(cls, config) -> str:
        try:
            conexion = psycopg2.connect(
                host=config["DB_HOST"], port=config["DB_PORT"], user=config["DB_USER"],
                password=config["DB_PASSWORD"], dbname="postgres", connect_timeout=5,
            )
        except psycopg2.OperationalError as error:
            raise RuntimeError(
                "E2E: no se pudo conectar a PostgreSQL. Revisa .env y ejecuta: "
                "docker compose up -d postgres mailpit"
            ) from error
        conexion.autocommit = True
        cls.addClassCleanup(conexion.close)

        nombre = f"reservas_e2e_{uuid4().hex[:12]}_test"
        with conexion.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre)))

        def eliminar() -> None:
            # Solo elimina la base que esta ejecución acaba de crear.
            with conexion.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nombre))
                )

        cls.addClassCleanup(eliminar)
        return nombre

    @staticmethod
    def _ejecutar(argumentos, entorno) -> None:
        proceso = subprocess.run(
            [sys.executable, *argumentos], cwd=ROOT, env=entorno,
            capture_output=True, text=True, errors="replace", timeout=60,
        )
        if proceso.returncode:
            raise RuntimeError(f"E2E: falló {' '.join(argumentos)}\n{proceso.stdout}{proceso.stderr}")

    @classmethod
    def _iniciar_api(cls, entorno, puerto) -> None:
        registro = tempfile.TemporaryFile(mode="w+b")
        cls.addClassCleanup(registro.close)
        proceso = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(puerto)],
            cwd=ROOT, env=entorno, stdout=registro, stderr=subprocess.STDOUT,
        )

        def detener() -> None:
            proceso.terminate()
            try:
                proceso.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proceso.kill()
                proceso.wait()

        cls.addClassCleanup(detener)
        limite = time.monotonic() + 30
        while time.monotonic() < limite and proceso.poll() is None:
            try:
                if httpx2.get(f"{cls.api_url}/openapi.json", timeout=1.0).status_code == 200:
                    return
            except httpx2.HTTPError:
                pass
            time.sleep(0.2)
        registro.seek(0)
        raise RuntimeError("E2E: la API no inició\n" + registro.read().decode(errors="replace")[-3000:])

    # ---------- Ayudas de los flujos ----------

    def setUp(self) -> None:
        self.api = httpx2.Client(base_url=self.api_url, timeout=10.0)
        self.addCleanup(self.api.close)

    def estado(self, respuesta, esperado):
        self.assertEqual(
            respuesta.status_code, esperado,
            f"{respuesta.request.method} {respuesta.request.url.path}",
        )
        return respuesta

    def registrar(self):
        correo = f"e2e.{uuid4().hex[:10]}@example.com"
        clave = _clave()
        cuenta = self.estado(self.api.post("/auth/registro", json={
            "nombre": "Estudiante E2E", "carrera": "Informática",
            "correo": correo, "password": clave,
        }), 201).json()
        self.assertEqual(cuenta["rol"], "estudiante")
        return correo, clave, cuenta["estudiante_id"]

    def login(self, correo, clave):
        respuesta = self.estado(
            self.api.post("/auth/login", json={"correo": correo, "password": clave}), 200
        )
        sesion = {
            "bearer": {"Authorization": f"Bearer {respuesta.json()['access_token']}"},
            "csrf": respuesta.json()["csrf_token"],
            "refresh": respuesta.cookies.get("refresh_token"),
        }
        self.assertTrue(sesion["refresh"], "login no entregó la cookie refresh_token")
        self.api.cookies.clear()
        return sesion

    def con_refresh(self, ruta, sesion):
        """Envía exactamente el refresh y el CSRF indicados, aunque ya sean antiguos."""
        self.api.cookies.clear()
        respuesta = self.api.post(ruta, headers={
            "X-CSRF-Token": sesion["csrf"], "Cookie": f"refresh_token={sesion['refresh']}",
        })
        self.api.cookies.clear()
        return respuesta

    def renovar(self, sesion):
        respuesta = self.estado(self.con_refresh("/auth/refresh", sesion), 200)
        nueva = {
            "bearer": {"Authorization": f"Bearer {respuesta.json()['access_token']}"},
            "csrf": respuesta.json()["csrf_token"],
            "refresh": respuesta.cookies.get("refresh_token"),
        }
        self.assertTrue(nueva["refresh"])
        self.assertNotEqual(nueva["refresh"], sesion["refresh"])
        return nueva

    def crear_sala(self):
        return self.estado(self.api.post("/salas", headers=self.admin, json={
            "nombre": f"Sala E2E {uuid4().hex[:8]}", "capacidad": 5,
            "ubicacion": "Biblioteca", "equipamiento": ["Pizarra"],
        }), 201).json()["id"]

    @staticmethod
    def datos_reserva(sala_id, estudiante_id):
        return {
            "sala_id": sala_id, "estudiante_id": estudiante_id, "fecha": "2026-12-20",
            "hora_inicio": "10:00:00", "hora_fin": "11:00:00", "cantidad_personas": 3,
        }

    def tokens_de_recuperacion(self, correo, cantidad):
        """Lee los permisos desde el correo de prueba y borra solo esos mensajes."""
        with httpx2.Client(base_url=self.mailpit_url, timeout=10.0) as mailpit:
            limite = time.monotonic() + 10
            ids = []
            while time.monotonic() < limite:
                mensajes = mailpit.get("/api/v1/messages", params={"limit": 200}).json()["messages"]
                ids = [m["ID"] for m in mensajes
                       if correo in [d["Address"].lower() for d in m.get("To") or []]]
                if len(ids) >= cantidad:
                    break
                time.sleep(0.2)
            self.assertEqual(len(ids), cantidad, "no llegaron los correos de recuperación")
            tokens = []
            for mensaje_id in ids:
                texto = mailpit.get(f"/api/v1/message/{mensaje_id}").json()["Text"]
                candidatos = [linea.strip() for linea in texto.splitlines()
                              if linea.strip().count(".") == 2 and " " not in linea.strip()]
                self.assertEqual(len(candidatos), 1, "el correo no contiene un único JWT")
                tokens.append(candidatos[0])
            mailpit.request("DELETE", "/api/v1/messages", json={"IDs": ids}).raise_for_status()
        return tokens

    # ---------- Escenario 1: acceso y negocio ----------

    def test_flujo_1_acceso_negocio_y_logout(self) -> None:
        sala_id = self.crear_sala()
        correo, clave, estudiante_id = self.registrar()
        self.estado(self.api.post("/auth/login", json={"correo": correo, "password": _clave()}), 401)

        sesion = self.login(correo, clave)
        yo = self.estado(self.api.get("/auth/me", headers=sesion["bearer"]), 200).json()
        self.assertEqual(yo["correo"], correo)

        # Operación protegida: crear y luego consultar lo que quedó guardado.
        datos = self.datos_reserva(sala_id, estudiante_id)
        creada = self.estado(
            self.api.post("/reservas", headers=sesion["bearer"], json=datos), 201
        ).json()
        consultada = self.estado(
            self.api.get(f"/reservas/{creada['id']}", headers=sesion["bearer"]), 200
        ).json()
        self.assertEqual(consultada, creada)
        self.assertEqual(consultada["sala_id"], sala_id)
        self.assertEqual(consultada["estudiante_id"], estudiante_id)

        # Regla principal: un horario superpuesto se rechaza y no se guarda.
        self.estado(self.api.post("/reservas", headers=sesion["bearer"], json=datos), 409)
        listado = self.estado(self.api.get("/reservas", headers=sesion["bearer"]), 200).json()
        self.assertEqual(listado["total"], 1)
        self.assertEqual(listado["items"], [creada])

        renovada = self.renovar(sesion)
        self.estado(self.api.get("/auth/me", headers=renovada["bearer"]), 200)

        # Logout y luego renovación rechazada con esa misma sesión.
        self.estado(self.con_refresh("/auth/logout", renovada), 204)
        self.estado(self.con_refresh("/auth/refresh", renovada), 401)

        # En otra sesión: reutilizar un refresh antiguo revoca también al nuevo.
        otra = self.login(correo, clave)
        descendiente = self.renovar(otra)
        self.estado(self.con_refresh("/auth/refresh", otra), 401)
        self.estado(self.con_refresh("/auth/refresh", descendiente), 401)

    # ---------- Escenario 2: recuperación ----------

    def test_flujo_2_recuperacion_uso_unico_e_invalidacion_de_sesiones(self) -> None:
        correo, clave_anterior, _ = self.registrar()
        sesion_previa = self.login(correo, clave_anterior)
        self.estado(self.api.get("/auth/me", headers=sesion_previa["bearer"]), 200)

        # Dos solicitudes: al usar un permiso, el otro pendiente debe anularse.
        for _ in range(2):
            self.estado(self.api.post("/auth/recuperacion/solicitar", json={"correo": correo}), 202)
        usado, pendiente = self.tokens_de_recuperacion(correo, 2)
        self.assertNotEqual(usado, pendiente)

        clave_nueva, clave_rechazada = _clave(), _clave()
        self.estado(self.api.post("/auth/recuperacion/confirmar",
                                  json={"token": usado, "password": clave_nueva}), 204)
        for token in (usado, pendiente):
            self.estado(self.api.post("/auth/recuperacion/confirmar",
                                      json={"token": token, "password": clave_rechazada}), 400)

        # Las sesiones anteriores ya no dan acceso ni permiten renovar.
        self.estado(self.api.get("/auth/me", headers=sesion_previa["bearer"]), 401)
        self.estado(self.con_refresh("/auth/refresh", sesion_previa), 401)

        for clave in (clave_anterior, clave_rechazada):
            self.estado(self.api.post("/auth/login", json={"correo": correo, "password": clave}), 401)
        nueva = self.login(correo, clave_nueva)
        self.estado(self.api.get("/auth/me", headers=nueva["bearer"]), 200)

    # ---------- Escenario 3: permisos ----------

    def test_flujo_3_permisos_por_rol_y_propiedad(self) -> None:
        correo_a, clave_a, estudiante_a = self.registrar()
        correo_b, clave_b, _ = self.registrar()
        duena = self.login(correo_a, clave_a)["bearer"]
        ajeno = self.login(correo_b, clave_b)["bearer"]

        # La misma operación: sin credencial, sin permiso y con permiso.
        sala = {"nombre": f"Sala permisos {uuid4().hex[:8]}", "capacidad": 5, "ubicacion": "Piso 2"}
        self.estado(self.api.post("/salas", json=sala), 401)
        self.estado(self.api.post("/salas", json=sala, headers=ajeno), 403)
        antes = self.estado(self.api.get("/salas", headers=self.admin), 200).json()
        self.assertNotIn(sala["nombre"], [s["nombre"] for s in antes])
        sala_id = self.estado(self.api.post("/salas", json=sala, headers=self.admin), 201).json()["id"]
        guardada = self.estado(self.api.get(f"/salas/{sala_id}", headers=self.admin), 200).json()
        self.assertEqual(guardada["nombre"], sala["nombre"])

        # Reservas ajenas: otro estudiante no puede verlas ni modificarlas.
        datos = self.datos_reserva(sala_id, estudiante_a)
        reserva = self.estado(self.api.post("/reservas", json=datos, headers=duena), 201).json()
        ruta = f"/reservas/{reserva['id']}"
        cambio = {**datos, "cantidad_personas": 1, "estado": "activa"}
        self.estado(self.api.get(ruta), 401)
        self.estado(self.api.get(ruta, headers=ajeno), 403)
        self.estado(self.api.put(ruta, json=cambio, headers=ajeno), 403)
        self.estado(self.api.delete(ruta, headers=ajeno), 403)
        self.estado(self.api.get("/reservas", params={"estudiante_id": estudiante_a}, headers=ajeno), 403)
        propias = self.estado(self.api.get("/reservas", headers=ajeno), 200).json()
        self.assertEqual(propias["total"], 0)
        self.assertEqual(self.estado(self.api.get(ruta, headers=duena), 200).json(), reserva)

        # Incidencias: el estudiante reporta, solo el administrador resuelve.
        incidencia = self.estado(self.api.post("/incidencias", headers=duena, json={
            "sala_id": sala_id, "reporte": "Proyector sin señal", "fecha": "2026-12-20",
        }), 201).json()
        ruta_incidencia = f"/incidencias/{incidencia['id']}"
        self.estado(self.api.put(ruta_incidencia, json={"resuelto": True}, headers=duena), 403)
        resuelta = self.estado(
            self.api.put(ruta_incidencia, json={"resuelto": True}, headers=self.admin), 200
        ).json()
        self.assertTrue(resuelta["resuelto"])