#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Control de tiras LED
====================
Programa pequeño que habla con el Arduino por USB y sirve la app web
para controlarlo desde el Mac o desde el móvil (en la misma WiFi).

    python3 control_tiras.py                 busca el Arduino solo
    python3 control_tiras.py --puerto /dev/cu.usbserial-1130
    python3 control_tiras.py --web 8080 --sin-navegador
    python3 control_tiras.py --buscar        solo dice en qué puerto está el Arduino

Necesita la librería pyserial: si no está instalada, usa la copia de la carpeta lib.
El ritmo de Traktor, las escenas y la Xone:K1 están en directo.py y mandos_midi.py
(Ableton Link, en link_ableton.py).
"""
import argparse
import json
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import shutil
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    # Si no está instalada (p. ej. en la Raspberry), se usa la copia que va en la carpeta lib
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        print('Falta la librería pyserial. Instálala con:\n\n    python3 -m pip install pyserial\n')
        sys.exit(1)

AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(AQUI, 'web')
BAUDIOS = 115200
sys.path.insert(0, AQUI)
import directo  # noqa: E402  (ritmo, escenas y mando MIDI)

# Los nombres de los efectos no caben en el Arduino: se leen de la lista de efectos.h
ARCHIVO_EFECTOS = os.path.join(AQUI, 'tiras_control', 'efectos.h')


def leer_nombres():
    try:
        with open(ARCHIVO_EFECTOS, encoding='utf-8') as f:
            s = f.read()
        bloque = s[s.index('#define EFECTOS(X)'):].split('\n\n')[0]
        return re.findall(r'X\((ef\w+),\s*\d+\)', bloque)
    except (OSError, ValueError):
        return []


NOMBRES = leer_nombres()

# Placas tipo Arduino: CH340 (clones), Arduino, FTDI, CP210x.
# El ESP32-S2 (placa WiFi del Flipper) se descarta.
VIDS_ARDUINO = {0x1A86, 0x2341, 0x2A03, 0x0403, 0x10C4}
VIDS_EXCLUIR = {0x303A}

# Solo se dejan pasar al Arduino estas órdenes (ver tiras_control.ino)
ORDEN_VALIDA = re.compile(
    r'^(?:\?|L|N|R'
    r'|[OBVDIMETPSU] \d{1,3}'
    r'|F [0-2]'
    r'|J [0-6] \d{1,2} \d{1,3}'
    r'|W \d{1,3} \d{1,2} \d'
    r'|Y \d{1,3} \d{1,2} [01]'
    r'|Q [0-9A-Fa-f]{16} \d{1,2} \d \d \d{1,3}(?: \d{1,2} \d)?'
    r'|A \d{1,3} [01]'
    r'|X \d{1,3} \d{1,3} \d{1,3} \d{1,3}'
    r'|C(?: [0-9A-Fa-f]{6}){4}'
    r'|K(?: \d{1,3}){4,12}'
    r'|Z(?: \d{1,3}){1,9})$')

# Nombres de las zonas (techo, paredes...): los guarda este programa, no el Arduino
ARCHIVO_ZONAS = os.path.join(AQUI, 'zonas.json')
ZONAS_DEF = ['Paredes', 'Techo', 'Zona 3']


def leer_zonas():
    try:
        with open(ARCHIVO_ZONAS, encoding='utf-8') as f:
            nombres = json.load(f).get('nombres')
        return limpiar_zonas(nombres)
    except (OSError, ValueError, AttributeError):
        return list(ZONAS_DEF)


def limpiar_zonas(nombres):
    """3 nombres de hasta 16 letras, sin caracteres raros; los vacíos vuelven al de fábrica."""
    if not isinstance(nombres, list):
        raise ValueError('nombres no válidos')
    limpios = []
    for k in range(3):
        n = nombres[k] if k < len(nombres) and isinstance(nombres[k], str) else ''
        n = ''.join(ch for ch in n if ch.isprintable()).strip()[:16]
        limpios.append(n or ZONAS_DEF[k])
    return limpios


def guardar_zonas(nombres):
    tmp = ARCHIVO_ZONAS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'nombres': nombres}, f, ensure_ascii=False)
    os.replace(tmp, ARCHIVO_ZONAS)

MANIFIESTO = {
    'name': 'PRISON LED CONTROL 2.0', 'short_name': 'PRISON LED', 'start_url': '/',
    'display': 'standalone', 'background_color': '#0b0e14', 'theme_color': '#0b0e14',
    'icons': [{'src': 'icono.png', 'sizes': '180x180', 'type': 'image/png'}],
}


def hora():
    return time.strftime('%H:%M:%S')


def buscar_puerto():
    candidatos = []
    for p in list_ports.comports():
        if p.vid is None or p.vid in VIDS_EXCLUIR:
            continue
        if p.vid in VIDS_ARDUINO:
            candidatos.append(p.device)
    candidatos.sort(key=lambda d: (not d.startswith('/dev/cu.'), d))
    return candidatos[0] if candidatos else None


class ErrorArduino(Exception):
    pass


class SesionSerie:
    """Una transacción pendiente solo puede completarse en el puerto que la inició."""
    def __init__(self, puerto):
        self.puerto = puerto
        self.respuestas = queue.Queue()
        self.listo = threading.Event()
        self.hola = threading.Event()
        self.fin = threading.Event()
        self.motivo = None
        self.ultimo_rx = self.ultimo_ok = self.telemetria = time.monotonic()


class Arduino:
    """Conexión con el Arduino. Un hilo lee todo lo que llega; las órdenes van de una en una."""

    def __init__(self, puerto=None, fabrica=None):
        self.fabrica = fabrica
        self.sesion = None
        self.pixeles = []
        self.conexiones = self.fallos = self.ordenes = 0
        self.rtt = self.causa = None
        self._parar = threading.Event()
        self.puerto_pedido = puerto
        self.ser = None
        self.puerto = None
        self.error = 'Buscando el Arduino…'
        self.estado = None          # último estado (JSON del Arduino)
        self.efectos = None         # lista de efectos con sus ajustes
        self.ver_efectos = 0        # sube cada vez que cambia la lista
        self.ma = None              # consumo estimado (mA)
        self.ma_pedido = None       # lo que gastaría sin el límite de corriente (mA)
        self.t_efecto = None        # cuándo empezó el efecto actual
        self.version = None
        self._orden = threading.Lock()
        self._ultimo_aviso = None
        self._hilo = threading.Thread(target=self._bucle, daemon=True, name="arduino")
        self._hilo.start()

    # ---------------- avisos en la ventana ----------------
    def _avisar(self, texto):
        if texto != self._ultimo_aviso:
            self._ultimo_aviso = texto
            print(f'[{hora()}] {texto}', flush=True)

    # ---------------- conexión ----------------
    def _abrir(self):
        try:
            puerto = 'Simulador' if self.fabrica else self.puerto_pedido or buscar_puerto()
        except (OSError, serial.SerialException) as exc:
            self.error = f'Error al buscar el puerto: {exc}'
            return False
        if not puerto:
            self.error = 'No encuentro el Arduino. ¿Está enchufado por USB?'
            self._avisar(self.error)
            return False
        try:
            ser = self.fabrica() if self.fabrica else serial.Serial(
                puerto, BAUDIOS, timeout=0.2, write_timeout=0.5, exclusive=True)
        except (serial.SerialException, OSError, ValueError) as e:
            texto = str(e)
            if 'busy' in texto.lower() or 'ocupado' in texto.lower() or 'lock' in texto.lower():
                self.error = (f'El puerto {puerto} está ocupado. Cierra el monitor serie del Arduino '
                              'y cualquier otra ventana de este control.')
            else:
                self.error = f'No puedo abrir {puerto}: {texto}'
            self._avisar(self.error)
            return False
        sesion = self.sesion = SesionSerie(ser)
        self.version = self.efectos = self.ma = self.ma_pedido = None
        self.ser, self.puerto = ser, puerto
        self.estado = None
        self.error = 'Conectando con el Arduino…'
        self._avisar(f'Puerto {puerto} abierto, esperando al Arduino…')
        threading.Thread(target=self._iniciar, args=(sesion,), daemon=True).start()
        return True

    def _invalidar(self, sesion, motivo):
        if not sesion.fin.is_set():
            sesion.motivo = motivo
            sesion.fin.set()
            sesion.listo.set()
            sesion.hola.set()
            sesion.respuestas.put(None)

    def cerrar(self):
        self._parar.set()
        if self.sesion:
            self._invalidar(self.sesion, 'Control cerrado')
        self._hilo.join(timeout=3)

    def _iniciar(self, sesion):
        sesion.hola.wait(5)
        try:
            if DIRECTO and DIRECTO.estrobo.blackout:
                self.orden('F 1', sesion=sesion)
            self.orden('?', sesion=sesion)
            self.orden('L', sesion=sesion)
            if not self.estado or not self.efectos:
                raise ErrorArduino('Respuesta de identificación incompleta')
            if sesion.fin.is_set():
                return
            self.conexiones += 1
            self.error = None
            self._avisar(f'Arduino conectado en {self.puerto}. {len(self.efectos)} efectos.')
            while not sesion.fin.wait(2):
                if time.monotonic() - sesion.ultimo_ok >= 1.8:
                    self.orden('?', espera=1.5, sesion=sesion)
        except ErrorArduino as exc:
            self._invalidar(sesion, str(exc))

    def _bucle(self):
        while not self._parar.is_set():
            if not self._abrir():
                self._parar.wait(2)
                continue
            sesion = self.sesion
            try:
                while not sesion.fin.is_set() and not self._parar.is_set():
                    linea = sesion.puerto.readline()
                    if linea and not sesion.fin.is_set():
                        self._recibir(linea.decode('ascii', 'replace').strip(), sesion)
                    if self.error is None and (self.estado or {}).get('v', 0) >= 4:
                        if time.monotonic() - sesion.telemetria > 8:
                            self._invalidar(sesion, 'El motor lleva 8 s sin enviar telemetría')
            except (OSError, serial.SerialException, ValueError) as exc:
                self._invalidar(sesion, f'Puerto interrumpido ({exc})')
            finally:
                self._invalidar(sesion, 'Control cerrado')
                self.ser = None
                try:
                    sesion.puerto.close()
                except OSError:
                    pass
                with self._orden:
                    self.estado = None
                    self.sesion = None
                    self.pixeles = []
                if not self._parar.is_set():
                    self.fallos += 1
                    self.causa = sesion.motivo
                    self.error = f'{self.causa}. Reconectando…'
                    self._avisar(self.error)
                    self._parar.wait(1)

    def _recibir(self, texto, sesion):
        if not texto:
            return
        sesion.ultimo_rx = time.monotonic()
        if texto == '!':
            sesion.listo.set()
        elif texto.startswith('#hola'):
            if sesion.hola.is_set() or self.error is None:
                self._invalidar(sesion, 'El firmware ha vuelto a arrancar')
            self.version = texto[5:].strip()
            sesion.hola.set()
        elif self.fabrica and texto.startswith('#pix '):
            try:
                self.pixeles = json.loads(texto[5:])
            except ValueError:
                pass
        elif texto.startswith('#m '):
            try:
                partes = [int(x) for x in texto[3:].split()]
                sesion.telemetria = time.monotonic()
                self.ma = partes[0]
                self.ma_pedido = partes[1] if len(partes) > 1 else partes[0]
            except (ValueError, IndexError):
                pass
        elif texto.startswith('#{'):
            self._nuevo_estado(texto[1:], evento=True)
        elif texto.startswith('#'):
            pass
        else:
            if texto.startswith('{'):
                self._nuevo_estado(texto)
            sesion.respuestas.put(texto)

    def _nuevo_estado(self, texto, evento=False):
        try:
            d = json.loads(texto)
        except ValueError:
            return
        if not isinstance(d, dict):
            return
        anterior = self.estado
        self.estado = d
        if evento or anterior is None or anterior.get('e') != d.get('e') or anterior.get('pr') != d.get('pr'):
            self.t_efecto = time.monotonic()
        self._marcar_activos(d.get('a'))

    def _marcar_activos(self, a):
        """Los efectos de la lista según "a" del estado (cambian con las escenas, sin pedir otra vez L)."""
        lista = self.efectos
        if not isinstance(a, str) or not lista:
            return
        try:
            bits = bytes.fromhex(a)
        except ValueError:
            return
        cambio = False
        for ef in lista:
            if ef and ef['n'] < len(bits) * 8:
                act = bool(bits[ef['n'] >> 3] >> (ef['n'] & 7) & 1)
                if ef['act'] != act:
                    ef['act'] = act
                    cambio = True
        if cambio:
            self.ver_efectos += 1

    def _linea_efecto(self, linea):
        # programa v3: n|seg|dur|colores|vel|activo (el nombre sale de efectos.h)
        # programa v2: n|nombre|seg|dur|colores|vel|activo
        p = linea.split('|')
        try:
            n = int(p[0])
            if not 0 <= n < 64:
                return
            if len(p) >= 7:
                ident, p = p[1], p[1:]
            elif len(p) == 6:
                ident = NOMBRES[n] if n < len(NOMBRES) else f'efecto{n}'
            else:
                return
            ef = {'n': n, 'id': ident, 'seg': int(p[1]), 'dur': int(p[2]),
                  'tema': int(p[3]), 'vel': int(p[4]), 'act': p[5] == '1'}
        except ValueError:
            return
        lista = list(self.efectos or [])
        while len(lista) <= n:
            lista.append(None)
        lista[n] = ef
        self.efectos = lista

    # ---------------- órdenes ----------------
    def orden(self, cmd, espera=4.0, sesion=None):
        sesion = sesion or self.sesion
        with self._orden:
            if sesion is None or sesion is not self.sesion or sesion.fin.is_set():
                raise ErrorArduino(self.error or 'El Arduino está desconectado')
            inicio = time.monotonic()
            try:
                sesion.listo.clear()
                sesion.puerto.write(b'@')
                if not sesion.listo.wait(1) or sesion.fin.is_set():
                    raise TimeoutError('No llegó el acuse del Arduino')
                orden = cmd() if callable(cmd) else cmd
                sesion.puerto.write(orden.encode('ascii') + b'\n')
                lineas = []
                limite = time.monotonic() + espera
                while True:
                    linea = sesion.respuestas.get(timeout=max(0, limite - time.monotonic()))
                    if linea is None or sesion.fin.is_set():
                        raise OSError('Conexión interrumpida')
                    if linea == 'FIN':
                        break
                    lineas.append(linea)
            except (OSError, serial.SerialException, queue.Empty) as exc:
                motivo = str(exc) or 'El Arduino no terminó de contestar'
                self._invalidar(sesion, motivo)
                raise ErrorArduino(motivo) from exc
            except Exception:
                self._invalidar(sesion, 'Transacción interrumpida')
                raise
            sesion.ultimo_ok = time.monotonic()
            self.rtt = round((sesion.ultimo_ok - inicio) * 1000, 1)
            self.ordenes += 1
            cambia_lista = False
            for linea in lineas:
                if linea.startswith('ERR'):
                    raise ErrorArduino(f'El Arduino no acepta la orden ({linea[3:].strip()})')
                if re.match(r'^\d+\|', linea):
                    self._linea_efecto(linea)
                    cambia_lista = True
            if cambia_lista:
                self.ver_efectos += 1
            return lineas

    def resumen(self):
        t = None
        if self.t_efecto is not None:
            t = round(time.monotonic() - self.t_efecto, 1)
        aviso = None
        e = self.estado
        if e and e.get('v', 0) < 3:
            aviso = ('El Arduino tiene el programa anterior: para el ritmo, las escenas y los efectos '
                     'nuevos, súbele el nuevo con «Subir programa al Arduino».')
        elif e and e.get('v', 0) < 4:
            aviso = ('El Arduino tiene el programa anterior: para que la pared vaya por su cuenta '
                     '(tiras en L), súbele el nuevo con «Subir programa al Arduino».')
        elif e and e.get('n') is not None and e.get('n') != len(NOMBRES):
            aviso = ('El programa del Arduino no es el de esta carpeta (los efectos no coinciden): '
                     'súbelo otra vez con «Subir programa al Arduino».')
        sesion = self.sesion
        return {
            'simulador': bool(self.fabrica),
            'diagnostico': {'rttMs': self.rtt, 'ordenes': self.ordenes, 'fallos': self.fallos,
                            'reconexiones': max(0, self.conexiones - 1), 'causa': self.causa,
                            'sinDatosMs': round((time.monotonic() - sesion.ultimo_rx) * 1000) if sesion else None},
            'conectado': self.ser is not None and self.estado is not None and self.error is None,
            'puerto': self.puerto, 'error': self.error, 'estado': self.estado,
            'ma': self.ma, 'maPedido': self.ma_pedido, 'transcurrido': t,
            'verEfectos': self.ver_efectos, 'version': self.version, 'zonas': leer_zonas(),
            'avisoPrograma': aviso,
        }


ARD = None
DIRECTO = None
URLS = []


class Web(BaseHTTPRequestHandler):
    server_version = 'PrisonLED/2.0'

    def log_message(self, formato, *args):
        pass

    def _enviar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(cuerpo)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, datos, codigo=200):
        self._enviar(codigo, json.dumps(datos, ensure_ascii=False).encode('utf-8'),
                     'application/json; charset=utf-8')

    def _archivo(self, nombre, tipo):
        try:
            with open(os.path.join(WEB, nombre), 'rb') as f:
                self._enviar(200, f.read(), tipo)
        except OSError:
            self._enviar(404, 'No encontrado'.encode('utf-8'), 'text/plain; charset=utf-8')

    def do_GET(self):
        ruta = urlparse(self.path).path
        if ruta in ('/', '/index.html'):
            self._archivo('index.html', 'text/html; charset=utf-8')
        elif ruta in ('/xone', '/xone.html'):        # panel en tiempo real para poner al lado de la Xone
            self._archivo('xone.html', 'text/html; charset=utf-8')
        elif ruta == '/icono.png':
            self._archivo('icono.png', 'image/png')
        elif ruta == '/manifest.webmanifest':
            self._enviar(200, json.dumps(MANIFIESTO).encode('utf-8'), 'application/manifest+json')
        elif ruta == '/api/estado':
            self._json(resumen())
        elif ruta == '/api/pixeles':
            self._json({'pixeles': ARD.pixeles})
        elif ruta == '/api/efectos':
            self._json({'efectos': ARD.efectos, 'verEfectos': ARD.ver_efectos})
        elif ruta == '/api/escenas':
            self._json(dict(DIRECTO.escenas.resumen(), especiales=DIRECTO.especiales.para_app()))
        elif ruta == '/api/mando':
            self._json(DIRECTO.mando.detalle())
        else:
            self._enviar(404, 'No encontrado'.encode('utf-8'), 'text/plain; charset=utf-8')

    def _leer_json(self):
        """Cuerpo JSON de la petición, o None (y ya se ha contestado con el error)."""
        # Solo la propia app: otra web abierta en el navegador no puede mandar órdenes
        origen = self.headers.get('Origin')
        if origen and urlparse(origen).netloc != self.headers.get('Host'):
            self._json({'ok': False, 'error': 'Origen no permitido'}, 403)
            return None
        if 'application/json' not in (self.headers.get('Content-Type') or ''):
            self._json({'ok': False, 'error': 'Petición no válida'}, 400)
            return None
        try:
            largo = int(self.headers.get('Content-Length') or 0)
            if not 0 <= largo <= 2000:
                raise ValueError
            datos = json.loads(self.rfile.read(largo) or b'{}')
            if not isinstance(datos, dict):
                raise ValueError
            return datos
        except ValueError:
            self._json({'ok': False, 'error': 'Petición no válida'}, 400)
            return None

    def do_POST(self):
        ruta = urlparse(self.path).path
        if ruta not in ('/api/cabina', '/api/cmd', '/api/zonas', '/api/escena', '/api/ritmo', '/api/mando'):
            return self._enviar(404, 'No encontrado'.encode('utf-8'), 'text/plain; charset=utf-8')
        datos = self._leer_json()
        if datos is None:
            return
        DIRECTO.automatico.tocar()                  # alguien usa la app: el automático vuelve a contar o se quita
        if ruta == '/api/cabina':
            accion = datos.get('accion')
            if accion == 'blackout' and isinstance(datos.get('valor'), bool):
                DIRECTO.estrobo.poner_blackout(datos['valor'])
            elif accion == 'reset':
                if (ARD.estado or {}).get('v', 0) < 5:
                    return self._json({'ok': False, 'error': 'RESET LED necesita firmware v5 conectado'}, 409)
                try:
                    ARD.orden('H')
                except ErrorArduino as exc:
                    return self._json({'ok': False, 'error': str(exc)}, 503)
            else:
                return self._json({'ok': False, 'error': 'Acción de cabina no válida'}, 400)
            return self._json(dict(resumen(), ok=True))
        if ruta in ('/api/escena', '/api/ritmo', '/api/mando'):
            try:
                extra = en_directo(ruta, datos)
            except (ValueError, TypeError, KeyError, IndexError) as e:
                d = resumen()
                d.update(ok=False, error=str(e) or 'Petición no válida')
                return self._json(d, 400)
            d = resumen()
            d['ok'] = True
            d.update(extra or {})
            return self._json(d)
        if ruta == '/api/zonas':
            try:
                nombres = limpiar_zonas(datos.get('nombres'))
                guardar_zonas(nombres)
            except (ValueError, OSError) as e:
                return self._json({'ok': False, 'error': f'No se pudieron guardar los nombres ({e})'}, 400)
            return self._json({'ok': True, 'zonas': nombres})
        cmd = str(datos.get('c', '')).strip()
        if not ORDEN_VALIDA.match(cmd):
            return self._json({'ok': False, 'error': 'Orden no válida'}, 400)
        if cmd.startswith('W '):                    # pared a mano: se queda aunque cambie la escena
            try:
                mp = int(cmd.split()[2])
                DIRECTO.escenas.pared_fija = mp or None
            except (IndexError, ValueError):
                pass
        if cmd.startswith('V '):                    # velocidad a mano: una subida ya no la toca
            DIRECTO.especiales.tomar_velocidad()
        if cmd.startswith('F '):                    # apagón / estrobo mientras se mantiene: lo lleva directo.py
            DIRECTO.estrobo.a_mano('app', int(cmd[2:]))
            d = ARD.resumen()
            d['ok'] = True
            return self._json(d)
        try:
            ARD.orden(cmd)
            if cmd == 'R':
                ARD.orden('L')
        except ErrorArduino as e:
            d = ARD.resumen()
            d.update(ok=False, error=str(e))
            return self._json(d, 503)
        d = ARD.resumen()
        d['ok'] = True
        self._json(d)


def resumen():
    d = ARD.resumen()
    d['urls'] = URLS
    d['directo'] = DIRECTO.resumen()
    return d


def en_directo(ruta, datos):
    """Escenas, ritmo y mando (desde la app)."""
    accion = str(datos.get('accion', ''))
    if ruta == '/api/escena':
        esc = DIRECTO.escenas
        if accion == 'fabrica':
            esc.fabrica()
            return None
        if accion == 'banco':
            esc.poner_banco(int(datos.get('valor')))
            return None
        if accion == 'estrobo':
            DIRECTO.estrobo.poner(int(datos.get('valor')))
            return None
        if accion == 'piloto':
            DIRECTO.piloto.poner(int(datos.get('valor')))
            return None
        if accion == 'automatico':                   # minutos sin tocar nada hasta las escenas solas (0 = nunca)
            DIRECTO.automatico.poner(int(datos.get('valor')))
            return None
        if accion == 'fx':                           # efecto especial: pulsado / soltado
            DIRECTO.especiales.pulsar(int(datos.get('n')), 'app', bool(datos.get('pulsado', True)))
            return None
        if accion == 'fxquitar':
            DIRECTO.especiales.soltar_todo('app')
            DIRECTO.especiales.quitar()
            return None
        if accion == 'atiempo':                      # escenas a mano: 0 al momento, 1 golpe, 4 uno
            esc.poner_atiempo(int(datos.get('valor')))
            return None
        n = int(datos.get('n'))
        if not 0 <= n < len(esc.lista):
            raise ValueError('Escena no válida')
        if accion == 'poner':
            if not esc.pedir(n):
                raise ValueError('Esa escena está vacía')
        elif accion == 'guardar':
            esc.capturar(n, datos.get('nombre'), incluir_pared=datos.get('incluirPared', True) is not False)
        elif accion == 'borrar':
            esc.borrar(n)
        elif accion == 'nombre':
            esc.renombrar(n, datos.get('nombre'), datos.get('color'))
        elif accion == 'copiar':                     # en el botón n, una copia de la escena «de»
            esc.copiar(n, int(datos.get('de')))
        elif accion == 'defabrica':                  # el botón n vuelve a su escena de fábrica
            esc.de_fabrica(n)
        else:
            raise ValueError('Acción no válida')
        return None
    if ruta == '/api/ritmo':
        r = DIRECTO.ritmo
        aviso = None
        if accion == 'tap':
            t = datos.get('valor')
            aviso = r.tap(float(t) / 1000 if isinstance(t, (int, float)) else None)
        elif accion == 'uno':
            aviso = r.uno()
        elif accion == 'parar':
            r.parar()
        elif accion == 'bpm':
            aviso = r.poner_bpm(float(datos.get('valor')))
        elif accion == 'mover':
            aviso = r.mover_bpm(float(datos.get('valor')))
        elif accion == 'ajuste':
            r.poner_ajuste(int(datos.get('valor')))
        elif accion == 'mult':
            r.poner_mult({0.5: 0.5, 1: 1, 2: 2}[float(datos.get('valor'))])
        elif accion == 'link':
            r.poner_link(bool(datos.get('valor')))
        else:
            raise ValueError('Acción no válida')
        return {'aviso': aviso} if aviso else None
    m = DIRECTO.mando
    if accion == 'paredmodo':
        valor = int(datos.get('valor'))
        if not 0 <= valor < len(directo.PARED):
            raise ValueError('Modo de pared no válido')
        m._poner_pared(valor)
        return None
    if accion == 'oido':                           # el oído: la música cambia las escenas
        DIRECTO.oido.poner(bool(datos.get('valor')))
        return None
    if accion == 'aprender':
        m.aprender(str(datos.get('id')))
    elif accion == 'cancelar':
        m.cancelar()
    elif accion == 'quitar':
        m.quitar(str(datos.get('id')))
    elif accion == 'poner':
        m.poner(str(datos.get('id') or ''), datos.get('clave'))
    elif accion == 'fabrica':
        m.fabrica()
    else:
        raise ValueError('Acción no válida')
    return {'mapa': m.detalle()['mapa']}


def direcciones():
    """Direcciones con las que el móvil puede abrir la app (misma WiFi)."""
    nombres = []
    try:
        local = subprocess.run(['/usr/sbin/scutil', '--get', 'LocalHostName'], capture_output=True,
                               text=True, timeout=2).stdout.strip()
        if local:
            nombres.append(local + '.local')
    except Exception:
        pass
    if not nombres and sys.platform.startswith('linux'):     # Raspberry: su nombre .local (avahi)
        nombre = socket.gethostname().split('.')[0] + '.local'
        try:
            socket.getaddrinfo(nombre, None, socket.AF_INET)
            nombres.append(nombre)
        except OSError:
            pass
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.254.254.254', 1))     # no envía nada: solo mira por qué red saldría
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return [ip for ip in sorted(ips) if not ip.startswith('127.')] + nombres


def vigilar_direcciones(puerto, cada=30):
    """La WiFi puede llegar después (la Raspberry se enciende antes que el router) o cambiar:
    se vuelven a mirar las direcciones cada poco para que la app enseñe las buenas."""
    global URLS
    while True:
        time.sleep(cada)
        nuevas = [f'http://{h}:{puerto}' for h in direcciones()]
        if nuevas != URLS:
            URLS = nuevas
            print(f'[{hora()}] En el móvil ahora: ' + ('   '.join(nuevas) if nuevas else 'sin red'), flush=True)


def main():
    global ARD, DIRECTO, URLS, ARCHIVO_ZONAS
    ap = argparse.ArgumentParser(description='Control de tiras LED')
    ap.add_argument('--simular', action='store_true', help='ensayo local con el firmware simulado')
    ap.add_argument('--puerto', help='puerto del Arduino (si no se pone, se busca solo)')
    ap.add_argument('--web', type=int, help='puerto de la web (por defecto 8080)')
    ap.add_argument('--sin-navegador', action='store_true', help='no abrir el navegador')
    ap.add_argument('--buscar', action='store_true', help='solo dice en qué puerto está el Arduino')
    a = ap.parse_args()

    if a.buscar:
        p = buscar_puerto()
        if p:
            print(p)
            return
        sys.exit(1)

    fabrica = None
    temporal = None
    if a.simular:
        import simulador_led
        temporal = tempfile.TemporaryDirectory(prefix='prison-led-')
        for nombre in ('directo.json', 'zonas.json'):
            origen = os.path.join(AQUI, nombre)
            if os.path.isfile(origen):
                shutil.copyfile(origen, os.path.join(temporal.name, nombre))
        directo.ARCHIVO = os.path.join(temporal.name, 'directo.json')
        ARCHIVO_ZONAS = os.path.join(temporal.name, 'zonas.json')
        try:
            fabrica = simulador_led.preparar(temporal.name)
        except RuntimeError as exc:
            ap.exit(1, str(exc) + '\n')
    if a.web is None:
        a.web = 8081 if a.simular else 8080
    srv = None
    for puerto in range(a.web, a.web + 10):
        try:
            srv = ThreadingHTTPServer(('127.0.0.1' if a.simular else '0.0.0.0', puerto), Web)
            break
        except OSError:
            continue
    if srv is None:
        print('No hay ningún puerto libre para la web.')
        sys.exit(1)
    srv.daemon_threads = True
    puerto = srv.server_address[1]
    URLS = [] if a.simular else [f'http://{h}:{puerto}' for h in direcciones()]

    print('=' * 60)
    print('  PRISON LED CONTROL 2.0' + (' · SIMULADOR' if a.simular else ''))
    print('=' * 60)
    print(f'  En este ordenador:  http://localhost:{puerto}')
    if URLS:
        print('  En el móvil (conectado a la misma WiFi):')
        for u in URLS:
            print(f'      {u}')
    print('  Deja esta ventana abierta mientras uses el control.')
    print('  Para cerrarlo: Ctrl+C o cierra la ventana.')
    print('=' * 60, flush=True)
    if not a.simular:
        threading.Thread(target=vigilar_direcciones, args=(puerto,), daemon=True, name='direcciones').start()

    if not NOMBRES:
        print(f'Aviso: no encuentro la lista de efectos en {ARCHIVO_EFECTOS}', flush=True)
    ARD = Arduino(a.puerto, fabrica)
    DIRECTO = directo.Directo(ARD, ErrorArduino, NOMBRES, simulador=a.simular)
    if not a.sin_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(f'http://localhost:{puerto}')).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nControl cerrado. ¡Hasta luego!')

    finally:
        ARD.cerrar()
        srv.server_close()
        if temporal:
            temporal.cleanup()


if __name__ == '__main__':
    main()
