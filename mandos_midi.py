#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mandos MIDI (Xone:K1, Traktor...) sin instalar nada
===================================================
En el Mac usa CoreMIDI (viene con macOS) a través de ctypes:
  - escucha todos los aparatos MIDI conectados (la Xone:K1, la «Traktor Virtual
    Output»...), también los que se enchufen después;
  - crea una entrada MIDI virtual llamada «Tiras LED» a la que Traktor puede mandar
    su reloj MIDI;
  - puede mandar notas a un aparato (para encender los botones de la K1).
En Linux (Raspberry Pi) lee los aparatos USB de /dev/snd/midiC*D* (sin probar).

Para ver qué llega:  python3 mandos_midi.py      (Ctrl+C para salir)
"""
import ctypes
import errno
import glob
import os
import re
import platform
import sys
import threading
import time


class LectorMidi:
    """Convierte bytes MIDI en mensajes completos (también con «running status»)."""

    LARGO = {0x80: 2, 0x90: 2, 0xA0: 2, 0xB0: 2, 0xC0: 1, 0xD0: 1, 0xE0: 2}
    LARGO_SIS = {0xF1: 1, 0xF2: 2, 0xF3: 1, 0xF6: 0}

    def __init__(self):
        self.estado = None
        self.datos = []
        self.sysex = False

    def leer(self, datos):
        for b in datos:
            if b >= 0xF8:                      # tiempo real (reloj...): va suelto, en cualquier sitio
                yield (b,)
                continue
            if b == 0xF0:
                self.estado = None
                self.datos = []
                self.sysex = True
                continue
            if b == 0xF7:
                self.sysex = False
                continue
            if b >= 0x80:
                self.sysex = False
                self.estado = b
                self.datos = []
                if b in self.LARGO_SIS and self.LARGO_SIS[b] == 0:
                    yield (b,)
                    self.estado = None
                continue
            if self.sysex or self.estado is None:
                continue
            self.datos.append(b)
            largo = self.LARGO.get(self.estado & 0xF0) if self.estado < 0xF0 else self.LARGO_SIS.get(self.estado)
            if largo is None:
                self.estado = None
                continue
            if len(self.datos) == largo:
                yield (self.estado, *self.datos)
                self.datos = []
                if self.estado >= 0xF0:        # los mensajes de sistema no repiten el estado
                    self.estado = None


# =====================================================================
#   Mac: CoreMIDI
# =====================================================================
class MidiMac:
    """al_recibir(origen, t, mensaje): origen = nombre del aparato, t = segundos (reloj()),
    mensaje = tupla de bytes, p. ej. (0x9E, 36, 127)."""

    UTF8 = 0x08000100

    def __init__(self, al_recibir, nombre_virtual='Tiras LED'):
        self.al_recibir = al_recibir
        self.nombre_virtual = nombre_virtual
        self.error = None
        self.aparatos = {}          # endpoint -> nombre (entradas conectadas)
        self._nombres = {}          # id de conexión -> nombre
        self._ids = 0
        self._lectores = {}         # id -> LectorMidi
        self._listo = threading.Event()
        self._cargar()
        threading.Thread(target=self._hilo, daemon=True, name='midi').start()
        self._listo.wait(5)

    # ---------------- librerías ----------------
    def _cargar(self):
        self.cm = cm = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI')
        self.cf = cf = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        libc = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
        u32, vp = ctypes.c_uint32, ctypes.c_void_p
        self.LECTURA = ctypes.CFUNCTYPE(None, vp, vp, vp)
        self.AVISO = ctypes.CFUNCTYPE(None, vp, vp)
        cm.MIDIClientCreate.argtypes = [vp, self.AVISO, vp, ctypes.POINTER(u32)]
        cm.MIDIInputPortCreate.argtypes = [u32, vp, self.LECTURA, vp, ctypes.POINTER(u32)]
        cm.MIDIOutputPortCreate.argtypes = [u32, vp, ctypes.POINTER(u32)]
        cm.MIDIDestinationCreate.argtypes = [u32, vp, self.LECTURA, vp, ctypes.POINTER(u32)]
        cm.MIDIGetNumberOfSources.restype = ctypes.c_ulong
        cm.MIDIGetSource.argtypes = [ctypes.c_ulong]
        cm.MIDIGetSource.restype = u32
        cm.MIDIGetNumberOfDestinations.restype = ctypes.c_ulong
        cm.MIDIGetDestination.argtypes = [ctypes.c_ulong]
        cm.MIDIGetDestination.restype = u32
        cm.MIDIPortConnectSource.argtypes = [u32, u32, vp]
        cm.MIDIObjectGetStringProperty.argtypes = [u32, vp, ctypes.POINTER(vp)]
        cm.MIDIPacketListInit.argtypes = [vp]
        cm.MIDIPacketListInit.restype = vp
        cm.MIDIPacketListAdd.argtypes = [vp, ctypes.c_size_t, vp, ctypes.c_uint64, ctypes.c_size_t, ctypes.c_char_p]
        cm.MIDIPacketListAdd.restype = vp
        cm.MIDISend.argtypes = [u32, u32, vp]
        cf.CFStringCreateWithCString.argtypes = [vp, ctypes.c_char_p, u32]
        cf.CFStringCreateWithCString.restype = vp
        cf.CFStringGetCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_long, u32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFRelease.argtypes = [vp]
        cf.CFRunLoopRunInMode.argtypes = [vp, ctypes.c_double, ctypes.c_bool]
        cf.CFRunLoopRunInMode.restype = ctypes.c_int32
        self.kNombre = vp.in_dll(cm, 'kMIDIPropertyDisplayName')
        self.kModo = vp.in_dll(cf, 'kCFRunLoopDefaultMode')
        # reloj de alta precisión, el mismo que llevan los mensajes MIDI
        libc.mach_absolute_time.restype = ctypes.c_uint64

        class Base(ctypes.Structure):
            _fields_ = [('numer', ctypes.c_uint32), ('denom', ctypes.c_uint32)]
        b = Base()
        libc.mach_timebase_info(ctypes.byref(b))
        self._mat = libc.mach_absolute_time
        self._escala = b.numer / b.denom / 1e9
        self.arm = platform.machine() == 'arm64'

    def reloj(self):
        return self._mat() * self._escala

    def _texto(self, s):
        return self.cf.CFStringCreateWithCString(None, s.encode('utf-8'), self.UTF8)

    def _nombre(self, obj):
        p = ctypes.c_void_p()
        if self.cm.MIDIObjectGetStringProperty(obj, self.kNombre, ctypes.byref(p)) or not p.value:
            return '¿?'
        buf = ctypes.create_string_buffer(256)
        ok = self.cf.CFStringGetCString(p, buf, 256, self.UTF8)
        self.cf.CFRelease(p)
        return buf.value.decode('utf-8', 'replace') if ok else '¿?'

    # ---------------- hilo de CoreMIDI ----------------
    def _hilo(self):
        try:
            u32 = ctypes.c_uint32
            self._cb_aviso = self.AVISO(lambda m, r: None)
            self._cb_leer = self.LECTURA(self._leido)
            self.cliente, self.entrada, self.salida, self.virtual = u32(), u32(), u32(), u32()
            for err, que in (
                    (self.cm.MIDIClientCreate(self._texto('Tiras LED'), self._cb_aviso, None, ctypes.byref(self.cliente)), 'cliente'),
                    (self.cm.MIDIInputPortCreate(self.cliente, self._texto('entrada'), self._cb_leer, None, ctypes.byref(self.entrada)), 'entrada'),
                    (self.cm.MIDIOutputPortCreate(self.cliente, self._texto('salida'), ctypes.byref(self.salida)), 'salida')):
                if err:
                    raise OSError(f'CoreMIDI no deja crear la {que} (error {err})')
            # entrada virtual «Tiras LED»: Traktor la ve como un aparato al que mandar el reloj
            self._id_virtual = self._nuevo_id(self.nombre_virtual)
            err = self.cm.MIDIDestinationCreate(self.cliente, self._texto(self.nombre_virtual), self._cb_leer,
                                                ctypes.c_void_p(self._id_virtual), ctypes.byref(self.virtual))
            if err:
                self.error = f'No se pudo crear la entrada virtual (error {err})'
        except Exception as e:                       # sin CoreMIDI: el resto sigue funcionando
            self.error = str(e)
            self._listo.set()
            return
        self._conectar()
        self._listo.set()
        while True:
            r = self.cf.CFRunLoopRunInMode(self.kModo, 1.0, False)
            if r == 1:                               # el bucle no tiene nada que atender
                time.sleep(1.0)
            try:
                self._conectar()                     # aparatos enchufados después
            except Exception:
                pass

    def _nuevo_id(self, nombre):
        self._ids += 1
        self._nombres[self._ids] = nombre
        self._lectores[self._ids] = LectorMidi()
        return self._ids

    def _conectar(self):
        vistos = {}
        for k in range(self.cm.MIDIGetNumberOfSources()):
            e = self.cm.MIDIGetSource(k)
            if e:
                vistos[e] = self._nombre(e)
        for e, nombre in vistos.items():
            if e not in self.aparatos:
                ident = self._nuevo_id(nombre)
                if not self.cm.MIDIPortConnectSource(self.entrada, e, ctypes.c_void_p(ident)):
                    self.aparatos[e] = nombre
        for e in list(self.aparatos):
            if e not in vistos:
                del self.aparatos[e]

    def _leido(self, lista, ref_puerto, ref_origen):
        """Lo llama CoreMIDI (en su hilo) con un MIDIPacketList."""
        try:
            ident = ref_origen or ref_puerto or 0
            nombre = self._nombres.get(ident, '¿?')
            lector = self._lectores.get(ident)
            if lector is None or not lista:
                return
            ahora = self.reloj()
            n = ctypes.c_uint32.from_address(lista).value
            p = lista + 4
            for _ in range(min(n, 1000)):
                ts = ctypes.c_uint64.from_address(p).value
                largo = ctypes.c_uint16.from_address(p + 8).value
                datos = ctypes.string_at(p + 10, largo)
                t = ts * self._escala if ts else ahora
                if abs(t - ahora) > 1.0:             # marca de tiempo rara: la hora de llegada
                    t = ahora
                for msg in lector.leer(datos):
                    self.al_recibir(nombre, t, msg)
                p += 10 + largo
                if self.arm:
                    p = (p + 3) & ~3
        except Exception as e:                       # nunca dejar que un fallo llegue a CoreMIDI
            print(f'[midi] {e.__class__.__name__}: {e}', file=sys.stderr, flush=True)

    # ---------------- envío ----------------
    def destinos(self):
        return {self.cm.MIDIGetDestination(k): self._nombre(self.cm.MIDIGetDestination(k))
                for k in range(self.cm.MIDIGetNumberOfDestinations())}

    def enviar(self, nombre, mensajes):
        """Manda mensajes (tuplas de bytes) al aparato que se llama así. Devuelve si lo encontró."""
        if self.error and not hasattr(self, 'salida'):
            return False
        destinos = [d for d, n in self.destinos().items() if n == nombre and d != self.virtual.value]
        if not destinos or not mensajes:
            return False
        datos = b''.join(bytes(m) for m in mensajes)
        buf = ctypes.create_string_buffer(max(64, len(datos) + 64))
        pkt = self.cm.MIDIPacketListInit(buf)
        pkt = self.cm.MIDIPacketListAdd(buf, len(buf), pkt, 0, len(datos), datos)
        if not pkt:
            return False
        resultados = [self.cm.MIDISend(self.salida, d, buf) for d in destinos]
        return all(r == 0 for r in resultados)

    def resumen(self):
        return sorted(set(self.aparatos.values()))


# =====================================================================
#   Linux (Raspberry Pi): /dev/snd/midiC*D*
# =====================================================================
class MidiLinux:
    def __init__(self, al_recibir, nombre_virtual=None):
        self.al_recibir = al_recibir
        self.error = None
        self.aparatos = {}          # ruta -> nombre
        self._archivos = {}
        self._fallos = {}           # ruta -> motivo ya avisado
        threading.Thread(target=self._buscar, daemon=True, name='midi').start()

    def reloj(self):
        return time.monotonic()

    def _nombre(self, ruta):
        """Nombre del aparato como en el Mac («XONE:K1»), sacado de /proc/asound/cards."""
        tarjeta = os.path.basename(ruta)[5:].split('D')[0]
        try:
            with open('/proc/asound/cards') as f:
                for linea in f:
                    m = re.match(r'\s*(\d+)\s+\[[^\]]*\]:.*? - (.+)$', linea)
                    if m and m.group(1) == tarjeta:
                        return m.group(2).strip()
        except OSError:
            pass
        try:
            with open(f'/proc/asound/card{tarjeta}/id') as f:
                return f.read().strip()
        except OSError:
            return os.path.basename(ruta)

    def _buscar(self):
        while True:
            rutas = glob.glob('/dev/snd/midiC*D*')
            for ruta in list(self._fallos):          # si se desenchufa, deja de ser un error
                if ruta not in rutas:
                    del self._fallos[ruta]
            for ruta in rutas:
                if ruta not in self.aparatos:
                    try:
                        f = open(ruta, 'r+b', buffering=0)
                    except OSError as e:
                        self._avisar_fallo(ruta, e)
                        continue
                    self._fallos.pop(ruta, None)
                    self.aparatos[ruta] = self._nombre(ruta)
                    self._archivos[ruta] = f
                    threading.Thread(target=self._leer, args=(ruta, f), daemon=True).start()
            self.error = self._texto_fallo()
            time.sleep(2)

    def _texto_fallo(self):
        for ruta, motivo in list(self._fallos.items()):
            return f'No puedo abrir {self._nombre(ruta)} ({motivo})'
        return None

    def _avisar_fallo(self, ruta, e):
        if e.errno in (errno.EACCES, errno.EPERM):
            motivo = 'sin permiso: el usuario tiene que estar en el grupo «audio»'
        elif e.errno == errno.EBUSY:
            motivo = 'lo está usando otro programa'
        else:
            motivo = e.strerror or str(e)
        if self._fallos.get(ruta) != motivo:
            self._fallos[ruta] = motivo
            print(f'[{time.strftime("%H:%M:%S")}] MIDI: No puedo abrir {self._nombre(ruta)} ({motivo})', flush=True)

    def _leer(self, ruta, f):
        lector, nombre = LectorMidi(), self.aparatos[ruta]
        try:
            while True:
                datos = f.read(64)
                if not datos:
                    break
                t = self.reloj()
                for msg in lector.leer(datos):
                    self.al_recibir(nombre, t, msg)
        except OSError:
            pass
        self._archivos.pop(ruta, None)
        self.aparatos.pop(ruta, None)
        try:
            f.close()
        except OSError:
            pass

    def enviar(self, nombre, mensajes):
        ok = False
        for ruta, n in list(self.aparatos.items()):
            archivo = self._archivos.get(ruta)
            if n == nombre and archivo is not None:
                datos = b''.join(bytes(m) for m in mensajes)
                try:
                    ok = archivo.write(datos) == len(datos)
                except (ValueError, OSError):
                    continue
        return ok

    def resumen(self):
        return sorted(set(self.aparatos.values()))


class SinMidi:
    error = 'Este ordenador no tiene MIDI que se pueda usar'
    aparatos = {}

    def __init__(self, *a, **k):
        pass

    def reloj(self):
        return time.monotonic()

    def enviar(self, nombre, mensajes):
        return False

    def resumen(self):
        return []


def abrir(al_recibir, nombre_virtual='Tiras LED'):
    """El MIDI de este ordenador (o uno que no hace nada si no hay)."""
    try:
        if sys.platform == 'darwin':
            return MidiMac(al_recibir, nombre_virtual)
        if sys.platform.startswith('linux'):
            return MidiLinux(al_recibir, nombre_virtual)
    except Exception as e:
        s = SinMidi()
        s.error = f'No se pudo abrir el MIDI: {e}'
        return s
    return SinMidi()


if __name__ == '__main__':
    def ver(origen, t, msg):
        if msg[0] != 0xF8:
            print(f'{t:12.3f}  {origen:24s}  ' + ' '.join(f'{b:02X}' for b in msg), flush=True)
    m = abrir(ver)
    print('Error:', m.error) if m.error else None
    print('Aparatos:', ', '.join(m.resumen()) or 'ninguno')
    print('Escuchando (Ctrl+C para salir)…')
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
