"""Efectos especiales a ritmo de la música (Traktor o TAP), encima de lo que dibuja el Arduino.

Cada efecto es una tira de pasos de semicorchea (16 por compás de 4 golpes):
    N = normal (se ve el efecto de colores)    A = apagón    E = estrobo (4 destellos por golpe)
Solo se apaga o se corta la luz: nunca se enciende más (no gasta más corriente) y no se guarda
nada en el Arduino.

tipo:
    mantener  suena mientras mantienes el botón; se repite siempre en fase con el compás
    disparo   un toque: suena una vez en su sitio del compás y vuelve solo
    subida    un toque: varios compases que van a más y acaban justo en un uno (pulsar otra vez: se quita)
velocidad (subidas): las animaciones se aceleran golpe a golpe hasta esas veces su velocidad
    (1.6 = un 60 % más rápido) y vuelven a la suya justo en el uno. Si mueves la velocidad o pones una escena
    mientras tanto, se queda la tuya.
empieza (para disparo y subida), en golpes desde el siguiente uno:
    0   empieza en el siguiente uno (si lo pulsas en el primer medio golpe, cuenta este uno)
    -1  empieza un golpe antes del uno; 'antes' = acaba justo en el siguiente uno

Ideas de partida de los agentes de DeepSeek (pulso, tijera, motor, cadera, ametralladora, subidas
que acaban en negro y revientan en el uno), ajustadas a mano.
"""


def _c(*golpes):
    """Un compás con los 4 golpes dados (4 pasos cada uno)."""
    assert len(golpes) == 4 and all(len(g) == 4 for g in golpes)
    return ''.join(golpes)


def _veces(compas, n):
    return compas * n


ESPECIALES = [
    # ---- fila 1: para mantener, lo básico ----
    {'nombre': 'Pulso', 'tipo': 'mantener',
     'desc': 'Un corte de estrobo en cada golpe',
     'pasos': _c('ENNN', 'ENNN', 'ENNN', 'ENNN')},
    {'nombre': 'Tijera', 'tipo': 'mantener',
     'desc': 'Corte a contratiempo, entre golpe y golpe (house)',
     'pasos': _c('NNEN', 'NNEN', 'NNEN', 'NNEN')},
    {'nombre': 'Corcheas', 'tipo': 'mantener',
     'desc': 'Enciende y apaga a corcheas',
     'pasos': _c('NNAA', 'NNAA', 'NNAA', 'NNAA')},
    {'nombre': 'Motor', 'tipo': 'mantener',
     'desc': 'Un compás a semicorcheas de negro y otro de estrobo (techno)',
     'pasos': _c('NANA', 'NANA', 'NANA', 'NANA') + _c('NENE', 'NENE', 'NENE', 'NENE')},

    # ---- fila 2: para mantener, estilos ----
    {'nombre': 'Cadera', 'tipo': 'mantener',
     'desc': 'Rebote en la última semicorchea de cada golpe (reggaetón)',
     'pasos': _c('NNNA', 'NNNA', 'NNNA', 'NNNA')},
    {'nombre': 'Dembow', 'tipo': 'mantener',
     'desc': 'Luz en el bombo y estrobo en la caja del dembow',
     'pasos': _c('NAAE', 'NAEA', 'NAAE', 'NAEA')},
    {'nombre': 'Tresillo', 'tipo': 'mantener',
     'desc': 'Tres, tres y dos: golpes de luz latinos y afro',
     'pasos': _c('NAAN', 'AANA', 'NAAN', 'AANA')},
    {'nombre': 'Trance', 'tipo': 'mantener',
     'desc': 'Puerta de trance a semicorcheas',
     'pasos': _c('NANN', 'ANNA', 'NANN', 'ANNA')},

    # ---- fila 3: un toque, golpes en su sitio ----
    {'nombre': 'Hueco', 'tipo': 'disparo', 'empieza': 'antes',
     'desc': 'Negro en el último golpe: la luz vuelve justo en el uno',
     'pasos': 'AAAA'},
    {'nombre': 'Impacto', 'tipo': 'disparo', 'empieza': 0,
     'desc': 'Estrobo en el primer golpe del siguiente compás',
     'pasos': 'EEEE'},
    {'nombre': 'Drop', 'tipo': 'disparo', 'empieza': -1,
     'desc': 'Hueco en el último golpe y estrobo en el uno',
     'pasos': 'AAAA' + 'EEEE'},
    {'nombre': 'Ametralla', 'tipo': 'disparo', 'empieza': 'antes',
     'desc': 'Ametralladora de estrobo y negro en los dos últimos golpes',
     'pasos': _c('NNNN', 'NNNN', 'EAEA', 'EAEA')},

    # ---- fila 4: un toque, redoble y subidas que acaban en el uno ----
    {'nombre': 'Redoble', 'tipo': 'disparo', 'empieza': 'antes',
     'desc': 'Un compás que se acelera y acaba en el uno',
     'pasos': _c('NNAA', 'NNAA', 'NANA', 'EEEE')},
    {'nombre': 'Subida 4', 'tipo': 'subida', 'empieza': 0, 'velocidad': 1.5,
     'desc': '4 compases a más: golpes, corcheas, semicorcheas, estrobo y negro antes del uno',
     'pasos': _c('ENNN', 'ENNN', 'ENNN', 'ENNN') + _c('ENEN', 'ENEN', 'ENEN', 'ENEN')
              + _c('NANA', 'NANA', 'NANA', 'NANA') + _c('EEEE', 'EEEE', 'EEEE', 'AAAA')},
    {'nombre': 'Subida 8', 'tipo': 'subida', 'empieza': 0, 'velocidad': 1.6,
     'desc': '8 compases a más, para house y techno',
     'pasos': _veces(_c('ENNN', 'ENNN', 'ENNN', 'ENNN'), 2) + _veces(_c('ENEN', 'ENEN', 'ENEN', 'ENEN'), 2)
              + _veces(_c('NANA', 'NANA', 'NANA', 'NANA'), 2) + _c('EAEA', 'EAEA', 'EAEA', 'EAEA')
              + _c('EEEE', 'EEEE', 'EEEE', 'AAAA')},
    {'nombre': 'Subida 16', 'tipo': 'subida', 'empieza': 0, 'velocidad': 1.8,
     'desc': '16 compases a más, para trance y subidas largas',
     'pasos': _veces(_c('ENNN', 'NNNN', 'ENNN', 'NNNN'), 4) + _veces(_c('ENNN', 'ENNN', 'ENNN', 'ENNN'), 4)
              + _veces(_c('ENEN', 'ENEN', 'ENEN', 'ENEN'), 3) + _veces(_c('NANA', 'NANA', 'NANA', 'NANA'), 3)
              + _c('EAEA', 'EAEA', 'EAEA', 'EAEA') + _c('EEEE', 'EEEE', 'EEEE', 'AAAA')},
]

for _e in ESPECIALES:
    assert set(_e['pasos']) <= set('NAE') and len(_e['pasos']) % 4 == 0, _e['nombre']
    assert _e['tipo'] in ('mantener', 'disparo', 'subida'), _e['nombre']
    assert _e['tipo'] != 'mantener' or len(_e['pasos']) % 16 == 0, _e['nombre']
    assert len(_e['nombre']) <= 10, _e['nombre']
assert len(ESPECIALES) == 16
