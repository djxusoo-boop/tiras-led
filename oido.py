#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
El oído: escucha la música por una tarjeta de sonido y cambia las escenas según la canción
=========================================================================================
Montaje: salida REC de la mesa (Pioneer DJM-900 Nexus) -> entrada A de la Traktor Audio 6
(interruptor en LÍNEA) -> USB a la Raspberry. Se lee con `arecord` (alsa-utils), sin librerías.

Qué detecta (pensado para hardcore, ~175 golpes por minuto, pero vale para todo):
  · pegada  : cada bombo (subida brusca de los graves). Si no hay Traktor/Link/TAP mandando el
              ritmo, una serie de pegadas regulares sincroniza los efectos con el bombo.
  · bajón   : el bombo y los graves desaparecen un rato (break)        -> escena BAJON
  · subidón : durante el bajón la energía va subiendo (redobles, risers) -> escena SUBIDA
  · drop    : vuelve el bombo fuerte después del bajón o del subidón    -> escena DROP
  · silencio: no suena nada: no toca nada.

Las escenas se buscan por nombre en la lista (las de fábrica): se cambian en ESCENAS más abajo.
Se enciende y apaga con el potenciómetro 3 de la fila 3 de la Xone (derecha: encendido) o en
la web (POST /api/mando {"accion": "oido", "valor": 0/1}). Variables de entorno opcionales:
  OIDO_DISPOSITIVO  p. ej. plughw:CARD=A6,DEV=0 (si no, la primera tarjeta con entrada)
  OIDO=0            no escuchar nunca
"""
import array
import random
import os
import re
import shutil
import subprocess
import threading
import time

RATE = 22050                 # muestras por segundo (mono); arecord convierte con plughw
BLOQUE = 256                 # ~11,6 ms por bloque
ESCENAS = {                  # el nombre de la escena (la primera que se llame así)
    'bajon': ('Marea', 'Espejo suave', 'Aurora'),
    'subida': ('Subida', 'Barrido al golpe'),
    'drop': ('Drop', 'Apoteosis', 'Gran final'),
}


def buscar_dispositivo():
    if os.environ.get('OIDO_DISPOSITIVO'):
        return os.environ['OIDO_DISPOSITIVO']
    try:
        txt = subprocess.run(['arecord', '-l'], capture_output=True, text=True, timeout=5,
                             env=dict(os.environ, LC_ALL='C')).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    tarjetas = re.findall(r'card (\d+): (\S+) \[([^\]]*)\], device (\d+)', txt)
    if not tarjetas:
        return None
    for num, ident, nombre, dev in tarjetas:                 # mejor la de Native Instruments
        if re.search(r'audio ?6|traktor|native', nombre + ident, re.I):
            return f'plughw:{num},{dev}'
    num, _, _, dev = tarjetas[0]
    return f'plughw:{num},{dev}'


class Oido:
    def __init__(self, directo, simulador=False):
        self.d = directo
        self.activo = os.environ.get('OIDO', '1') != '0'
        self.dispositivo = None
        self.estado = 'sin tarjeta'          # sin tarjeta, silencio, normal, bajon, subida, drop
        self.error = None
        self.pegadas = 0
        self.ultima_pegada = 0.0
        self.nivel = 0.0                     # 0..1 aprox., para la web
        self._escena_puesta = None
        self._nivel_enviado = 0
        self._recientes = []
        self.pegadas_escena = 0
        if simulador:
            self.activo = False
            self.estado = 'simulador'
            return
        if not shutil.which('arecord'):
            self.error = 'Falta arecord (sudo apt install alsa-utils)'
            return
        threading.Thread(target=self._bucle, daemon=True, name='oido').start()

    # ---------------- lo que se ve en la web ----------------
    def resumen(self):
        return {'activo': self.activo, 'dispositivo': self.dispositivo, 'estado': self.estado,
                'pegadas': self.pegadas, 'nivel': round(self.nivel, 2), 'error': self.error}

    def poner(self, activo):
        self.activo = bool(activo)
        if not self.activo:
            self.d.ritmo.perder_audio()

    # ---------------- escuchar ----------------
    def _bucle(self):
        while True:
            self.dispositivo = buscar_dispositivo()
            if not self.dispositivo:
                self.estado = 'sin tarjeta'
                time.sleep(5)
                continue
            try:
                self._escuchar()
            except Exception as e:                       # nunca tumbar el control por el oído
                self.error = f'Oído: {e}'
            self.d.ritmo.perder_audio()
            self.nivel = 0.0
            if self._nivel_enviado:
                self.d.cola.pedir('U', 'U 0')
                self._nivel_enviado = 0
            self.estado = 'sin tarjeta'
            time.sleep(3)                                # se soltó el cable: se vuelve a buscar

    def _escuchar(self):
        p = subprocess.Popen(['arecord', '-q', '-D', self.dispositivo, '-f', 'S16_LE', '-c', '1',
                              '-r', str(RATE), '--buffer-time=64000', '--period-time=12000', '-t', 'raw'], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        self.error = None
        try:
            self._analizar(p.stdout)
        finally:
            p.kill()
            _, stderr = p.communicate()
            err = stderr.decode(errors='replace').strip()
            if err:
                self.error = 'Oído: ' + err.splitlines()[-1][:120]

    def _analizar(self, f):
        bajo = alto = prev = 0.0
        kb = 2 * 3.1416 * 120 / RATE                    # paso bajo ~120 Hz: el bombo
        lento_b = largo_b = lento_t = 1e-6              # medias: ~0,15 s, ~20 s y ~2 s
        rapido_b = 0.0
        hist_t = []                                      # energía de los últimos ~6 s (cada 0,5 s)
        t_hist = t_bajon = t_cambio = t_nivel = 0.0
        armado = True
        instante = None
        n = BLOQUE * 2
        while True:
            datos = f.read(n)
            if len(datos) < n:
                return
            m = array.array('h', datos)
            eb = et = 0.0
            for x in m:
                x /= 32768.0
                bajo += kb * (x - bajo)
                alto = x - prev                           # agudos (derivada: paso alto simple)
                prev = x
                eb += bajo * bajo
                et += x * x + alto * alto
            eb /= BLOQUE
            et /= BLOQUE
            # Un lote de bloques puede llegar junto por la tubería. Sus intervalos son
            # los del reloj de muestreo. Tras una pausa larga nos anclamos a la captura actual.
            llegada = self.d.ritmo.reloj()
            if instante is None or abs(llegada - instante) > 0.12:
                instante = llegada
            ahora = instante
            instante += BLOQUE / RATE
            # medias a distinto plazo (por bloque de ~11,6 ms)
            rapido_b += 0.5 * (eb - rapido_b)
            lento_b += 0.08 * (eb - lento_b)
            largo_b += 0.0006 * (eb - largo_b)
            lento_t += 0.006 * (et - lento_t)
            self.nivel = min(1.0, (lento_t ** 0.5) * 4)
            # ---- nivel para los vúmetros de la pared (~15 veces por segundo) ----
            if ahora - t_nivel > 0.066:
                t_nivel = ahora
                self._nivel_vu(rapido_b, largo_b)
            # ---- pegada: los graves saltan por encima de su media corta ----
            if armado and rapido_b > 2.2 * lento_b and rapido_b > 0.15 * largo_b and eb > 1e-5 \
                    and ahora - self.ultima_pegada > 0.22:
                armado = False
                self.pegadas += 1
                self.ultima_pegada = ahora
                if self.activo:
                    self.d.ritmo.pegada_audio(ahora)
            elif rapido_b < 1.3 * lento_b:
                armado = True
            # ---- secciones: cada 0,5 s ----
            if ahora - t_hist < 0.5:
                continue
            t_hist = ahora
            hist_t = (hist_t + [lento_t])[-12:]
            if lento_t < 1e-6:                           # no suena nada
                self.estado = 'silencio'
                continue
            sin_bombo = ahora - self.ultima_pegada > 1.5 and lento_b < 0.35 * largo_b
            if sin_bombo:
                if self.estado not in ('bajon', 'subida'):
                    t_bajon = ahora
                    self._cambio('bajon')
                elif self.estado == 'bajon' and ahora - t_bajon > 3 and len(hist_t) >= 8 \
                        and hist_t[-1] > 1.6 * min(hist_t[:4]):
                    self._cambio('subida')               # la energía sube sin bombo: subidón
            elif ahora - self.ultima_pegada < 0.6 and lento_b > 0.7 * largo_b:
                if self.estado in ('bajon', 'subida'):
                    self._cambio('drop')                 # vuelve el bombo: ¡drop!
                    t_cambio = ahora
                elif self.estado not in ('drop', 'normal'):
                    self._cambio('normal')               # entra la música (o vuelve tras el silencio)
                elif self.pegadas - self.pegadas_escena >= 64:
                    self._cambio('drop' if self.estado == 'drop' and ahora - t_cambio < 45 else 'normal')

    # ---------------- lo que hace con las luces ----------------
    def _nivel_vu(self, rapido_b, largo_b):
        """Con la pared en vúmetro y el oído encendido, la altura sale de los graves de verdad."""
        try:
            mp = self.d.mando._val('mp')
        except Exception:
            return
        vu = mp == 1 or 7 <= mp <= 19
        if self.activo and vu and largo_b > 1e-6:
            n = max(1, min(255, int(255 * (rapido_b / (largo_b * 2.5)) ** 0.5)))
        else:
            n = 0
        if n != self._nivel_enviado:
            self.d.cola.pedir('U', f'U {n}')
        self._nivel_enviado = n

    def _cambio(self, estado):
        """Elige una escena que pegue con la parte de la canción, variando: cada banco tiene la fila 1
        tranquila, la 2 con groove, la 3 a tope y la 4 especiales (ver escenas_fabrica.py)."""
        self.estado = estado
        if not self.activo:
            return
        esc = self.d.escenas
        fila = {'bajon': (0,), 'subida': (1, 3), 'drop': (2,), 'normal': (1, 2)}.get(estado)
        if fila is None:
            return
        nombres = ESCENAS.get(estado, ())
        if estado == 'subida':                         # las subidas, mejor una que se llame así
            cand = [k for k, e in enumerate(esc.lista) if e and e.get('nombre') in nombres]
        else:
            cand = []
        cand = cand or [k for k, e in enumerate(esc.lista) if e and (k % 16) // 4 in fila]
        cand = [k for k in cand if k != esc.activa and k not in self._recientes] or cand
        if cand:
            k = random.choice(cand)
            esc.poner(k)
            self._recientes = (self._recientes + [k])[-8:]   # no repetir las últimas 8
            self.pegadas_escena = self.pegadas
