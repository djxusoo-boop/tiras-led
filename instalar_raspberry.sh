#!/bin/bash
# Deja el control de las tiras LED instalado en una Raspberry Pi (Kali, Raspberry Pi OS u otro
# Linux con systemd): arranca solo al encenderla y se vuelve a poner en marcha si algo falla.
#
#   Instalar (dentro de esta carpeta, en la Raspberry):  sudo bash instalar_raspberry.sh
#   Quitarlo:                                             sudo bash instalar_raspberry.sh quitar
#   Ver lo que va haciendo:                               journalctl -u tiras-led -f
#   Pararlo un rato / arrancarlo otra vez:                sudo systemctl stop tiras-led   (o start)
set -u
SERVICIO=tiras-led
CARPETA="$(cd "$(dirname "$0")" && pwd)"
USUARIO="${SUDO_USER:-}"
R="${TIRAS_LED_RAIZ:-}"          # solo para probarlo fuera de la Raspberry; normalmente vacío
UNIDAD="$R/etc/systemd/system/$SERVICIO.service"
WIFI="$R/etc/NetworkManager/conf.d/tiras-led-wifi.conf"
WP_04="$R/etc/wireplumber/main.lua.d/51-tiras-led-sin-midi.lua"
WP_05="$R/etc/wireplumber/wireplumber.conf.d/51-tiras-led-sin-midi.conf"

if [ "$(id -u)" -ne 0 ]; then
  echo "Hace falta sudo:  sudo bash $0"
  exit 1
fi

if [ "${1:-}" = "quitar" ]; then
  systemctl disable --now "$SERVICIO" 2>/dev/null
  rm -f "$UNIDAD" "$WIFI" "$WP_04" "$WP_05"
  systemctl daemon-reload
  echo "Quitado: ya no arranca solo. La carpeta $CARPETA sigue ahí."
  exit 0
fi

if [ -z "$USUARIO" ] || [ "$USUARIO" = root ]; then
  echo "Ejecútalo con sudo desde tu usuario (no como root):  sudo bash $0"
  exit 1
fi
if [ ! -f "$CARPETA/control_tiras.py" ] || [ ! -f "$CARPETA/web/index.html" ] || [ ! -f "$CARPETA/web/xone.html" ]; then
  echo "Faltan archivos de la aplicación o web en $CARPETA"
  exit 1
fi

echo "== Control de tiras LED: instalando en $(hostname) para el usuario $USUARIO"

# 1) Del sistema solo hace falta Python 3 (Kali y Raspberry Pi OS ya lo traen) y avahi, que da el
#    nombre «$(hostname).local» para abrir la app igual en casa y en la fiesta. pyserial no hace
#    falta: va una copia en la carpeta lib. Solo se usa internet si falta algo.
FALTAN=""
command -v python3 >/dev/null || FALTAN="python3"
command -v arecord >/dev/null || FALTAN="$FALTAN alsa-utils"
systemctl cat avahi-daemon.service >/dev/null 2>&1 || FALTAN="$FALTAN avahi-daemon"
if [ -n "$FALTAN" ]; then
  echo "-- Instalando:$FALTAN (hace falta internet)…"
  apt-get update -q && apt-get install -y -q $FALTAN || exit 1
fi
PY="$(command -v python3)"
if [ -z "$PY" ]; then
  echo "No hay python3 y no se ha podido instalar. Conecta la Raspberry a internet y vuelve a probar."
  exit 1
fi
if ! (cd "$CARPETA" && "$PY" -B -c 'import sys; sys.path.append("lib"); import serial.tools.list_ports'); then
  echo "No se puede cargar pyserial (ni la de la carpeta lib). Copia la carpeta entera otra vez."
  exit 1
fi

# 2) Permisos: el Arduino (grupo dialout) y la Xone:K1 (grupo audio)
usermod -aG dialout,audio "$USUARIO"

# 3) El nombre en la red (avahi), encendido
if systemctl cat avahi-daemon.service >/dev/null 2>&1; then
  systemctl enable --now avahi-daemon >/dev/null 2>&1
else
  echo "-- Aviso: sin avahi no va el nombre $(hostname).local: abre la app con la IP de la Raspberry."
fi

# 4) WiFi sin ahorro de energía: si no, los avisos de Link y la app llegan a trompicones
if [ -d "$(dirname "$WIFI")" ]; then
  printf '[connection]\nwifi.powersave = 2\n' > "$WIFI"
fi
if command -v iw >/dev/null; then
  for w in "$R"/sys/class/net/wl*; do
    [ -e "$w" ] && iw dev "$(basename "$w")" set power_save off 2>/dev/null
  done
fi

# 5) brltty (para pantallas braille) a veces se queda los Arduino con chip CH340
if dpkg -s brltty >/dev/null 2>&1; then
  echo "-- Aviso: está instalado brltty. Si no aparece el Arduino, quítalo con:  sudo apt remove brltty"
fi

# 6) Con escritorio, el sonido (PipeWire) abre todos los aparatos MIDI con su «puente MIDI» mientras
#    hay una sesión abierta, y entonces la Xone:K1 sale ocupada. Aquí no hace falta: se apaga.
#    Vale desde el siguiente arranque (o al volver a entrar en el escritorio).
if [ -d "$R/usr/share/wireplumber/main.lua.d" ]; then        # WirePlumber 0.4 (Raspberry Pi OS 12)
  mkdir -p "$(dirname "$WP_04")"
  printf '%s\n' '-- tiras-led: sin puente MIDI, para que la Xone:K1 quede libre para el control de las tiras' \
    'if alsa_monitor and alsa_monitor.properties then alsa_monitor.properties["alsa.midi"] = false end' \
    > "$WP_04"
elif [ -f "$R/usr/share/wireplumber/wireplumber.conf" ]; then  # WirePlumber 0.5 o más nuevo (Kali)
  mkdir -p "$(dirname "$WP_05")"
  printf '%s\n' '# tiras-led: sin puente MIDI, para que la Xone:K1 quede libre para el control de las tiras' \
    'wireplumber.profiles = {' '  main = {' '    monitor.alsa-midi = disabled' '  }' '}' \
    > "$WP_05"
fi

# 7) El servicio: arranca al encender (sin esperar a la WiFi) y se levanta solo si se cae
cat > "$UNIDAD" <<EOF
[Unit]
Description=Control de tiras LED (app, escenas y ritmo de Traktor por Link)
After=network.target sound.target

[Service]
User=$USUARIO
SupplementaryGroups=dialout audio
WorkingDirectory=$CARPETA
ExecStart=$PY "$CARPETA/control_tiras.py" --sin-navegador
Restart=always
RestartSec=3
TimeoutStopSec=10
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$SERVICIO" >/dev/null 2>&1
DESDE="$(date '+%Y-%m-%d %H:%M:%S')"
systemctl restart "$SERVICIO"
sleep 6
echo
journalctl -u "$SERVICIO" --since "$DESDE" --no-pager -o cat | tail -n 25
echo
ARDUINO="$(ls "$R"/dev/ttyUSB* "$R"/dev/ttyACM* 2>/dev/null | head -n 1)"
if systemctl is-active --quiet "$SERVICIO"; then
  echo "== Listo: el control arranca solo cada vez que enciendas la Raspberry."
  echo "   En el iPad o el móvil abre la dirección que sale arriba, debajo de «En el móvil»."
  if [ -z "$ARDUINO" ]; then
    echo "   No veo ningún Arduino por USB: enchúfalo a la Raspberry (lo coge solo al enchufarlo)."
  fi
  echo "   Si la contraseña de la Raspberry sigue siendo la de fábrica, cámbiala con:  passwd"
else
  echo "== Algo ha fallado: mira los mensajes de arriba."
  exit 1
fi
