"""Regresiones de la cabina. MIDI, Link, audio y serie están aislados del equipo."""
import array
import io
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import control_tiras
import directo
import mandos_midi
import oido


class Cabina(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        archivo = patch.object(directo, 'ARCHIVO', str(Path(tmp.name) / 'directo.json'))
        archivo.start()
        self.addCleanup(archivo.stop)
        self.ard = Mock(ser=object(), estado={'v': 5, 'f': 0})
        with patch('threading.Thread.start'), patch.object(mandos_midi, 'abrir') as midi, \
                patch.object(directo.link_ableton, 'Link') as link, patch.object(oido.shutil, 'which') as audio:
            self.d = directo.Directo(self.ard, RuntimeError, control_tiras.NOMBRES, simulador=True)
        for abrir in (midi, link, audio):
            abrir.assert_not_called()
        self.m = self.d.mando
        self.r = self.d.ritmo
        self.t = 10.0
        self.r.reloj = lambda: self.t

    def nota(self, nota, abajo=True, origen='XONE:K1', canal=5):
        self.d._recibir(origen, self.t, ((0x90 if abajo else 0x80) | canal, nota, 100 if abajo else 0))

    def test_escena_captura_pared_y_grupos_sin_modificar_antiguas(self):
        self.ard.estado.update(a='01' + '00' * 7, jp=2, jt=4, jb=180, z=[0, 1, 0, 1, 0, 0, 0, 0])
        e = self.d.escenas.capturar(0, 'Mi combinado')
        self.assertEqual(e['paredEscena'], {'juego': 2, 'tema': 4, 'brillo': 180})
        self.assertEqual(e['tiras'][:4], [0, 1, 0, 1])
        self.assertIn('J 2 4 180', self.d.escenas.ordenes(e))
        self.d.escenas.copiar(1, 0)
        self.assertEqual(self.d.escenas.lista[1], e)
        self.assertEqual(self.d.escenas.limpiar(e), e)
        antiguo = self.d.escenas.fab[2]
        self.assertFalse(any(isinstance(c, str) and c.startswith('J ') for c in self.d.escenas.ordenes(antiguo)))
        techo = self.d.escenas.capturar(3, 'Solo techo', incluir_pared=False)
        self.assertNotIn('paredEscena', techo)
        self.assertFalse(self.d.escenas.misma_luz(e, techo))
        self.ard.estado['v'] = 4
        self.assertFalse(any(isinstance(c, str) and c.startswith('J ') for c in self.d.escenas.ordenes(e)))

    def test_capa_pared_y_recogida_de_faders(self):
        self.ard.estado.update(pa=36, jp=2, jt=4, jb=200, b=120, mp=0, se=0)
        def cc(n, v):
            self.d._recibir('XONE:K1', self.t, (0xB5, n, v))
        self.nota(12)
        cc(4, 127)
        cc(9, 127)
        self.assertEqual(self.d.cola._pend['J'][0](), 'J 6 13 200')
        cc(16, 0)
        self.assertEqual(self.m._val('jb'), 200)
        cc(16, 100)
        cc(16, 64)
        self.assertEqual(self.m._val('jb'), 129)
        self.nota(12, False)
        cc(16, 127)
        self.assertNotIn('B', self.d.cola._pend)
        cc(16, 60)
        self.assertEqual(self.d.cola._pend['B'], ['B 120'])
        cc(4, 0)
        self.assertEqual(self.m._val('jp'), 0)
        self.assertEqual(self.d.cola._pend['J'][0](), 'J 0 13 129')

    def test_vumetro_automatico_respeta_pared_independiente(self):
        self.ard.estado.update(jp=2, mp=directo.VU0)
        self.m.vucambio = 4
        with patch.object(directo.time, 'sleep', side_effect=[None, InterruptedError]), \
                patch.object(directo.time, 'monotonic', side_effect=[0, 100]), \
                patch.object(self.m, '_poner_pared') as poner:
            with self.assertRaises(InterruptedError):
                self.m._bucle_vu()
        poner.assert_not_called()

    def test_rechaza_tiempos_no_finitos(self):
        for valor in (float('nan'), float('inf'), -float('inf')):
            with self.assertRaises(ValueError):
                self.r.poner_bpm(valor)
            with self.assertRaises(ValueError):
                self.r.tap(valor)
        self.assertIsNone(self.r.T)
        self.assertEqual(self.r.taps, [])

    def test_blackout_prioritario_y_reset(self):
        self.nota(12)
        self.nota(48)
        self.nota(48)  # Note On duplicado
        self.nota(12, False)
        self.nota(48, False)
        self.nota(49)
        self.assertTrue(self.d.estrobo.blackout)
        self.assertEqual(self.d.estrobo._deseado(self.t)[0], 1)
        self.d.estrobo.poner_blackout(False)
        self.assertEqual(self.d.estrobo._deseado(self.t)[0], 2)
        self.nota(49, False)
        self.nota(12)
        self.ard.estado['v'] = 4
        self.nota(49)
        self.assertNotIn('resetled', self.d.cola._pend)
        self.nota(49, False)
        self.ard.estado['v'] = 5
        self.nota(49)
        orden = self.d.cola._pend['resetled'][0]
        self.assertEqual(orden(), 'H')
        self.ard.ser = object()
        self.assertIsNone(orden())

    def test_learn_especifico_persistencia_y_mapa_viejo(self):
        self.m.mapa.extend(self.m._limpiar_mapa([{'c': 'n', 'num': 80, 'acc': 'uno'}]))
        self.m.aprender('blackout')
        self.nota(80, origen='Pedal')
        self.nota(80, False, origen='Pedal')
        self.assertFalse(self.d.estrobo.blackout)
        self.nota(80, origen='Otro')
        self.nota(80, origen='Pedal', canal=7)
        self.assertFalse(self.d.estrobo.blackout)
        self.nota(80, origen='Pedal')
        self.assertTrue(self.d.estrobo.blackout)
        mapa = self.m._limpiar_mapa(directo.Guardado().leer('mapa'))
        self.assertIn({'c': 'n', 'num': 80, 'acc': 'blackout', 'origen': 'Pedal', 'can': 5}, mapa)
        self.assertIn({'c': 'n', 'num': 80, 'acc': 'uno'}, mapa)

    def test_learn_cc_encoder_y_cancelacion(self):
        self.m.aprender('ajuste')
        with patch('threading.Timer.start'):
            self.d._recibir('XONE:K1', self.t, (0xb4, 21, 127))
            self.d._recibir('Otro', self.t, (0xb4, 21, 64))
        captura = self.m.aprende
        self.assertEqual(captura['vals'], [127])
        self.m._acabar_cc(captura)
        self.assertTrue(self.m._buscar('c', 4, 21, 'XONE:K1')['rel'])
        self.m.aprender('blackout')
        self.m.cancelar()
        self.assertIsNone(self.m.aprende)

    def test_feedback_reintento_canal_y_desenchufe(self):
        self.m.salida = Mock()
        self.m.salida.resumen.return_value = ['XONE:K1']
        self.m.salida.enviar.side_effect = [False, True, True]
        self.m._actualizar_luces()
        self.assertEqual(self.m.feedback, 'Reintentando')
        self.m._actualizar_luces()
        self.m._actualizar_luces()
        self.assertEqual(self.m.salida.enviar.call_count, 2)
        self.nota(12)
        self.m._actualizar_luces()
        msgs = self.m.salida.enviar.call_args.args[1]
        self.assertIn((0x95, 12, 127), msgs)
        self.assertIn((0x85, 16, 0), msgs)
        self.assertIn((0x85, 20, 0), msgs)
        self.m.salida.resumen.return_value = []
        self.m._actualizar_luces()
        self.assertFalse(self.m.shift)
        self.assertEqual(self.m.feedback, 'Sin Xone')

    def test_soltar_durante_learn_y_tras_cambio_de_mapa(self):
        self.nota(49)
        self.m.aprender('blackout')
        self.nota(49, False)
        self.assertFalse(self.m.sostenidos)
        self.m.cancelar()
        self.nota(49)
        self.m.quitar('estrobo')
        self.nota(49, False)
        self.assertFalse(self.m.sostenidos)

    def test_audio_sintetico_y_expiracion(self):
        # PCM de 12 bombos a 175 BPM, con armónico y decaimiento durante 75 ms.
        periodo = 60 / 175
        samples = array.array('h')
        for k in range(int(oido.RATE * periodo * 12)):
            t = k / oido.RATE
            fase = t % periodo
            v = math.sin(2 * math.pi * 66 * t) * math.exp(-fase * 36) if fase < 0.075 else 0
            samples.append(int(v * 20000))
        f = io.BytesIO(samples.tobytes())
        self.r.reloj = lambda: 10 + f.tell() / (2 * oido.RATE)
        self.d.oido.activo = True
        with patch.object(self.d.escenas, 'poner'):
            self.d.oido._analizar(f)
        self.assertGreaterEqual(self.d.oido.pegadas, 10)
        self.assertEqual(self.r.resumen()['fuente'], 'audio')
        self.assertAlmostEqual(self.r.bpm(), 175, delta=3)
        self.r.reloj = lambda: 30
        self.assertIsNone(self.r.bpm())

    def test_audio_no_roba_manual_link_ni_midi(self):
        self.r.poner_bpm(140)
        for _ in range(8):
            self.t += 60 / 175
            self.r.pegada_audio(self.t)
        self.assertEqual(self.r.resumen()['fuente'], 'manual')
        self.r.parar()
        self.assertEqual(self.r.resumen()['fuente'], 'audio')
        self.r.tap()
        self.t += .5
        self.r.tap()
        self.assertEqual(self.r.resumen()['fuente'], 'tap')
        self.r.link = Mock(actual='Traktor')
        self.r.link.golpe.return_value = (1, 0.4)
        self.r.link.resumen.return_value = {}
        self.assertEqual(self.r.resumen()['fuente'], 'link')
        for _ in range(50):
            self.t += .35 / 24
            self.r.recibir_midi('Traktor MIDI', self.t, (0xF8,))
        self.assertEqual(self.r.resumen()['fuente'], 'midi')
        self.assertAlmostEqual(self.r.bpm(), 60 / .35)

    def test_bancos_j_k_y_mascaras_firmware(self):
        esc = self.d.escenas
        self.assertEqual(len(esc.lista), len(directo.BANCOS) * 16)
        self.assertEqual(directo.BANCOS[9:], ['Hardcore', 'Hard techno'])
        for i in range(144, 176):
            e = esc.lista[i]
            raw = directo.ESCENAS_FABRICA[i]
            self.assertEqual(e['efectos'], raw['efectos'])
            self.assertEqual(e['nombre'], raw['nombre'])
            q = esc.ordenes(e)[-1].split()
            mascara = int.from_bytes(bytes.fromhex(q[1]), 'little')
            self.assertEqual(mascara, sum(1 << control_tiras.NOMBRES.index(x) for x in raw['efectos']))

    def test_segunda_capa_fx_y_sus_secuencias(self):
        esp = self.d.especiales
        self.assertEqual(len(esp.lista), 22)
        self.nota(15)
        self.nota(12)
        self.nota(37)  # primer pad de la segunda columna, FX18 Rebote
        self.assertIn(17, esp.resumen()['activos'])
        self.nota(12, False)
        self.nota(37, False)
        self.assertNotIn(17, esp.resumen()['activos'])
        eco = esp.lista[16]['pasos']
        self.assertEqual([i for i in range(len(eco)) if eco[i] == 'N' and (not i or eco[i-1] != 'N')],
                         [0, 3, 6, 9])
        self.assertEqual(esp.lista[18]['pasos'][-12:], 'A' * 12)
        for fx in esp.lista[16:]:
            pasos = fx['pasos']
            for k, paso in enumerate(pasos):
                f, siguiente = esp._paso(pasos, k + 0.1, (k + 0.1) / 4, len(pasos) / 4)
                self.assertEqual(f, directo.F_PASO[paso])
                self.assertGreater(siguiente, (k + 0.1) / 4)

    def test_running_status_y_sysex(self):
        lector = mandos_midi.LectorMidi()
        self.assertEqual(list(lector.leer([0x95, 48, 0xf8, 100, 48, 0])),
                         [(0xf8,), (0x95, 48, 100), (0x95, 48, 0)])
        self.assertEqual(list(lector.leer([0xf0, 0x12, 0xf7, 48, 100])), [])


if __name__ == '__main__':
    unittest.main()
