"""Transacciones aisladas y recuperación usando el firmware real simulado."""
import tempfile
import time
import unittest
from unittest.mock import patch

import control_tiras as control
import simulador_led


def esperar(predicado, segundos=6):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if predicado():
            return
        time.sleep(0.02)
    raise AssertionError('No se alcanzó el estado esperado')


class Transporte(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fabrica = staticmethod(simulador_led.preparar(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.ard = control.Arduino(fabrica=self.fabrica)
        self.addCleanup(self.ard.cerrar)
        esperar(lambda: self.ard.resumen()['conectado'])

    def test_reconectar_proceso_y_rechazar_sesion_anterior(self):
        anterior = self.ard.sesion
        self.ard.ser.proceso.kill()
        esperar(lambda: self.ard.conexiones == 2)
        with self.assertRaises(control.ErrorArduino):
            self.ard.orden('B 255', sesion=anterior)
        self.ard.orden('B 80')
        self.assertEqual(self.ard.estado['b'], 80)
        self.assertEqual(self.ard.resumen()['diagnostico']['reconexiones'], 1)

    def test_timeout_invalida_respuestas_tardias(self):
        anterior = self.ard.sesion
        with patch.object(anterior.puerto, 'write', return_value=1):
            with self.assertRaises(control.ErrorArduino):
                self.ard.orden('B 240', espera=.05)
        self.assertTrue(anterior.fin.is_set())
        esperar(lambda: self.ard.conexiones == 2)
        self.ard.orden('B 70')
        self.assertEqual(self.ard.estado['b'], 70)

    def test_error_firmware_no_rompe_conexion(self):
        with self.assertRaises(control.ErrorArduino):
            self.ard.orden('J 9 0 255')
        self.ard.orden('J 4 1 190')
        self.assertEqual(self.ard.estado['jp'], 4)
        self.assertEqual(self.ard.conexiones, 1)
        self.assertGreater(self.ard.ordenes, 2)

    def test_validacion_comandos_v5_y_paredes_antiguas(self):
        for cmd in ('J 6 13 255', 'S 240', 'U 255', 'W 36 20 0',
                    'Q FFFFFFFFFFFFFFFF 1 0 2 3 19 1'):
            self.assertIsNotNone(control.ORDEN_VALIDA.fullmatch(cmd), cmd)
        for cmd in ('J 7 0 255', 'S -1', 'B 5\nR'):
            self.assertIsNone(control.ORDEN_VALIDA.fullmatch(cmd), cmd)
