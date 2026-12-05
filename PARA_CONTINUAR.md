# Tiras LED: cómo está y cómo seguir

Para quien siga mejorando la app. El manual de uso es `LEEME.txt`; esto es lo de dentro.

## Qué es

Un Arduino controla tiras LED (WS2812, 30 LED/m). Un ordenador (Mac o Raspberry Pi 4) hace de «cerebro»:
sirve una app web para el móvil, guarda escenas, sigue el ritmo de la música (reloj MIDI de Traktor,
Ableton Link o TAP) y lee una controladora Allen & Heath Xone:K1 por MIDI.

```
 Móvil / iPad ──HTTP :8080──▶ control_tiras.py ──serie 115200──▶ Arduino ──▶ tiras
                                   │   ▲
                       MIDI (K1, Traktor)   Link (red)
```

## Montaje actual (5 dic 2026)

- 4 tiras de 5 m (150 LED cada una) en L: suben 1,20 m por la pared (36 LED) y siguen 3,80 m por el techo.
- Zigzag (la 2 y la 4 van al revés), la 1 sale del Arduino abajo a la derecha. En el Arduino:
  `K 4 150 10 0 3 2 1 0 4 5 6 7` y `W 36 0 0` (ya guardado en su EEPROM).
- Fuente de 30 A, límite de corriente en el Arduino a 25 A.
- El Arduino y la K1 van ahora enchufados a la Raspberry Pi 4 (Kali, usuario `kali`, IP 192.168.1.135).
  El GND del Arduino tiene que ir al negativo de la fuente; si no, salen destellos de colores raros.

## Archivos

| Archivo | Qué hace |
|---|---|
| `control_tiras.py` | Servidor: HTTP (app y API JSON), puerto serie con el Arduino, arranca `Directo`. |
| `directo.py` | Todo lo «en directo»: `Ritmo`, `Cola` de órdenes, `Escenas`, `Estrobo`, `Especiales`, `Piloto` (escenas solas), `Automatico`, `Mando` (mapa MIDI de la K1). Guarda en `directo.json`. |
| `escenas_fabrica.py` | Las 80 escenas de fábrica (5 bancos de 16: A Esenciales, B Estrobos, C Ambientes, D Estilos, E Pared y techo). |
| `efectos_especiales.py` | Los 16 efectos especiales (cortes a ritmo, subidas, drops). |
| `mandos_midi.py` | MIDI en macOS (CoreMIDI) y Linux (ALSA): entrada virtual «Tiras LED». |
| `link_ableton.py` | Ableton Link hecho a mano (tempo y fase de los Traktor de la red). |
| `web/index.html` | La app entera (HTML + CSS + JS en un archivo, sin librerías). |
| `tiras_control/tiras_control.ino`, `efectos.h` | Programa del Arduino (v4): 54 efectos, zonas, pared/techo, estrobo, limitador de corriente. |
| `instalar_raspberry.sh` | Instalador en la Raspberry: permisos (dialout, audio), servicio systemd `tiras-led`, WirePlumber sin puente MIDI. |
| `Pasar a la Raspberry.command` | Desde el Mac: copia la carpeta a `~/tiras_led` de la Raspberry por ssh y ejecuta el instalador. |
| `Abrir control de tiras.command`, `Subir programa al Arduino.command` | Lanzadores para el Mac. |
| `lib/` | Copia de pyserial (no hay que instalar nada). |
| `directo.json`, `zonas.json` | Ajustes guardados (banco, automático, botones de escena cambiados, nombres de zonas). |

## Órdenes al Arduino (serie, una por línea, la app antepone `@`)

`B` brillo 0-255 · `V` velocidad 20-200 % · `D` segundos por efecto · `M` modo (0 azar, 1 orden, 2 fijo) ·
`E n` efecto · `T` tema de colores (15 solo azul) · `O 0/1` apagar/encender · `I` límite en A · `P` pruebas ·
`F 0-2` normal/apagón/estrobo · `W pa mp se` pared (LED, modo, sentido) · `Y pulso frase velRitmo` ·
`Q act16hex tema zonas modo primero pared sentido` (escena de golpe) · `A n v` efecto en la lista ·
`C` colores propios · `K nt nl rev orden p0..p7` tiras · `Z modo z0..z7` zonas · `G` golpe de la música · `R` fábrica.
Cada orden se guarda en la EEPROM 2 s después. El Arduino responde con el estado en JSON (`#{...}`).
Ojo: si bajas el número de tiras o LED, los que sobran se quedan con su última luz (manda `O 0` antes).

## API de la app

- `GET /api/estado` (la app lo pide cada 500 ms), `GET /api/escenas`, `GET /api/mando`.
- `POST /api/cmd {"c": "B 200"}` orden directa al Arduino.
- `POST /api/escena {"accion": ...}`: `poner`, `guardar`, `borrar`, `nombre`, `copiar` (n, de), `defabrica`,
  `banco`, `estrobo`, `piloto`, `automatico`, `atiempo`, `fx`, `fxquitar`, `fabrica`.
- `POST /api/ritmo` (tap, uno, parar, bpm, link...), `POST /api/mando` (aprender, poner, quitar, fabrica).

## Lo último que se hizo

- Faders de la K1 y de la app: brillo, velocidad (centro = normal), pulso, estrobo a ritmo.
- Automático: con música y 5 min sin tocar nada, se ponen las escenas solas; cualquier toque lo quita.
- «Asignar»: elegir qué escena va en cada botón. Solo se guardan los botones cambiados (`cambiadas` en
  `directo.json`); el resto sigue a `escenas_fabrica.py`, así que mejorar una escena de fábrica llega a todos.
- La K1 funciona en cualquier canal MIDI (se cambió de canal para no chocar con Serum).

## Pendiente ahora mismo (Raspberry)

1. **La app no carga en la Raspberry** (`/` da 404) aunque la API responde: falta la carpeta `web/` en
   `~/tiras_led`. Volver a pasar con «Pasar a la Raspberry.command» y comprobar `ls ~/tiras_led/web`.
2. **Sin permiso para el Arduino ni la K1** (`Permission denied: /dev/ttyUSB0`, «grupo audio»).
   El servicio ya lleva `SupplementaryGroups=dialout audio`. Comprobar en la Raspberry:
   ```
   groups kali
   systemctl status tiras-led
   journalctl -u tiras-led -n 50
   ls -l /dev/ttyUSB0 /dev/snd/seq
   ```
   Si hace falta: `sudo usermod -aG dialout,audio kali` y reiniciar. Comprobar también que no haya otra
   copia del control corriendo a mano fuera del servicio (`ps aux | grep control_tiras`).
3. Desde fuera se ve el estado con: `curl http://192.168.1.135:8080/api/estado`.

## Ideas para seguir

- Que el Arduino apague solo los LED que sobran al cambiar `K` (ahora hay que hacer `O 0` / `O 1`).
- Banco F «Mis escenas» si hace falta más sitio.
- Copia de seguridad de `directo.json` desde la app (descargar / subir).
- Afinar las escenas del banco E con las tiras ya montadas en L.

## Cómo trabajar sin estropear nada

- **No lanzar pruebas que creen una K1, un Traktor o equipos de Link de mentira con el control de
  verdad en marcha**: el control de verdad les hace caso y cambia las luces y las escenas guardadas.
  Parar antes el servicio (`sudo systemctl stop tiras-led`) o el control del Mac.
- Antes de probar con el Arduino, apuntar el estado (`/api/estado`) y dejarlo igual al acabar.
- El Arduino solo puede estar conectado a un ordenador: si usas la Raspberry, cierra el control del Mac.
- Para subir otro programa al Arduino: «Subir programa al Arduino.command» (Mac, con arduino-cli).
- Todo el texto de la app y del LEEME va en español, claro y sin tecnicismos: lo usa un DJ en directo.
