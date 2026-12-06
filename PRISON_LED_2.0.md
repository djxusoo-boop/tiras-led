# PRISON LED CONTROL 2.0

Implementación del 6 de diciembre de 2026, rama feature/prison-led-control-2.0, sobre 2b1e539.

## Uso en directo

Abrir con el lanzador habitual o con `python3 control_tiras.py`. La cabina ofrece escena actual, BPM, matriz de escenas, faders, oído, retorno MIDI y diagnóstico USB.

BLACKOUT queda enclavado hasta pulsarlo de nuevo, también al cambiar escenas. RESET LED envía negro a los 1050 LED soportados y reinicia el efecto actual. Conserva geometría, colores, límite de corriente y blackout. Requiere firmware v5. El apagón momentáneo y el estrobo originales siguen disponibles.

Para el montaje en L, configurar el número real de LED de pared en Tiras. Por ejemplo, 36 LED de pared y 114 de techo dentro de cada tira de 150. Elegir una escena de techo y una escena de paredes. La pared dispone de Martillo, Riel, Sólido, Pulso, Contratiempo y Ola, con tema y brillo propios. Sus cambios conservan la selección del techo. Ambos tramos comparten BPM, brillo maestro, blackout y límite de corriente. El pulso de la escena de techo se aplica a su tramo. La opción de seguir la escena recupera los modos históricos de pared, incluidos los vúmetros.

La pared tiene seis motores compactos específicos. La selección de los 56 efectos completos corresponde al techo. Esta distribución cabe en el Uno y permite combinar ambos tramos simultáneamente.

## Escenas combinadas y control de paredes

La captura de escenas incluye el juego, tema y brillo independiente de paredes, además de los grupos de tiras. En «Guardar aquí» se puede desmarcar «Incluir juego, colores y brillo de paredes al guardar». Los pads muestran «Pared incluida» cuando contienen esa configuración. Las escenas anteriores conservan su compatibilidad y dejan intacto el juego independiente de paredes. La geometría física y el brillo maestro siguen siendo ajustes del montaje.

Con el mapa original de Xone K1, mantener LAYER convierte el potenciómetro Pared (CC 4) en selector del juego independiente, Colores (CC 9) en selector de su tema y el primer fader (CC 16) en brillo de paredes. LAYER + pad guarda una escena combinada. MIDI Learn ofrece también las tres acciones de pared y avisa cuando un control sustituye una asignación anterior.

El primer fader requiere alcanzar el valor actual antes de tomar el control, tanto al entrar en LAYER como al volver al brillo maestro. La aplicación indica el porcentaje que hay que alcanzar. Así se evitan saltos de intensidad al cambiar de función. El brillo de pared en la web se actualiza durante el arrastre mediante la cola de órdenes agrupadas.

Seleccionar manualmente un modo histórico de pared desactiva el juego independiente. El cambio automático de color del vúmetro permanece suspendido mientras hay un juego independiente activo. Los comandos de escena se envían en orden; el protocolo no garantiza un cambio atómico de ambos tramos en el mismo fotograma.

Dos revisiones DeepSeek V4.1 Flash mediante OpenCode contrastaron el alcance de captura y la ergonomía del mapeo. Se incorporaron la indicación del tramo guardado, la recogida de faders y el aviso de sustitución en MIDI Learn. Las propuestas se verificaron con pruebas locales.

## Efectos y escenas

- Se conservan los 54 identificadores y posiciones de los efectos anteriores. Martillo y Riel se añaden al final.
- Martillo abre impactos desde el centro y alterna calles con ecos. Riel intercambia recorridos de ida y vuelta con desfase entre tiras.
- Los 56 efectos comparten el envío con redondeo de intensidad, la atención serie durante esperas y fotogramas omitidos, y la recuperación del reloj de golpe anticipado.
- Bolas usa aritmética fija en dieciseisavos de LED. Libera espacio de programa ocupado por la emulación de coma flotante.
- Los bancos J Hardcore y K Hard techno añaden 32 escenas. Los 144 lugares anteriores y las escenas personalizadas conservan sus índices.
- Los seis FX añadidos incluyen ecos a tres semicorcheas, síncopas, huecos y variación por compases. Los 16 FX originales conservan sus índices.

Se consultó DeepSeek V4.1 Flash mediante OpenCode para contrastar patrones musicales. Se incorporaron alternancia espacial, ecos a tres semicorcheas y descansos por frase tras revisarlos en el motor local.

## Xone K1 y audio

MIDI Learn conserva origen y canal del control aprendido. Los mapas antiguos sin origen mantienen su compatibilidad. Se liberan pulsaciones al desconectar un dispositivo y se conserva la acción de la pulsación original aunque el mapa cambie antes de soltarla.

El retorno luminoso se mantiene por dispositivo y canal. Reintenta envíos fallidos, apaga estados antiguos al cambiar canal y resincroniza al reconectar. SHIFT y EXIT usan sus desplazamientos especiales de nota. El mapa se contrastó con la implementación MIDI del fabricante. [Manual Xone K1](https://www.allen-heath.com/content/uploads/2023/07/XoneK1_UG_AP9694_2.pdf)

- LAYER + Apagón alterna BLACKOUT.
- LAYER + Estrobo ejecuta RESET LED.
- EXIT cambia entre escenas y FX.
- En FX, LAYER + los seis primeros pads dispara FX 17–22.
- Las acciones nuevas también se pueden aprender desde otro control.

La fuente de audio tiene su propio reloj, pierde vigencia al desaparecer las pegadas y respeta MIDI, Link y tempo manual. El análisis usa la cadencia de las muestras y una mediana de intervalos para reducir saltos. arecord solicita un búfer de 64 ms y periodos de 12 ms. Los valores reales dependen del dispositivo ALSA. El nivel vuelve a cero al perder la captura y la aplicación vuelve a buscar la tarjeta.

## Congelaciones y recuperación

Se corrigieron causas reproducibles en software.

- Al reducir la geometría, los LED que quedaban fuera conservaban su color. Ahora K y RESET LED limpian la cadena completa.
- U enviaba un estado JSON completo y marcaba guardado en cada actualización del vúmetro. U y S ahora responden OK/FIN y permanecen en RAM.
- Los fotogramas omitidos atendían solamente el botón. Ahora también atienden USB y tareas periódicas.
- Una respuesta retrasada podía mezclarse con una transacción posterior. Cada conexión tiene sus propios eventos y respuestas. Un timeout invalida toda la sesión.
- El puerto tiene límite de escritura, sondeo durante inactividad, vigilancia de telemetría y reconexión automática.
- El firmware incluye watchdog AVR de cuatro segundos. El estrobo F2 expira tras 6,5 segundos sin órdenes. F1 conserva el apagón.
- Apagar la instalación fuerza negro también con pared independiente.

Los diagnósticos muestran ida y vuelta de la última orden, antigüedad de recepción, número de órdenes, fallos, reconexiones y último motivo. La ida y vuelta incluye espera del firmware. La latencia óptica exige medir la instalación física.

## Firmware y protocolo

Firmware v5, configuración histórica EEPROM v4. Los tres valores de pared independiente se guardan en 240–242 tras dos segundos de reposo. Una comprobación de compilación impide que la lista de efectos invada ese espacio.

- H limpia y reanuda el efecto. Responde OK/FIN.
- J modo tema brillo elige pared independiente. Modos 0–6, tema 0–13, brillo 0–255. El tema 0 toma colores del techo.
- El estado añade jp, jt y jb.
- S estela y U nivel tienen respuesta corta.
- POST /api/cabina recibe {"accion":"reset"} o {"accion":"blackout","valor":true}.
- GET /api/pixeles devuelve los fotogramas del ensayo simulado.

El Uno mantiene datos en pin 6. El Mega utiliza pin 10 (PB4), elegido para mantener el envío AVR con instrucciones de puerto de un ciclo. El botón permanece en pin 2. La compilación Mega necesita ese cableado.

La estimación de consumo se vuelve conservadora cuando la pared usa una paleta diferente, para contemplar la posibilidad de blanco. El consumo real se verifica con la fuente.

## Simulador

~~~sh
python3 control_tiras.py --simular
~~~

Abre localhost:8081. Necesita un compilador C++ (g++ en Raspberry/Linux o herramientas de Xcode en macOS). Ejecuta el .ino y efectos.h reales en un subproceso, adaptando EEPROM, reloj, puerto serie y salida de píxeles. La web muestra los colores después de gamma, blackout, limitación y orden del cable.

El ensayo usa copias temporales de directo.json y zonas.json, EEPROM privada, HTTP local y MIDI/Link/audio inertes. Al reconectar el subproceso dentro del mismo ensayo se conserva su EEPROM temporal.

Los tiempos corresponden al ordenador anfitrión. La generación eléctrica WS2812, el coste AVR, el watchdog del microcontrolador y la respuesta USB física requieren prueba en placa.

## Verificación reproducible

~~~sh
python3 -m unittest discover -s tests -v
c++ -std=c++14 -O1 -g -fsanitize=address,undefined tests/motor_efectos.cpp -o /tmp/prison-led-motor
/tmp/prison-led-motor
arduino-cli compile --fqbn arduino:avr:uno \
  --build-property compiler.c.extra_flags=-mcall-prologues \
  --build-property compiler.cpp.extra_flags=-mcall-prologues tiras_control
arduino-cli compile --fqbn arduino:avr:mega \
  --build-property compiler.c.extra_flags=-mcall-prologues \
  --build-property compiler.cpp.extra_flags=-mcall-prologues tiras_control
~~~

Las pruebas cubren todos los efectos sobre seis geometrías, 256 fotogramas por efecto y montaje, 86 016 fotogramas en total, con comprobación ASan/UBSan. Se incluyen geometrías mínimas y el máximo de 1050 LED, todos los órdenes de color, inversión, escenas independientes, brillo, apagado, blackout, reset, persistencia y recuperación después de matar el proceso. Las pruebas de transporte verifican rechazo de sesiones antiguas y timeout. Las de HTTP recorren la aplicación completa y comprueban que los ajustes originales conservan su hash.

Las pruebas MIDI usan mensajes aislados. El audio se prueba con PCM sintético de 175 BPM. La revisión de navegador se realiza contra el modo simulado.

## Raspberry Pi

El instalador comprueba que las dos páginas web estén presentes e instala alsa-utils cuando falta arecord. Se conservan los grupos dialout/audio, el reinicio systemd y la configuración MIDI. La copia excluye .git, builds y artefactos de pruebas. Los cambios se comprobaron sintácticamente en macOS. La instalación real del servicio queda pendiente.

## Pendiente en la instalación física

Comprobar el firmware v5 en la placa identificada, incluida la recuperación del watchdog con su bootloader. El Uno tiene poco margen de flash y 461 bytes libres para pila y variables locales tras los globales. La prueba de escritorio detecta accesos inválidos, pero el máximo de pila AVR se debe observar en pl durante una sesión prolongada.

Probar K1 real y sus tres colores, Audio 6 con música hardcore/hard techno, desfase óptico y selección de entrada, desconexión USB, retorno de alimentación, apagón durante reconexión, temperaturas y consumo. Al reiniciar físicamente, el firmware carga la EEPROM y el host vuelve a imponer el blackout de la sesión cuando recupera comunicación. Puede existir una ventana de luz durante ese arranque.

Los binarios compilados se encuentran localmente en build/uno y build/mega. La grabación en placa y el despliegue en Raspberry requieren identificar el equipo y realizar la prueba física.

## Resultado de esta revisión

28 pruebas automatizadas superadas. La ampliación del mapeo se comprobó también en navegador, guardando una escena combinada en el simulador. El firmware no cambia en esta ampliación. Compilación Uno de 31 994 bytes de flash y 1587 bytes globales. Compilación Mega de 33 582 bytes de flash y 1587 bytes globales. Verificación de efectos con ASan/UBSan superada.

En Chrome se comprobó entrada en BLACKOUT, RESET conservando el apagón, salida del apagón, configuración de pared de 36 LED, Riel y paleta Fuego independientes, cambio al banco Hardcore y escena Doble maza, y activación de MIDI Learn. Se revisó la vista de escritorio a 1440 × 1000 y móvil a 390 × 844. Las capturas locales están en output/playwright.
