"""Pruebas del mismo parser y motor de píxeles que se compilan para el Arduino."""
import json
import subprocess
from pathlib import Path
import tempfile
import time
import unittest

from simulador_led import preparar, PuertoSimulado


class FirmwareSimuladoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compilacion = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.compilacion.cleanup)
        preparar(cls.compilacion.name)
        cls.binario = Path(cls.compilacion.name) / 'firmware-simulado'

    def setUp(self):
        datos = tempfile.TemporaryDirectory()
        self.addCleanup(datos.cleanup)
        self.eeprom = Path(datos.name) / 'eeprom.bin'
        self.abrir()

    def abrir(self):
        self.serie = PuertoSimulado(self.binario, self.eeprom)
        self.addCleanup(self.serie.close)
        self.hasta(lambda s: s.startswith('#hola '))

    def hasta(self, condicion, segundos=2):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            linea = self.serie.readline().decode('ascii').strip()
            if condicion(linea):
                return linea
        self.fail('Tiempo de espera agotado leyendo el firmware')

    def orden(self, orden, imagenes=None):
        self.serie.write(b'@')
        self.hasta(lambda s: s == '!')
        self.serie.write(orden.encode('ascii') + b'\n')
        lineas = []
        def termina(s):
            if imagenes is not None and s.startswith('#pix '):
                imagenes.append(json.loads(s[5:]))
            if s and not s.startswith('#') and s != 'FIN':
                lineas.append(s)
            return s == 'FIN'
        self.hasta(termina)
        return lineas

    def estado(self):
        return json.loads(self.orden('?')[0])

    def imagen(self):
        return json.loads(self.hasta(lambda s: s.startswith('#pix '))[5:])

    def test_seis_montajes_y_256_fotogramas_de_cada_efecto(self):
        fuente = Path(__file__).with_name('motor_efectos.cpp')
        with tempfile.TemporaryDirectory() as carpeta:
            binario = Path(carpeta) / 'motor'
            subprocess.run(['c++', '-std=c++14', '-O2', fuente, '-o', binario], check=True)
            salida = subprocess.check_output([binario], timeout=30, text=True)
        self.assertIn(f"{self.estado()['n']} efectos, 6 montajes", salida)

    def test_lista_y_cada_efecto_con_geometria_pequena(self):
        self.orden('K 1 1 0 0')
        self.orden('V 250')
        self.orden('M 2')
        lista = self.orden('L')
        self.assertEqual(len(lista), self.estado()['n'])
        for n, fila in enumerate(lista):
            with self.subTest(efecto=n):
                self.assertEqual(int(fila.split('|')[0]), n)
                self.orden(f'E {n}')
                self.hasta(lambda s: s.startswith('#{') and json.loads(s[1:])['e'] == n)
                self.assertEqual(len(self.imagen()[0]), 1)

    def test_geometria_color_cable_y_blackout(self):
        for orden_color in range(6):
            with self.subTest(orden_color=orden_color):
                self.orden(f'K 2 6 2 {orden_color} 0 1')
                self.orden('P 4')
                a, b = self.imagen()
                self.assertEqual(len(a), 6)
                self.assertEqual(b, a[::-1])
                # Rojo, verde y azul por tramos, igual en los seis órdenes del cable.
                for indice, color in zip((0, 2, 4), range(3)):
                    valores = bytes.fromhex(a[indice])
                    self.assertGreater(valores[color], 0)
                    self.assertEqual(sum(valores), valores[color])
        self.assertEqual(self.orden('F 1'), ['OK'])
        self.assertTrue(all(c == '000000' for tira in self.imagen() for c in tira))
        self.orden('F 0')
        self.assertTrue(any(c != '000000' for c in self.imagen()[0]))

    def test_reducir_geometria_limpia_hasta_el_ultimo_led_anterior(self):
        self.orden('K 7 150 0 0')  # máximo de 1050 LED
        self.orden('P 5')
        self.assertTrue(all(c != '000000' for tira in self.imagen() for c in tira))
        imagenes = []
        self.orden('K 1 4 0 0', imagenes)
        self.assertIn([['000000'] * 150 for _ in range(7)], imagenes)
        self.assertEqual(len(self.imagen()[0]), 4)

    def test_reset_conserva_configuracion_y_blackout(self):
        self.orden('K 3 12 2 1')
        self.orden('I 7')
        self.orden('B 73')
        self.orden('F 1')
        self.orden('H')
        estado = self.estado()
        self.assertEqual([estado[k] for k in ('nt', 'nl', 'l', 'b', 'f')], [3, 12, 7, 73, 1])
        self.assertEqual(self.imagen(), [['000000'] * 12 for _ in range(3)])

    def test_escena_de_pared_independiente_del_techo(self):
        self.orden('K 1 32 0 0')
        self.orden('W 12 0 0')
        self.orden('M 2')
        self.orden('T 14')
        self.orden('C 00FF00 00FF00 00FF00 00FF00')
        self.orden('E 9')  # Color sólido, techo verde
        self.orden('J 3 4 200')  # pared con paleta Fuego
        def paredes_y_techo(s):
            if not s.startswith('#pix '):
                return False
            tira = [bytes.fromhex(c) for c in json.loads(s[5:])[0]]
            return len(tira) == 32 and all(r > 0 for r, g, b in tira[:12]) and all(
                g > 0 and not r and not b for r, g, b in tira[12:])
        self.hasta(paredes_y_techo)
        self.orden('J 3 4 0')
        self.hasta(lambda s: s.startswith('#pix ') and json.loads(s[5:])[0][:12] == ['000000'] * 12
                   and all(c != '000000' for c in json.loads(s[5:])[0][12:]))
        self.orden('J 3 4 200')
        self.hasta(paredes_y_techo)
        self.orden('F 1')
        self.assertEqual(self.imagen(), [['000000'] * 32])
        self.orden('H')
        self.assertEqual(self.imagen(), [['000000'] * 32])
        self.orden('F 0')
        self.hasta(paredes_y_techo)
        self.orden('O 0')
        self.hasta(lambda s: s.startswith('#pix ') and json.loads(s[5:]) == [['000000'] * 32])
        self.orden('O 1')
        self.hasta(paredes_y_techo)
        self.assertEqual([self.estado()[k] for k in ('jp', 'jt', 'jb')], [3, 4, 200])

    def test_interrupcion_y_nueva_conexion_con_eeprom_privada(self):
        self.orden('B 62')
        self.orden('I 5')
        self.orden('J 6 13 140')
        limite = time.monotonic() + 2.3
        while time.monotonic() < limite:
            self.serie.readline()
        self.serie.proceso.kill()
        self.serie.proceso.wait(timeout=1)
        with self.assertRaises(OSError):
            self.hasta(lambda _: False)
        self.serie.close()
        self.abrir()
        estado = self.estado()
        self.assertEqual([estado[k] for k in ('b', 'l', 'jp', 'jt', 'jb')], [62, 5, 6, 13, 140])

    def test_estrobo_sin_host_caduca(self):
        self.orden('F 2')
        self.assertEqual(self.estado()['f'], 2)
        fin = time.monotonic() + 6.8
        while time.monotonic() < fin:
            self.serie.readline()  # el host recibe telemetría y deja de enviar órdenes
        self.assertEqual(self.estado()['f'], 0)

    def test_orden_incompleta_no_bloquea(self):
        self.serie.write(b'@')
        self.hasta(lambda s: s == '!')
        self.hasta(lambda s: s.startswith('ERR'))
        self.hasta(lambda s: s == 'FIN')
        self.assertEqual(self.estado()['on'], 1)
