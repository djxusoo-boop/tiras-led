#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Puente Traktor -> Raspberry: lee el Link de Traktor en este Mac y manda a la Raspberry
el tempo (golpes por minuto) y el uno de cada compás.

Hace falta cuando macOS no deja a Traktor hablar con la red local (permiso «Red local"):
entonces su Link solo se oye dentro del Mac. Uso:  python3 puente_traktor.py [nombre o IP de la Raspberry; por defecto kali-raspberrypi.local]
"""
import json, os, socket, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import link_ableton

NOMBRE = sys.argv[1] if len(sys.argv) > 1 else 'kali-raspberrypi.local'
PI = None
LAT = 0.015            # lo que tarda en llegar la orden por la wifi (se mide al empezar)


def buscar():
    """El nombre (.local) tarda ~1 s en cada consulta: se busca la IP una vez y se mide la wifi."""
    global PI, LAT
    try:
        ip = socket.gethostbyname(NOMBRE)
    except OSError as e:
        print(time.strftime('%H:%M:%S'), 'No encuentro la Raspberry:', e, flush=True)
        return False
    PI = f'http://{ip}:8080/api/ritmo'
    ts = []
    for _ in range(8):
        t = time.monotonic()
        try:
            urllib.request.urlopen(f'http://{ip}:8080/api/estado', timeout=2).read()
        except OSError:
            return False
        ts.append(time.monotonic() - t)
    LAT = sorted(ts)[len(ts) // 2] / 2         # la mitad de la ida y vuelta
    print(time.strftime('%H:%M:%S'), f'Raspberry en {ip} (la wifi tarda {LAT * 1000:.0f} ms)', flush=True)
    return True

def mandar(accion, valor=None):
    if PI is None and not buscar():
        return False
    d = {'accion': accion}
    if valor is not None:
        d['valor'] = valor
    try:
        r = urllib.request.Request(PI, json.dumps(d).encode(), {'Content-Type': 'application/json'})
        urllib.request.urlopen(r, timeout=2).read()
        return True
    except OSError as e:
        print(time.strftime('%H:%M:%S'), 'No llego a la Raspberry:', e, flush=True)
        buscar()                         # quiza cambio de IP (otro router): se vuelve a buscar
        return False

link = link_ableton.Link()
print('Puente en marcha. Esperando a Traktor (con LINK encendido)...', flush=True)
bpm_ant, compas = None, 0
while True:
    g = link.golpe(time.monotonic())
    if g is None:
        if bpm_ant is not None:
            print(time.strftime('%H:%M:%S'), 'Traktor ya no se oye', flush=True)
            mandar('parar'); bpm_ant = None
        time.sleep(0.5); continue
    x, T = g
    bpm = round(60 / T, 2)
    if bpm_ant is None or abs(bpm - bpm_ant) > 0.05:
        mandar('bpm', bpm)
        if bpm_ant is None:
            print(time.strftime('%H:%M:%S'), f'Traktor a {bpm} golpes por minuto', flush=True)
        bpm_ant = bpm
        compas = 0                      # al cambiar el tempo, el uno enseguida
    # el siguiente uno (golpes 0, 4, 8... de la sesion)
    siguiente = (int(x // 4) + 1) * 4
    falta = (siguiente - x) * T - LAT
    if falta > 0.6:
        time.sleep(min(falta - 0.5, 0.5)); continue
    time.sleep(max(0.0, falta))
    if compas % 4 == 0:                 # cada 4 compases: el tempo otra vez (por si la Raspberry
        mandar('bpm', bpm)              # se reinicio) y el uno
        mandar('uno')
    compas += 1
    time.sleep(0.1)
