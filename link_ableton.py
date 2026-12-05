#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ableton Link: el tempo y el golpe de Traktor (y de cualquier programa con Link) por la red
=========================================================================================
Lo usa directo.py (el ritmo). Solo escucha: nunca anuncia su propio estado ni cambia el
tempo, así que las luces siguen a los DJ y nunca al revés (en Traktor no sale como uno más).

  · Los programas con Link avisan por la red (multicast 224.76.78.75, puerto 20808) unas
    cuatro veces por segundo: su tempo, su línea de golpes y su sesión.
  · La línea de golpes va en la hora común de la sesión. Para pasarla a la hora de este
    ordenador se mide la diferencia con pings a uno de ellos (como hace Link: más de 100
    medidas y la mediana) y se vuelve a medir cada 10 s.
  · El compás: los golpes 0, 4, 8... de la sesión son el uno (como en Traktor con Link).

Sin librerías: funciona igual en el Mac y en una Raspberry Pi.
"""
import re
import socket
import struct
import subprocess
import threading
import time

GRUPO, PUERTO = '224.76.78.75', 20808
CAB_DESC = b'_asdp_v\x01'                  # mensajes de «aquí estoy»
CAB_MED = b'_link_v\x01'                   # pings para medir la hora de la sesión
ALIVE, RESPUESTA, ADIOS = 1, 2, 3
PING, PONG = 1, 2
PUNTOS = 100                               # como Link: la medición acaba con más de 100 puntos
REINTENTOS = 8                             # pings sin contestar antes de darla por fallida
ESPERA_PONG = 0.15                         # s que se espera cada pong (Link: 0,05; aquí más, por la WiFi)
REMEDIR = 10.0                             # s entre dos mediciones de la misma sesión
REINTENTAR = 2.0                           # s para volver a probar una sesión que no se pudo medir
EPS_SESION = 500000                        # µs: regla de Link para elegir entre dos sesiones


def _entradas(datos, i):
    """{clave de 4 letras: valor} de un mensaje de Link desde la posición i (None si está mal)."""
    campos = {}
    while i + 8 <= len(datos):
        clave, tam = struct.unpack_from('>4sI', datos, i)
        i += 8
        if i + tam > len(datos):
            return None
        campos[clave] = datos[i:i + tam]
        i += tam
    return campos


def _entero(campos, clave):
    v = campos.get(clave)
    return struct.unpack('>q', v)[0] if v is not None and len(v) == 8 else None


def direcciones():
    """IPv4 de este ordenador, para escuchar Link en todas sus redes."""
    for cmd in (['/sbin/ifconfig'], ['ifconfig'], ['ip', '-4', '-o', 'addr', 'show']):
        try:
            sal = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        ips = set(re.findall(r'\binet (?:addr:)?(\d+\.\d+\.\d+\.\d+)', sal))
        if ips:
            return ips
    return set()


class Sesion:
    def __init__(self, sid, tl):
        self.sid = sid
        self.tl = tl              # (µs por golpe, origen en micro-golpes, origen en µs de la sesión)
        self.icp = None           # hora de la sesión - hora de aquí (µs); None = sin medir
        self.t_med = -1e9         # cuándo se midió o se intentó (reloj de aquí, s)


class Link:
    """Sigue la sesión de Link de la red. golpe(t) da el golpe de la sesión a la hora t."""

    def __init__(self, reloj=time.monotonic, al_cambiar=None):
        self.reloj = reloj
        self.al_cambiar = al_cambiar or (lambda: None)
        self.lock = threading.Lock()
        self.pares = {}           # ident -> [sesión, timeline, (ip, puerto) para medir, visto, ttl]
        self.sesiones = {}        # id de sesión -> Sesion
        self.actual = None        # la sesión que se sigue
        self.error = None
        self._ultimo = None       # lo último que se avisó al ritmo
        self._medir = threading.Event()
        self._sock = None
        self._ips = None
        try:
            self._abrir()
        except OSError as e:
            self.error = f'No puedo escuchar Link en la red ({e})'
            return
        threading.Thread(target=self._escuchar, daemon=True, name='link').start()
        threading.Thread(target=self._bucle_medir, daemon=True, name='link-medir').start()

    # ---------------- escuchar ----------------
    def _abrir(self):
        """Socket del multicast de Link, apuntado al grupo en cada red de este ordenador."""
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, 'SO_REUSEPORT'):         # Traktor (y cualquier Link) escucha el mismo puerto
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(('', PUERTO))
        s.settimeout(0.5)
        self._ips = direcciones()
        unidas = 0
        for ip in sorted(self._ips) or ['0.0.0.0']:
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                             socket.inet_aton(GRUPO) + socket.inet_aton(ip))
                unidas += 1
            except OSError:
                pass
        if not unidas:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                         socket.inet_aton(GRUPO) + socket.inet_aton('0.0.0.0'))
        self._sock = s
        self.error = None

    def _escuchar(self):
        revisar = self.reloj() + 10
        while True:
            try:
                ahora = self.reloj()
                if ahora > revisar:                  # redes nuevas (la WiFi se conecta, etc.)
                    revisar = ahora + 10
                    if direcciones() != self._ips or not self.pares:
                        self._abrir()
                try:
                    datos, _ = self._sock.recvfrom(2048)
                except socket.timeout:
                    datos = None
                if datos:
                    self._mensaje(datos)
                self._caducar()
            except Exception as e:                    # el hilo no se puede morir
                self.error = f'Link: {e.__class__.__name__}: {e}'
                time.sleep(1)
                try:
                    self._abrir()
                except OSError:
                    pass

    def _mensaje(self, datos):
        if len(datos) < 20 or datos[:8] != CAB_DESC:
            return
        tipo, ttl, grupo = struct.unpack_from('>BBH', datos, 8)
        ident = datos[12:20]
        if grupo != 0:
            return
        ahora = self.reloj()
        with self.lock:
            if tipo == ADIOS:
                if self.pares.pop(ident, None) is not None:
                    self._limpiar()
            elif tipo in (ALIVE, RESPUESTA):
                c = _entradas(datos, 20)
                if not c:
                    return
                tl, sid, ep = c.get(b'tmln'), c.get(b'sess'), c.get(b'mep4')
                if tl is None or len(tl) != 24 or sid is None or len(sid) != 8:
                    return
                tl = struct.unpack('>qqq', tl)
                if not 100000 <= tl[0] <= 4000000:  # de 15 a 600 golpes por minuto
                    return
                par = self.pares.get(ident)
                if ep is not None and len(ep) == 6:
                    ep = (socket.inet_ntoa(ep[:4]), struct.unpack('>H', ep[4:])[0])
                else:
                    ep = par[2] if par else None
                otra = par is not None and par[0] != sid
                self.pares[ident] = [sid, tl, ep, ahora, max(1, ttl)]
                ses = self.sesiones.get(sid)
                if ses is None:
                    self.sesiones[sid] = Sesion(sid, tl)
                    self._medir.set()                # sesión nueva: a medirla
                elif tl[1] > ses.tl[1]:              # Link: vale la línea con el origen más alto
                    ses.tl = tl
                if otra:
                    self._limpiar()
            else:
                return
        self._comprobar()

    def _caducar(self):
        ahora = self.reloj()
        with self.lock:
            viejos = [k for k, p in self.pares.items() if ahora - p[3] > p[4]]
            for k in viejos:
                del self.pares[k]
            if viejos:
                self._limpiar()
        if viejos:
            self._comprobar()

    def _limpiar(self):
        """Quita las sesiones sin nadie y elige la que se sigue (con el lock puesto)."""
        vivas = {p[0] for p in self.pares.values()}
        for sid in [s for s in self.sesiones if s not in vivas]:
            del self.sesiones[sid]
        self._elegir()

    def _elegir(self):
        """Como Link: manda la sesión con la hora más adelantada (más de 0,5 s); si van a la par,
        la de id más bajo."""
        cur = self.sesiones.get(self.actual)
        if cur is not None and cur.icp is None:
            cur = None
        for s in self.sesiones.values():
            if s.icp is None or s is cur:
                continue
            if cur is None:
                cur = s
                continue
            dif = s.icp - cur.icp
            if dif > EPS_SESION or (abs(dif) < EPS_SESION and s.sid < cur.sid):
                cur = s
        self.actual = cur.sid if cur else None

    # ---------------- medir la hora de la sesión ----------------
    def _us(self):
        return int(self.reloj() * 1e6)

    def _bucle_medir(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.bind(('', 0))
        while True:
            try:
                self._medir.wait(1.0)
                self._medir.clear()
                ahora = self.reloj()
                with self.lock:
                    toca = None
                    for s in self.sesiones.values():
                        espera = REMEDIR if s.icp is not None else REINTENTAR
                        if ahora - s.t_med < espera:
                            continue
                        fundador = self.pares.get(s.sid)
                        if fundador and fundador[0] == s.sid and fundador[2]:
                            ep = fundador[2]
                        else:
                            ep = next((p[2] for p in self.pares.values() if p[0] == s.sid and p[2]), None)
                        if ep:
                            toca = (s.sid, ep)
                            s.t_med = ahora
                            break
                if not toca:
                    continue
                icp = self._medicion(sock, *toca)
                with self.lock:
                    s = self.sesiones.get(toca[0])
                    if s is not None:
                        s.t_med = self.reloj()
                        if icp is not None:
                            s.icp = icp
                        self._elegir()
                self._comprobar()
                self._medir.set()                    # por si hay otra esperando
            except Exception as e:                    # el hilo no se puede morir
                self.error = f'Link: {e.__class__.__name__}: {e}'
                time.sleep(1)

    def _medicion(self, sock, sid, ep):
        """Diferencia (µs) entre la hora de la sesión y la de aquí, con pings como los de Link.
        None si no contesta."""
        sock.setblocking(False)
        try:
            while True:                              # lo que quedara de otra medición
                sock.recvfrom(512)
        except OSError:
            pass
        sock.settimeout(ESPERA_PONG)

        def ping(ht, pgt=None):
            carga = struct.pack('>4sIq', b'__ht', 8, ht)
            if pgt is not None:
                carga += struct.pack('>4sIq', b'_pgt', 8, pgt)
            sock.sendto(CAB_MED + bytes((PING,)) + carga, ep)

        datos = []
        reintentos = 0
        fin = self.reloj() + 5.0
        ping(self._us())
        while len(datos) <= PUNTOS:
            if self.reloj() > fin:
                return None
            try:
                msg, _ = sock.recvfrom(512)
            except socket.timeout:
                reintentos += 1
                if reintentos > REINTENTOS:
                    return None
                ping(self._us())
                continue
            except OSError:
                return None
            hr = self._us()
            if len(msg) < 9 or msg[:8] != CAB_MED or msg[8] != PONG:
                continue
            c = _entradas(msg, 9)
            if not c:
                continue
            if c.get(b'sess') != sid:
                return None                          # ya está en otra sesión
            g, hs, gp = _entero(c, b'__gt'), _entero(c, b'__ht'), _entero(c, b'_pgt')
            if g is None or hs is None:
                continue
            ping(hr, g)                              # el siguiente, en cuanto llega este
            if g and hs:
                datos.append(g - (hr + hs) / 2)
                if gp:
                    datos.append((g + gp) / 2 - hs)
        datos.sort()
        n = len(datos)
        return datos[n // 2] if n % 2 else (datos[n // 2 - 1] + datos[n // 2]) / 2

    # ---------------- lo que usa el ritmo ----------------
    @staticmethod
    def _x(estado, t):
        _, (mpb, bo, to), icp = estado
        return bo / 1e6 + (t * 1e6 + icp - to) / mpb

    def _estado(self):
        s = self.sesiones.get(self.actual)
        return (s.sid, s.tl, s.icp) if s is not None and s.icp is not None else None

    def golpe(self, t):
        """(golpe de la sesión con decimales, s por golpe) a la hora t de este reloj, o None."""
        with self.lock:
            e = self._estado()
        if e is None:
            return None
        return self._x(e, t), e[1][0] / 1e6

    def _comprobar(self):
        """Avisa al ritmo si cambia la sesión, el tempo (más del 0,2 %) o el golpe (más de 2 ms)."""
        t = self.reloj()
        with self.lock:
            e, ant = self._estado(), self._ultimo
            if e is None or ant is None:
                cambio = (e is None) != (ant is None)
            elif e[0] != ant[0]:
                cambio = True
            else:
                T, T0 = e[1][0], ant[1][0]
                cambio = abs(T - T0) > T0 * 0.002 or abs(self._x(e, t) - self._x(ant, t)) * T > 2000
            if cambio:
                self._ultimo = e
        if cambio:
            self.al_cambiar()

    def resumen(self):
        with self.lock:
            e = self._estado()
            return {
                'equipos': sum(1 for p in self.pares.values() if p[0] == self.actual) if e else 0,
                'bpm': round(60e6 / e[1][0], 1) if e else None,
                'midiendo': e is None and bool(self.sesiones),
                'error': self.error,
            }
