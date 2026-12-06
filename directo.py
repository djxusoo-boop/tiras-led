#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tiras LED en directo: ritmo de la música, escenas y mando MIDI
==============================================================
Lo usa control_tiras.py (no hace falta abrirlo).

  Ritmo    el reloj MIDI de Traktor, o Ableton Link por la red (los Traktor con LINK
           encendido), o TAP, o BPM a mano: el Arduino recibe cada
           golpe un poco antes de que llegue y los efectos van a tiempo.
  Escenas  80 "looks" completos (5 bancos de 16: efectos, colores, zonas, velocidad,
           pulso, ráfagas de estrobo, qué hace la pared...) que se ponen de un toque: desde
           la app o desde la matriz de la Xone:K1.
  Estrobo  las ráfagas de estrobo de cada escena, justo a tiempo con la música, y el
           apagón / estrobo mientras se mantiene pulsado.
  Piloto   "escenas solas": cada 8, 16 o 32 compases pasa a la siguiente escena de la
           misma fila, justo en el uno.
  Mando    la Xone:K1 (o cualquier mando MIDI) con un mapa de fábrica, luces en
           los botones y "Aprender" para cambiar lo que hace cada control.

Todo lo que se cambia aquí se guarda en directo.json (junto a este archivo).
"""
import collections
import copy
import json
import math
import os
import re
import statistics
import threading
import time

import link_ableton
import mandos_midi
from efectos_especiales import ESPECIALES
from escenas_fabrica import BANCOS, ESCENAS_FABRICA

AQUI = os.path.dirname(os.path.abspath(__file__))
ARCHIVO = os.path.join(AQUI, 'directo.json')
XONE = re.compile(r'xone|\bk[12]\b', re.I)        # mandos a los que se les encienden los botones


def hora():
    return time.strftime('%H:%M:%S')


def limitar(v, a, b):
    return a if v < a else b if v > b else v


def esperar_hasta(reloj, objetivo):
    """Espera hasta la hora objetivo del reloj. El sistema despierta tarde (hasta la mitad de lo
    que se duerme), así que duerme a trozos y los últimos milisegundos los cuenta despierto."""
    while True:
        falta = objetivo - reloj()
        if falta <= 0:
            return
        time.sleep(falta * 0.5 if falta > 0.003 else 0)


def entero(v, a, b, defecto):
    try:
        return limitar(int(v), a, b)
    except (TypeError, ValueError):
        return defecto


# =====================================================================
#   Guardado (directo.json)
# =====================================================================
class Guardado:
    def __init__(self):
        self._lock = threading.Lock()
        try:
            with open(ARCHIVO, encoding='utf-8') as f:
                self.datos = json.load(f)
            if not isinstance(self.datos, dict):
                raise ValueError
        except (OSError, ValueError):
            self.datos = {}

    def leer(self, clave, defecto=None):
        return copy.deepcopy(self.datos.get(clave, defecto))

    def poner(self, clave, valor):
        with self._lock:
            self.datos[clave] = copy.deepcopy(valor)
            self._escribir()

    def quitar(self, clave):
        with self._lock:
            if clave in self.datos:
                del self.datos[clave]
                self._escribir()

    def _escribir(self):                            # con el candado puesto
        tmp = ARCHIVO + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.datos, f, ensure_ascii=False, indent=1)
            os.replace(tmp, ARCHIVO)
        except OSError as e:
            print(f'[{hora()}] No se pudo guardar {ARCHIVO}: {e}', flush=True)


# =====================================================================
#   Cola de órdenes de los mandos (un hilo; las de la misma clave se juntan)
# =====================================================================
class Atiempo:
    """Orden que se calcula justo cuando el Arduino ya escucha (la Cola se la pasa tal cual).
    Con hora (y reloj), la Cola espera sin ocupar el Arduino hasta justo antes de esa hora."""

    def __init__(self, f, hora=None, reloj=None):
        self.f, self.hora, self.reloj = f, hora, reloj

    def __call__(self):
        return self.f()


class Cola:
    """Si mueves un fader deprisa llegan muchos mensajes: solo se manda el último de cada clave."""

    def __init__(self, ard, error_cls):
        self.ard, self.Error = ard, error_cls
        self._pend = collections.OrderedDict()
        self._cv = threading.Condition()
        self._ultimo_error = None
        self.estrobo = None                         # para no retrasar sus F (efectos a semicorcheas)
        threading.Thread(target=self._bucle, daemon=True, name='cola').start()

    def pedir(self, clave, ordenes):
        """ordenes: una orden o una lista; cada una puede ser un texto, una función que lo da
        en el momento de mandarla, o None (no se manda)."""
        if not isinstance(ordenes, (list, tuple)):
            ordenes = [ordenes]
        with self._cv:
            self._pend[clave] = list(ordenes)
            self._cv.notify()

    def _bucle(self):
        while True:
            with self._cv:
                while not self._pend:
                    self._cv.wait()
                clave, ordenes = self._pend.popitem(last=False)
            for o in ordenes:
                try:
                    if isinstance(o, Atiempo):
                        if o.hora is not None:      # el Arduino tarda hasta una imagen en escuchar
                            esperar_hasta(o.reloj, min(o.hora - 0.04, o.reloj() + 1.0))
                        self.ard.orden(o)
                        self._ultimo_error = None
                        continue
                    cmd = o() if callable(o) else o
                    if cmd:
                        if self.estrobo and clave != 'escena':
                            self.estrobo.esperar_hueco()
                        self.ard.orden(cmd)
                    self._ultimo_error = None
                except self.Error as e:
                    if str(e) != self._ultimo_error:
                        self._ultimo_error = str(e)
                        print(f'[{hora()}] Mando: {e}', flush=True)
                    break
                except Exception as e:                    # el hilo no se puede morir
                    print(f'[{hora()}] Mando: {e.__class__.__name__}: {e}', flush=True)
                    break


# =====================================================================
#   Ritmo de la música
# =====================================================================
LATENCIA = 0.004        # s que tarda una orden en llegar al Arduino por el USB
PULSOS_TEMPO = 48       # pulsos de reloj MIDI (24 por golpe) con los que se calcula el tempo


class Ritmo:
    """Rejilla de golpes: el golpe k suena a la hora t0 + (k - n0) * T.
    Viene del reloj MIDI (Traktor de este ordenador) si llega; si no, de Ableton Link (los Traktor
    de la red con LINK encendido); si no, del TAP o del BPM puesto a mano."""

    def __init__(self, ard, error_cls, guardado):
        self.ard, self.Error, self.g = ard, error_cls, guardado
        self.reloj = time.monotonic                 # se cambia por el del MIDI (el de sus mensajes)
        self.lock = threading.RLock()
        self.ajuste = entero(guardado.leer('ajuste', 0), -250, 250, 0)   # ms: + = las luces se adelantan
        self.mult = 1                               # 0.5 medio tiempo, 1 normal, 2 doble
        self.manual = None                          # None, 'tap' o 'manual'
        self.t0 = self.n0 = self.T = None
        self.taps = []                              # (número de golpe, hora)
        self.tap_off = None                         # desfase entre el móvil y este ordenador
        # Rejilla del bombo, independiente de TAP. Se descarta tras tres golpes ausentes.
        self.audio = None
        self.audio_anterior = None
        self.audio_intervalos = collections.deque(maxlen=7)
        # reloj MIDI
        self.m_origen = None
        self.m_ult = -1e9                           # hora del último pulso
        self.m_total = 0                            # pulsos contados desde que se abrió el programa
        self.m_cero = None                          # pulso con el que empieza el golpe 0 (None = no se sabe)
        self.m_segura = False                       # la fase vino de Traktor (Start), no de "el uno"
        self.m_corre = None                         # None = no se sabe, True tras Start, False tras Stop
        self.m_t_inicio = -1e9                      # hora del último Start / Continue / posición
        self.m_pulsos = collections.deque(maxlen=PULSOS_TEMPO)
        self.m_bpm = None                           # último tempo avisado
        # Ableton Link (los Traktor de la red con LINK encendido)
        self.link = None                            # link_ableton.Link (lo pone Directo)
        self.usar_link = bool(guardado.leer('link', True))
        self.l_uno = 0                              # golpes que se corre el uno respecto al de Link
        self.l_sesion = None
        self.enviando = False                       # el Arduino está siguiendo un ritmo
        self.error = None
        self.estrobo = None                         # para no retrasar sus F
        self._urgente = False
        self._evento = threading.Event()
        threading.Thread(target=self._bucle, daemon=True, name='ritmo').start()

    # ---------------- reloj MIDI (lo llama el hilo del MIDI) ----------------
    def recibir_midi(self, origen, t, msg):
        """Devuelve True si el mensaje era del reloj MIDI."""
        b = msg[0]
        if b not in (0xF8, 0xFA, 0xFB, 0xFC, 0xF2):
            return False
        with self.lock:
            if origen != self.m_origen:
                if self.m_origen is not None and t - self.m_ult < 1.0:
                    return True                     # ya manda otro reloj: este se ignora
                self.m_origen = origen
                self.m_pulsos.clear()
                self.m_cero, self.m_segura, self.m_corre = None, False, None
            if b == 0xF8:
                if t - self.m_ult > 0.5:            # vuelve tras una pausa: el tempo se calcula de nuevo
                    self.m_pulsos.clear()
                    if t - self.m_ult > 1.0 and self.m_t_inicio < self.m_ult:
                        # vuelve sin Start (p. ej. Traktor reiniciado): sigue, pero el uno ya no se sabe
                        self.m_cero, self.m_segura = None, False
                        if self.m_corre is False:
                            self.m_corre = None
                self.m_ult = t
                self.m_total += 1
                self.m_pulsos.append((self.m_total, t))
                if self.m_cero is None:             # sin Start: la fase no se sabe (vale "el uno")
                    self.m_cero, self.m_segura = self.m_total, False
                if (self.m_total - self.m_cero) % 24 == 0:
                    self._vigilar_tempo()
            elif b == 0xFA:                         # Start: el siguiente pulso es el golpe 0
                self.m_cero, self.m_segura, self.m_corre = self.m_total + 1, True, True
                self.m_t_inicio = t
                self._avisar()
            elif b == 0xFB:                         # Continue
                self.m_corre = True
                self.m_t_inicio = t
                self._avisar()
            elif b == 0xFC:                         # Stop
                self.m_corre = False
                self._avisar()
            elif b == 0xF2 and len(msg) >= 3:       # posición (en semicorcheas = 6 pulsos)
                self.m_cero = self.m_total + 1 - (msg[1] | msg[2] << 7) * 6
                self.m_segura = True
                self.m_t_inicio = t
                self._avisar()
        return True

    def _vigilar_tempo(self):
        r = self._rejilla_midi()
        if r:
            bpm = 60 / r[2]
            if self.m_bpm is None or abs(bpm - self.m_bpm) > self.m_bpm * 0.004:
                self.m_bpm = bpm
                self._avisar()

    def _midi_vivo(self, ahora):
        return self.m_corre is not False and ahora - self.m_ult < 0.4 and len(self.m_pulsos) >= 12

    def _rejilla_midi(self):
        """Recta que mejor pasa por los últimos pulsos -> (hora de un golpe, su número, T)."""
        n = len(self.m_pulsos)
        if n < 12 or self.m_cero is None:
            return None
        x0, y0 = self.m_pulsos[-1]
        xs = [p[0] - x0 for p in self.m_pulsos]
        ys = [p[1] - y0 for p in self.m_pulsos]
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx <= 0:
            return None
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx     # segundos por pulso
        if not 60 / 300 / 24 <= b <= 60 / 30 / 24:
            return None
        a = my - b * mx                             # hora (relativa) del último pulso, ya alisada
        k = (x0 - self.m_cero) // 24                # golpe en el que cae el último pulso
        xk = self.m_cero + 24 * k                   # pulso con el que empezó ese golpe
        return y0 + a + b * (xk - x0), k, 24 * b

    def _rejilla_link(self, ahora):
        """(t0, n0, T) de la sesión de Link de la red, o None."""
        if self.link is None or not self.usar_link:
            return None
        r = self.link.golpe(ahora)
        if not r or not 0.2 <= r[1] <= 2.0:
            return None
        if self.link.actual != self.l_sesion:       # otra sesión: el uno vuelve a ser el de Link
            self.l_sesion, self.l_uno = self.link.actual, 0
        return ahora, r[0] + self.l_uno, r[1]

    def perder_audio(self):
        with self.lock:
            self.audio = self.audio_anterior = None
            self.audio_intervalos.clear()
            self._avisar()

    def pegada_audio(self, t):
        """Acepta un tempo tras tres intervalos coherentes. Tolera un bombo perdido."""
        with self.lock:
            ant = self.audio_anterior
            if ant is not None and t <= ant:
                return
            self.audio_anterior = t
            previa = self._rejilla_audio(t)
            if ant is None or t - ant > 1.5:
                self.audio_intervalos.clear()
                return
            dt = t - ant
            if previa and abs(dt - 2 * previa[2]) < previa[2] * 0.18:
                dt *= 0.5
            if not 0.25 <= dt <= 1.5:
                return
            self.audio_intervalos.append(dt)
            ultimos = list(self.audio_intervalos)[-3:]
            if len(ultimos) < 3:
                return
            centro = statistics.median(ultimos)
            estables = [x for x in self.audio_intervalos if abs(x - centro) <= centro * 0.12]
            if any(abs(x - centro) > centro * 0.12 for x in ultimos):
                return
            periodo = statistics.median(estables)
            numero = 0
            fase = t
            if previa:
                numero = previa[1] + max(1, round((t - previa[0]) / previa[2]))
                esperado = previa[0] + (numero - previa[1]) * previa[2]
                if abs(t - esperado) < 0.09 * periodo:
                    fase = esperado + (t - esperado) * 0.35
            self.audio = (fase, numero, periodo)
            if not previa and not self.manual and not self._midi_vivo(t) and not self._rejilla_link(t):
                self._avisar()

    def _rejilla_audio(self, ahora):
        if self.audio and ahora - self.audio[0] <= self.audio[2] * 3:
            return self.audio
        return None

    # ---------------- rejilla ----------------
    def _rejilla(self, ahora):
        """(t0, n0, T) de los golpes de la música, o None si no hay ritmo."""
        if self._midi_vivo(ahora):
            r = self._rejilla_midi()
            if r:
                if self.manual:                     # Traktor manda: lo del TAP ya no vale
                    self.manual, self.taps = None, []
                return r
        r = self._rejilla_link(ahora)
        if r:
            if self.manual:                         # Link manda: lo del TAP ya no vale
                self.manual, self.taps = None, []
            return r
        if self.manual and self.T:
            return self.t0, self.n0, self.T
        return self._rejilla_audio(ahora)

    def _cual(self, ahora):
        """Qué manda ahora: 'midi', 'link', 'tap', 'manual' o None."""
        if self._midi_vivo(ahora) and self._rejilla_midi():
            return 'midi'
        if self._rejilla_link(ahora):
            return 'link'
        return self.manual or ('audio' if self._rejilla_audio(ahora) else None)

    def _virtual(self, ahora):
        """La rejilla que se manda al Arduino (con medio tiempo o doble): (t0, ref, Tv);
        el golpe j suena a t0 + (j - ref) * Tv."""
        r = self._rejilla(ahora)
        if not r:
            return None
        t0, n0, T = r
        m = self.mult
        if not 0.2 <= T / m <= 2.0:                 # el Arduino entiende de 30 a 300 golpes por minuto
            m = 1
            if not 0.2 <= T <= 2.0:
                return None
        return t0, n0 * m, T / m

    @staticmethod
    def _siguiente(t, rej):
        t0, ref, Tv = rej
        j = math.floor((t - t0) / Tv + ref) + 1
        return j, t0 + (j - ref) * Tv

    def posicion(self, ahora=None):
        """(golpe, fase 0-1, segundos por golpe) de lo que se ve ahora, o None."""
        with self.lock:
            ahora = self.reloj() if ahora is None else ahora
            rej = self._virtual(ahora)
        if not rej:
            return None
        t0, ref, Tv = rej
        x = (ahora + self.ajuste / 1000 - t0) / Tv + ref
        k = math.floor(x)
        return k, x - k, Tv

    def golpes(self, t):
        """(golpe de la música con decimales, s por golpe) de lo que se ve a la hora t, o None.
        Cuenta golpes de verdad (sin medio tiempo ni doble) desde el uno."""
        with self.lock:
            r = self._rejilla(t)
            if not r:
                return None
            t0, n0, T = r
            return (t + self.ajuste / 1000 - t0) / T + n0, T

    # ---------------- envío al Arduino ----------------
    def _avisar(self):
        self._urgente = True
        self._evento.set()

    def _dormir(self, s):
        if s > 0:
            self._evento.wait(s)
        self._evento.clear()

    def _arduino_listo(self):
        e = self.ard.estado
        return self.ard.ser is not None and e is not None and e.get('v', 0) >= 3

    def _orden_g(self):
        """La orden G, calculada justo cuando el Arduino ya escucha (control_tiras la llama entonces)."""
        with self.lock:
            ahora = self.reloj()
            rej = self._virtual(ahora)
            if not rej:
                return 'G 0'
            adelanto = self.ajuste / 1000 + LATENCIA
            j, tj = self._siguiente(ahora + adelanto + 0.03, rej)      # al menos 30 ms por delante
            Tv = rej[2]
        falta = (tj - adelanto - ahora) * 1000
        return f'G {limitar(round(Tv * 1000), 200, 2000)} {j % 256} {limitar(round(falta), 0, 2000)}'

    def _mandar(self, cmd):
        try:
            self.ard.orden(cmd, espera=1.5)
            self.error = None
            return True
        except self.Error as e:
            self.error = str(e)
            return False

    def _bucle(self):
        proximo = 0.0                               # cuándo volver a mandar el golpe
        while True:
            try:
                ahora = self.reloj()
                with self.lock:
                    rej = self._virtual(ahora)
                    urgente, self._urgente = self._urgente, False
                if not self._arduino_listo():
                    self.enviando = False
                    self._dormir(0.5)
                    continue
                if rej is None:
                    if self.enviando and self._mandar('G 0'):
                        self.enviando = False
                    self._dormir(0.3)
                    continue
                if urgente or not self.enviando or ahora >= proximo:
                    if self.estrobo:
                        self.estrobo.esperar_hueco(0.035)
                    if not self._mandar(self._orden_g):
                        self._dormir(0.5)
                        continue
                    self.enviando = True
                    # el siguiente, a mitad del golpe que viene (o del otro, si van muy seguidos)
                    ahora = self.reloj()
                    with self.lock:
                        rej = self._virtual(ahora)
                    if rej:
                        _, tj = self._siguiente(ahora, rej)
                        Tv = rej[2]
                        proximo = tj + Tv / 2 + (Tv if Tv < 0.35 else 0)
                    continue
                self._dormir(min(proximo - ahora, 0.3))
            except Exception as e:                    # el hilo no se puede morir
                print(f'[{hora()}] Ritmo: {e.__class__.__name__}: {e}', flush=True)
                time.sleep(1)

    # ---------------- lo que se puede hacer desde la app o el mando ----------------
    def tap(self, t_movil=None):
        """t_movil: hora del toque en el móvil (s). Los intervalos salen de ahí, sin los saltos de
        la WiFi; para la hora real se usa el desfase más pequeño visto (el viaje más rápido)."""
        with self.lock:
            ahora = self.reloj()
            if self._midi_vivo(ahora):
                return 'Ya manda el ritmo Traktor'
            if self._rejilla_link(ahora):
                return 'Ya manda el ritmo de Link (para usar TAP, apaga «Seguir a Link»)'
            t = ahora if t_movil is None else float(t_movil)
            if not math.isfinite(t):
                raise ValueError("Hora de TAP no válida")
            if self.taps and (abs(t - self.taps[-1][1]) > 2.0 or (t_movil is None) != (self.tap_off is None)):
                self.taps = []
            if not self.taps:
                self.tap_off = None if t_movil is None else ahora - t
            elif t_movil is not None:
                self.tap_off = min(self.tap_off, ahora - t)
            if self.taps and t <= self.taps[-1][1]:
                return None
            i = self.taps[-1][0] + 1 if self.taps else 0
            self.taps = (self.taps + [(i, t)])[-8:]
            if len(self.taps) < 2:
                return None
            if self.tap_off is not None:
                t += self.tap_off                       # a la hora de este ordenador
            off = self.tap_off or 0.0
            xs = [p[0] for p in self.taps]
            ys = [p[1] + off - t for p in self.taps]
            n = len(xs)
            mx, my = sum(xs) / n, sum(ys) / n
            sxx = sum((x - mx) ** 2 for x in xs)
            T = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
            if not 60 / 240 <= T <= 60 / 40:
                return 'Toca TAP a cada golpe (entre 40 y 240 por minuto)'
            self.T = T
            self.t0, self.n0 = t + my + T * (i - mx), i     # el último toque, alisado; el primero fue "el uno"
            self.manual = 'tap'
            self._avisar()
        return None

    def poner_bpm(self, bpm):
        bpm = float(bpm)
        if not math.isfinite(bpm):
            raise ValueError("BPM no válido")
        with self.lock:
            t = self.reloj()
            if self._midi_vivo(t):
                return 'Ya manda el ritmo Traktor'
            if self._rejilla_link(t):
                return 'Ya manda el ritmo de Link (para ponerlo a mano, apaga «Seguir a Link»)'
            T = 60 / limitar(float(bpm), 40.0, 240.0)
            if self.manual and self.T:
                self.n0 = (t - self.t0) / self.T + self.n0      # sigue por donde iba
            else:
                self.n0 = 0.0                                   # empieza ya, en el uno
            self.t0, self.T, self.manual = t, T, 'manual'
            self._avisar()
        return None

    def mover_bpm(self, d):
        with self.lock:
            bpm = 60 / self.T if self.manual and self.T else None
        return self.poner_bpm(round((bpm + d) * 2) / 2 if bpm else 120)

    def poner_ajuste(self, ms):
        self.ajuste = entero(ms, -250, 250, 0)
        self.g.poner('ajuste', self.ajuste)
        self._avisar()

    def mover_ajuste(self, d):
        self.poner_ajuste(self.ajuste + d)

    def poner_mult(self, m):
        if m in (0.5, 1, 2):
            self.mult = m
            self._avisar()

    def uno(self):
        """Lo que suena ahora es el primer golpe del compás (y de la frase)."""
        with self.lock:
            t = self.reloj()
            if self._midi_vivo(t):
                r = self._rejilla_midi()
                if not r:
                    return None
                t0, n0, T = r
                x = (t - t0) / T + n0
                k = round(x)
                if self.m_segura or abs(x - k) < 0.15:
                    self.m_cero += 24 * k               # la fase ya está bien: solo se cuenta desde aquí
                else:                                   # la fase no se sabía: el pulso más cercano es el uno
                    self.m_cero = min(self.m_pulsos, key=lambda p: abs(p[1] - t))[0]
            elif self._rejilla_link(t):                 # la fase es la de Link: el golpe más cercano es el uno
                self.l_uno -= round(self._rejilla_link(t)[1])
            elif self.manual and self.T:
                self.t0, self.n0 = t, 0.0
            elif self._rejilla_audio(t):
                self.audio = (t, 0, self.audio[2])
            else:
                return 'Aún no hay ritmo: pon el reloj de Traktor o toca TAP a cada golpe'
            self._avisar()
        return None

    def parar(self):
        with self.lock:
            self.manual, self.taps = None, []
            self._avisar()

    def poner_link(self, v):
        """Seguir (o no) a la sesión de Link de la red."""
        with self.lock:
            self.usar_link = bool(v)
            self.g.poner('link', self.usar_link)
            self._avisar()

    def bpm(self):
        with self.lock:
            r = self._rejilla(self.reloj())
        return 60 / r[2] if r else None

    def resumen(self):
        with self.lock:
            ahora = self.reloj()
            midi = self._midi_vivo(ahora)
            rej = self._rejilla(ahora)
            reciente = ahora - self.m_ult < 2.0
            d = {
                'fuente': self._cual(ahora) if rej else None,
                'link': dict(self.link.resumen(), seguir=self.usar_link) if self.link else None,
                'bpm': round(60 / rej[2], 1) if rej else None,
                'mult': self.mult, 'ajuste': self.ajuste,
                'reloj': self.m_origen if reciente else None,
                'parado': bool(reciente and self.m_corre is False),
                'segura': self.m_segura if midi else None,
                'enviando': self.enviando, 'error': self.error,
            }
        pos = self.posicion(ahora)
        if pos:
            k, fase, Tv = pos
            d.update(golpe=k % 4, n=k % 256, falta=round((1 - fase) * Tv * 1000), msGolpe=round(Tv * 1000))
        return d


# =====================================================================
#   Escenas
# =====================================================================
FRASES = (0, 1, 2, 4, 8, 16, 32)

NESC = 16 * len(BANCOS)                 # escenas en total (bancos de 16)
LETRAS = 'ABCDEFGHIJKL'                    # letra de cada banco

# Tiras en L (suben por la pared y siguen por el techo): lo que hace la pared mientras el efecto va
# en el techo (órdenes W y Q del Arduino, desde el programa 4). 0 = nada aparte: el efecto usa la tira entera.
VU0, NVU = 7, 13                        # en PARED: los vúmetros de color van del 7 al 19
PARED = ['Con el techo', 'Vúmetro', 'Pulso', 'Reflejo', 'Luz de fondo', 'Estrobo', 'Apagada',
         'Vú amatista', 'Vú cobalto', 'Vú esmeralda', 'Vú rubí', 'Vú ámbar', 'Vú orquídea', 'Vú champán', 'Vú turquesa', 'Vú atardecer', 'Vú hielo', 'Vú fuego', 'Vú lavanda', 'Vú océano', 'Chispas']

# Ráfagas de estrobo de las escenas: (nombre, golpes del ciclo, desde el golpe, cuántos golpes).
# El estrobo del Arduino corta la imagen 4 veces por golpe, a tiempo con la música.
ESTROBOS = [
    ('Sin estrobo', 0, 0, 0),
    ('Al final de cada compás', 4, 3.5, 0.5),
    ('Al final de cada 2 compases', 8, 7, 1),
    ('Al final de cada 4 compases', 16, 15, 1),
    ('Al final de cada 8 compases', 32, 30, 2),
    ('En los golpes 2 y 4', 2, 1, 0.5),
    ('Siempre', 1, 0, 1),
]
# Las mismas, de menos a más estrobo: el orden del fader (abajo, sin estrobo; arriba, siempre) y de la app
ESTROBO_SUBE = (0, 4, 3, 2, 1, 5, 6)
ESTROBO_FADER = (0, 3, 2, 1, 5, 6)      # el fader: sin el de cada 8 compases (casi no se notaba)


class Estrobo:
    """La orden F del Arduino: 1 apagón, 2 estrobo (4 destellos por golpe), 0 normal.
    Lo que se mantiene pulsado (en la app o en el mando) manda sobre las ráfagas de la escena."""

    def __init__(self, ard, error_cls, ritmo):
        self.ard, self.Error, self.ritmo = ard, error_cls, ritmo
        self.patron = 0                             # ESTROBOS[patron]: el de la escena puesta
        self.blackout = False
        self._sesion_f = None
        self.mano = {}                              # 'app' / 'mando' -> 1 o 2, mientras se mantiene
        self.enviado = 0                            # lo que tiene puesto el Arduino
        self.error = None
        self.escenas = None                         # para no pisar un cambio de escena a tiempo
        self.especiales = None                      # efectos especiales a ritmo (entre la mano y las ráfagas)
        self.proximo = None                         # hora del siguiente cambio de F (las demás órdenes esperan)
        self._t0 = None                             # sin música: compases de 120 BPM desde aquí
        self._evento = threading.Event()
        threading.Thread(target=self._bucle, daemon=True, name='estrobo').start()

    def poner(self, patron):
        self.patron = entero(patron, 0, len(ESTROBOS) - 1, 0)
        self._evento.set()

    def poner_blackout(self, valor):
        self.blackout = bool(valor)
        self._evento.set()

    def a_mano(self, quien, f):
        if f in (1, 2):
            self.mano[quien] = f
        else:
            self.mano.pop(quien, None)
        self._evento.set()

    def resumen(self):
        return {'patron': self.patron, 'f': self.enviado, 'error': self.error, 'blackout': self.blackout}

    def rejilla(self, t):
        """(golpe con decimales, s por golpe) a la hora t. Sin música: golpes de 120 desde la primera vez."""
        g = self.ritmo.golpes(t)
        if g:
            self._t0 = None
            return g
        t0 = self._t0
        if t0 is None:
            t0 = self._t0 = t
        return (t - t0) / 0.5, 0.5

    def _auto(self, x, T, t):
        """(F de las ráfagas en el golpe x, hora del siguiente cambio)."""
        _, ciclo, desde, dur = ESTROBOS[self.patron]
        if not ciclo:
            return 0, t + 0.5
        if dur >= ciclo:
            return 2, t + 0.5
        c = x % ciclo
        if desde <= c < desde + dur:
            return 2, t + (desde + dur - c) * T
        return 0, t + ((desde - c) % ciclo) * T

    def _deseado(self, t):
        """(F a la hora t, hora del siguiente cambio). Manda lo que se mantiene pulsado (apagón,
        estrobo); luego los efectos especiales; luego las ráfagas de la escena."""
        if self.blackout:
            return 1, t + 0.25
        mano = set(self.mano.values())
        if mano:
            return (1 if 1 in mano else 2), t + 0.5
        x, T = self.rejilla(t)
        f, xc = self.especiales.deseado(x) if self.especiales else (None, None)
        if f is not None:
            return f, t + (xc - x) * T
        f, cambio = self._auto(x, T, t)
        if xc is not None:                          # antes empieza un efecto especial
            cambio = min(cambio, t + (xc - x) * T)
        return f, cambio

    def esperar_hueco(self, dur=0.055):
        """Para las demás órdenes: si la F tiene que cambiar enseguida, primero ella (si no, otra
        orden ocuparía al Arduino justo entonces y la F llegaría tarde)."""
        for _ in range(4):
            p = self.proximo
            if p is None:
                return
            ahora = self.ritmo.reloj()
            if p - ahora > dur + 0.04 or ahora > p + 0.03:
                return
            esperar_hasta(self.ritmo.reloj, p + 0.012)

    def _mandar(self, cambio=None):
        """Manda la F que toca. Con cambio, espera (un poco) a esa hora para que caiga justo."""
        hecho = []

        def orden():                                # se llama cuando el Arduino ya escucha
            ahora = self.ritmo.reloj()
            if cambio is not None:
                falta = cambio - LATENCIA - ahora
                if 0 < falta < 0.05:
                    esperar_hasta(self.ritmo.reloj, cambio - LATENCIA)
                    ahora = self.ritmo.reloj()
            f = self._deseado(ahora + LATENCIA + 0.002)[0]
            hecho.append((f, self.ard.ser))
            return f'F {f}'
        try:
            self.ard.orden(orden, espera=1.5)
            if hecho:
                self.enviado, self._sesion_f = hecho[0]
                e = self.ard.estado
                if e is not None:                   # F solo contesta "OK": el estado se pone al día aquí
                    e['f'] = self.enviado
            self.error = None
        except self.Error as e:
            self.error = str(e)
            self._evento.wait(0.5)
            self._evento.clear()

    def _bucle(self):
        while True:
            try:
                e = self.ard.estado
                if self.ard.ser is None or not e or e.get('v', 0) < 3:
                    self.enviado = 0                # al conectarse, el Arduino empieza sin F
                    self.proximo = None
                    self._evento.wait(0.5)
                    self._evento.clear()
                    continue
                ahora = self.ritmo.reloj()
                esc = self.escenas.cambio_en if self.escenas else None
                if esc is not None and not self.blackout and not self.mano and esc - 0.1 < ahora < esc + 0.04:
                    # justo en el uno cambia la escena sola: primero ella. Cada corte del estrobo
                    # empieza encendido, así que unos milisegundos más tarde no se nota
                    self.proximo = None
                    self._evento.wait(max(0.002, esc + 0.04 - ahora))
                    self._evento.clear()
                    continue
                f, cambio = self._deseado(ahora + LATENCIA)
                if f != self.enviado or self._sesion_f is not self.ard.ser or e.get('f', f) != f:
                    self.proximo = ahora
                    self._mandar()
                    continue
                if self._deseado(cambio + 0.002)[0] == f:      # ahí no cambia nada: solo volver a mirar
                    self.proximo = None
                    self._evento.wait(min(max(cambio - LATENCIA - ahora, 0.002), 0.25))
                    self._evento.clear()
                    continue
                self.proximo = cambio
                espera = cambio - LATENCIA - ahora - 0.035      # llamar al Arduino 35 ms antes del cambio
                if espera > 0.05:                               # (el sistema despierta tarde: de sobra)
                    self._evento.wait(min(espera - 0.04, 0.25))
                    self._evento.clear()
                    continue
                if espera > 0:                                  # lo último, con precisión
                    esperar_hasta(self.ritmo.reloj, cambio - LATENCIA - 0.035)
                self._mandar(cambio)
            except Exception as ex:                  # el hilo no se puede morir
                print(f'[{hora()}] Estrobo: {ex.__class__.__name__}: {ex}', flush=True)
                time.sleep(1)


# =====================================================================
#   Efectos especiales a ritmo (la lista está en efectos_especiales.py)
# =====================================================================
F_PASO = {'N': 0, 'A': 1, 'E': 2}                   # normal, apagón, estrobo


class Especiales:
    """Pasos de semicorchea de normal (N), apagón (A) y estrobo (E), siempre en fase con el compás.
    «mantener» suena mientras se pulsa; «disparo» y «subida» se piden una vez y caen en su sitio
    del compás (en el siguiente uno, o acabando en él); pulsarlos otra vez los quita."""

    CADUCA_APP = 2.5                                # s: la app repite «sigo pulsando» cada segundo

    def __init__(self, lista):
        self.lista = lista
        self.rejilla = None                         # hora -> (golpe, s por golpe): la del estrobo
        self.reloj = None
        self.estrobo = None
        self.pulsados = {}                          # n -> {quién: (orden de llegada, hora)}
        self.disparos = []                          # [n, golpe de inicio, golpe de fin]; manda el último
        self._orden = 0
        self.lock = threading.Lock()
        self.ard = self.cola = None
        self._vel = None                            # la velocidad de la subida que suena

    def arrancar(self, ard, cola):
        self.ard, self.cola = ard, cola
        threading.Thread(target=self._bucle_vel, daemon=True, name='especiales').start()

    def tomar_velocidad(self):
        """Otro ha puesto la velocidad (fader, app, escena): la subida ya no la toca ni la devuelve."""
        v = self._vel
        if v is not None:
            v['tomado'] = True

    def _subida_activa(self, x):
        with self.lock:
            for n, x0, x1 in reversed(self.disparos):
                if x0 <= x < x1 and self.lista[n].get('velocidad'):
                    return n, x0, x1
        return None

    def _bucle_vel(self):
        while True:
            try:
                time.sleep(0.05)
                e = self.ard.estado
                if self.ard.ser is None or not e:
                    self._vel = None
                    continue
                x = self._x()
                act = self._subida_activa(x)
                v = self._vel
                if v is not None and (act is None or (act[0], act[1]) != (v['n'], v['x0'])):
                    if not v['tomado'] and v['ultimo'] != v['base']:
                        self.cola.pedir(('V', 'fx'), f"V {v['base']}")     # su velocidad de antes
                    self._vel = v = None
                if act is None:
                    continue
                n, x0, x1 = act
                if v is None:
                    base = e.get('s')
                    if not isinstance(base, int):
                        continue
                    self._vel = v = {'n': n, 'x0': x0, 'base': base, 'ultimo': base, 'tomado': False}
                if v['tomado']:
                    continue
                avance = min(1.0, math.floor(x - x0 + 1e-6) / max(1.0, x1 - x0 - 1))
                quiero = limitar(round(v['base'] * (1 + (self.lista[n]['velocidad'] - 1) * avance)), 20, 200)
                if quiero != v['ultimo']:
                    v['ultimo'] = quiero
                    self.cola.pedir(('V', 'fx'), f'V {quiero}')
            except Exception as ex:                  # el hilo no se puede morir
                print(f'[{hora()}] Efectos especiales: {ex.__class__.__name__}: {ex}', flush=True)
                time.sleep(1)

    def _x(self):
        return self.rejilla(self.reloj() + LATENCIA)[0]

    def pulsar(self, n, quien, pulsado=True):
        if not 0 <= n < len(self.lista):
            raise ValueError('Efecto especial no válido')
        fx = self.lista[n]
        with self.lock:
            if fx['tipo'] == 'mantener':
                if pulsado:
                    q = self.pulsados.setdefault(n, {})
                    if quien not in q:
                        self._orden += 1
                    q[quien] = (q[quien][0] if quien in q else self._orden, time.monotonic())
                else:
                    q = self.pulsados.get(n, {})
                    q.pop(quien, None)
                    if not q:
                        self.pulsados.pop(n, None)
            elif pulsado:
                x = self._x()
                vivos = [d for d in self.disparos if d[0] == n and d[2] > x]
                if vivos:                                       # otra vez: se quita
                    self.disparos = [d for d in self.disparos if d not in vivos]
                else:
                    x0 = self._inicio(fx, x)
                    self.disparos = [d for d in self.disparos if d[2] > x - 32]
                    self.disparos.append([n, x0, x0 + len(fx['pasos']) / 4])
        if self.estrobo:
            self.estrobo._evento.set()

    def soltar_todo(self, quien):
        with self.lock:
            for n in list(self.pulsados):
                self.pulsados[n].pop(quien, None)
                if not self.pulsados[n]:
                    del self.pulsados[n]
        if self.estrobo:
            self.estrobo._evento.set()

    def quitar(self):
        """Quita todo lo pedido (lo pulsado a mano sigue hasta que se suelte)."""
        with self.lock:
            self.disparos = []
        if self.estrobo:
            self.estrobo._evento.set()

    @staticmethod
    def _inicio(fx, x):
        """Golpe en que empieza un disparo o una subida pedidos en el golpe x."""
        largo = len(fx['pasos']) / 4
        emp = fx.get('empieza', 0)
        desde = -largo if emp == 'antes' else emp   # golpes desde el uno al que va
        uno = math.floor(x / 4 + 1e-9) * 4          # el uno del compás que suena
        if desde >= 0:                              # en el siguiente uno, o en este si llega tarde
            return uno + desde if x - uno < 0.5 else uno + 4 + desde
        necesita = max(0.25, min(-desde, largo) / 2)     # lo de antes del uno: que quede la mitad
        fin = uno + 4
        while fin - x < necesita:
            fin += 4
        return fin + desde

    def _vigentes(self, ahora):
        for n in list(self.pulsados):               # lo de la app caduca si deja de avisar
            q = self.pulsados[n]
            for quien in [k for k, (_, h) in q.items() if k == 'app' and ahora - h > self.CADUCA_APP]:
                del q[quien]
            if not q:
                del self.pulsados[n]

    def deseado(self, x):
        """(F, golpe del siguiente cambio) del efecto que suena en el golpe x; (None, golpe en que
        empieza el siguiente) si ahora no suena ninguno; (None, None) si no hay ninguno pedido."""
        with self.lock:
            self._vigentes(time.monotonic())
            if self.pulsados:                       # el último que se ha pulsado
                n = max(self.pulsados, key=lambda k: min(o for o, _ in self.pulsados[k].values()))
                pasos = self.lista[n]['pasos']
                f, xc = self._paso(pasos, (x * 4) % len(pasos), x, None)
                return f, min(xc, x + 0.5)          # y mirar a menudo si se ha soltado
            proximo = min((d[1] for d in self.disparos if d[1] > x), default=None)
            activos = [d for d in self.disparos if d[1] <= x < d[2]]
            if not activos:
                return None, proximo
            n, x0, x1 = activos[-1]
            f, xc = self._paso(self.lista[n]['pasos'], (x - x0) * 4, x, x1)
            return f, (xc if proximo is None else min(xc, proximo))

    @staticmethod
    def _paso(pasos, pos, x, fin):
        """F del paso pos (en semicorcheas) y golpe en que cambia. Sin fin, el patrón se repite."""
        largo = len(pasos)
        k = min(int(pos), largo - 1) if fin is not None else int(pos) % largo
        v = pasos[k]
        j = 1
        while j <= largo and pasos[(k + j) % largo] == v:
            if fin is not None and k + j >= largo:
                break
            j += 1
        xc = x + (k + j - pos) / 4
        if fin is not None:
            xc = fin if k + j >= largo else min(xc, fin)
        elif j > largo:
            xc = x + 2                              # todo igual: volver a mirar dentro de un rato
        return F_PASO[v], xc

    def resumen(self):
        x = self._x() if self.rejilla else 0.0
        with self.lock:
            activos, armados, subida = set(self.pulsados), set(), None
            for n, x0, x1 in self.disparos:
                if x0 <= x < x1:
                    activos.add(n)
                    if self.lista[n]['tipo'] == 'subida':
                        subida = {'n': n, 'compas': int((x - x0) // 4) + 1, 'de': math.ceil((x1 - x0) / 4)}
                elif x0 > x:
                    armados.add(n)
            return {'activos': sorted(activos), 'armados': sorted(armados - activos), 'subida': subida}

    def para_app(self):
        return [{'nombre': e['nombre'], 'desc': e['desc'], 'tipo': e['tipo'],
                 'compases': math.ceil(len(e['pasos']) / 16), 'acelera': bool(e.get('velocidad'))}
                for e in self.lista]


# =====================================================================
#   Escenas (5 bancos de 16)
# =====================================================================
A_TIEMPO = (0, 1, 4)                    # escenas a mano: al momento, en el siguiente golpe o en el uno
A_TIEMPO_TXT = {0: 'al momento', 1: 'en el siguiente golpe', 4: 'en el siguiente uno'}


class Escenas:
    def __init__(self, ard, cola, guardado, nombres):
        self.pared_fija = None                      # pared elegida a mano: las escenas no la cambian
        self.zonas_base = None                      # grupos de tiras de antes de una escena con 'tiras'
        self.ard, self.cola, self.g = ard, cola, guardado
        self.nombres = nombres                      # ids de los efectos, en el orden del Arduino
        # Solo se guardan los botones que has cambiado: los demás siguen a las de fábrica (y les llegan
        # sus mejoras). Antes se guardaban las 80 enteras ('escenas'): se pasan al formato nuevo.
        self.fab = self._fabrica()
        self.lista = copy.deepcopy(self.fab)
        cambiadas = guardado.leer('cambiadas')
        antiguas = guardado.leer('escenas')
        if isinstance(cambiadas, dict):
            for k, e in cambiadas.items():
                try:
                    k = int(k)
                except (TypeError, ValueError):
                    continue
                if 0 <= k < NESC:
                    self.lista[k] = self.limpiar(e)     # None: el botón vacío
        elif isinstance(antiguas, list) and antiguas:
            for k, e in enumerate(antiguas[:NESC]):     # los bancos que no estaban, de fábrica
                self.lista[k] = self.limpiar(e)
        if antiguas is not None:
            self._escribir_cambiadas()
        self.banco = entero(guardado.leer('banco', 0), 0, len(BANCOS) - 1, 0)   # el de la matriz de la K1
        self.activa = None
        self.estrobo = None                         # Estrobo (lo pone Directo)
        self.ver = 1                                # sube cada vez que cambian (la app las recarga)
        self.v_mano = 0                             # sube cada vez que se pone una escena a mano
        self.reloj = time.monotonic                 # el del ritmo (lo pone Directo)
        self.tarda = None                           # s que tardan las órdenes de una escena hasta la Q
        self._medidas = collections.deque(maxlen=5)
        self.especiales = None
        self.cambio_en = None                       # hora del cambio a tiempo que va a llegar (para el estrobo)
        self.desfase = None                         # ms entre el último cambio a tiempo y su uno
        self.ritmo = None                           # Ritmo (lo pone Directo)
        self.atiempo = guardado.leer('atiempo', 1)
        if self.atiempo not in A_TIEMPO:
            self.atiempo = 1
        self.pendiente = None                       # (escena, golpe): pedida a mano, espera su golpe
        self._lock_p = threading.Lock()
        self._ev_p = threading.Event()
        threading.Thread(target=self._bucle_atiempo, daemon=True, name='atiempo').start()

    def _fabrica(self):
        return [self.limpiar(e) for e in ESCENAS_FABRICA]

    def limpiar(self, e):
        """Una escena con todos sus campos y valores válidos (o None)."""
        if not isinstance(e, dict):
            return None
        efs = []
        for x in e.get('efectos') or []:
            if isinstance(x, str) and x in self.nombres and x not in efs:
                efs.append(x)
        if not efs:
            return None
        nombre = ''.join(ch for ch in str(e.get('nombre') or '') if ch.isprintable()).strip()[:14]
        color = str(e.get('color') or '')
        out = {
            'nombre': nombre or 'Escena',
            'desc': ''.join(ch for ch in str(e.get('desc') or '') if ch.isprintable()).strip()[:80],
            'color': color if re.fullmatch(r'#[0-9a-fA-F]{6}', color) else '#4f8cff',
            'efectos': efs,
            'modo': entero(e.get('modo'), 0, 2, 0),
            'tema': entero(e.get('tema'), 0, 15, 0),
            'zonas': entero(e.get('zonas'), 0, 4, 0),
            'vel': entero(e.get('vel'), 20, 200, 100),
            'pulso': entero(e.get('pulso'), 0, 255, 0),
            'frase': e.get('frase') if e.get('frase') in FRASES else 0,
            'velRitmo': 1 if e.get('velRitmo') else 0,
            'dur': entero(e.get('dur'), 0, 250, 0),
            'estrobo': entero(e.get('estrobo'), 0, len(ESTROBOS) - 1, 0),
            'pared': entero(e.get('pared'), 0, len(PARED) - 1, 0),
            'sentido': 1 if e.get('sentido') else 0,
        }
        pared_escena = e.get('paredEscena')
        if isinstance(pared_escena, dict):
            out['paredEscena'] = {
                'juego': entero(pared_escena.get('juego'), 0, 6, 0),
                'tema': entero(pared_escena.get('tema'), 0, 13, 0),
                'brillo': entero(pared_escena.get('brillo'), 0, 255, 255),
            }
        t = e.get('tiras')                          # grupo (zona 0-2) de cada tira: juegos entre tiras
        if isinstance(t, list) and t and all(isinstance(z, int) and 0 <= z <= 2 for z in t):
            out['tiras'] = (t + [0] * 8)[:8]
        if out['tema'] == 14:
            cols = e.get('colores')
            if (isinstance(cols, list) and len(cols) == 4
                    and all(isinstance(c, str) and re.fullmatch(r'[0-9a-fA-F]{6}', c) for c in cols)):
                out['colores'] = [c.lower() for c in cols]
            else:
                out['tema'] = 0
        return out

    def _escribir_cambiadas(self):
        cambiadas = {str(k): e for k, e in enumerate(self.lista) if e != self.fab[k]}
        if cambiadas:
            self.g.poner('cambiadas', cambiadas)
        else:
            self.g.quitar('cambiadas')
        self.g.quitar('escenas')                    # el formato de antes

    def _guardar(self):
        self._escribir_cambiadas()
        self.ver += 1

    @staticmethod
    def misma_luz(a, b):
        """Dos escenas que se ven igual (sin mirar el nombre, la descripción ni el color del botón)."""
        if not (a and b) or set(a['efectos']) != set(b['efectos']):
            return False
        if a['modo'] == 2 and a['efectos'][0] != b['efectos'][0]:     # fijo: el efecto que se queda
            return False
        return all(a.get(k) == b.get(k) for k in ('modo', 'tema', 'colores', 'zonas', 'vel', 'pulso', 'frase',
                                                  'velRitmo', 'dur', 'estrobo', 'pared', 'sentido', 'tiras', 'paredEscena'))

    def ordenes(self, e):
        idx = [self.nombres.index(x) for x in e['efectos']]
        act = bytearray(8)
        for n in idx:
            act[n >> 3] |= 1 << (n & 7)
        lista = [lambda: 'O 1' if not (self.ard.estado or {}).get('on', 1) else None]   # si estaba apagado
        if e['tema'] == 14:
            lista.append('C ' + ' '.join(e['colores']))
        lista += [f"V {e['vel']}", f"D {e['dur']}", f"Y {e['pulso']} {e['frase']} {e['velRitmo']}"]
        pared_escena = e.get('paredEscena')
        if pared_escena is not None and (self.ard.estado or {}).get('v', 0) >= 5:
            lista.append(f"J {pared_escena['juego']} {pared_escena['tema']} {pared_escena['brillo']}")
        primero = idx[0] if e['modo'] in (1, 2) else 255
        # lo de la pared va siempre (las escenas que no dicen nada: la tira entera y hacia fuera);
        # el programa anterior del Arduino no lo mira
        # tiras en grupos (juegos entre tiras); al salir de ellas, los grupos de antes
        z = (self.ard.estado or {}).get('z')
        if e.get('tiras'):
            if self.zonas_base is None and isinstance(z, list):
                self.zonas_base = z
            lista.append(f"Z {e['zonas']} " + ' '.join(map(str, e['tiras'])))
        elif self.zonas_base is not None:
            lista.append(f"Z {e['zonas']} " + ' '.join(map(str, self.zonas_base)))
            self.zonas_base = None
        # la pared: la de la escena, salvo que la hayas elegido tu a mano (pared_fija)
        pared = e.get('pared', 0) if self.pared_fija is None else self.pared_fija
        lista.append(f"Q {act.hex().upper()} {e['tema']} {e['zonas']} {e['modo']} {primero} "
                     f"{pared} {e.get('sentido', 0)}")
        return lista

    def poner(self, n, a_mano=True, cuando=None):
        """Pone la escena n. Con cuando (hora del reloj del ritmo), el cambio cae justo a esa hora."""
        e = self.lista[n] if 0 <= n < NESC else None
        if not e:
            return False
        self.activa = n
        self.poner_banco(n // 16)
        if self.especiales:                         # la escena trae su velocidad
            self.especiales.tomar_velocidad()
        if a_mano:
            self.v_mano += 1
        ordenes = self.ordenes(e)
        patron = e.get('estrobo', 0)
        q, inicio = ordenes[-1], []

        def empezar():
            inicio.append(self.reloj())
            return None

        def medir():                                # lo que tardan las órdenes de antes de la Q
            if inicio:
                self._medidas.append(limitar(self.reloj() - inicio[0], 0.0, 1.0))
                m = sorted(self._medidas)
                self.tarda = m[len(m) // 2]         # la mediana: una vez de mala suerte no cuenta
            return None

        def q_final():                              # se calcula cuando el Arduino ya escucha la Q
            if cuando is not None:                  # escenas solas: la Q (el cambio) cae en el uno
                falta = cuando - LATENCIA - self.reloj()
                if 0 < falta < 0.05:
                    esperar_hasta(self.reloj, cuando - LATENCIA)
                self.desfase = round((self.reloj() + LATENCIA - cuando) * 1000)
                if self.cambio_en == cuando:
                    self.cambio_en = None
                if self.estrobo:
                    self.estrobo.poner(patron)      # y despierta al estrobo, que esperaba a la escena
            return q
        self.cambio_en = cuando                     # a mano (None): nada que esperar
        self.cola.pedir('escena', [empezar] + ordenes[:-1] + [medir, Atiempo(q_final, cuando, self.reloj)])
        if cuando is None and self.estrobo:
            self.estrobo.poner(patron)
        return True

    def adelanto(self):
        """Segundos antes del uno a los que hay que empezar a mandar una escena. Con margen: lo que
        sobre, la Cola lo espera sin ocupar al Arduino."""
        return (0.15 if self.tarda is None else self.tarda) + 0.1

    # ---------------- escenas a tiempo (las que se ponen a mano) ----------------
    def poner_atiempo(self, v):
        v = int(v)
        if v not in A_TIEMPO:
            raise ValueError('Elige 0 (al momento), 1 (en el golpe) o 4 (en el uno)')
        self.atiempo = v
        self.g.poner('atiempo', v)
        if not v:                                   # al momento: la que esperaba, ya
            with self._lock_p:
                p, self.pendiente = self.pendiente, None
            if p:
                self.poner(p[0])
        self._ev_p.set()

    def _objetivo(self, x, T):
        """El primer golpe (o uno) al que les da tiempo a llegar a las órdenes de una escena."""
        cada = self.atiempo or 1
        return math.ceil((x + self.adelanto() / T) / cada - 1e-9) * cada

    def pedir(self, n):
        """Una escena elegida a mano (app, K1). Con música y «a tiempo», el cambio cae en el siguiente
        golpe o uno al que se llegue; sin música o «al momento», enseguida. False si está vacía."""
        if not (0 <= n < NESC and self.lista[n]):
            return False
        g = self.ritmo.golpes(self.reloj()) if self.atiempo and self.ritmo else None
        if not g:
            with self._lock_p:
                self.pendiente = None
            return self.poner(n)
        with self._lock_p:
            if self.pendiente and n == self.activa:     # la que ya está: se queda y no viene la otra
                self.pendiente = None
                return True
            self.v_mano += 1                            # escenas solas: se ha elegido una a mano
            self.pendiente = (n, self._objetivo(*g))
        self.poner_banco(n // 16)
        self._ev_p.set()
        return True

    def _bucle_atiempo(self):
        while True:
            try:
                espera = self._paso_atiempo()
            except Exception as ex:                  # el hilo no se puede morir
                print(f'[{hora()}] Escenas a tiempo: {ex.__class__.__name__}: {ex}', flush=True)
                espera = 0.5
            if espera > 0:
                self._ev_p.wait(espera)
            self._ev_p.clear()

    def _paso_atiempo(self):
        with self._lock_p:
            p = self.pendiente
        if not p:
            return 1.0
        n, x_obj = p
        ahora = self.reloj()
        g = self.ritmo.golpes(ahora) if self.ritmo else None
        cuando = None
        if g:
            x, T = g
            cuando = ahora + (x_obj - x) * T
            falta = cuando - ahora
            if not self.adelanto() - 0.08 <= falta <= (self.atiempo or 1) * T + self.adelanto() + 0.1:
                x_obj = self._objetivo(x, T)        # el ritmo ha saltado (Uno, TAP...): el siguiente
                cuando = ahora + (x_obj - x) * T
            espera = cuando - self.adelanto() - ahora
            if espera > 0:
                with self._lock_p:
                    if self.pendiente == p:
                        self.pendiente = (n, x_obj)
                return min(0.05, max(0.003, espera))
        with self._lock_p:
            if self.pendiente != p:                 # ha cambiado mientras tanto
                return 0
            self.pendiente = None
        self.poner(n, a_mano=True, cuando=cuando)   # sin música (se ha parado): al momento
        return 0

    def poner_banco(self, b):
        b = entero(b, 0, len(BANCOS) - 1, 0)
        if b != self.banco:
            self.banco = b
            self.g.poner('banco', b)

    def mover_banco(self, d):
        self.poner_banco((self.banco + d) % len(BANCOS))

    def paso(self, d):
        hay = [k for k in range(NESC) if self.lista[k]]
        if not hay:
            return
        p = self.pendiente
        base = p[0] if p else self.activa           # girando deprisa: desde la que espera
        if base in hay:
            k = hay[(hay.index(base) + d) % len(hay)]
        else:
            k = hay[0] if d > 0 else hay[-1]
        self.pedir(k)

    def capturar(self, n, nombre=None, incluir_pared=True):
        """Guarda en la escena n lo que se ve ahora."""
        s = copy.deepcopy(self.ard.estado)
        if not s or s.get('v', 0) < 3:
            raise ValueError('El Arduino tiene un programa antiguo: súbele el nuevo')
        a = bytes.fromhex(s.get('a', '') or '')
        efs = [self.nombres[i] for i in range(min(len(self.nombres), len(a) * 8)) if a[i >> 3] >> (i & 7) & 1]
        modo = s.get('m', 0)
        fijo = s.get('fx')
        if modo == 2 and isinstance(fijo, int) and fijo < len(self.nombres):
            efs = [self.nombres[fijo]] + [x for x in efs if x != self.nombres[fijo]]
        anterior = self.lista[n] or {}
        pal = s.get('pal') or []
        color = anterior.get('color') or '#4f8cff'
        if s.get('t', 0) != 0 and pal and re.fullmatch(r'[0-9a-fA-F]{6}', str(pal[0])):
            color = '#' + pal[0].lower()
        sin_nombre = not nombre
        if sin_nombre:                               # guardar encima de otra escena: nombre nuevo
            nombre = anterior.get('nombre') if self.activa == n and anterior else f'Mi escena {n + 1}'
        e = {
            'nombre': nombre,
            'desc': f'Guardada el {time.strftime("%d/%m a las %H:%M")}',
            'color': color, 'efectos': efs, 'modo': modo, 'tema': s.get('t', 0), 'colores': s.get('c'),
            'zonas': s.get('zm', 0), 'vel': s.get('s', 100), 'pulso': s.get('py', 0),
            'frase': s.get('fr', 0), 'velRitmo': s.get('vr', 0), 'dur': s.get('d', 0),
            'estrobo': self.estrobo.patron if self.estrobo else 0,
            'pared': s.get('mp', 0), 'sentido': s.get('se', 0),
        }
        if incluir_pared and s.get('v', 0) >= 5:
            e['paredEscena'] = {'juego': s.get('jp', 0), 'tema': s.get('jt', 0),
                                 'brillo': s.get('jb', 255)}
        e['tiras'] = s.get('z')
        e = self.limpiar(e)
        if not e:
            raise ValueError('No hay ningún efecto en la lista')
        puesta = self.lista[self.activa] if self.activa is not None else None
        if puesta and sin_nombre and self.misma_luz(e, puesta):
            # lo que se ve es la escena puesta, sin tocar (p. ej. de otro banco): una copia exacta, con su nombre
            e = copy.deepcopy(puesta)
        self.lista[n] = e
        self.activa = n
        self._guardar()
        return e

    def copiar(self, n, de):
        """Pone en el botón n una copia de la escena de (de cualquier banco)."""
        if not (0 <= n < NESC and 0 <= de < NESC):
            raise ValueError('Escena no válida')
        e = self.lista[de]
        if not e:
            raise ValueError('Esa escena está vacía')
        if n != de:
            self.lista[n] = copy.deepcopy(e)
            if self.activa == n:                    # la que suena ya no es la de ese botón
                self.activa = None
            self._guardar()
        return self.lista[n]

    def de_fabrica(self, n):
        """Vuelve a poner en el botón n la escena que traía de fábrica."""
        if not 0 <= n < NESC:
            raise ValueError('Escena no válida')
        if self.lista[n] != self.fab[n]:
            self.lista[n] = copy.deepcopy(self.fab[n])
            if self.activa == n:
                self.activa = None
            self._guardar()
        return self.lista[n]

    def borrar(self, n):
        self.lista[n] = None
        if self.activa == n:
            self.activa = None
        self._guardar()

    def renombrar(self, n, nombre, color=None):
        e = self.lista[n]
        if not e:
            raise ValueError('Esa escena está vacía')
        nombre = ''.join(ch for ch in str(nombre or '') if ch.isprintable()).strip()[:14]
        if nombre:
            e['nombre'] = nombre
        if color and re.fullmatch(r'#[0-9a-fA-F]{6}', str(color)):
            e['color'] = color
        self._guardar()

    def fabrica(self):
        self.lista = copy.deepcopy(self.fab)
        self.activa = None
        self._guardar()

    def resumen(self):
        return {'escenas': self.lista, 'activa': self.activa, 'banco': self.banco, 'bancos': BANCOS,
                'estrobos': [x[0] for x in ESTROBOS], 'ver': self.ver,
                'fabrica': [e['nombre'] if e else None for e in self.fab],      # para «volver a la de fábrica»
                'cambiada': [self.lista[k] != self.fab[k] for k in range(NESC)]}


# =====================================================================
#   Escenas solas
# =====================================================================
PILOTO = (0, 8, 16, 32)                 # compases entre escena y escena (0 = no)


class Piloto:
    """Escenas solas: cada N compases pasa a la siguiente escena de la misma fila (misma energía),
    justo en el uno. Los compases se cuentan desde el uno (Traktor o «Uno»): los cambios caen al
    empezar cada frase. Sin música, compases de 120 golpes por minuto."""

    def __init__(self, escenas, ritmo, guardado):
        self.escenas, self.ritmo, self.g = escenas, ritmo, guardado
        self.compases = 0
        ultimos = guardado.leer('piloto', 16)
        self.ultimos = ultimos if ultimos in PILOTO[1:] else 16     # lo que pone el botón
        self.siguiente = None                       # la escena que viene (para la app y la K1)
        self.falta = None                           # golpes que faltan para el cambio
        self.con_musica = False
        self._hecho = None                          # golpe (el uno) cuyo cambio ya se ha mandado
        self._x = None                              # último golpe visto
        self._x_mano = None                         # golpe en el que se puso una escena a mano
        self._v_mano = escenas.v_mano
        self._t0 = None                             # sin música: se cuenta desde aquí
        self.ver = 0                                # sube con cada cambio (el automático sabe si son suyas)
        threading.Thread(target=self._bucle, daemon=True, name='piloto').start()

    def poner(self, compases):
        compases = int(compases)
        if compases not in PILOTO:
            raise ValueError('Elige 8, 16 o 32 compases (o 0 para quitarlo)')
        if compases:
            self.ultimos = compases
            self.g.poner('piloto', compases)
        self.compases = compases
        self.ver += 1

    def alternar(self):
        self.poner(0 if self.compases else self.ultimos)

    def elegir(self):
        """La siguiente escena con algo dentro de la misma fila que la puesta (o None)."""
        lista, act = self.escenas.lista, self.escenas.activa
        if act is None:
            b = self.escenas.banco * 16
            return next((k for k in range(b, b + 16) if lista[k]), None)
        fila = act - act % 4
        for d in range(1, 4):
            k = fila + (act - fila + d) % 4
            if lista[k]:
                return k
        return None

    def _posicion(self, t):
        g = self.ritmo.golpes(t)
        if g:
            self._t0 = None
            return g[0], g[1], True
        if self._t0 is None:
            self._t0 = t
        return (t - self._t0) / 0.5, 0.5, False

    def resumen(self):
        f = self.falta
        return {'compases': self.compases, 'ultimos': self.ultimos, 'siguiente': self.siguiente,
                'faltan': None if f is None else max(1, min(self.compases, math.ceil(f / 4 - 1e-6))),
                'conMusica': self.con_musica, 'desfase': self.escenas.desfase}

    def _bucle(self):
        while True:
            try:
                espera = self._paso()
            except Exception as ex:                  # el hilo no se puede morir
                print(f'[{hora()}] Escenas solas: {ex.__class__.__name__}: {ex}', flush=True)
                espera = 1.0
            time.sleep(espera)

    def _paso(self):
        n = self.compases
        if not n:
            self.siguiente = self.falta = self._x = self._hecho = None
            return 0.1
        largo = 4 * n                               # golpes de cada bloque
        ahora = self.ritmo.reloj()
        x, T, self.con_musica = self._posicion(ahora)
        if self._x is None or not 0 <= x - self._x < 2:      # empieza o salta (Uno, TAP...): sin cambio
            self._x_mano = None
            self._hecho = None
        self._x = x
        if self.escenas.v_mano != self._v_mano:     # escena puesta a mano: se sigue desde ella
            self._v_mano = self.escenas.v_mano
            self._x_mano = x
        uno = (math.floor(x / largo + 1e-9) + 1) * largo     # golpe del próximo cambio
        if self._hecho is not None and uno <= self._hecho:
            uno = self._hecho + largo
        self.falta = uno - x
        self.siguiente = self.elegir()
        t_uno = ahora + (uno - x) * T
        falta_s = t_uno - self.escenas.adelanto() - ahora
        if falta_s > 0:
            return min(0.05, max(0.003, falta_s))
        self._hecho = uno
        encendida = (self.escenas.ard.estado or {}).get('on', 1)
        recien = self._x_mano is not None and uno - self._x_mano < largo / 2
        pend = self.escenas.pendiente
        if pend is not None and pend[1] <= uno + 0.01:      # una elegida a mano llega antes o a la vez
            recien = True
        if self.siguiente is not None and encendida and not recien:
            self.escenas.poner(self.siguiente, a_mano=False, cuando=t_uno)
        return 0.01


# =====================================================================
#   Automático: si nadie toca nada en unos minutos, escenas solas
# =====================================================================
AUTO = (0, 2, 5, 10)                    # minutos sin tocar la K1 ni la app (0 = nunca)


class Automatico:
    """Si en unos minutos nadie toca la K1 ni la app y hay música (Traktor, Link o TAP), pone las escenas
    solas. Si la escena puesta es de la fila 4 (especiales: subidas, drops, estrobo) o no hay ninguna,
    antes pasa a la primera de la fila 2 (con groove) del mismo banco. En cuanto se toca algo, las quita
    (si siguen siendo las suyas) y todo vuelve a ir a mano. Si la música se para un rato, también."""

    SIN_MUSICA = 60                     # s sin música con el automático en marcha: se quita

    def __init__(self, piloto, escenas, ritmo, ard, guardado):
        self.piloto, self.escenas, self.ritmo, self.ard, self.g = piloto, escenas, ritmo, ard, guardado
        m = guardado.leer('auto', 5)
        self.minutos = m if m in AUTO else 5
        self.ultimo = time.monotonic()      # la última vez que se tocó algo (K1 o app)
        self.activo = False                 # las escenas solas las ha puesto el automático
        self.avisar = lambda texto: None    # lo pone Directo: aviso para la app
        self._ver = None                    # piloto.ver cuando las puso
        self._sin_musica = None             # desde cuándo no hay música (con el automático en marcha)
        self._lock = threading.Lock()
        threading.Thread(target=self._bucle, daemon=True, name='automatico').start()

    def poner(self, minutos):
        minutos = int(minutos)
        if minutos not in AUTO:
            raise ValueError('Elige 2, 5 o 10 minutos (o 0 para quitarlo)')
        self.minutos = minutos
        self.g.poner('auto', minutos)

    def tocar(self):
        """Se ha tocado la K1 o la app: vuelve a contar y, si estaba en marcha, se quita."""
        with self._lock:
            self.ultimo = time.monotonic()
            if not self.activo:
                return
            self.activo = False
            suyas = self.piloto.ver == self._ver and bool(self.piloto.compases)
            if suyas:
                self.piloto.poner(0)
        if suyas:
            self.avisar('Automático quitado: lo llevas tú')

    def resumen(self):
        falta = None
        if self.minutos and not self.activo:
            falta = max(0, math.ceil(self.minutos * 60 - (time.monotonic() - self.ultimo)))
        return {'minutos': self.minutos, 'activo': self.activo, 'falta': falta}

    def _bucle(self):
        while True:
            time.sleep(1)
            try:
                self._paso()
            except Exception as ex:                  # el hilo no se puede morir
                print(f'[{hora()}] Automático: {ex.__class__.__name__}: {ex}', flush=True)

    def _paso(self):
        ahora = time.monotonic()
        musica = bool(self.ritmo.golpes(self.ritmo.reloj()))
        texto = None
        with self._lock:
            if self.activo:
                if self.piloto.ver != self._ver or not self.piloto.compases:
                    self.activo = False             # alguien ha cambiado las escenas solas: ya no son suyas
                elif musica:
                    self._sin_musica = None
                elif self._sin_musica is None:
                    self._sin_musica = ahora
                elif ahora - self._sin_musica > self.SIN_MUSICA:
                    self.activo = False
                    self.piloto.poner(0)
                    self.ultimo = ahora
                    texto = 'Automático: sin música, quito las escenas solas'
            elif self._toca(ahora, musica):
                texto = self._empezar()
        if texto:
            self.avisar(texto)

    def _toca(self, ahora, musica):
        if not self.minutos or not musica or self.piloto.compases:
            return False
        if ahora - self.ultimo < self.minutos * 60:
            return False
        s = self.ard.estado or {}
        return self.ard.ser is not None and bool(s) and bool(s.get('on', 1))

    def _empezar(self):
        act = self.escenas.activa
        b = self.escenas.banco if act is None else act // 16
        if act is None or act % 16 >= 12:          # especiales (fila 4) o ninguna: la fila 2, con groove
            k = next((b * 16 + i for i in range(4, 8) if self.escenas.lista[b * 16 + i]), None)
            if k is not None:
                self.escenas.pedir(k)              # a tiempo, como si la eligieras tú
        self.piloto.poner(self.piloto.ultimos)
        self._ver = self.piloto.ver
        self.activo = True
        self._sin_musica = None
        return f'Automático: escenas solas cada {self.piloto.compases} compases (toca algo y lo llevas tú)'


# =====================================================================
#   Mando MIDI (Xone:K1 y otros)
# =====================================================================
# (id, nombre, tipo, grupo). Tipos: valor (fader/potenciómetro), giro (encoder: paso a paso),
# boton (al pulsar), mantener (mientras está pulsado)
ACCIONES = [
    ('paredjuego', 'Pared independiente: juego', 'valor', 'Pared y techo'),
    ('paredtema', 'Pared independiente: colores', 'valor', 'Pared y techo'),
    ('paredbrillo', 'Pared independiente: brillo', 'valor', 'Pared y techo'),
    ('brillo', 'Brillo general', 'valor', 'Luz'),
    ('velocidad', 'Velocidad', 'valor', 'Luz'),
    ('blackout', 'BLACKOUT (queda activo hasta volver a pulsar)', 'boton', 'Luz'),
    ('resetled', 'RESET LED (refrescar toda la instalación)', 'boton', 'Luz'),
    ('encender', 'Encender / apagar', 'boton', 'Luz'),
    ('apagon', 'Apagón (mientras lo pulsas)', 'mantener', 'Luz'),
    ('estrobo', 'Estrobo (mientras lo pulsas)', 'mantener', 'Luz'),
    ('estroboauto', 'Estrobo a ritmo: de nada (abajo o a la izquierda) a siempre', 'valor', 'Luz'),
    ('efecto', 'Efecto anterior / siguiente', 'giro', 'Efectos'),
    ('siguiente', 'Siguiente efecto', 'boton', 'Efectos'),
    ('fijo', 'Dejar fijo el efecto (sí / no)', 'boton', 'Efectos'),
    ('duracion', 'Segundos por efecto (sin música)', 'valor', 'Efectos'),
    ('colores', 'Colores: tema anterior / siguiente', 'giro', 'Colores'),
    ('azar', 'Colores al azar', 'boton', 'Colores'),
    ('zonas', 'Zonas: modo anterior / siguiente', 'giro', 'Zonas'),
    ('zonas0', 'Zonas: todas juntas', 'boton', 'Zonas'),
    ('zonas1', 'Zonas: por turnos', 'boton', 'Zonas'),
    ('zonas2', 'Zonas: iguales', 'boton', 'Zonas'),
    ('zonas3', 'Zonas: al revés', 'boton', 'Zonas'),
    ('zonas4', 'Zonas: ambiente', 'boton', 'Zonas'),
    ('pared', 'Pared: qué hace (de izquierda a derecha: con el techo, vúmetro, pulso, reflejo, '
              'luz de fondo, estrobo, apagada)', 'valor', 'Pared y techo'),
    ('sentido', 'Sentido de los efectos (izquierda: desde la pared; derecha: hacia la pared)', 'valor',
     'Pared y techo'),
    ('sentidocambiar', 'Cambiar el sentido de los efectos', 'boton', 'Pared y techo'),
    ('pulso', 'Pulso en cada golpe', 'valor', 'Ritmo'),
    ('tema', 'Colores: al azar (a la izquierda) y los 13 temas', 'valor', 'Colores'),
    ('zonasmodo', 'Zonas: juntas, turnos, iguales, al revés, ambiente', 'valor', 'Zonas'),
    ('ritmox', 'Ritmo: medio tiempo, normal, doble', 'valor', 'Ritmo'),
    ('estela', 'Estela: lo que se estiran los efectos al pasar (izquierda: la de cada efecto)', 'valor', 'Efectos'),
    ('oido', 'Oído: la música cambia las escenas (izquierda: no; derecha: sí)', 'valor', 'Escenas'),
    ('vucambio', 'Vúmetro que cambia de color (izquierda: no; luego cada 16, 8 o 4 compases)', 'valor', 'Pared y techo'),
    ('libre', 'Todo al azar (sí / no): escenas, colores y pared van solos y alternando', 'boton', 'Escenas'),
    ('bancoabs', 'Banco de escenas (de la A a la última)', 'valor', 'Escenas'),
    ('tap', 'TAP (toca a cada golpe)', 'boton', 'Ritmo'),
    ('uno', 'El uno (primer golpe del compás)', 'boton', 'Ritmo'),
    ('bpm', 'BPM fino (sin Traktor)', 'giro', 'Ritmo'),
    ('parar', 'Parar el ritmo de TAP', 'boton', 'Ritmo'),
    ('frase', 'Compases por efecto', 'giro', 'Ritmo'),
    ('velritmo', 'Velocidad al ritmo (sí / no)', 'boton', 'Ritmo'),
    ('medio', 'Ritmo a medio tiempo', 'boton', 'Ritmo'),
    ('normal', 'Ritmo normal', 'boton', 'Ritmo'),
    ('doble', 'Ritmo al doble', 'boton', 'Ritmo'),
    ('ajuste', 'Adelantar / retrasar las luces', 'giro', 'Ritmo'),
    ('escena', 'Escena anterior / siguiente', 'giro', 'Escenas'),
    ('banco', 'Banco de escenas anterior / siguiente', 'giro', 'Escenas'),
    ('auto', 'Escenas solas (sí / no)', 'boton', 'Escenas'),
    ('autocompases', 'Escenas solas: cada cuántos compases', 'valor', 'Escenas'),
    ('atiempo', 'Escenas a tiempo: al momento / en el golpe / en el uno', 'valor', 'Escenas'),
    ('guardar', 'Guardar (mantén y pulsa una escena)', 'mantener', 'Escenas'),
] + [(f'pared{i}', f'Pared: {p.lower()}', 'boton', 'Pared y techo') for i, p in enumerate(PARED)] \
  + [(f'banco{i}', f'Banco {LETRAS[i]} ({b})', 'boton', 'Escenas') for i, b in enumerate(BANCOS)] \
  + [(f'escena{i}', f'Escena {i} del banco', 'boton', 'Escenas') for i in range(1, 17)] \
  + [('paginafx', 'Matriz: escenas o efectos especiales', 'boton', 'Efectos especiales')] \
  + [(f'fx{i}', f'Efecto especial {i}: {e["nombre"]}', 'mantener', 'Efectos especiales')
     for i, e in enumerate(ESPECIALES, 1)]
TIPO = {a[0]: a[2] for a in ACCIONES}
NOMBRE = {a[0]: a[1] for a in ACCIONES}
MULT = {'medio': 0.5, 'normal': 1, 'doble': 2}


def mapa_k1():
    """Mapa de fábrica para la Xone:K1 / K2 (canal 15, capas sin enganchar)."""
    m = []

    def nota(num, acc, **k):
        m.append({'c': 'n', 'num': num, 'acc': acc, 'xone': True, **k})

    def cc(num, acc, **k):
        m.append({'c': 'c', 'num': num, 'acc': acc, 'xone': True, **k})

    for f, base in enumerate((36, 32, 28, 24)):          # matriz 4x4: escenas 1-16 (fila de arriba = 36-39)
        for c in range(4):
            nota(base + c, f'escena{f * 4 + c + 1}', capas=True)
    for num, acc in zip((16, 17, 18, 19), ('brillo', 'velocidad', 'pulso', 'estroboauto')):
        cc(num, acc)                                     # faders: para jugar en directo
    for num, acc in zip((0, 1, 2, 3), ('efecto', 'colores', 'bpm', 'frase')):
        cc(num, acc, rel=True)                           # encoders de arriba
    for num, acc in zip((52, 53, 54, 55), ('siguiente', 'azar', 'tap', 'uno')):
        nota(num, acc)                                   # al pulsarlos
    for num, acc in zip((48, 49, 50, 51), ('apagon', 'estrobo', 'fijo', 'encender')):
        nota(num, acc)                                   # botones bajo los potenciómetros, fila 1
    for num, acc in zip((44, 45, 46, 47), ('zonas0', 'zonas1', 'zonas2', 'zonas4')):
        nota(num, acc)                                   # fila 2
    for num, acc in zip((40, 41, 42, 43), ('medio', 'normal', 'doble', 'velritmo')):
        nota(num, acc)                                   # fila 3
    cc(5, 'duracion')                                    # potenciómetro encima del botón Estrobo
    cc(6, 'autocompases')                                # potenciómetro encima del botón Fijo
    cc(7, 'atiempo')                                     # potenciómetro encima del botón Encender
    cc(4, 'pared')                                       # potenciómetro encima del botón Apagón
    cc(8, 'sentido')                                     # el de debajo (fila 2, a la izquierda)
    cc(9, 'tema')                                        # fila 2: colores, zonas y ritmo
    cc(10, 'zonasmodo')
    cc(11, 'ritmox')
    cc(13, 'estela')
    cc(14, 'oido')
    cc(15, 'vucambio')                                   # fila 3, a la derecha: vúmetro que cambia de color                                       # fila 3: el oído (la música manda)                                     # fila 3: lo que se estiran los efectos
    cc(12, 'bancoabs')                                   # fila 3, a la izquierda: el banco de escenas
    nota(14, 'libre')                                     # pulsar el encoder de abajo a la derecha
    cc(20, 'banco', rel=True)                            # encoders de abajo
    cc(21, 'ajuste', rel=True)
    nota(13, 'parar')
    nota(12, 'guardar')                                  # LAYER
    nota(15, 'paginafx')                                 # EXIT: la matriz pasa a efectos especiales
    return m


def nombre_control(c, num):
    """Cómo se llama un control en la Xone:K1/K2."""
    if c == 'c':
        if 0 <= num <= 3:
            return f'Encoder {num + 1} (arriba)'
        if 4 <= num <= 15:
            return f'Potenciómetro {(num - 4) % 4 + 1}, fila {(num - 4) // 4 + 1}'
        if 16 <= num <= 19:
            return f'Fader {num - 15}'
        if num in (20, 21):
            return f'Encoder de abajo {"izquierdo" if num == 20 else "derecho"}'
        return f'CC {num}'
    base = num
    if 60 <= num <= 75:
        base = num - 36
    elif 96 <= num <= 111:
        base = num - 72
    if 24 <= base <= 39:
        f = 3 - (base - 24) // 4
        return f'Matriz: fila {f + 1}, botón {(base - 24) % 4 + 1}'
    if 52 <= num <= 55:
        return f'Pulsar encoder {num - 51}'
    if 40 <= num <= 51:
        f = 2 - (num - 40) // 4
        return f'Botón {(num - 40) % 4 + 1} bajo los potenciómetros, fila {f + 1}'
    return {12: 'LAYER', 13: 'Pulsar encoder de abajo izq.', 14: 'Pulsar encoder de abajo der.',
            15: 'EXIT SETUP'}.get(num, f'Nota {num}')


class Mando:
    def __init__(self, ard, cola, ritmo, escenas, guardado):
        self.ard, self.cola, self.ritmo, self.escenas, self.g = ard, cola, ritmo, escenas, guardado
        self.vucambio = 0                           # compases entre colores del vúmetro (0: fijo)
        threading.Thread(target=self._bucle_vu, daemon=True, name='vu').start()
        self.salida = None                         # el MIDI (para encender los botones)
        self.lock = threading.RLock()
        mapa = guardado.leer('mapa')
        self.mapa = self._limpiar_mapa(mapa) if isinstance(mapa, list) else mapa_k1()
        self.aprende = None
        self.aviso = None                          # (texto, hora): lo último que ha pasado, para la app
        self.toque = None                          # último control tocado (para la app)
        self.shift = False
        self.sostenidos = set()
        self._obj = {}                             # valores pedidos que aún no ha confirmado el Arduino
        self._abs = {}                             # último valor de los potenciómetros usados como giro
        self._destello = {}                        # nota -> (hasta, color)
        self._luz = {}
        self._canales = {}
        self.feedback = 'Sin Xone'
        self._pulsados = {}
        self.canal = 14                            # canal de la K1 (15 en el mando)
        self.estrobo = None                        # Estrobo (lo pone Directo)
        self.piloto = None                         # Piloto (lo pone Directo)
        self.especiales = None                     # Especiales (lo pone Directo)
        self.al_tocar = None                       # el automático (lo pone Directo): se ha tocado el mando
        self.pagina_fx = False                     # la matriz: escenas (no) o efectos especiales (sí)
        self.modo_previo = 0
        threading.Thread(target=self._bucle_luces, daemon=True, name='luces').start()

    # ---------------- mapa ----------------
    @staticmethod
    def _limpiar_mapa(mapa):
        limpio = []
        for e in mapa:
            if not isinstance(e, dict) or e.get('acc') not in TIPO or e.get('c') not in ('n', 'c'):
                continue
            x = {'c': e['c'], 'num': entero(e.get('num'), 0, 127, 0), 'acc': e['acc']}
            if isinstance(e.get('can'), int) and 0 <= e['can'] <= 15:
                x['can'] = e['can']
            if isinstance(e.get('origen'), str) and e['origen']:
                x['origen'] = e['origen']
            for k in ('rel', 'capas', 'xone'):
                if e.get(k):
                    x[k] = True
            limpio.append(x)
        return limpio

    def _guardar(self):
        self.g.poner('mapa', self.mapa)

    @staticmethod
    def _coincide(e, c, can, num):
        if e['c'] != c or (e.get('can') is not None and can is not None and e['can'] != can):
            return False
        return e['num'] == num or bool(e.get('capas') and num in (e['num'] + 36, e['num'] + 72))

    def _buscar(self, c, can, num, origen):
        # Un Learn específico prima sobre una asignación antigua para todos los aparatos.
        comun = None
        for e in self.mapa:
            if (not e.get('xone') or XONE.search(origen)) and self._coincide(e, c, can, num):
                if e.get('origen') == origen:
                    return e
                if not e.get('origen') and comun is None:
                    comun = e
        return comun

    # ---------------- mensajes del mando (hilo del MIDI) ----------------
    def recibir_midi(self, origen, t, msg):
        if origen == 'Tiras LED' or len(msg) < 3:      # la entrada virtual es para el reloj de Traktor
            return
        tipo, can = msg[0] & 0xF0, msg[0] & 0x0F
        if tipo == 0x90 and msg[2] > 0:
            ev = ('n', msg[1], True, msg[2])
        elif tipo == 0x80 or tipo == 0x90:
            ev = ('n', msg[1], False, 0)
        elif tipo == 0xB0:
            ev = ('c', msg[1], None, msg[2])
        else:
            return
        if XONE.search(origen):
            self._canales[origen] = self.canal = can
        self.toque = {'clave': f'{ev[0]}{ev[1]}', 'origen': origen, 'can': can, 't': time.time()}
        tocado = bool(XONE.search(origen))            # la K1, o un control de otro mando con algo asignado
        try:
            with self.lock:
                tecla = (origen, can, ev[0], ev[1])
                # Un Note Off debe liberar el pad aunque se haya entrado en Learn,
                # cambiado la página FX o reasignado ese control mientras se mantenía.
                if tecla in self._pulsados:
                    if ev[2] is False or (ev[0] == 'c' and ev[3] < 64):
                        self._soltar(tecla)
                    return
                if self.aprende and self._aprender(origen, can, ev):
                    tocado = True
                    return
                e = self._buscar(ev[0], can, ev[1], origen)
                if e:
                    tocado = True
                    self._hacer(e, ev, origen, can)
        except Exception as ex:                       # un fallo no puede llegar a CoreMIDI
            print(f'[{hora()}] Mando: {ex.__class__.__name__}: {ex}', flush=True)
        finally:
            if tocado and self.al_tocar:              # después de hacerlo: el automático vuelve a contar o se quita
                try:
                    self.al_tocar()
                except Exception as ex:
                    print(f'[{hora()}] Automático: {ex.__class__.__name__}: {ex}', flush=True)

    @staticmethod
    def _delta(v):
        return v if v < 64 else v - 128               # encoders: 1 = derecha, 127 = izquierda

    def _accion_pad(self, acc):
        if self.pagina_fx and acc.startswith('escena') and acc[6:].isdigit():
            pad = int(acc[6:])
            if self.shift and self.especiales and 16 + pad <= len(self.especiales.lista):
                pad += 16
            return f'fx{pad}'
        return acc

    def _hacer(self, e, ev, origen, can):
        acc = self._accion_pad(e['acc'])
        c, num, pulsado, v = ev
        if self.shift and c == 'c' and XONE.search(origen):
            acc = {(4, 'pared'): 'paredjuego', (9, 'tema'): 'paredtema',
                   (16, 'brillo'): 'paredbrillo'}.get((num, acc), acc)
        tipo = TIPO[acc]
        if tipo in ('boton', 'mantener'):
            pulsado = v >= 64 if c == 'c' else pulsado
            clave = (origen, can, c, num)
            if pulsado:
                if self.shift and acc in ('apagon', 'estrobo'):
                    acc = 'blackout' if acc == 'apagon' else 'resetled'
                self._pulsados[clave] = acc
            else:
                return
            tipo = TIPO[acc]
        if tipo == 'boton':
            if pulsado:
                if c == 'n':
                    self._destello[num] = (time.time() + 0.15, 'a')
                self._boton(acc, num)
        elif tipo == 'mantener':
            self._mantener(acc, pulsado)
        elif tipo == 'valor':
            if c == 'c':
                if e.get('rel'):
                    self._valor_rel(acc, self._delta(v))
                else:
                    self._valor_abs(acc, v)
        elif tipo == 'giro':
            if c == 'n':
                if pulsado:
                    self._giro(acc, 1)
            elif e.get('rel'):
                d = self._delta(v)
                if d:
                    self._giro(acc, d)
            else:                                         # potenciómetro usado como encoder
                clave = ('giro', origen, can, num)
                ant = self._abs.get(clave)
                if ant is None or abs(v - ant[0]) > 40:
                    self._abs[clave] = (v, 0)
                    return
                acum = ant[1] + v - ant[0]
                pasos = int(acum / 8)
                self._abs[clave] = (v, acum - pasos * 8)
                if pasos:
                    self._giro(acc, pasos)

    # valores actuales: lo último pedido (si es reciente) o lo que dice el Arduino
    def _val(self, clave, defecto=0):
        o = self._obj.get(clave)
        if o and time.time() - o[1] < 1.5:
            return o[0]
        s = self.ard.estado or {}
        return s.get(clave, defecto)

    def _poner(self, clave, valor):
        self._obj[clave] = (valor, time.time())

    def _pedir_y(self):
        self.cola.pedir('Y', lambda: f"Y {self._val('py')} {self._val('fr')} {self._val('vr')}")

    def _boton(self, acc, num=None):
        if acc == 'blackout' and self.estrobo:
            self.estrobo.poner_blackout(not self.estrobo.blackout)
        elif acc == 'resetled':
            if self.ard.ser is None or self._val('v') < 5:
                self.aviso = ('RESET LED requiere Arduino conectado con firmware v5', time.time())
            else:
                sesion = self.ard.ser
                self.cola.pedir('resetled', lambda: 'H' if self.ard.ser is sesion and self._val('v') >= 5 else None)
        elif acc == 'paginafx':
            self.pagina_fx = not self.pagina_fx
            if not self.pagina_fx and self.especiales:
                self.especiales.soltar_todo('mando')
            self.aviso = ('Matriz: efectos especiales (EXIT para volver a las escenas)' if self.pagina_fx
                          else 'Matriz: escenas', time.time())
        elif acc == 'libre' and self.piloto:              # todo al azar / todo a mano
            self.libre = not getattr(self, 'libre', False)
            if self.libre:
                self.piloto.poner(8)                       # escenas solas cada 8 compases, en el uno
                self._poner('t', 0)
                self.cola.pedir('T', 'T 0')                # colores que cambian solos
                self.escenas.pared_fija = None             # la pared la deciden las escenas
                self.vucambio = 0
                if getattr(self, 'oido', None):
                    self.oido.poner(True)                  # y si hay tarjeta, la música manda
                self.aviso = ('Todo al azar: las luces juegan solas', time.time())
            else:
                self.piloto.poner(0)
                self.aviso = ('Todo a mano: tú mandas', time.time())
        elif acc == 'auto' and self.piloto:
            self.piloto.alternar()
            p = self.piloto
            self.aviso = (f'Escenas solas: cada {p.compases} compases' if p.compases
                          else 'Escenas solas: no', time.time())
        elif acc.startswith('banco') and acc[5:].isdigit():
            self.escenas.poner_banco(int(acc[5:]))
            b = self.escenas.banco
            self.aviso = (f'Banco {LETRAS[b]}: {BANCOS[b]}', time.time())
        elif acc.startswith('escena') and acc[6:].isdigit():
            n = self.escenas.banco * 16 + int(acc[6:]) - 1
            if self.shift:
                try:
                    self.escenas.capturar(n)
                    self.aviso = (f'Guardado en la escena {LETRAS[n // 16]}{n % 16 + 1}', time.time())
                    if num is not None:
                        self._destello[num] = (time.time() + 0.8, 'r')
                except ValueError as ex:
                    self.aviso = (str(ex), time.time())
            elif not self.escenas.pedir(n):
                self.aviso = (f'La escena {LETRAS[n // 16]}{n % 16 + 1} está vacía: mantén LAYER y púlsala '
                              f'para guardar ahí lo que se ve',
                              time.time())
        elif acc == 'siguiente':
            self.cola.pedir(('N', time.time()), 'N')
        elif acc == 'fijo':
            if self._val('m') == 2:
                m = self.modo_previo
            else:
                self.modo_previo, m = self._val('m'), 2
            self._poner('m', m)
            self.cola.pedir('M', f'M {m}')
        elif acc == 'azar':
            self._poner('t', 0)
            self.cola.pedir('T', 'T 0')
        elif acc == 'encender':
            on = 0 if self._val('on', 1) else 1
            self._poner('on', on)
            self.cola.pedir('O', f'O {on}')
        elif acc.startswith('zonas') and acc[5:].isdigit():
            self._poner('zm', int(acc[5:]))
            self.cola.pedir('Z', f'Z {acc[5:]}')
        elif acc.startswith('pared') and acc[5:].isdigit():
            self._poner_pared(int(acc[5:]))
        elif acc == 'sentidocambiar':
            self._poner_sentido(0 if self._val('se') else 1)
        elif acc == 'tap':
            r = self.ritmo.tap()
            if r:
                self.aviso = (r, time.time())
        elif acc == 'uno':
            r = self.ritmo.uno()
            if r:
                self.aviso = (r, time.time())
        elif acc == 'parar':
            self.ritmo.parar()
        elif acc == 'velritmo':
            self._poner('vr', 0 if self._val('vr') else 1)
            self._pedir_y()
        elif acc in MULT:
            self.ritmo.poner_mult(MULT[acc])

    def _soltar(self, clave):
        acc = self._pulsados.pop(clave)
        if TIPO[acc] == 'mantener' and acc not in self._pulsados.values():
            self._mantener(acc, False)

    def _mantener(self, acc, pulsado):
        if acc.startswith('fx') and acc[2:].isdigit() and self.especiales:
            k = int(acc[2:]) - 1
            if 0 <= k < len(self.especiales.lista):
                self.especiales.pulsar(k, 'mando', pulsado)
                if pulsado:
                    fx = self.especiales.lista[k]
                    self.aviso = (f'Efecto especial: {fx["nombre"]}', time.time())
        elif acc in ('apagon', 'estrobo'):
            (self.sostenidos.add if pulsado else self.sostenidos.discard)(acc)
            f = 1 if 'apagon' in self.sostenidos else 2 if 'estrobo' in self.sostenidos else 0
            if self.estrobo:
                self.estrobo.a_mano('mando', f)
            else:
                self.cola.pedir('F', f'F {f}')
        elif acc == 'guardar':
            self.shift = pulsado

    def _recoger_fader(self, acc, v):
        clave = 'b' if acc == 'brillo' else 'jb'
        actual = self._val(clave, 120 if clave == 'b' else 255)
        datos = getattr(self, '_pickup', {})
        anterior, esperado, adquirido = datos.get(acc, (v, actual, False))
        if getattr(self, '_ultimo_fader', None) != acc:
            anterior, adquirido = v, False
        self._ultimo_fader = acc
        if esperado != actual:
            adquirido = False
        objetivo = round(actual * 127 / 255)
        adquirido = adquirido or abs(v - objetivo) <= 2 or (v - objetivo) * (anterior - objetivo) <= 0
        datos[acc] = (v, max(1 if clave == 'b' else 0, round(v * 255 / 127)) if adquirido else actual, adquirido)
        self._pickup = datos
        if not adquirido:
            tramo = 'general' if clave == 'b' else 'de pared'
            self.aviso = (f'Acerca el fader {tramo} a {round(actual * 100 / 255)} %', time.time())
        return adquirido

    def _valor_abs(self, acc, v):
        if acc in ('brillo', 'paredbrillo') and not self._recoger_fader(acc, v):
            return
        if acc in ('paredjuego', 'paredtema', 'paredbrillo'):
            clave, valor = {'paredjuego': ('jp', min(6, v * 7 // 128)),
                            'paredtema': ('jt', min(13, v * 14 // 128)),
                            'paredbrillo': ('jb', round(v * 255 / 127))}[acc]
            self._poner_independiente(clave, valor)
            return
        if acc == 'brillo':
            b = max(1, round(v * 255 / 127))
            self._poner('b', b)
            self.cola.pedir('B', f'B {b}')
        elif acc == 'velocidad':                           # el centro del fader = 100 %
            s = round(20 + v * 80 / 64) if v <= 64 else round(100 + (v - 64) * 150 / 63)   # arriba: 250 %
            if self.especiales:
                self.especiales.tomar_velocidad()
            self._poner('s', s)
            self.cola.pedir('V', f'V {s}')
        elif acc == 'pulso':
            self._poner('py', round(v * 255 / 127))
            self._pedir_y()
        elif acc == 'duracion':                            # abajo del todo = lo de cada efecto
            d = 0 if v < 3 else round(3 + (v - 3) * 57 / 124)
            self._poner('d', d)
            self.cola.pedir('D', f'D {d}')
        elif acc == 'estroboauto':                         # de abajo a arriba, cada vez más: sin estrobo .. siempre
            self._poner_estrobo(ESTROBO_FADER[min(len(ESTROBO_FADER) - 1, v * len(ESTROBO_FADER) // 128)])
        elif acc == 'autocompases':                        # izquierda: no; luego 8, 16 y 32 compases
            self._poner_piloto(PILOTO[min(len(PILOTO) - 1, v * len(PILOTO) // 128)])
        elif acc == 'atiempo':                             # izquierda: al momento; centro: golpe; derecha: uno
            self._poner_atiempo(A_TIEMPO[min(len(A_TIEMPO) - 1, v * len(A_TIEMPO) // 128)])
        elif acc == 'pared':                               # de izquierda a derecha, los modos de la pared
            self._poner_pared(min(len(PARED) - 1, v * len(PARED) // 128))
        elif acc == 'sentido':                             # izquierda: desde la pared; derecha: hacia ella
            self._poner_sentido(1 if v >= 64 else 0)
        elif acc == 'tema':                                # izquierda: al azar; luego los 13 temas
            t = min(13, v * 14 // 128)
            if t != self._val('t'):
                self._poner('t', t)
                self.cola.pedir('T', f'T {t}')
                self.aviso = ('Colores: ' + ('al azar' if not t else f'tema {t}'), time.time())
        elif acc == 'zonasmodo':
            z = min(4, v * 5 // 128)
            if z != self._val('zm'):
                self._poner('zm', z)
                self.cola.pedir('Z', f'Z {z}')
        elif acc == 'estela':                              # izquierda: la de cada efecto; derecha: muy larga
            e = 0 if v < 4 else round(v * 240 / 127)
            if e != getattr(self, '_estela', None):
                self._estela = e
                self.cola.pedir('S', f'S {e}')
        elif acc == 'oido' and getattr(self, 'oido', None):
            on = v >= 64
            if on != self.oido.activo:
                self.oido.poner(on)
                self.aviso = ('Oído ' + ('encendido: la música cambia las escenas' if on else 'apagado'), time.time())
        elif acc == 'vucambio':                            # 0 no; 16, 8 o 4 compases
            self.vucambio = (0, 16, 8, 4)[min(3, v * 4 // 128)]
            if self.vucambio and not (VU0 <= self._val('mp') < VU0 + NVU):
                self._poner_pared(VU0)                     # si la pared no estaba en un vúmetro, se pone
            self.aviso = ('Vúmetro: ' + (f'cambia de color cada {self.vucambio} compases' if self.vucambio else 'fijo'),
                          time.time())
        elif acc == 'ritmox':                              # tercios: medio, normal, doble
            self.ritmo.poner_mult((0.5, 1, 2)[min(2, v * 3 // 128)])
        elif acc == 'bancoabs':
            b = min(len(BANCOS) - 1, v * len(BANCOS) // 128)
            if b != self.escenas.banco:
                self.escenas.poner_banco(b)
                self.aviso = (f'Banco {LETRAS[b]}: {BANCOS[b]}', time.time())

    def _valor_rel(self, acc, d):
        if acc in ('paredjuego', 'paredtema', 'paredbrillo'):
            clave, tope = {'paredjuego': ('jp', 6), 'paredtema': ('jt', 13),
                           'paredbrillo': ('jb', 255)}[acc]
            self._poner_independiente(clave, limitar(self._val(clave) + d, 0, tope))
            return
        if acc == 'brillo':
            b = limitar(self._val('b', 128) + d * 4, 1, 255)
            self._poner('b', b)
            self.cola.pedir('B', f'B {b}')
        elif acc == 'velocidad':
            s = limitar(self._val('s', 100) + d * 5, 20, 200)
            if self.especiales:
                self.especiales.tomar_velocidad()
            self._poner('s', s)
            self.cola.pedir('V', f'V {s}')
        elif acc == 'pulso':
            self._poner('py', limitar(self._val('py') + d * 8, 0, 255))
            self._pedir_y()
        elif acc == 'duracion':
            dd = limitar(self._val('d') + d, 0, 120)
            self._poner('d', dd)
            self.cola.pedir('D', f'D {dd}')
        elif acc == 'estroboauto' and self.estrobo:
            p = self.estrobo.patron
            i = ESTROBO_SUBE.index(p) if p in ESTROBO_SUBE else 0
            self._poner_estrobo(ESTROBO_SUBE[limitar(i + (1 if d > 0 else -1), 0, len(ESTROBO_SUBE) - 1)])
        elif acc == 'autocompases' and self.piloto:
            i = PILOTO.index(self.piloto.compases) if self.piloto.compases in PILOTO else 0
            self._poner_piloto(PILOTO[limitar(i + (1 if d > 0 else -1), 0, len(PILOTO) - 1)])
        elif acc == 'atiempo':
            i = A_TIEMPO.index(self.escenas.atiempo)
            self._poner_atiempo(A_TIEMPO[limitar(i + (1 if d > 0 else -1), 0, len(A_TIEMPO) - 1)])
        elif acc == 'pared':
            self._poner_pared(limitar(self._val('mp') + (1 if d > 0 else -1), 0, len(PARED) - 1))
        elif acc == 'sentido':
            self._poner_sentido(1 if d > 0 else 0)

    # pared y techo (programa 4 del Arduino): W tramo-de-pared modo sentido
    def _pared_lista(self):
        if (self.ard.estado or {}).get('v', 0) >= 4:
            return True
        self.aviso = ('Para la pared hace falta el programa nuevo en el Arduino: '
                      '«Subir programa al Arduino»', time.time())
        return False

    def _pedir_w(self):
        self.cola.pedir('W', lambda: f"W {self._val('pa')} {self._val('mp')} {self._val('se')}")

    def _bucle_vu(self):
        """Vúmetro que cambia de color: pasa al siguiente cada vucambio compases."""
        t0 = time.monotonic()
        while True:
            time.sleep(0.25)
            mp = self._val('mp')
            if self._val('jp') or not self.vucambio or not (VU0 <= mp < VU0 + NVU):
                t0 = time.monotonic()
                continue
            try:
                bpm = float(self.ritmo.resumen().get('bpm') or 120)
            except Exception:
                bpm = 120.0
            if time.monotonic() - t0 >= self.vucambio * 4 * 60 / bpm:
                t0 = time.monotonic()
                try:
                    self._poner_pared(VU0 + (mp - VU0 + 1) % NVU)
                except Exception:
                    pass

    def _poner_independiente(self, clave, valor):
        if self._val('v') < 5 or not self._val('pa'):
            self.aviso = ('Configura los LED de pared con firmware v5 en Tiras', time.time())
            return
        self._poner(clave, valor)
        self.cola.pedir('J', lambda: f"J {self._val('jp')} {self._val('jt')} {self._val('jb', 255)}")
        self.aviso = ('Controlando la escena de paredes', time.time())

    def _poner_pared(self, m):
        if (m == self._val('mp') and not self._val('jp')) or not self._pared_lista():
            return
        self._poner('mp', m)
        if self._val('jp'):
            self._poner('jp', 0)
            self.cola.pedir('J', lambda: f"J 0 {self._val('jt')} {self._val('jb', 255)}")
        self._pedir_w()
        self.escenas.pared_fija = m or None          # elegida a mano: se queda; «con el techo»: mandan las escenas
        falta = ' (antes, en la web, en Tiras, di cuántos LED van en la pared)' if m and not self._val('pa') else ''
        self.aviso = (f'Pared: {PARED[m].lower()}{falta}', time.time())

    def _poner_sentido(self, se):
        if se == self._val('se') or not self._pared_lista():
            return
        self._poner('se', se)
        self._pedir_w()
        if self._val('pa'):
            txt = 'hacia la pared' if se else 'desde la pared'
        else:
            txt = 'desde el final de las tiras' if se else 'desde el inicio de las tiras'
        self.aviso = (f'Efectos: {txt}', time.time())

    def _poner_piloto(self, n):
        if self.piloto and n != self.piloto.compases:
            self.piloto.poner(n)
            self.aviso = (f'Escenas solas: cada {n} compases' if n else 'Escenas solas: no', time.time())

    def _poner_atiempo(self, v):
        if v != self.escenas.atiempo:
            self.escenas.poner_atiempo(v)
            self.aviso = (f'Escenas a mano: {A_TIEMPO_TXT[v]}', time.time())

    def _poner_estrobo(self, p):
        if self.estrobo and p != self.estrobo.patron:
            self.estrobo.poner(p)
            self.aviso = (f'Estrobo: {ESTROBOS[p][0].lower()}', time.time())

    def _giro(self, acc, d):
        if acc == 'efecto':
            efs = [e for e in (self.ard.efectos or []) if e]
            activos = [e['n'] for e in efs if e.get('act')] or [e['n'] for e in efs]
            if not activos:
                return
            actual = self._val('e')
            i = activos.index(actual) + d if actual in activos else (0 if d > 0 else -1)
            n = activos[i % len(activos)]
            self._poner('e', n)
            self.cola.pedir('E', f'E {n}')
        elif acc == 'colores':
            t = self._val('t')
            t = ((t - 1 + d) % 13) + 1 if 1 <= t <= 13 else (1 if d > 0 else 13)
            self._poner('t', t)
            self.cola.pedir('T', f'T {t}')
        elif acc == 'zonas':
            z = (self._val('zm') + d) % 5
            self._poner('zm', z)
            self.cola.pedir('Z', f'Z {z}')
        elif acc == 'bpm':
            r = self.ritmo.mover_bpm(d * 0.5)
            if r:
                self.aviso = (r, time.time())
        elif acc == 'ajuste':
            self.ritmo.mover_ajuste(d * 5)
        elif acc == 'frase':
            f = self._val('fr')
            i = FRASES.index(f) if f in FRASES else 0
            self._poner('fr', FRASES[limitar(i + (1 if d > 0 else -1), 0, 5)])
            self._pedir_y()
        elif acc == 'escena':
            self.escenas.paso(1 if d > 0 else -1)
        elif acc == 'banco':
            self.escenas.mover_banco(1 if d > 0 else -1)
            b = self.escenas.banco
            self.aviso = (f'Banco {LETRAS[b]}: {BANCOS[b]}', time.time())

    # ---------------- aprender ----------------
    def aprender(self, acc):
        if acc not in TIPO:
            raise ValueError('Esa acción no existe')
        with self.lock:
            self.aprende = {'acc': acc, 'hasta': time.time() + 20, 'cc': None}

    def cancelar(self):
        with self.lock:
            self.aprende = None

    def _aprender(self, origen, can, ev):
        a = self.aprende
        if time.time() > a['hasta']:
            self.aprende = None
            return False
        c, num, pulsado, v = ev
        tipo = TIPO[a['acc']]
        if c == 'n':
            if pulsado and a['cc'] is None:
                if tipo == 'valor':
                    self.aviso = ('Para esto mueve un fader o un potenciómetro', time.time())
                else:
                    self._asignar({'c': 'n', 'num': num, 'can': can, 'origen': origen}, a['acc'])
            return True
        if a['cc'] is None:                          # primer movimiento: se mira medio segundo cómo manda
            a['cc'], a['vals'], a['origen'] = (can, num), [v], origen
            threading.Timer(0.5, self._acabar_cc, args=(a,)).start()
        elif a['cc'] == (can, num) and a['origen'] == origen:
            a['vals'].append(v)
        return True

    def _acabar_cc(self, a):
        with self.lock:
            if self.aprende is not a:
                return
            can, num = a['cc']
            vals = a['vals']
            if XONE.search(a['origen'] or ''):
                rel = num in (0, 1, 2, 3, 20, 21)
            else:                                    # encoders: siempre 1-7 o 121-127, y se repiten
                cerca = all(x <= 7 or x >= 121 for x in vals) and 0 not in vals and 127 not in vals[:1]
                rel = cerca and (len(vals) > len(set(vals)) or TIPO[a['acc']] == 'giro')
            e = {'c': 'c', 'num': num, 'can': can, 'origen': a['origen']}
            if rel:
                e['rel'] = True
            self._asignar(e, a['acc'])

    def _asignar(self, e, acc):
        anterior = self._buscar(e['c'], e['can'], e['num'], e['origen'])
        e['acc'] = acc
        self.mapa = [x for x in self.mapa if x['acc'] != acc and not (
            x.get('origen') == e['origen'] and self._coincide(x, e['c'], e['can'], e['num']))]
        self.mapa.append(e)
        self.aprende = None
        reemplazo = f' · sustituye {NOMBRE[anterior["acc"]]} en {e["origen"]}' if anterior and anterior['acc'] != acc else ''
        self.aviso = (f'«{NOMBRE[acc]}» → {nombre_control(e["c"], e["num"])}{reemplazo}', time.time())
        self._guardar()

    def poner(self, acc, clave):
        """Desde el dibujo de la K1 en la app: clave = 'c16' (CC 16) o 'n36' (nota 36)."""
        m = re.fullmatch(r'([nc])(\d{1,3})', str(clave))
        if not m or int(m.group(2)) > 127:
            raise ValueError('Control no válido')
        c, num = m.group(1), int(m.group(2))
        if acc and acc not in TIPO:
            raise ValueError('Esa acción no existe')
        with self.lock:
            self.mapa = [x for x in self.mapa if not self._coincide(x, c, None, num)]
            if acc:
                e = {'c': c, 'num': num, 'acc': acc}
                if c == 'c' and num in (0, 1, 2, 3, 20, 21):
                    e['rel'] = True
                if c == 'n' and 24 <= num <= 39:
                    e['capas'] = True
                self.mapa = [x for x in self.mapa if x['acc'] != acc]
                self.mapa.append(e)
            self._guardar()

    def quitar(self, acc):
        with self.lock:
            self.mapa = [x for x in self.mapa if x['acc'] != acc]
            self._guardar()

    def fabrica(self):
        with self.lock:
            self.mapa = mapa_k1()
            self.aprende = None
            self._guardar()

    # ---------------- luces de los botones de la K1 ----------------
    def _luces_deseadas(self, destino, canal):
        q, fxr = {}, None
        pos = self.ritmo.posicion()
        golpe = pos is not None and pos[1] < 0.18
        uno = golpe and pos[0] % 4 == 0
        s = self.ard.estado or {}
        ahora = time.time()
        for e in self.mapa:
            nota = e['num']
            if e['c'] != 'n' or not (nota in (12, 15) or 24 <= nota <= 55):
                continue
            if self._buscar('n', canal, nota, destino) is not e:
                continue
            acc, col = self._accion_pad(e['acc']), None
            if acc.startswith('fx') and acc[2:].isdigit():
                k = int(acc[2:]) - 1
                if fxr is None and self.especiales:
                    fxr = self.especiales.resumen()
                if fxr and 0 <= k < len(self.especiales.lista):
                    if k in fxr['activos']:
                        col = 'g'
                    elif k in fxr['armados']:
                        col = 'g' if golpe else None       # pedido: parpadea hasta que empieza
                    else:
                        col = 'r' if self.especiales.lista[k]['tipo'] == 'mantener' else 'a'
            elif acc.startswith('escena') and acc[6:].isdigit():
                n = self.escenas.banco * 16 + int(acc[6:]) - 1
                hay = self.escenas.lista[n] is not None
                p = self.piloto
                pend = self.escenas.pendiente
                if self.shift:
                    col = 'r' if hay else 'a'
                elif pend and pend[0] == n:
                    col = 'g' if golpe else 'a'     # elegida a mano: parpadea hasta que entra
                elif self.escenas.activa == n:
                    col = 'g'
                elif p and p.compases and p.siguiente == n and p.falta is not None and p.falta <= 4:
                    col = 'g' if golpe else 'a'     # la que viene parpadea en el último compás
                elif hay:
                    col = 'a'
            elif acc == 'blackout' or (acc == 'apagon' and self.estrobo and self.estrobo.blackout):
                col = 'r' if self.estrobo and self.estrobo.blackout else None
            elif acc == 'paginafx':
                col = 'a' if self.pagina_fx else None
            elif acc in ('apagon', 'estrobo'):
                col = 'r' if acc in self.sostenidos else None
            elif acc.startswith('banco') and acc[5:].isdigit():
                col = 'g' if self.escenas.banco == int(acc[5:]) else None
            elif acc == 'auto':
                col = 'g' if self.piloto and self.piloto.compases else None
            elif acc == 'encender':
                col = 'g' if s.get('on') else 'r'
            elif acc == 'fijo':
                col = 'g' if s.get('m') == 2 else None
            elif acc == 'velritmo':
                col = 'g' if s.get('vr') else None
            elif acc.startswith('zonas') and acc[5:].isdigit():
                col = 'g' if s.get('zm') == int(acc[5:]) else None
            elif acc.startswith('pared') and acc[5:].isdigit():
                col = 'g' if s.get('mp', 0) == int(acc[5:]) else None
            elif acc == 'sentidocambiar':
                col = 'g' if s.get('se') else None
            elif acc in MULT:
                col = 'g' if self.ritmo.mult == MULT[acc] else None
            elif acc == 'tap':
                col = ('r' if uno else 'g') if golpe else None
            elif acc == 'uno':
                col = 'r' if uno else None
            elif acc == 'guardar':
                col = 'r' if self.shift else None
            d = self._destello.get(nota)
            if d and d[0] > ahora:
                col = d[1]
            q[nota] = col
        return q

    @staticmethod
    def _mensajes_luz(nota, col, canal):
        # SHIFT/EXIT tienen retornos C0/E0/G#0 y D#0/G0/B0 (manual K1, pág. 14).
        paso = 4 if nota in (12, 15) else 36
        notas = {'r': nota, 'a': nota + paso, 'g': nota + 2 * paso}
        msgs = [(0x80 | canal, n, 0) for c, n in notas.items() if c != col]
        if col:
            msgs.append((0x90 | canal, notas[col], 127))
        return msgs

    def _actualizar_luces(self):
        aparatos = self.salida.resumen()
        destinos = {n for n in aparatos if XONE.search(n)}
        with self.lock:
            for clave in list(self._pulsados):
                if clave[0] not in aparatos:
                    self._soltar(clave)
        for destino in self._luz.keys() - destinos:
            del self._luz[destino]
        ok = True
        for destino in destinos:
            canal = self._canales.get(destino, 14)
            antes_canal, antes = self._luz.get(destino, (canal, {}))
            with self.lock:
                quiero = self._luces_deseadas(destino, canal)
            msgs = []
            if antes_canal != canal:
                for nota in antes:
                    msgs.extend(self._mensajes_luz(nota, None, antes_canal))
                antes = {}
            for nota in antes.keys() - quiero.keys():
                msgs.extend(self._mensajes_luz(nota, None, canal))
            for nota, col in quiero.items():
                if nota not in antes or col != antes[nota]:
                    msgs.extend(self._mensajes_luz(nota, col, canal))
            if msgs:
                if self.salida.enviar(destino, msgs):
                    self._luz[destino] = (canal, quiero)
                else:
                    ok = False
        self.feedback = ('Enviado' if ok else 'Reintentando') if destinos else 'Sin Xone'

    def _bucle_luces(self):
        while True:
            time.sleep(0.25 if self.feedback == 'Reintentando' else 0.03)
            try:
                if self.salida is not None:
                    self._actualizar_luces()
            except Exception as e:
                if self.feedback != 'Reintentando':
                    print(f'[{hora()}] Luces del mando: {e}', flush=True)
                self.feedback = 'Reintentando'

    # ---------------- para la app ----------------
    def resumen(self):
        a = self.aprende
        if a and time.time() > a['hasta']:
            self.aprende = a = None
        toque = self.toque if self.toque and time.time() - self.toque['t'] < 1.5 else None
        aviso = self.aviso[0] if self.aviso and time.time() - self.aviso[1] < 4 else None
        return {'aprende': a['acc'] if a else None, 'toque': toque and toque['clave'], 'aviso': aviso,
                'shift': self.shift, 'paginaFx': self.pagina_fx, 'estela': getattr(self, '_estela', 0),
                'vucambio': self.vucambio, 'feedback': self.feedback, 'canal': self.canal + 1,
                'origen': toque and toque['origen'], 'canalToque': toque and toque['can'] + 1}

    def detalle(self):
        with self.lock:
            mapa = [dict(e, clave=f"{e['c']}{e['num']}", control=nombre_control(e['c'], e['num']),
                         nombre=NOMBRE[e['acc']]) for e in self.mapa]
        controles = {f'c{n}': nombre_control('c', n) for n in range(22)}
        controles.update({f'n{n}': nombre_control('n', n) for n in (12, 13, 14, 15, *range(24, 56))})
        return {'acciones': [{'id': a, 'nombre': n, 'tipo': t, 'grupo': g} for a, n, t, g in ACCIONES],
                'mapa': mapa, 'controles': controles}


# =====================================================================
#   Todo junto
# =====================================================================
class Directo:
    def __init__(self, ard, error_cls, nombres, simulador=False):
        self.g = Guardado()
        self.cola = Cola(ard, error_cls)
        self.ritmo = Ritmo(ard, error_cls, self.g)
        self.escenas = Escenas(ard, self.cola, self.g, nombres)
        self.mando = Mando(ard, self.cola, self.ritmo, self.escenas, self.g)
        self.midi = mandos_midi.SinMidi() if simulador else mandos_midi.abrir(self._recibir, 'Tiras LED')
        self.ritmo.reloj = self.midi.reloj
        self.link = None if simulador else link_ableton.Link(self.midi.reloj, self.ritmo._avisar)   # con el mismo reloj
        self.ritmo.link = self.link
        self.mando.salida = self.midi
        self.estrobo = Estrobo(ard, error_cls, self.ritmo)     # con el reloj del MIDI ya puesto
        import oido                                 # el oído: la música por la tarjeta de sonido
        self.escenas.estrobo = self.mando.estrobo = self.estrobo
        self.estrobo.escenas = self.escenas
        self.cola.estrobo = self.ritmo.estrobo = self.estrobo
        self.especiales = Especiales(ESPECIALES)
        self.especiales.rejilla = self.estrobo.rejilla
        self.especiales.reloj = lambda: self.ritmo.reloj()
        self.especiales.estrobo = self.estrobo
        self.estrobo.especiales = self.mando.especiales = self.escenas.especiales = self.especiales
        self.especiales.arrancar(ard, self.cola)
        self.escenas.reloj = lambda: self.ritmo.reloj()
        self.escenas.ritmo = self.ritmo
        self.piloto = Piloto(self.escenas, self.ritmo, self.g)
        self.mando.piloto = self.piloto
        self.automatico = Automatico(self.piloto, self.escenas, self.ritmo, ard, self.g)
        self.automatico.avisar = self._aviso_auto
        self.mando.al_tocar = self.automatico.tocar
        self.oido = oido.Oido(self, simulador=simulador)
        self.mando.oido = self.oido
        if simulador:
            self.midi.error = None
            return
        if self.midi.error:
            print(f'[{hora()}] MIDI: {self.midi.error}', flush=True)
        else:
            aparatos = ', '.join(self.midi.resumen()) or 'ninguno todavía'
            print(f'[{hora()}] MIDI listo (entrada virtual «Tiras LED»). Aparatos: {aparatos}', flush=True)
        if self.link.error:
            print(f'[{hora()}] {self.link.error}', flush=True)
        else:
            print(f'[{hora()}] Link: escuchando la red (los Traktor con LINK encendido)', flush=True)

    def _recibir(self, origen, t, msg):
        if not self.ritmo.recibir_midi(origen, t, msg):
            self.mando.recibir_midi(origen, t, msg)

    def _aviso_auto(self, texto):
        """El aviso del automático, en la app. Si el control que se acaba de tocar ha dicho algo, van juntos."""
        a = self.mando.aviso
        if a and time.time() - a[1] < 0.3 and texto not in a[0]:
            texto = f'{a[0]} · {texto}'
        self.mando.aviso = (texto, time.time())

    def resumen(self):
        p = self.escenas.pendiente
        return {'oido': self.oido.resumen(), 'ritmo': self.ritmo.resumen(), 'escena': self.escenas.activa, 'verEscenas': self.escenas.ver,
                'pendiente': p[0] if p else None, 'atiempo': self.escenas.atiempo,
                'banco': self.escenas.banco, 'estrobo': self.estrobo.resumen(), 'piloto': self.piloto.resumen(),
                'automatico': self.automatico.resumen(),
                'especiales': dict(self.especiales.resumen(), pagina=self.mando.pagina_fx),
                'mando': dict(self.mando.resumen(), aparatos=self.midi.resumen(), error=self.midi.error)}
