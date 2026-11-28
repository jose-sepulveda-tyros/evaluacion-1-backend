"""Tres escenarios E2E: API, PostgreSQL y correo SMTP reales, siempre aislados.

Requiere Docker Desktop y PostgreSQL accesible con DB_* y permiso CREATE DATABASE.
Ejecutar desde la raíz: python tests_manual/verificar_sesiones.py
Nunca borra datos ni mensajes de los servicios habituales.
"""
import json
import argparse
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

import psycopg2
from psycopg2 import sql
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from infrastructure.database import build_database_url
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.security.passwords import Argon2PasswordHasher


class Client:
    def __init__(self, base):
        self.base = base
        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))
        self.access = ""
        self.csrf = ""

    def request(self, method, path, body=None, headers=None):
        values = {"Content-Type": "application/json"}
        if self.access:
            values["Authorization"] = "Bearer " + self.access
        values.update(headers or {})
        req = Request(self.base + path, method=method, headers=values,
                      data=None if body is None else json.dumps(body).encode())
        try:
            response = self.opener.open(req, timeout=15)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read() or "null")

    def register(self, correo, password):
        status, account = self.request("POST", "/auth/registro", {
            "nombre": "Alumno de prueba", "carrera": "Informática", "correo": correo, "password": password})
        assert status == 201, "El registro E2E debe responder 201"
        return account

    def login(self, correo, password):
        status, body = self.request("POST", "/auth/login", {"correo": correo, "password": password})
        assert status == 200, "El login E2E debe responder 200"
        self.access, self.csrf = body["access_token"], body["csrf_token"]

    def refresh_cookie(self):
        return next(cookie.value for cookie in self.cookies if cookie.name == "refresh_token")

    def refresh(self):
        status, body = self.request("POST", "/auth/refresh", headers={"X-CSRF-Token": self.csrf})
        if status == 200:
            self.access, self.csrf = body["access_token"], body["csrf_token"]
        return status


def wait_url(url):
    for _ in range(150):
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, OSError):
            time.sleep(.1)
    raise RuntimeError("Un servicio temporal no inició a tiempo")


def mailbox_token(base, correo, exclude=()):
    for _ in range(100):
        with urlopen(base + "/api/v1/messages", timeout=5) as response:
            messages = json.load(response)["messages"]
        for message in messages:
            if not any(recipient["Address"] == correo for recipient in message["To"]):
                continue
            with urlopen(base + "/api/v1/message/" + message["ID"], timeout=5) as response:
                text = json.load(response)["Text"]
            matches = re.findall(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", text)
            for token in matches:
                if token not in exclude:
                    return token
        time.sleep(.1)
    raise RuntimeError("No llegó el correo de recuperación al Mailpit temporal")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker-image", help="Ejecuta la API desde una imagen; requiere el contenedor reservas-postgres")
    args = parser.parse_args()
    docker = shutil.which("docker") or "/Applications/Docker.app/Contents/Resources/bin/docker"
    subprocess.run([docker, "info"], check=True, capture_output=True)
    url = build_database_url()
    admin = psycopg2.connect(host=url.host, port=url.port, user=url.username,
                            password=url.password, dbname="postgres")
    admin.autocommit = True
    name = "sesiones_" + uuid.uuid4().hex[:12] + "_test"
    mail_name = "mailpit-sesiones-test-" + uuid.uuid4().hex[:10]
    api_name = "api-sesiones-test-" + uuid.uuid4().hex[:10]
    network = None
    if args.docker_image:
        networks = json.loads(subprocess.check_output([docker, "inspect", "--format",
            "{{json .NetworkSettings.Networks}}", "reservas-postgres"], text=True))
        network = next(iter(networks))
    created = mail_started = False
    server = None
    engine = None
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    def stop():
        nonlocal server
        if server is not None:
            if isinstance(server, str):
                subprocess.run([docker, "rm", "-f", server], check=True, capture_output=True)
            else:
                server.terminate()
                server.wait(timeout=10)
            server = None

    def start(env):
        nonlocal server
        if args.docker_image:
            container_env = dict(env, DB_HOST="reservas-postgres", DB_PORT="5432",
                                 SMTP_HOST=mail_name, SMTP_PORT="1025")
            command = [docker, "run", "-d", "--name", api_name, "--network", network,
                       "-p", f"127.0.0.1:{port}:8000"]
            for key in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD",
                        "JWT_SECRET_KEY", "JWT_ISSUER", "JWT_AUDIENCE", "APP_ENV",
                        "AUTH_COOKIE_SECURE", "AUTH_TRUSTED_ORIGINS", "SMTP_HOST", "SMTP_PORT",
                        "SMTP_FROM", "SMTP_STARTTLS", "SMTP_USERNAME", "SMTP_PASSWORD"):
                if key in container_env:
                    command.extend(["-e", key])
            subprocess.run(command + [args.docker_image], env=container_env,
                           check=True, capture_output=True)
            server = api_name
        else:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host",
                "127.0.0.1", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_url(base + "/openapi.json")

    try:
        with admin.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        created = True
        mail_command = [docker, "run", "-d", "--name", mail_name]
        if network:
            mail_command.extend(["--network", network])
        subprocess.run(mail_command + ["-p", "127.0.0.1::1025", "-p", "127.0.0.1::8025", "axllent/mailpit:v1.27.4"],
            check=True, capture_output=True)
        mail_started = True

        def published_port(container_port):
            mapping = subprocess.check_output([docker, "port", mail_name, container_port], text=True).strip()
            return mapping.rsplit(":", 1)[1]

        mail_base = "http://127.0.0.1:" + published_port("8025/tcp")
        wait_url(mail_base + "/api/v1/messages")
        env = dict(os.environ, DB_NAME=name, JWT_SECRET_KEY=secrets.token_urlsafe(48),
            APP_ENV="development", AUTH_COOKIE_SECURE="false", AUTH_TRUSTED_ORIGINS=base,
            SMTP_HOST="127.0.0.1", SMTP_PORT=published_port("1025/tcp"),
            SMTP_STARTTLS="false", SMTP_USERNAME="", SMTP_PASSWORD="")
        migration = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                   env=env, capture_output=True, text=True)
        if migration.returncode:
            raise RuntimeError("Falló la migración de la base E2E temporal")
        engine = create_engine(url.set(database=name))
        password, new_password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        with Session(engine) as session:
            CuentaRepository(session).crear_admin("admin-e2e@example.com", Argon2PasswordHasher().hash_password(password))
        start(env)
        admin_client = Client(base)
        admin_client.login("admin-e2e@example.com", password)
        status, room = admin_client.request("POST", "/salas", {
            "nombre": "Sala E2E", "capacidad": 4, "ubicacion": "Piso 1", "equipamiento": []})
        assert status == 201

        # 1. Credenciales, negocio, rotación persistente y logout.
        user = Client(base)
        account = user.register("flujo@example.com", password)
        user.login("flujo@example.com", password)
        assert user.request("GET", "/auth/me")[0] == 200
        data = {"sala_id": room["id"], "estudiante_id": account["estudiante_id"],
            "fecha": "2026-12-20", "hora_inicio": "10:00", "hora_fin": "11:00",
            "cantidad_personas": 2, "estado": "activa"}
        status, reservation = user.request("POST", "/reservas", data)
        assert status == 201
        assert user.refresh() == 200
        stop(); start(env)
        assert user.refresh() == 200
        assert user.request("GET", "/reservas/" + str(reservation["id"]))[0] == 200
        refresh, csrf = user.refresh_cookie(), user.csrf
        assert user.request("POST", "/auth/logout", headers={"X-CSRF-Token": csrf})[0] == 204
        assert user.request("POST", "/auth/refresh", headers={"Cookie": "refresh_token=" + refresh,
            "X-CSRF-Token": csrf})[0] == 401
        print("E2E 1/3 OK: login, operación protegida, rotación, reinicio y logout con refresh rechazado")

        # 2. El JWT se obtiene desde el correo SMTP real, nunca desde la API.
        one, two = Client(base), Client(base)
        one.register("recuperacion@example.com", password)
        one.login("recuperacion@example.com", password)
        two.login("recuperacion@example.com", password)
        snapshots = [(client.access, client.refresh_cookie(), client.csrf) for client in (one, two)]
        status, message = one.request("POST", "/auth/recuperacion/solicitar", {"correo": "recuperacion@example.com"})
        assert status == 202 and "token" not in message
        reset = mailbox_token(mail_base, "recuperacion@example.com")
        one.request("POST", "/auth/recuperacion/solicitar", {"correo": "recuperacion@example.com"})
        second_reset = mailbox_token(mail_base, "recuperacion@example.com", exclude=(reset,))
        assert one.request("POST", "/auth/recuperacion/confirmar", {"token": reset, "password": new_password})[0] == 204
        for token in (reset, second_reset):
            assert one.request("POST", "/auth/recuperacion/confirmar", {"token": token, "password": new_password})[0] == 400
        for access, refresh, csrf in snapshots:
            assert one.request("GET", "/auth/me", headers={"Authorization": "Bearer " + access})[0] == 401
            assert one.request("POST", "/auth/refresh", headers={"Cookie": "refresh_token=" + refresh,
                "X-CSRF-Token": csrf})[0] == 401
        assert one.request("POST", "/auth/login", {"correo": "recuperacion@example.com", "password": password})[0] == 401
        one.login("recuperacion@example.com", new_password)
        print("E2E 2/3 OK: recuperación desde SMTP, uso único, nueva contraseña e invalidación de todas las credenciales previas")

        # 3. Identidad, permisos, replay y competencia sobre permisos de un uso.
        other = Client(base)
        other.register("permisos@example.com", password)
        other.login("permisos@example.com", password)
        assert Client(base).request("GET", "/salas")[0] == 401
        assert other.request("POST", "/salas", {"nombre": "Sala ajena", "capacidad": 4,
            "ubicacion": "Piso 1", "equipamiento": []})[0] == 403
        assert other.request("GET", "/reservas/" + str(reservation["id"]))[0] == 403
        assert admin_client.request("GET", "/reservas/" + str(reservation["id"]))[0] == 200
        old_cookie, old_csrf = other.refresh_cookie(), other.csrf
        def concurrent_refresh(_):
            client = Client(base)
            status, body = client.request("POST", "/auth/refresh", headers={
                "Cookie": "refresh_token=" + old_cookie, "X-CSRF-Token": old_csrf})
            return status, body, client
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(concurrent_refresh, range(2)))
        assert sorted(result[0] for result in results) == [200, 401]
        _, renewed, successful_client = next(result for result in results if result[0] == 200)
        assert successful_client.request("POST", "/auth/refresh", headers={"X-CSRF-Token": renewed["csrf_token"]})[0] == 401
        other.request("POST", "/auth/recuperacion/solicitar", {"correo": "permisos@example.com"})
        token = mailbox_token(mail_base, "permisos@example.com")
        def concurrent_reset(_):
            return Client(base).request("POST", "/auth/recuperacion/confirmar", {"token": token, "password": new_password})[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(concurrent_reset, range(2))) == [204, 400]
        print("E2E 3/3 OK: 401/403, permisos correctos, replay revoca descendientes y recuperación concurrente permite un solo uso")
        print("Resultado: 3 escenarios E2E correctos con API, PostgreSQL y Mailpit reales")
        return 0
    finally:
        stop()
        if engine is not None:
            engine.dispose()
        if mail_started:
            subprocess.run([docker, "rm", "-f", mail_name], check=True, capture_output=True)
        if created:
            with admin.cursor() as cursor:
                cursor.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
        admin.close()


if __name__ == "__main__":
    raise SystemExit(main())
