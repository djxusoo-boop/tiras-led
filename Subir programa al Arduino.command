#!/bin/bash
# Doble clic para grabar en el Arduino el programa de las tiras (carpeta tiras_control).
# Hace falta arduino-cli (brew install arduino-cli) con el núcleo arduino:avr.
cd "$(dirname "$0")" || exit 1
fin() { echo; read -r -p "Pulsa Intro para cerrar… "; exit "${1:-0}"; }

CLI="$(command -v arduino-cli)"
[ -z "$CLI" ] && [ -x /opt/homebrew/bin/arduino-cli ] && CLI=/opt/homebrew/bin/arduino-cli
if [ -z "$CLI" ]; then
  echo "No encuentro arduino-cli. Instálalo con:   brew install arduino-cli"
  fin 1
fi

# El control de tiras tiene el puerto ocupado: se cierra antes de subir
if pgrep -f "control_tiras.py" >/dev/null 2>&1; then
  echo "Cerrando el control de tiras para poder subir el programa…"
  pkill -f "control_tiras.py"
  sleep 1
fi

PUERTO=""
for p in /opt/homebrew/Caskroom/miniforge/base/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c "import serial" >/dev/null 2>&1; then
    PUERTO="$("$p" control_tiras.py --buscar)"; break
  fi
done
[ -z "$PUERTO" ] && PUERTO="$(ls /dev/cu.usbserial-* /dev/cu.wchusbserial* 2>/dev/null | head -1)"
if [ -z "$PUERTO" ]; then
  echo "No encuentro el Arduino. ¿Está enchufado por USB?"
  fin 1
fi

echo "Arduino en $PUERTO"
echo "Compilando…"
# -mcall-prologues: el programa casi llena el Arduino y así ocupa unos 2 KB menos
SALIDA="$(mktemp -d)"
"$CLI" compile --fqbn arduino:avr:uno \
  --build-property "compiler.c.extra_flags=-mcall-prologues" \
  --build-property "compiler.cpp.extra_flags=-mcall-prologues" \
  --output-dir "$SALIDA" tiras_control || fin 1
echo "Subiendo…"
if "$CLI" upload -p "$PUERTO" --fqbn arduino:avr:uno --input-dir "$SALIDA" tiras_control; then
  echo
  echo "¡Listo! El Arduino ya tiene el programa nuevo. Ya puedes abrir el control de tiras."
  fin 0
else
  echo
  echo "No se ha podido subir. Desenchufa y vuelve a enchufar el Arduino y prueba otra vez."
  fin 1
fi
