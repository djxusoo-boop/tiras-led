"""Recorrido HTTP de la aplicación con EEPROM y ajustes temporales."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class WebCompleta(unittest.TestCase):
    def test_sesion_simulada_desde_api(self):
        raiz = Path(__file__).resolve().parents[1]
        archivos = [raiz / n for n in ('directo.json', 'zonas.json')]
        originales = [hashlib.sha256(p.read_bytes()).digest() for p in archivos]
        with socket.socket() as disponible:
            disponible.bind(('127.0.0.1', 0))
            puerto = disponible.getsockname()[1]
        proceso = subprocess.Popen([sys.executable, 'control_tiras.py', '--simular',
                                    '--sin-navegador', '--web', str(puerto)], cwd=raiz,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        base = f'http://127.0.0.1:{puerto}'

        def pedir(ruta, datos=None):
            req = Request(base + ruta, data=json.dumps(datos).encode() if datos is not None else None,
                          headers={'Content-Type': 'application/json'})
            with urlopen(req, timeout=5) as respuesta:
                return json.load(respuesta)

        try:
            fin = time.monotonic() + 10
            while time.monotonic() < fin:
                try:
                    if pedir('/api/estado')['conectado']:
                        break
                except (URLError, TimeoutError):
                    pass
                time.sleep(.1)
            else:
                self.fail('La aplicación no llegó a conectar con su firmware')
            for ruta in ('/', '/xone'):
                with urlopen(base + ruta) as respuesta:
                    self.assertIn(b'PRISON', respuesta.read())
            self.assertTrue(pedir('/api/estado')['simulador'])
            self.assertEqual(len(pedir('/api/efectos')['efectos']), 56)
            for cmd in ('K 4 150 10 0 3 2 1 0', 'W 36 0 0', 'J 2 4 180'):
                self.assertTrue(pedir('/api/cmd', {'c': cmd})['ok'])
            self.assertTrue(pedir('/api/ritmo', {'accion': 'bpm', 'valor': 180})['ok'])
            pedir('/api/escena', {'accion': 'atiempo', 'valor': 0})
            self.assertTrue(pedir('/api/escena', {'accion': 'poner', 'n': 145})['ok'])
            self.assertTrue(pedir('/api/cabina', {'accion': 'blackout', 'valor': True})['ok'])
            time.sleep(.35)
            estado = pedir('/api/estado')
            self.assertTrue(estado['directo']['estrobo']['blackout'])
            self.assertEqual(estado['estado']['jp'], 2)
            self.assertTrue(all(c == '000000' for tira in pedir('/api/pixeles')['pixeles'] for c in tira))
            self.assertTrue(pedir('/api/cabina', {'accion': 'reset'})['ok'])
            self.assertTrue(pedir('/api/estado')['directo']['estrobo']['blackout'])
            pedir('/api/cabina', {'accion': 'blackout', 'valor': False})
            time.sleep(.35)
            self.assertTrue(any(c != '000000' for tira in pedir('/api/pixeles')['pixeles'] for c in tira))
            pedir('/api/escena', {'accion': 'guardar', 'n': 0, 'nombre': 'Pared fuego'})
            capturada = pedir('/api/escenas')['escenas'][0]
            self.assertEqual(capturada['paredEscena'], {'juego': 2, 'tema': 4, 'brillo': 180})
            pedir('/api/cmd', {'c': 'J 6 1 50'})
            pedir('/api/escena', {'accion': 'poner', 'n': 0})
            fin = time.monotonic() + 3
            while time.monotonic() < fin:
                s = pedir('/api/estado')['estado']
                if [s[k] for k in ('jp', 'jt', 'jb')] == [2, 4, 180]:
                    break
                time.sleep(.05)
            else:
                self.fail('La escena no recuperó su pared')
            pedir('/api/mando', {'accion': 'paredmodo', 'valor': 2})
            time.sleep(.35)
            self.assertEqual(pedir('/api/estado')['estado']['jp'], 0)
            self.assertTrue(pedir('/api/mando', {'accion': 'aprender', 'id': 'blackout'})['ok'])
            self.assertEqual(pedir('/api/estado')['directo']['mando']['aprende'], 'blackout')
            pedir('/api/mando', {'accion': 'cancelar'})
            with self.assertRaises(HTTPError) as error:
                pedir('/api/ritmo', {'accion': 'bpm', 'valor': 'nan'})
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
            self.assertEqual(pedir('/api/estado')['directo']['ritmo']['bpm'], 180)
            self.assertEqual(originales, [hashlib.sha256(p.read_bytes()).digest() for p in archivos])
        finally:
            proceso.terminate()
            try:
                _, errores = proceso.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                proceso.kill()
                _, errores = proceso.communicate()
            self.assertNotIn(b'Traceback', errores)
