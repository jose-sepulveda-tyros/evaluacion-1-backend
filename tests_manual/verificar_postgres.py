"""Verificación aislada; nunca restablece la base normal del proyecto."""
import os, sys, subprocess, socket, time, json, uuid, secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import psycopg2
from psycopg2 import sql
from sqlalchemy import create_engine, inspect
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from infrastructure.database import build_database_url, Base
from infrastructure import models
from infrastructure.repositories.cuenta_repository import CuentaRepository
from infrastructure.security.passwords import Argon2PasswordHasher
from sqlalchemy.orm import Session

url = build_database_url()
admin = psycopg2.connect(host=url.host,port=url.port,user=url.username,password=url.password,dbname='postgres')
admin.autocommit=True
name='reservas_'+uuid.uuid4().hex[:12]+'_test'
with admin.cursor() as cursor:cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
env=dict(os.environ,DB_NAME=name,JWT_SECRET_KEY=secrets.token_urlsafe(48),
         APP_ENV='development',AUTH_COOKIE_SECURE='false',SMTP_HOST='localhost')
engine=create_engine(url.set(database=name))
server=None
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
base=f'http://127.0.0.1:{port}'
env['AUTH_TRUSTED_ORIGINS']=base
def run(*args):
 p=subprocess.run([sys.executable,*args],env=env,capture_output=True,text=True)
 if p.returncode:raise RuntimeError(p.stdout+p.stderr)
 return p.stdout

def start():
 global server
 server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 for _ in range(100):
  try:urlopen(base+'/openapi.json',timeout=1);return
  except Exception:time.sleep(.1)
 raise RuntimeError('El servidor de pruebas no inició')
def stop():
 global server
 if server:server.terminate();server.wait(timeout=10);server=None

token = ""
def request(method,path,body=None,auth=None):
 data=None if body is None else json.dumps(body).encode()
 headers={'Content-Type':'application/json'}
 selected = token if auth is None else auth
 if selected: headers['Authorization']='Bearer '+selected
 req=Request(base+path,data=data,method=method,headers=headers)
 try:
  with urlopen(req,timeout=15) as r:return r.status,json.loads(r.read() or 'null')
 except HTTPError as e:return e.code,json.loads(e.read())
try:
 run('-m','alembic','upgrade','head')
 run('-m','alembic','downgrade','base')
 run('-m','alembic','upgrade','head')
 with engine.connect() as conn:
  assert MigrationContext.configure(conn).get_current_revision()=='0003'
  assert compare_metadata(MigrationContext.configure(conn),Base.metadata)==[]
 print('OK PostgreSQL: upgrade / downgrade / upgrade; esquema coincide con ORM')
 admin_password=secrets.token_urlsafe(24)
 with Session(engine) as session:
  CuentaRepository(session).crear_admin('admin-test@example.com', Argon2PasswordHasher().hash_password(admin_password))
 start()
 status,login=request('POST','/auth/login',{'correo':'admin-test@example.com','password':admin_password})
 assert status==200
 token=login['access_token']
 env['API_TEST_TOKEN']=token
 output=run('tests_manual/verificar_coleccion.py','--base-url',base)
 print(output.splitlines()[-1])
 status,before=request('GET','/reservas')
 assert status==200 and before['total']>0
 stop();start()
 assert request('GET','/reservas')==(200,before)
 print('OK PostgreSQL: reservas conservadas después de reiniciar Uvicorn')
 # Dos solicitudes paralelas no pueden ocupar el mismo horario.
 status,sala=request('POST','/salas',{'nombre':'Sala concurrencia','capacidad':10,'ubicacion':'Piso 2','equipamiento':[]})
 assert status==201
 alumnos=[]
 for n in range(2):
  status,a=request('POST','/estudiantes',{'nombre':f'Alumno paralelo {n}','carrera':'Informática','correo':f'paralelo{n}@example.com','activo':True})
  assert status==201;alumnos.append(a['id'])
 def reservar(alumno):
  return request('POST','/reservas',{'sala_id':sala['id'],'estudiante_id':alumno,'fecha':'2026-12-10','hora_inicio':'10:00','hora_fin':'11:00','cantidad_personas':2,'estado':'activa'})
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(reservar,alumnos))
 assert sorted(status for status,_ in results)==[201,409],results
 print('OK PostgreSQL: solicitudes simultáneas -> 201 y 409, sin superposición')
 # Autenticación y permisos por HTTP real, sin sustituir API, ORM ni PostgreSQL.
 assert request('GET','/salas',auth='')[0]==401
 students=[]
 for n in range(2):
  correo=f'auth-student-{n}@example.com'
  status,account=request('POST','/auth/registro',{'nombre':f'Alumno auth {n}','carrera':'Informática','correo':correo,'password':admin_password})
  assert status==201
  status,login=request('POST','/auth/login',{'correo':correo,'password':admin_password})
  assert status==200
  students.append((account,login['access_token']))
 own,own_token=students[0];other,other_token=students[1]
 assert request('GET','/auth/me',auth=own_token)[1]['id']==own['id']
 assert request('POST','/salas',{'nombre':'Sala prohibida','capacidad':4,'ubicacion':'Piso 1','equipamiento':[]},auth=own_token)[0]==403
 data={'sala_id':sala['id'],'estudiante_id':own['estudiante_id'],'fecha':'2026-12-12','hora_inicio':'10:00','hora_fin':'11:00','cantidad_personas':2,'estado':'activa'}
 status,reserva=request('POST','/reservas',data,auth=own_token)
 assert status==201
 assert request('GET','/reservas',auth=other_token)[1]['total']==0
 assert request('GET',f"/reservas/{reserva['id']}",auth=other_token)[0]==403
 assert request('DELETE',f"/reservas/{reserva['id']}",auth=other_token)[0]==403
 assert request('PUT',f"/reservas/{reserva['id']}",data,auth=own_token)[0]==200
 stop();start()
 assert request('GET','/auth/me',auth=own_token)[0]==200
 assert request('GET',f"/reservas/{reserva['id']}",auth=own_token)[0]==200
 assert request('DELETE',f"/reservas/{reserva['id']}",auth=own_token)[0]==204
 incidence={'sala_id':sala['id'],'reporte':'Sin plumones','fecha':'2026-12-12','resuelto':True}
 assert request('POST','/incidencias',incidence,auth=own_token)[0]==403
 assert request('POST','/incidencias',{**incidence,'resuelto':False},auth=own_token)[0]==201
 # Misma dirección y correo: el límite también permanece tras reiniciar la API.
 for _ in range(5):
  assert request('POST','/auth/login',{'correo':'limit@example.com','password':'incorrecta'})[0]==401
 assert request('POST','/auth/login',{'correo':'limit@example.com','password':'incorrecta'})[0]==429
 stop();start()
 assert request('POST','/auth/login',{'correo':'limit@example.com','password':'incorrecta'})[0]==429
 with Session(engine) as session:
  account=session.get(models.CuentaModel,own['id'])
  account.credential_version+=1
  session.commit()
 assert request('GET','/auth/me',auth=own_token)[0]==401
 print('OK PostgreSQL: registro, login, me, 401/403, aislamiento de reservas y persistencia tras reinicio')
 print('OK PostgreSQL: permisos de incidencias, rate limit persistente y versión de credenciales')
 print('Verificación PostgreSQL completada en base temporal aislada.')
finally:
 stop();engine.dispose()
 with admin.cursor() as cursor:
  cursor.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
 admin.close()
