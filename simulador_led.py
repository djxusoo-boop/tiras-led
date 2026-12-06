"""Compila una vez por ensayo el sketch real y le conecta dos tuberías locales."""
import os
from pathlib import Path
import select
import shutil
import subprocess
import threading
import time


class PuertoSimulado:
    def __init__(self, programa, eeprom):
        self.proceso = subprocess.Popen([programa, eeprom], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, bufsize=0)
        self._pendiente = bytearray()
        self._cerrar = threading.Lock()

    def write(self, datos):
        try:
            return self.proceso.stdin.write(datos)
        except ValueError as exc:
            raise OSError('Simulador cerrado') from exc

    def readline(self):
        fin = time.monotonic() + 0.2
        while True:
            pos = self._pendiente.find(b'\n')
            if pos >= 0:
                linea = bytes(self._pendiente[:pos + 1])
                del self._pendiente[:pos + 1]
                return linea
            resto = fin - time.monotonic()
            if resto <= 0:
                return b''
            try:
                salida = self.proceso.stdout.fileno()
                if not select.select([salida], [], [], resto)[0]:
                    return b''
                trozo = os.read(salida, 16384)
            except ValueError as exc:
                raise OSError('Simulador cerrado') from exc
            if not trozo:
                raise OSError('El proceso del firmware se ha cerrado')
            self._pendiente.extend(trozo)

    def close(self):
        with self._cerrar:
            if self.proceso.poll() is None:
                self.proceso.terminate()
                try:
                    self.proceso.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.proceso.kill()
                    self.proceso.wait()
            self.proceso.stdin.close()
            self.proceso.stdout.close()


def preparar(directorio_temporal):
    """Devuelve una fábrica de puertos que comparten solo la EEPROM de este ensayo."""
    cpp = shutil.which('c++')
    if not cpp:
        raise RuntimeError('El simulador necesita un compilador C++ (g++ en Raspberry Pi o las herramientas de Xcode en Mac).')
    fuentes = Path(__file__).resolve().parent / 'simulador'
    directorio = Path(directorio_temporal)
    programa = directorio / 'firmware-simulado'
    compilacion = subprocess.run([cpp, '-std=c++14', '-O2', '-I', str(fuentes),
                                  str(fuentes / 'firmware.cpp'), '-o', str(programa)],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if compilacion.returncode:
        raise RuntimeError(f'No se pudo compilar el simulador:\n{compilacion.stdout}')
    return lambda: PuertoSimulado(programa, directorio / 'eeprom.bin')
