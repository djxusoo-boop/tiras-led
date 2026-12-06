#!/bin/bash
# Doble clic: copia el control de las tiras a la Raspberry Pi (a la carpeta tiras_led de su usuario)
# y lo deja instalado: arranca solo cada vez que la enciendas. La Raspberry tiene que estar
# encendida y en la misma red que este Mac. Su contraseña la escribes tú (no se ve al escribirla).
# Sirve también para actualizarla: las escenas que ya tenga la Raspberry no se pisan si no quieres.
cd "$(dirname "$0")" || exit 1
fin() { echo; read -r -p "Pulsa Intro para cerrar esta ventana." _; exit "${1:-0}"; }

echo "=============================================================="
echo "  PASAR EL CONTROL DE LAS TIRAS A LA RASPBERRY PI"
echo "=============================================================="
echo "La Raspberry tiene que estar encendida, en la misma red que este Mac,"
echo "y mejor con el Arduino ya enchufado a ella por USB."
echo
read -r -p "Dirección de la Raspberry (por ejemplo kali.local o 192.168.1.40): " HOST
HOST="${HOST// /}"
[ -n "$HOST" ] || fin 1
read -r -p "Usuario de la Raspberry [kali]: " USU
USU="${USU// /}"
USU="${USU:-kali}"
DEST="$USU@$HOST"

CONTROL="/tmp/tiras-ssh-$$"
OPC=(-o ControlMaster=auto -o "ControlPath=$CONTROL" -o ControlPersist=300 -o ConnectTimeout=10
     -o StrictHostKeyChecking=accept-new)
cerrar() { ssh -O exit "${OPC[@]}" "$DEST" 2>/dev/null; }

echo
echo "-- Conectando con $DEST (escribe la contraseña de la Raspberry)…"
RESP=$(ssh -n "${OPC[@]}" "$DEST" 'if [ -f "$HOME/tiras_led/directo.json" ] || [ -f "$HOME/tiras_led/zonas.json" ]; then echo TIRAS_SI; else echo TIRAS_NO; fi')
if [ $? -ne 0 ]; then
  echo "No he podido conectar. Revisa la dirección, el usuario y que la Raspberry esté en la red."
  cerrar
  fin 1
fi
YA=no
[[ "$RESP" == *TIRAS_SI* ]] && YA=si

DATOS=si
if [ "$YA" = si ]; then
  echo
  echo "La Raspberry ya tiene escenas y ajustes guardados (los suyos)."
  read -r -p "¿Los cambio por los de este Mac? Se guarda una copia de los suyos. [s/N]: " R
  case "$R" in s|S|si|SI|Si|sí|Sí|SÍ) DATOS=si ;; *) DATOS=no ;; esac
fi

# En la Raspberry: se descomprime aparte y luego se pone encima. Las escenas (directo.json) y las
# zonas (zonas.json) que ya tenga solo se cambian si has dicho que sí (y antes se copian).
read -r -d '' REMOTO <<'FIN'
D="$HOME/tiras_led"; T="$HOME/.tiras_led_nuevo"
rm -rf "$T" && mkdir -p "$T" "$D" || exit 1
tar -xf - -C "$T" 2>/dev/null
if [ ! -f "$T/control_tiras.py" ]; then rm -rf "$T"; exit 1; fi
C="$D/copia_$(date +%Y%m%d-%H%M%S)"
for f in directo.json zonas.json; do
  if [ -f "$D/$f" ] && [ -f "$T/$f" ]; then
    if [ "$DATOS" = si ]; then mkdir -p "$C" && cp -p "$D/$f" "$C/"; else rm -f "$T/$f"; fi
  fi
done
cp -Rp "$T/." "$D/" && rm -rf "$T"
FIN

echo
echo "-- Copiando el programa a la carpeta tiras_led de la Raspberry…"
if ! COPYFILE_DISABLE=1 tar --no-xattrs -cf - --exclude='__pycache__' --exclude='*.pyc' \
       --exclude='.git' --exclude='output' --exclude='.playwright-cli' --exclude='build' --exclude='.DS_Store' --exclude='*.command' --exclude='*.tmp' . \
     | ssh "${OPC[@]}" "$DEST" "DATOS=$DATOS; $REMOTO"; then
  echo "No se ha podido copiar."
  cerrar
  fin 1
fi
[ "$YA" = si ] && [ "$DATOS" = no ] && echo "   (las escenas y ajustes de la Raspberry se quedan como estaban)"

echo "-- Instalando. Si vuelve a pedir contraseña es la misma (es para sudo)…"
ssh -t "${OPC[@]}" "$DEST" 'cd "$HOME/tiras_led" && sudo bash instalar_raspberry.sh'
R=$?
cerrar
echo
if [ $R -eq 0 ]; then
  echo "Hecho. En el iPad o el móvil abre la dirección que ha salido arriba, debajo de «En el móvil»."
  echo "Si en este Mac está abierto el control, ciérralo: el Arduino ahora va en la Raspberry."
fi
fin $R
