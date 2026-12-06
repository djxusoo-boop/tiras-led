# Continuación de PRISON LED CONTROL 2.0

Actualizado el 6 de diciembre de 2026. Rama feature/prison-led-control-2.0.

La implementación, las pruebas y los límites están en [PRISON_LED_2.0.md](PRISON_LED_2.0.md). Se conservan debajo las notas históricas. Las direcciones y dispositivos de esas notas necesitan verificación física.

Esta versión incorpora 56 efectos, 176 escenas, 22 FX, seis escenas independientes para paredes, firmware v5, watchdog, recuperación serie, MIDI Learn mejorado, retorno K1, diagnóstico y simulador con el sketch real. La EEPROM de configuración v4 sigue siendo compatible. Las escenas editadas conservan sus índices.

Para ensayar, ejecutar python3 control_tiras.py --simular. Para probar, python3 -m unittest discover -s tests -v. Compilar Uno/Mega con -mcall-prologues. La prueba física en Arduino, K1, Audio 6 y Raspberry permanece pendiente.

La ampliación de escenas guarda opcionalmente el estado independiente de paredes y los grupos de tiras. LAYER modifica Pared, Colores y el primer fader para controlar paredes, con recogida de brillo. El vúmetro automático respeta el juego independiente. Hay 28 pruebas superadas y verificación de captura desde navegador simulado. Los cambios de esta ampliación están en directo.py, control_tiras.py, web/index.html y sus pruebas, sin cambios de firmware.

---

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

## Lo nuevo del 5 de diciembre de 2026 (léelo antes de tocar nada)

**Memoria del Arduino Uno: 99 % (quedan ~14 bytes).** No cabe nada nuevo en el firmware.
Todo lo que se pueda, hacedlo en la Raspberry (Python). Para más efectos: pasar a un Arduino
Mega 2560 (el programa ya compila para el Mega; hay que mover los pines de datos).
Compilar SIEMPRE con `-mcall-prologues` (ver más arriba) o no cabe.

### Firmware (tiras_control/)
- Curva de luz gamma 1,7 (`GAMMA[64]` en el .ino): más contraste y estelas más bonitas.
- Orden nueva `S n` (0-240): estelas más largas en todos los efectos (`estela` en `fundirTira`).
  Vive en RAM: al reiniciar el Arduino vuelve a 0.
- La velocidad propia de cada efecto (`X n dur tema vel`) es ahora un **% de la general**
  (`velDe()`). Las de cada efecto se igualaron con `velocidades.py` (las guarda la EEPROM).
- 13 vúmetros de color para la pared (`VU_COL`, estilos 0-4) y el modo de pared `Chispas`.
  La bola de pico es blanca y se queda ~2,5 s.
- Temas de color (`TEMAS`) rehechos con colores vecinos (degradados). La lista de la web
  (`TEMAS` en web/index.html) tiene que ser igual.
- El pulso (fader 3, «flash») funciona también sin música, con el reloj propio.

### Servidor (Python)
- `escenas_fabrica.py`: 7 bancos (A-G). F «Tiras y tramos», G «Juegos de tiras».
  Campo nuevo opcional `tiras`: grupo (0-2) de cada tira; con `zonas` 1-4 cada grupo hace
  su juego (alternas, parejas, fuera/dentro). Al salir de esas escenas se vuelve a los grupos
  de antes (`Escenas.zonas_base`). Casi todas las escenas van con colores al azar (tema 0).
- Pared fija: si eliges la pared a mano (Xone o web), las escenas no la cambian
  (`Escenas.pared_fija`); elegir «Con el techo» devuelve el mando a las escenas.
- **`oido.py` (nuevo):** escucha la música por una tarjeta de sonido con `arecord`
  (salida REC de la Pioneer DJM-900 Nexus -> entrada A de la Traktor Audio 6 en LÍNEA ->
  USB a la Raspberry). Detecta pegadas (bombo), bajón, subidón y drop, y pone las escenas
  de `ESCENAS` (por nombre). Si nadie manda el ritmo, el bombo hace de TAP.
  Probado con audio sintético (prueba en `oido.py`, función `_analizar`); **falta probarlo
  con la Audio 6 de verdad**: ajustar umbrales (2.2, 0.35, 0.7, 1.6) con música real.
  Estado en `/api/estado` -> `directo.oido`. Encender/apagar: potenciómetro 3 de la fila 3
  de la Xone, o `POST /api/mando {"accion":"oido","valor":1}`.
- Xone: potenciómetros nuevos (colores, forma/zonas, ritmo, banco, estela, oído). La chuleta
  está en `chuleta_xone_k1.html`. Queda libre el potenciómetro 4 de la fila 3.

### Puente Traktor (puente/puente_traktor.py, en el Mac)
macOS no deja salir el Link de Traktor a la red si Traktor no tiene el permiso «Red local».
El puente lee el Link dentro del Mac y manda a la Raspberry el tempo y el uno
(`/api/ritmo`). Se arranca con `python3 puente/puente_traktor.py` (busca la Raspberry por su nombre, kali-raspberrypi.local, así vale en cualquier router).
Lo ideal es dar el permiso a Traktor y no usar el puente.

### Panel en tiempo real (web/xone.html, lo hizo un agente de DeepSeek)
Se abre en http://kali-raspberrypi.local:8080/xone (tablet al lado de la Xone): dibuja la K1 con el
valor actual de cada control, la escena, el efecto y los golpes por minuto. Solo lee /api/estado,
/api/escenas y /api/efectos. Detalles por pulir: «Estela» y «Vúmetro» no vienen en el estado
(habría que añadirlos a resumen() de Mando) y «Escenas a tiempo» muestra mal algún valor.

### Ideas pendientes (en orden: lo que más se nota en la fiesta)
1. **Probar y afinar el oído** (`oido.py`) con la Traktor Audio 6 y hardcore a ~175 golpes por minuto:
   - En la Raspberry, `arecord -l` tiene que listar la Audio 6 (si no, mirar el driver snd-usb-caiaq
     o `OIDO_DISPOSITIVO`). Estado en `/api/estado` -> `directo.oido`.
   - Ajustar umbrales de `_analizar`: pegada (2.2, 0.15, 0.22 s), bajón (1,5 s sin bombo y graves
     < 0.35 de la media larga), subidón (energía x1.6), drop (graves > 0.7).
   - En el drop: flash/estrobo en cada pegada (por ejemplo `F 2` breve o subir `Y` pulso).
   - En la web (pantalla Directo): nivel, estado (bajón/subidón/drop) y botón para encenderlo.
2. **Puente de Traktor que arranque solo** al encender el Mac (LaunchAgent en
   ~/Library/LaunchAgents con `python3 puente/puente_traktor.py`). O mejor: dar a Traktor el
   permiso «Red local» de macOS y no usar el puente.
3. **Afinar el sincronismo** con música real: el puente compensa la wifi (mide la mitad de la
   ida y vuelta); el resto con el encoder derecho de abajo de la Xone (`ajuste`) o `ADELANTO`
   en el .ino y `LATENCIA` en directo.py.
4. **Revisar con agentes (DeepSeek por opencode, sin `--auto`)** los bancos F y G, el mapa de la
   Xone y los vúmetros, y quedarse con lo bueno.
5. **Repasar las velocidades** de cada efecto a 175 golpes por minuto (`velocidades.py`, % de la
   general; se cambian también en la app, hoja de cada efecto).

6. **Colores sólidos y sus escenas** (lo pidió el usuario): efecto «Color sólido» (todas las
   tiras de un color fijo), «Sólido alterno» (tiras pares/impares o pared/techo en dos colores que
   se cambian en cada golpe o compás) y «Fundido» (pasa suave de un color del tema al siguiente).
   En el Uno no caben (quedan ~14 bytes): hay que liberar sitio (quitar un efecto poco usado o
   compactar) o pasar al Mega. Luego, un banco H «Sólidos» con escenas: rojo, azul, morado,
   blanco cálido, alterno rojo/azul, alterno al golpe, fundido lento, fundido al compás.

**Con un Arduino Mega 2560** (en el Uno no cabe nada más):
- Vúmetros con el volumen real (orden nueva que mande el nivel del oído a `vu[]`).
- Efectos nuevos y degradados de más de 4 colores (más bits por LED).
- Guardar la estela en EEPROM.
- Seguridad: si no llega nada de la Raspberry en unos segundos, soltar apagón/estrobo (`extra = 0`)
  y reiniciar con watchdog si el Arduino se cuelga.
