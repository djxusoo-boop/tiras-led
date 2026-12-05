#!/bin/bash
# Doble clic para abrir el control de las tiras LED.
# Deja esta ventana abierta mientras lo uses (desde el Mac o desde el móvil).
cd "$(dirname "$0")" || exit 1

# Si ya está abierto, solo abre el navegador (dos a la vez se pelearían por el Arduino)
if [ $# -eq 0 ] && curl -s -m 1 http://localhost:8080/api/estado 2>/dev/null | grep -q '"conectado"'; then
  echo "El control de tiras ya está abierto. Abriendo el navegador…"
  open http://localhost:8080
  exit 0
fi

PY=""
for p in /opt/homebrew/Caskroom/miniforge/base/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c "import serial" >/dev/null 2>&1; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  echo "Falta Python con la librería pyserial."
  echo "Instálala con:   python3 -m pip install pyserial"
  read -r -p "Pulsa Intro para cerrar… "
  exit 1
fi
"$PY" control_tiras.py "$@"
