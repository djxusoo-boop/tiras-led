// =====================================================================
//  TIRAS LED CON APP  -  Arduino Uno
//
//  54 efectos (10 de ellos al ritmo de la musica) para tiras LED paralelas empalmadas en serie (hasta 8 tiras y
//  1050 LED, p. ej. 7 x 150), repartidas en zonas (paredes, techo...), con un tramo de pared
//  que puede ir por su cuenta (tiras en L), y control desde el movil o el Mac con la app (control_tiras.py).
//
//  OJO: no cabe compilado normal. Hay que compilarlo con -mcall-prologues (lo hace
//  «Subir programa al Arduino.command»):
//    arduino-cli compile --fqbn arduino:avr:uno --build-property compiler.c.extra_flags=-mcall-prologues
//                        --build-property compiler.cpp.extra_flags=-mcall-prologues tiras_control
//
//  Conexion:  pin 6 -> DI de la primera tira.   GND del Arduino al GND de la fuente.
//             BI de la primera tira -> GND.      USB al Mac (o a una Raspberry) para la app.
//  Boton OPCIONAL entre el pin 2 y GND:
//     pulsacion corta -> siguiente efecto
//     mantener 1,5 s  -> cambia entre "solo azul" y los colores de antes
//
//  Todo lo que se cambia en la app (efectos, colores, tiras...) se guarda en
//  el Arduino y sigue igual aunque se desenchufe.
//
//  Como habla con la app (puerto serie a 115200):
//    la app envia '@'; el Arduino, al acabar de enviar la imagen a las tiras,
//    contesta "!"; la app envia una linea con la orden y el Arduino contesta
//    con unas lineas y "FIN". Los avisos sueltos del Arduino empiezan por '#'.
//    ?            estado (JSON)
//    L            lista de efectos: n|seg|dur|colores|vel|en la lista
//                 (los nombres los saca control_tiras.py de efectos.h)
//    O 0/1        apagar / encender
//    B n          brillo 1-255
//    V n          velocidad 20-200 %
//    D n          segundos por efecto (0 = los de cada efecto)
//    I n          limite de corriente en amperios (0 = sin limite)
//    M n          como se eligen: 0 al azar, 1 en orden, 2 fijo
//    E n          poner ya el efecto n
//    N            siguiente efecto
//    T n          colores: 0 al azar, 1-13 tema, 14 personalizados, 15 solo azul
//    C rrggbb x4  colores personalizados
//    A n 0/1      quitar / poner el efecto n en la lista (n = 255: todos)
//    X n d c v    ajustes de un efecto: segundos (0 = general), colores
//                 (0 = general, 1-15 como T, 16 = al azar), velocidad (0 = general)
//    K nt nl rev orden p0 .. p7
//                 tiras: cuantas (1-8), LED por tira (nt x nl <= 1050), cuales van
//                 al reves (bits), orden de color (0 GRB 1 RGB 2 BRG 3 RBG 4 GBR 5 BGR)
//                 y columna en la que esta cada tira del cable
//    Z modo z0 .. z7
//                 zonas: como juegan (0 todas juntas, 1 por turnos, 2 iguales,
//                 3 al reves, 4 ambiente) y zona (0-2) de cada tira del cable
//    W pared modo sentido
//                 pared y techo: LED de pared al inicio de cada tira (0 = no hay pared aparte),
//                 que hace la pared (0 sigue al efecto: tira entera, 1 vumetro, 2 pulso,
//                 3 reflejo del techo, 4 luz de fondo, 5 estrobo, 6 apagada) y sentido de
//                 los efectos (1 = al reves: salen del final de la tira y van hacia la pared)
//    P n          prueba: 0 ninguna, 1 identificar, 2 barra, 3 recorrido, 4 colores, 5 blanco,
//                 6 pared y techo (pared en rojo, techo en azul, la esquina en blanco)
//    R            volver a los ajustes de fabrica
//  Ritmo de la musica (Traktor, TAP...; lo manda control_tiras.py):
//    G ms n falta golpe: ms por golpe, numero del siguiente golpe (0-255, n & 3 = 0 es
//                 "el uno") y ms que faltan para el. "G 0" = ya no hay musica.
//                 Si deja de llegar, a los 16 golpes se para solo. Contesta solo "OK".
//    Y pulso frase sigue
//                 pulso en cada golpe (0-255, 0 = nada), cambiar de efecto justo antes
//                 de cada frase de 1/2/4/8/16/32 compases (0 = por segundos) y si la
//                 velocidad sigue al ritmo (0/1; 120 BPM = la velocidad puesta)
//    F n          0 normal, 1 apagon (negro), 2 estrobo; no se guarda. Contesta "OK".
//    Q lista tema zonas modo efecto [pared sentido]
//                 escena de una vez: efectos en la lista (16 cifras hex, como "a" del
//                 estado), colores (como T), modo de las zonas (como Z), modo (como M),
//                 efecto con el que empezar (255 = el que toque) y, si van, que hace la
//                 pared y el sentido (como W)
//  Avisos: "#m real pedido" cada 2 s = mA que gasta (como mucho) y los que gastaria
//  sin el limite de corriente.
// =====================================================================
#include <EEPROM.h>
#ifdef __AVR__
#include <avr/wdt.h>
#endif
#include "efectos.h"

#define VERSION_FW 5
#define PIN_BOTON  2
#define FRAME_MS   30          // ritmo a velocidad 100 %: ~33 imagenes por segundo

// Pin de datos: pin 6 del Uno = PORTD bit 6
#if defined(__AVR_ATmega2560__)
#define DATOS_PORT PORTB
#define DATOS_DDR DDRB
#define DATOS_BIT 4
#else
#define DATOS_PORT PORTD
#define DATOS_DDR  DDRD
#define DATOS_BIT  6
#endif

// ========================== ajustes guardados ==========================
struct Config {
  uint8_t marca, version;
  uint8_t on, modo, fijo, tema, temaPrevio;
  uint8_t brillo, vel, dur, lim;
  uint8_t nt, nl, rev, orden;
  uint8_t pos[5];                 // columna de las tiras 1-5 del cable
  uint8_t pers[4][3];
  uint8_t act[6];
  // --- desde la version 2 (se anade al final: los ajustes de antes se conservan) ---
  uint8_t pos2[MAX_TIRAS - 5];    // columna de las tiras 6-8
  uint8_t zona[MAX_TIRAS];        // zona de cada tira (0-2)
  uint8_t zmodo;                  // como juegan las zonas
  // --- desde la version 3 ---
  uint8_t pulso;                  // pulso en cada golpe de la musica (0 = nada)
  uint8_t frase;                  // cambiar de efecto en frases de n compases (0 = por segundos)
  uint8_t velRitmo;               // la velocidad sigue al ritmo de la musica
  uint8_t act2[2];                // efectos 48-63 en la lista (act solo llega al 47)
  // --- desde la version 4 ---
  uint8_t pared;                  // LED de pared al inicio de cada tira (0 = no hay pared aparte)
  uint8_t mpared;                 // que hace la pared (P_SIGUE .. P_APAGADA, en efectos.h)
  uint8_t sentido;                // 1 = los efectos van al reves (desde el final, hacia la pared)
};
struct AjusteEf { uint8_t dur, tema, vel; };

#define MARCA       0xA7
#define VERSION_CFG 4
#define EE_CFG      0
#define EE_EF       64        // 3 bytes por efecto: segundos, colores, velocidad
static_assert(sizeof(Config) <= EE_EF, "Config no cabe antes de los ajustes de los efectos");
static_assert(EE_EF + NUM_EF * 3 <= 240, "Los ajustes invaden la escena de pared");
static_assert(NUM_EF <= 64, "como mucho 64 efectos (act + act2)");

const uint8_t PERS_DEF[4][3] PROGMEM = {{0, 0, 255}, {0, 0x50, 255}, {0, 255, 255}, {255, 255, 255}};

#ifdef __AVR__
void watchdogInicio() __attribute__((naked, section(".init3"), used));
void watchdogInicio() { MCUSR = 0; wdt_disable(); }
#endif

Config cfg;
uint8_t &posTira(uint8_t q) { return q < 5 ? cfg.pos[q] : cfg.pos2[q - 5]; }
bool guardarPendiente = false;
unsigned long tCambio = 0;

// estado del programa
uint8_t efActual = 0, durEf = 0, velEf = 100, temaEf = 0;
int8_t pedido = -1;              // efecto pedido desde la app
bool siguientePedido = false;    // "siguiente" (app o boton)
uint8_t prueba = 0;              // prueba de tiras en marcha
bool avisar = false;             // enviar el estado a la app tras la proxima imagen
uint8_t jugados[8];              // efectos que ya han salido en esta vuelta (modo al azar)

uint8_t periodo = FRAME_MS;      // ms por imagen (segun la velocidad)
unsigned long reloj = 0;
uint16_t maAhora = 0, maPico = 0, maPedidoPico = 0;
unsigned long tInforme = 0;
char lin[48];
char *cur;

// ====================== envio a las tiras (WS2812/WS2813) ======================
// Tiempos exactos en ensamblador (16 MHz, 1 ciclo = 62,5 ns):
//   bit 0: alto 6 ciclos (375 ns)   bit 1: alto 13 ciclos (812 ns)   periodo ~1,25 us
#ifdef PRISON_SIMULADOR
inline void enviarByte(uint8_t b) { simByte(b); }
#else
static inline void enviarByte(uint8_t b) __attribute__((always_inline));
static inline void enviarByte(uint8_t b) {
  uint8_t cnt;
  asm volatile(
    "ldi  %[cnt], 8        \n\t"
    "1:                    \n\t"
    "sbi  %[port], %[bit]  \n\t"   // sube la linea
    "nop                   \n\t"
    "nop                   \n\t"
    "nop                   \n\t"
    "sbrs %[b], 7          \n\t"   // si el bit es 1, no bajes todavia
    "cbi  %[port], %[bit]  \n\t"   // bit 0: baja pronto
    "rjmp .+0              \n\t"
    "rjmp .+0              \n\t"
    "nop                   \n\t"
    "lsl  %[b]             \n\t"
    "cbi  %[port], %[bit]  \n\t"   // bit 1: baja tarde
    "rjmp .+0              \n\t"
    "dec  %[cnt]           \n\t"
    "brne 1b               \n\t"
    : [b] "+r" (b), [cnt] "=&d" (cnt)
    : [port] "I" (_SFR_IO_ADDR(DATOS_PORT)), [bit] "I" (DATOS_BIT)
  );
}

#endif

// Mientras se envian datos las interrupciones estan paradas y millis() no avanza.
// El Timer1 sigue contando por hardware: con el se mide el tiempo perdido y se suma.
unsigned long msExtra = 0;
uint16_t usSobra = 0;
unsigned long ahora() { return millis() + msExtra; }

// ============================ ritmo de la musica ============================
// La app manda cada golpe (G) un poco antes de que llegue y aqui se marca en la
// imagen que toca. Sin musica, el Arduino lleva su propio ritmo para los efectos.
uint16_t msBeat = 0;             // ms por golpe de la musica (0 = no hay musica)
unsigned long tProx = 0;         // cuando toca el siguiente golpe
unsigned long tGolpe = 0;        // cuando fue el ultimo
uint8_t nProx = 0;               // numero del siguiente golpe
uint8_t sinNoticias = 0;         // golpes seguidos sin saber nada de la app
uint8_t golpesEf = 0;            // golpes desde que empezo el efecto
unsigned long ultimaOrden = 0;
uint8_t extra = 0;               // 0 normal, 1 apagon, 2 estrobo
#define ADELANTO 10              // ms que tarda una imagen en llegar a las tiras

uint16_t msGolpe() { return msBeat ? msBeat : 50000U / velEf; }   // sin musica: 120 BPM a velocidad 100 %

uint8_t faseGolpe() {
  uint16_t p = msGolpe();
  long d = (long)(ahora() - tGolpe);
  if (d < 0) return 0;   // imagen anticipada para que el golpe llegue al final del cable
  return d >= p ? 255 : (uint8_t)((d << 8) / p);
}

void ponerPeriodo() {            // ms por imagen segun la velocidad (y el ritmo, si se ha pedido)
  uint16_t v = velEf;
  if (cfg.velRitmo && msBeat) v = (uint32_t)v * 500 / msBeat;
  periodo = 3000 / (v < 20 ? 20 : (v > 250 ? 250 : v));
}

void ritmo() {                   // en cada imagen
  unsigned long t = ahora();
  golpe = (long)(t + ADELANTO - tProx) >= 0;
  if (!golpe) return;
  nGolpe = nProx++;
  tGolpe = tProx;
  tProx += msGolpe();
  if ((long)(t - tProx) >= 0) tProx = t + msGolpe();     // venia muy atrasado: no recupera golpes
  if (golpesEf < 255) golpesEf++;
  if (msBeat && ++sinNoticias > 16) { msBeat = 0; ponerPeriodo(); }   // la app ya no manda el ritmo
}

// El efecto acaba al pasar sus segundos. Con musica y "frase", acaba justo antes del
// primer golpe de la frase (lo que dura el fundido): el siguiente empieza en "el uno".
bool sigue() {
  if (saltar) return false;
  if (msBeat && cfg.frase && cfg.modo != 2 && !prueba)
    return golpesEf < 4 || (nProx & (cfg.frase * 4 - 1)) || (long)(tProx - ahora()) > 10L * periodo;
  return (long)(ahora() - finEf) < 0;
}

// canal (0 R, 1 G, 2 B) que va en cada uno de los 3 bytes de cada LED
const uint8_t ORDENES[6][3] PROGMEM = {{1, 0, 2}, {0, 1, 2}, {2, 0, 1}, {0, 2, 1}, {1, 2, 0}, {2, 1, 0}};
uint8_t PALFP[16];    // la de la pared con vumetro de color (igual que PALF)
// Curva de luz (gamma 1,7): mas contraste, negros mas negros y estelas que se apagan con gracia
const uint8_t GAMMA[64] PROGMEM = {0,1,1,1,2,3,5,6,8,9,11,13,15,17,20,22,25,28,30,33,36,39,43,46,49,53,57,60,64,68,72,76,81,85,89,94,98,103,108,113,118,123,128,133,139,144,149,155,161,166,172,178,184,190,196,202,209,215,222,228,235,241,248,255};
uint8_t PALF[16];     // paleta ya ordenada para el cable y con el brillo (4 bytes por color, el 4o sin uso)

void enviarTodo() {
  // --- consumo aproximado (y limitador de corriente) ---
  uint32_t suma[4] = {0, 0, 0, 0};
  uint16_t total = (uint16_t)nTiras * nLT;
  for (uint16_t i = 0; i < total; i++) { uint8_t x = mem[i]; suma[x >> 6] += x & 63; }
  uint32_t acc = 0;
  for (uint8_t c = 0; c < 4; c++) acc += suma[c] * ((uint16_t)PAL[c][0] + PAL[c][1] + PAL[c][2]);
  // Las paletas de pared pueden tener más blanco que las del techo.
  if (nPared && (temaPared || ES_VU)) {
    acc = 0;
    for (uint8_t c = 0; c < 4; c++) acc += suma[c] * 765UL;
  }
  uint8_t br = cfg.brillo;
  if ((!cfg.on && !prueba) || extra == 1 || (extra == 2 && (faseGolpe() & 32))) br = 0;   // apagon / estrobo (4 por golpe)
  uint32_t ma = (acc >> 8) * br / 800;      // ~20 mA por color de cada LED a tope
  uint16_t reposo = total;                  // ~1 mA por LED aunque este apagado
  uint16_t sinLimite = ma + reposo;         // lo que gastaria sin limite
  if (sinLimite > maPedidoPico) maPedidoPico = sinLimite;
  if (cfg.lim) {
    uint32_t tope = (uint32_t)cfg.lim * 1000;
    tope = tope > reposo + 200UL ? tope - reposo : 200;
    if (ma > tope) { br = (uint32_t)br * tope / ma; if (!br) br = 1; ma = tope; }
  }
  maAhora = ma + reposo;
  if (maAhora > maPico) maPico = maAhora;
  uint8_t brTecho = br;
  if (cfg.pulso) {                          // pulso (flash): a tope en el golpe y baja hasta el siguiente; sin musica, con el reloj propio
    uint8_t caida = cuad(255 - faseGolpe());
    brTecho = (uint16_t)brTecho * (uint8_t)(255 - cfg.pulso + ((uint16_t)cfg.pulso * caida >> 8)) >> 8;
  }
  uint16_t m = (uint16_t)br + 1;
  for (uint8_t k = 0; k < 3; k++) {
    uint8_t canal = pgm_read_byte(&ORDENES[cfg.orden][k]);
    for (uint8_t c = 0; c < 4; c++) PALF[c * 4 + k] = (PAL[c][canal] * ((uint16_t)brTecho + 1)) >> 8;
    if (escenaPared && !prueba) {
      for (uint8_t c = 0; c < 4; c++) {
        uint32_t color = temaPared ? pgm_read_dword(&TEMAS[temaPared - 1][c]) : 0;
        uint8_t canalValor = temaPared ? color >> ((2 - canal) * 8) : PAL[c][canal];
        PALFP[c * 4 + k] = (canalValor * m) >> 8;
      }
    } else if (ES_VU && !prueba)           // la pared con sus propios colores
      for (uint8_t c = 0; c < 4; c++) PALFP[c * 4 + k] = (pgm_read_byte(&VU_COL[modoPared - P_VU0][c * 3 + canal]) * m) >> 8;
  }
  const uint8_t *palPared = ((escenaPared || ES_VU) && !prueba) ? PALFP : PALF;

  // --- envio: las tiras en el orden del cable ---
  // Cada tira en dos tramos: la pared (los nPared primeros LED desde el inicio) y el lienzo
  // (el resto; al reves si lienzoInv). Sin pared aparte, el primero no tiene LED.
  uint16_t t0 = TCNT1;
  uint8_t sreg = SREG;
  cli();
  for (uint8_t q = 0; q < nTiras; q++) {
    bool r = (revMask >> q) & 1;                    // tira montada al reves: el lienzo sale antes
    for (uint8_t k = 0; k < 2; k++) {
      bool lienzo = (k == 0) == r;
      uint8_t n = lienzo ? nL : nPared;
      if (!n) continue;
      const uint8_t *p = tiraMem(q) + (lienzo ? nPared : 0);
      int8_t paso = 1;
      if (lienzo ? r != lienzoInv : r) { p += n - 1; paso = -1; }
      for (uint8_t j = 0; j < n; j++) {
        // calculos minimos entre LED y LED (la linea no debe quedarse baja mucho rato)
        uint8_t x = *p; p += paso;
        const uint8_t *c = (lienzo ? PALF : palPared) + (__builtin_avr_swap(x) & 0x0C);   // color = 2 bits altos (x4)
        uint8_t v = pgm_read_byte(&GAMMA[x & 63]);              // intensidad 0-255 con la curva
        uint8_t b0 = ((uint16_t)c[0] * v + 128) >> 8;
        uint8_t b1 = ((uint16_t)c[1] * v + 128) >> 8;
        uint8_t b2 = ((uint16_t)c[2] * v + 128) >> 8;
        enviarByte(b0); enviarByte(b1); enviarByte(b2);
      }
    }
  }
  SREG = sreg;
#ifdef PRISON_SIMULADOR
  simImagen(nTiras, nLT, cfg.orden);
#endif
  uint32_t us = (uint32_t)(uint16_t)(TCNT1 - t0) * 64 + usSobra;   // 1 tic = 64 us
  if (us > 1024) us -= 1024;   // millis() ya recupera ~1 ms al volver las interrupciones
  msExtra += us / 1000;
  usSobra = us % 1000;
  delayMicroseconds(300);      // pausa para que la tira "acepte" la imagen
}

// Una cadena WS2812 conserva su último valor hasta recibir otro fotograma.
// Enviar ceros hasta el último LED soportado también recupera colas huérfanas.
void limpiarCable() {
  uint8_t sreg = SREG;
  cli();
  for (uint16_t i = 0; i < MAX_PUNTOS * 3; i++) enviarByte(0);
  SREG = sreg;
  delayMicroseconds(300);
#ifdef PRISON_SIMULADOR
  simNegro();
#endif
}

// ============================ ajustes ============================
uint8_t limitar(long v, uint8_t a, uint8_t b) { return v < a ? a : (v > b ? b : (uint8_t)v); }

void cambio() { guardarPendiente = true; tCambio = ahora(); }

uint8_t &actByte(uint8_t k) { return k < 6 ? cfg.act[k] : cfg.act2[k - 6]; }
bool activo(uint8_t n) { return (actByte(n >> 3) >> (n & 7)) & 1; }
void ponerActivo(uint8_t n, bool v) {
  uint8_t &b = actByte(n >> 3);
  if (v) b |= 1 << (n & 7);
  else b &= ~(1 << (n & 7));
}
uint8_t contarActivos() {
  uint8_t k = 0;
  for (uint8_t n = 0; n < NUM_EF; n++) if (activo(n)) k++;
  return k;
}

void leerAjuste(uint8_t n, AjusteEf &a) {
  uint16_t d = EE_EF + n * 3;
  a.dur = EEPROM.read(d); a.tema = EEPROM.read(d + 1); a.vel = EEPROM.read(d + 2);
  if (a.dur > 250) a.dur = 0;
  if (a.tema > 16) a.tema = 0;
  if (a.vel && (a.vel < 20 || a.vel > 200)) a.vel = 0;
}
void guardarAjuste(uint8_t n, const AjusteEf &a) {
  uint16_t d = EE_EF + n * 3;
  EEPROM.update(d, a.dur); EEPROM.update(d + 1, a.tema); EEPROM.update(d + 2, a.vel);
}

void porDefecto() {
  escenaPared = temaPared = 0; brilloPared = 255;
  memset(&cfg, 0, sizeof(cfg));
  cfg.marca = MARCA; cfg.version = VERSION_CFG;
  cfg.on = 1;
  cfg.brillo = 120; cfg.vel = 100;
  cfg.nt = 5; cfg.nl = 150; cfg.rev = 0x0A;        // 5 tiras de 5 m en zigzag
  for (uint8_t q = 0; q < MAX_TIRAS; q++) posTira(q) = q;   // zonas: todas en la 0, juntas
  memcpy_P(cfg.pers, PERS_DEF, sizeof(cfg.pers));
  memset(cfg.act, 0xFF, sizeof(cfg.act));
  memset(cfg.act2, 0xFF, sizeof(cfg.act2));
  for (uint16_t d = EE_EF; d < EE_EF + 3 * NUM_EF; d++) EEPROM.update(d, 0);
}

void validar() {
  cfg.on = cfg.on ? 1 : 0;
  if (cfg.modo > 2) cfg.modo = 0;
  if (cfg.fijo >= NUM_EF) cfg.fijo = 0;
  if (cfg.tema > 15) cfg.tema = 0;
  if (cfg.temaPrevio > 14) cfg.temaPrevio = 0;
  if (!cfg.brillo) cfg.brillo = 1;
  cfg.vel = limitar(cfg.vel, 20, 250);
  if (cfg.dur > 250) cfg.dur = 250;
  if (cfg.lim > 40) cfg.lim = 40;
  cfg.nt = limitar(cfg.nt, 1, MAX_TIRAS);
  cfg.nl = limitar(cfg.nl, 1, MAX_LEDS);
  if ((uint16_t)cfg.nt * cfg.nl > MAX_PUNTOS) cfg.nl = MAX_PUNTOS / cfg.nt;
  cfg.rev &= (uint8_t)((1 << cfg.nt) - 1);
  if (cfg.orden > 5) cfg.orden = 0;
  uint8_t visto = 0; bool ok = true;              // cada columna solo una vez
  for (uint8_t q = 0; q < cfg.nt; q++) {
    uint8_t c = posTira(q);
    if (c >= cfg.nt || ((visto >> c) & 1)) { ok = false; break; }
    visto |= 1 << c;
  }
  for (uint8_t q = 0; q < MAX_TIRAS; q++) {
    if (!ok || q >= cfg.nt) posTira(q) = q;
    if (cfg.zona[q] >= ZONAS) cfg.zona[q] = 0;
  }
  if (cfg.zmodo > Z_AMBIENTE) cfg.zmodo = Z_JUNTAS;
  if (cfg.frase > 32 || (cfg.frase & (cfg.frase - 1))) cfg.frase = 0;   // 1, 2, 4, 8, 16 o 32
  cfg.velRitmo = cfg.velRitmo ? 1 : 0;
  if (cfg.pared + 8 > cfg.nl) cfg.pared = 0;      // al techo le quedan al menos 8 LED
  if (cfg.mpared >= P_MODOS) cfg.mpared = P_SIGUE;
  cfg.sentido = cfg.sentido ? 1 : 0;
}

void cargar() {
  EEPROM.get(EE_CFG, cfg);
  if (cfg.marca != MARCA || cfg.version < 1 || cfg.version > VERSION_CFG) porDefecto();
  else if (cfg.version < VERSION_CFG) {           // de versiones anteriores: se conserva todo
    if (cfg.version == 1) {
      for (uint8_t q = 5; q < MAX_TIRAS; q++) posTira(q) = q;
      memset(cfg.zona, 0, sizeof(cfg.zona));
      cfg.zmodo = Z_JUNTAS;
    }
    if (cfg.version < 3) {
      cfg.pulso = 0; cfg.frase = 0; cfg.velRitmo = 0;
      memset(cfg.act2, 0xFF, sizeof(cfg.act2));  // los efectos nuevos, en la lista
    }
    cfg.pared = 0; cfg.mpared = P_SIGUE; cfg.sentido = 0;   // sin pared aparte, como antes
    cfg.version = VERSION_CFG;
  }
  escenaPared = EEPROM.read(240);
  temaPared = EEPROM.read(241);
  brilloPared = EEPROM.read(242);
  if (escenaPared > 6 || temaPared > 13) { escenaPared = temaPared = 0; brilloPared = 255; }
  validar();
  EEPROM.put(EE_CFG, cfg);                        // solo escribe lo que cambia
}

void aplicarTiras() {
  nTiras = cfg.nt; nLT = cfg.nl;
  revMask = cfg.rev;
  for (uint8_t q = 0; q < MAX_TIRAS; q++) { posCol[q] = posTira(q); zonaDe[q] = cfg.zona[q]; }
  modoZonas = cfg.zmodo;
  limpiar();
  montarLienzo(255);
}

// zona para el siguiente efecto (255 = todas juntas)
uint8_t turnoZona = ZONAS - 1;
uint8_t zonaPara() {
  uint8_t m = zonasConTiras();
  if (modoZonas == Z_JUNTAS || !(m & (m - 1))) return 255;     // una sola zona con tiras
  if (modoZonas != Z_TURNOS) { uint8_t z = 0; while (!((m >> z) & 1)) z++; return z; }   // la primera
  do turnoZona = (turnoZona + 1) % ZONAS; while (!((m >> turnoZona) & 1));
  return turnoZona;
}

// t: 0 al azar, 1-13 tema, 14 personalizados, 15 solo azul, 16 al azar
void aplicarTema(uint8_t t) {
  soloAzul = (t == 15);
  paletaBloqueada = !(t == 0 || t == 16);
  coloresPropios = false;
  if (t >= 1 && t <= 13) usarTema(t - 1);
  else if (t == 14) memcpy(PAL, cfg.pers, sizeof(PAL));
  else if (t == 15) usarTema(0);
  else temaAzar();
}

// La velocidad propia de un efecto es un % de la general: el fader los mueve a todos juntos
uint8_t velDe(uint8_t v) { return v ? limitar((uint16_t)cfg.vel * v / 100, 20, 250) : cfg.vel; }

void ajustarVelocidad() {
  AjusteEf aj; leerAjuste(efActual, aj);
  velEf = velDe(aj.vel);
  ponerPeriodo();
}

// vuelve a empezar el efecto actual (si ya se ha pedido otro, se respeta ese)
void reiniciarEfecto() { if (pedido < 0) pedido = efActual; saltar = true; }

void elegirColores(uint8_t t) {
  if (t == 15 && cfg.tema != 15) cfg.temaPrevio = cfg.tema;
  cfg.tema = t;
  if (!prueba) reiniciarEfecto();
}

void alternarAzul() {
  if (cfg.tema == 15) cfg.tema = cfg.temaPrevio;
  else { cfg.temaPrevio = cfg.tema; cfg.tema = 15; }
  cambio();
  if (!prueba) reiniciarEfecto();
}

// ============================ mensajes a la app ============================
void numero(uint16_t v) {          // como Serial.print(v), pero gasta menos pila
  char b[5]; uint8_t i = 5;
  do { b[--i] = '0' + v % 10; v /= 10; } while (v);
  Serial.write(b + i, 5 - i);
}
void nibble(uint8_t n) { Serial.write(n < 10 ? '0' + n : 'A' - 10 + n); }
void hexByte(uint8_t v) { nibble(v >> 4); nibble(v & 15); }
void hexColor(const uint8_t *c) { Serial.print('"'); hexByte(c[0]); hexByte(c[1]); hexByte(c[2]); Serial.print('"'); }
#define CAMPO(nombre, valor) { Serial.print(F(",\"" nombre "\":")); numero(valor); }

// Los campos del estado que son un byte salen de esta tabla (ocupa mucho menos
// memoria que escribirlos uno a uno). Nombres y valores, en el mismo orden.
const char NOMBRES_CAMPOS[] PROGMEM = "on,m,fx,t,b,s,d,l,e,ed,es,et,cp,pr,nt,nl,r,o,zm,za,py,fr,vr,f,pa,mp,se,jp,jt,jb";
const uint8_t *const VALORES_CAMPOS[] PROGMEM = {
  &cfg.on, &cfg.modo, &cfg.fijo, &cfg.tema, &cfg.brillo, &cfg.vel, &cfg.dur, &cfg.lim,
  &efActual, &durEf, &velEf, &temaEf, (const uint8_t *)&coloresPropios, &prueba,
  &cfg.nt, &cfg.nl, &cfg.rev, &cfg.orden, &cfg.zmodo, &zonaLienzo,
  &cfg.pulso, &cfg.frase, &cfg.velRitmo, &extra, &cfg.pared, &cfg.mpared, &cfg.sentido, &escenaPared, &temaPared, &brilloPared};

void imprimirEstado() {
  Serial.print(F("{\"v\":")); numero(VERSION_FW);
  const char *p = NOMBRES_CAMPOS;
  for (uint8_t k = 0; k < sizeof(VALORES_CAMPOS) / sizeof(VALORES_CAMPOS[0]); k++) {
    Serial.print(F(",\""));
    char ch;
    while ((ch = pgm_read_byte(p++)) && ch != ',') Serial.write(ch);
    Serial.print(F("\":"));
    numero(*(const uint8_t *)pgm_read_ptr(&VALORES_CAMPOS[k]));
  }
  CAMPO("tr", temaActual + 1);  CAMPO("n", (uint8_t)NUM_EF);  CAMPO("pl", pilaLibre());
  Serial.print(F(",\"p\":["));
  for (uint8_t q = 0; q < MAX_TIRAS; q++) { if (q) Serial.print(','); numero(posTira(q)); }
  Serial.print(F("],\"z\":["));
  for (uint8_t q = 0; q < MAX_TIRAS; q++) { if (q) Serial.print(','); numero(cfg.zona[q]); }
  Serial.print(F("],\"c\":["));
  for (uint8_t k = 0; k < 4; k++) { if (k) Serial.print(','); hexColor(cfg.pers[k]); }
  Serial.print(F("],\"pal\":["));
  for (uint8_t k = 0; k < 4; k++) { if (k) Serial.print(','); hexColor(PAL[k]); }
  Serial.print(F("],\"a\":\""));
  for (uint8_t k = 0; k < 8; k++) hexByte(actByte(k));
  Serial.println(F("\"}"));
}

void imprimirEfecto(uint8_t n) {
  AjusteEf aj; leerAjuste(n, aj);
  numero(n); Serial.print('|');
  numero(pgm_read_byte(&LISTA[n].segundos)); Serial.print('|');
  numero(aj.dur); Serial.print('|');
  numero(aj.tema); Serial.print('|');
  numero(aj.vel); Serial.print('|');
  Serial.println(activo(n) ? 1 : 0);
}

void listar() { for (uint8_t n = 0; n < NUM_EF; n++) imprimirEfecto(n); }

// ============================ ordenes de la app ============================
int16_t num() {                       // siguiente numero de la orden (-1 si no hay)
  while (*cur == ' ') cur++;
  if (*cur < '0' || *cur > '9') return -1;
  int16_t v = 0;
  while (*cur >= '0' && *cur <= '9') {
    if (v < 3000) v = v * 10 + (*cur - '0');
    cur++;
  }
  return v;
}

bool leerHex(uint8_t *p, uint8_t n) {   // n bytes en hexadecimal seguidos ("rrggbb" = 3)
  while (*cur == ' ') cur++;
  for (uint8_t k = 0; k < n; k++) {
    uint8_t v = 0;
    for (uint8_t h = 0; h < 2; h++) {
      char ch = *cur;
      uint8_t d;
      if (ch >= '0' && ch <= '9') d = ch - '0';
      else if ((ch | 32) >= 'a' && (ch | 32) <= 'f') d = (ch | 32) - 'a' + 10;
      else return false;
      cur++;
      v = (v << 4) | d;
    }
    p[k] = v;
  }
  return true;
}
bool leerColor(uint8_t *rgb) { return leerHex(rgb, 3); }

void mal() { Serial.println(F("ERR valor no valido")); }   // un solo texto en la memoria
#define MAL { mal(); return; }

void procesar() {
  char orden = lin[0];
  cur = lin + 1;
  int16_t a = num();
  switch (orden) {
    case 'J': {
      int16_t t = num(), b = num();
      if (a < 0 || a > 6 || t < 0 || t > 13 || b < 0 || b > 255) MAL;
      escenaPared = a; temaPared = t; brilloPared = b;
      reiniciarEfecto(); break;
    }
    case 'H': limpiarCable(); limpiar(); reiniciarEfecto(); Serial.println(F("OK")); return;
    case '?': imprimirEstado(); return;
    case 'L': listar(); return;
    case 'O': if (a < 0) MAL; cfg.on = a ? 1 : 0; saltar = true; break;
    case 'B': if (a < 1) MAL; cfg.brillo = limitar(a, 1, 255); break;
    case 'V': if (a < 0) MAL; cfg.vel = limitar(a, 20, 250); if (!prueba) ajustarVelocidad(); break;
    case 'D': if (a < 0) MAL; cfg.dur = limitar(a, 0, 250); break;
    case 'I': if (a < 0) MAL; cfg.lim = limitar(a, 0, 40); break;
    case 'M': if (a < 0 || a > 2) MAL; cfg.modo = a; if (a == 2) cfg.fijo = efActual; break;
    case 'E': if (a < 0 || a >= (int16_t)NUM_EF) MAL;
              pedido = a; if (cfg.modo == 2) cfg.fijo = a;
              prueba = 0; saltar = true; break;
    case 'N': siguientePedido = true; prueba = 0; saltar = true; break;
    case 'S': if (a < 0) MAL; estela = limitar(a, 0, 240); Serial.println(F("OK")); return;   // S n: estelas mas largas (0 = normal)
    case 'U': if (a < 0) MAL; nivelU = limitar(a, 0, 255); Serial.println(F("OK")); return;   // U n: nivel de la musica para los vumetros
    case 'T': if (a < 0 || a > 15) MAL; elegirColores(a); break;
    case 'C': {
      uint8_t nuevo[4][3];
      cur = lin + 1;
      for (uint8_t k = 0; k < 4; k++) if (!leerColor(nuevo[k])) MAL;
      memcpy(cfg.pers, nuevo, sizeof(nuevo));
      if (temaEf == 14 && !prueba) memcpy(PAL, cfg.pers, sizeof(PAL));   // se ve al momento
      break;
    }
    case 'A': {
      int16_t v = num();
      if (a < 0 || v < 0) MAL;
      if (a == 255) { for (uint8_t n = 0; n < NUM_EF; n++) ponerActivo(n, v); listar(); }
      else if (a < (int16_t)NUM_EF) { ponerActivo(a, v); imprimirEfecto(a); }
      else MAL;
      break;
    }
    case 'X': {
      int16_t d = num(), t = num(), v = num();
      if (a < 0 || a >= (int16_t)NUM_EF || d < 0 || t < 0 || t > 16 || v < 0) MAL;
      AjusteEf antes, aj;
      leerAjuste(a, antes);
      aj.dur = limitar(d, 0, 250);
      aj.tema = t;
      aj.vel = v ? limitar(v, 20, 200) : 0;
      guardarAjuste(a, aj);
      imprimirEfecto(a);
      if (a == efActual && !prueba) {
        ajustarVelocidad();
        if (aj.tema != antes.tema) reiniciarEfecto();
      }
      break;
    }
    case 'K': {                    // K nt nl rev orden p0..p7 (las que falten: en orden)
      int16_t nl = num(), rev = num(), ord = num();
      if (a < 1 || nl < 1 || rev < 0 || ord < 0) MAL;
      limpiarCable();
      cfg.nt = limitar(a, 1, MAX_TIRAS);
      cfg.nl = limitar(nl, 1, MAX_LEDS);
      cfg.rev = rev;
      cfg.orden = ord <= 5 ? ord : 0;
      for (uint8_t q = 0; q < MAX_TIRAS; q++) { int16_t p = num(); posTira(q) = (p >= 0 && p < MAX_TIRAS) ? p : q; }
      validar();
      aplicarTiras();
      reiniciarEfecto();
      break;
    }
    case 'Z': {                    // Z modo z0..z7
      if (a < 0 || a > Z_AMBIENTE) MAL;
      cfg.zmodo = a;
      for (uint8_t q = 0; q < MAX_TIRAS; q++) { int16_t z = num(); if (z >= 0) cfg.zona[q] = z < ZONAS ? z : 0; }
      validar();
      aplicarTiras();
      reiniciarEfecto();
      break;
    }
    case 'G': {                    // golpe de la musica: G ms n falta (G 0 = ya no hay)
      int16_t n = num(), f = num();
      if (a < 0 || (a && (a < 200 || a > 2000 || n < 0 || f < 0 || f > 2000))) MAL;
      msBeat = a;
      if (a) { nProx = n; tProx = ahora() + f; sinNoticias = 0; }
      if (!prueba) ponerPeriodo();
      Serial.println(F("OK"));     // rapido: sin estado
      return;
    }
    case 'Y': {                    // Y pulso frase sigue
      int16_t f = num(), s = num();
      if (a < 0 || f < 0 || s < 0) MAL;
      cfg.pulso = limitar(a, 0, 255); cfg.frase = limitar(f, 0, 64); cfg.velRitmo = s ? 1 : 0;
      validar();
      if (!prueba) ponerPeriodo();
      break;
    }
    case 'F': if (a < 0 || a > 2) MAL; extra = a; Serial.println(F("OK")); return;
    case 'W': {                    // pared y techo: W pared modo sentido
      int16_t m = num(), s = num();
      if (a < 0 || m < 0 || m >= P_MODOS || s < 0) MAL;
      cfg.pared = a > 250 ? 0 : a; cfg.mpared = m; cfg.sentido = s ? 1 : 0;
      validar();
      reiniciarEfecto();
      break;
    }
    case 'Q': {                    // escena: Q lista tema zonas modo efecto [pared sentido]
      uint8_t act[8];
      cur = lin + 1;
      if (!leerHex(act, 8)) MAL;
      int16_t t = num(), z = num(), m = num(), e = num(), mp = num(), se = num();
      if (t < 0 || t > 15 || z < 0 || z > Z_AMBIENTE || m < 0 || m > 2 || e < 0 || mp >= P_MODOS) MAL;
      for (uint8_t k = 0; k < 8; k++) actByte(k) = act[k];
      if (t == 15 && cfg.tema != 15) cfg.temaPrevio = cfg.tema;
      cfg.tema = t; cfg.modo = m; cfg.zmodo = modoZonas = z;
      if (mp >= 0) { cfg.mpared = mp; cfg.sentido = se > 0; }
      prueba = 0;
      if (e < (int16_t)NUM_EF) { pedido = e; if (m == 2) cfg.fijo = e; }
      else siguientePedido = true;
      saltar = true;
      break;
    }
    case 'P': if (a < 0 || a > 6) MAL;
              if (a == 0 && prueba && pedido < 0) pedido = efActual;   // vuelve al efecto que habia
              prueba = a; saltar = true; break;
    case 'R': limpiarCable(); porDefecto(); EEPROM.put(EE_CFG, cfg); validar(); aplicarTiras();
              prueba = 0; reiniciarEfecto(); break;
    default: Serial.println(F("ERR orden desconocida")); return;
  }
  cambio();
  imprimirEstado();
}

bool leerLinea() {
  uint8_t n = 0;
  unsigned long t0 = millis();
  while (millis() - t0 < 300) {
    int c = Serial.read();
    if (c < 0) continue;
    if (c == '\n') { lin[n] = 0; return n > 0; }
    if (c == '\r' || c == '@') continue;
    if (n < sizeof(lin) - 1) lin[n++] = c;
  }
  return false;
}

void atender() {
  bool hubo = false;
  while (Serial.available()) {
    if (Serial.read() != '@') continue;      // la app siempre avisa con '@' antes de una orden
    Serial.println('!');
    if (leerLinea()) { ultimaOrden = ahora(); procesar(); }
    else Serial.println(F("ERR orden incompleta"));
    Serial.println(F("FIN"));
    hubo = true;
  }
  if (hubo) reloj = ahora();                 // la pausa no cuenta: el efecto sigue donde iba
}

// ============================ boton ============================
uint8_t estBoton = 0;        // 0 suelto, 1 pulsado, 2 pulsacion larga ya hecha
unsigned long tBoton = 0;
void leerBoton() {
  #if defined(__AVR_ATmega2560__)
  bool abajo = digitalRead(PIN_BOTON) == LOW;
#else
  bool abajo = !(PIND & _BV(PIN_BOTON));
#endif     // pin 2 = PORTD bit 2 (mas corto que digitalRead)
  unsigned long t = ahora();
  if (abajo) {
    if (!estBoton) { estBoton = 1; tBoton = t; }
    else if (estBoton == 1 && t - tBoton > 1500) { estBoton = 2; alternarAzul(); }
  } else if (estBoton) {
    if (estBoton == 1 && t - tBoton > 30) { siguientePedido = true; prueba = 0; saltar = true; }
    estBoton = 0;
  }
}

// ============================ ritmo ============================
void tareas() {
  if (Serial.available()) atender();
  leerBoton();
  unsigned long t = ahora();
  if (extra == 2 && t - ultimaOrden > 6500) extra = 0;
  if (guardarPendiente && t - tCambio > 2000) { EEPROM.put(EE_CFG, cfg); EEPROM.update(240, escenaPared); EEPROM.update(241, temaPared); EEPROM.update(242, brilloPared); guardarPendiente = false; }
  if (t - tInforme >= 2000) {
    tInforme = t;
    Serial.print(F("#m ")); numero(maPico); Serial.print(' '); numero(maPedidoPico); Serial.println();
    maPico = maPedidoPico = 0;
  }
  if (avisar) { avisar = false; Serial.print('#'); imprimirEstado(); }
}

// La llaman los efectos despues de dibujar cada imagen.
void mostrar() {
#ifdef __AVR__
  wdt_reset();
#endif
  ritmo();                       // marca el golpe para la imagen siguiente
  reloj += periodo;
  long atraso = (long)(ahora() - reloj);
  if (atraso > (long)periodo) {
    // A mucha velocidad no da tiempo a enviar todas las imagenes:
    // esta se calcula pero no se envia (el efecto avanza igual de rapido).
    if (atraso < 250) { tareas(); return; }
    reloj = ahora();
  }
  pintarZonas();
  if (!prueba) pintarPared();
  enviarTodo();
  tareas();
  while ((long)(reloj - ahora()) > 0) {
    if (Serial.available()) { atender(); break; }
#ifdef PRISON_SIMULADOR
    delayMicroseconds(500);
#endif
  }
}

// ============================ eleccion de efectos ============================
uint8_t siguienteEnOrden(uint8_t n) {
  bool todos = !contarActivos();
  for (uint8_t k = 0; k < NUM_EF; k++) {
    n = (n + 1) % NUM_EF;
    if (todos || activo(n)) return n;
  }
  return n;
}

bool puedeSalir(uint8_t n, uint8_t cuantos) {
  bool jugado = (jugados[n >> 3] >> (n & 7)) & 1;
  return (!cuantos || activo(n)) && !jugado && (n != efActual || cuantos == 1);
}

uint8_t elegir() {
  bool sig = siguientePedido;
  siguientePedido = false;
  if (pedido >= 0) { uint8_t n = pedido; pedido = -1; return n; }
  if (cfg.modo == 2) {                                   // fijo
    if (sig) { cfg.fijo = siguienteEnOrden(cfg.fijo); cambio(); }
    return cfg.fijo;
  }
  if (cfg.modo == 1) return siguienteEnOrden(efActual);  // en orden
  uint8_t cuantos = contarActivos();                     // al azar, sin repetir hasta acabar
  for (uint8_t vuelta = 0; vuelta < 2; vuelta++) {
    uint8_t libres = 0;
    for (uint8_t n = 0; n < NUM_EF; n++) if (puedeSalir(n, cuantos)) libres++;
    if (libres) {
      uint8_t k = azar(libres);
      for (uint8_t n = 0; n < NUM_EF; n++)
        if (puedeSalir(n, cuantos) && !k--) { jugados[n >> 3] |= 1 << (n & 7); return n; }
    }
    memset(jugados, 0, sizeof(jugados));                  // ya han salido todos: otra vuelta
  }
  return siguienteEnOrden(efActual);
}

void ejecutar(uint8_t n) {
  efActual = n;
  AjusteEf aj; leerAjuste(n, aj);
  durEf = aj.dur ? aj.dur : (cfg.dur ? cfg.dur : pgm_read_byte(&LISTA[n].segundos));
  temaEf = aj.tema ? aj.tema : cfg.tema;
  velEf = velDe(aj.vel);
  ponerPeriodo();
  golpesEf = 0;
  limpiar();
  modoPared = cfg.mpared; lienzoInv = cfg.sentido;
  montarLienzo(zonaPara(), (cfg.mpared || escenaPared) ? cfg.pared : 0);   // con la pared por su cuenta, el efecto va en el techo
  aplicarTema(temaEf);
  saltar = false;
  avisar = true;                 // la app recibe el estado tras la primera imagen
  finEf = ahora() + durEf * 1000UL;
  Efecto f = (Efecto)pgm_read_ptr(&LISTA[n].f);
  f();
}

void correrPrueba() {
  uint8_t p = prueba;
  saltar = false;
  soloAzul = false; paletaBloqueada = true; coloresPropios = false;
  periodo = FRAME_MS;
  limpiar();
  lienzoInv = false;
  montarLienzo(255, p == 6 ? cfg.pared : 0);   // las pruebas usan las tiras enteras (la 6: el techo)
  avisar = true;
  finEf = ahora() + 3600000UL;
  if (p == 1) pruebaIdentificar();
  else if (p == 2) pruebaBarra();
  else if (p == 3) pruebaCamino();
  else if (p == 4) pruebaColores();
  else if (p == 5) pruebaBlanco();
  else pruebaTramos();
}

void apagado() {
  limpiar();
  montarLienzo(255);             // todo en negro (sin zonas que respiren)
  avisar = true;
  while (!cfg.on && !prueba) mostrar();   // tiras en negro, atendiendo a la app
  saltar = false;
}

// ============================ pila ============================
// Al arrancar se marca la memoria libre; luego se ve cuanta no ha tocado nunca la pila.
#ifdef PRISON_SIMULADOR
void marcarPila() {}
uint16_t pilaLibre() { return 0; }
#else
extern uint8_t __heap_start;
// De paso, lo que hubiera en esa memoria al arrancar sirve de semilla para el azar.
void marcarPila() {
  for (uint8_t *p = &__heap_start; p < (uint8_t *)SP - 8; p++) { semilla = (semilla << 3 | semilla >> 13) ^ *p; *p = 0xA5; }
}
uint16_t pilaLibre() {
  uint16_t n = 0;
  for (uint8_t *p = &__heap_start; *p == 0xA5 && p < (uint8_t *)SP; p++) n++;
  return n;
}

#endif

// ============================ inicio ============================
void setup() {
  marcarPila();
  Serial.begin(115200);
  TCCR1A = 0; TCCR1B = _BV(CS12) | _BV(CS10);   // Timer1 libre, 16 MHz / 1024
  DATOS_DDR |= _BV(DATOS_BIT);
  DATOS_PORT &= ~_BV(DATOS_BIT);
#if defined(__AVR_ATmega2560__)
  pinMode(PIN_BOTON, INPUT_PULLUP);
#else
  DDRD &= ~_BV(PIN_BOTON); PORTD |= _BV(PIN_BOTON);
#endif   // boton: entrada con pull-up
  limpiarCable();
  cargar();
#ifdef __AVR__
  wdt_enable(WDTO_4S);
#endif
  aplicarTiras();
  semilla ^= (uint16_t)micros();
  if (!semilla) semilla = 0xACE1;
  usarTema(0);
  limpiar();
  reloj = ahora();
  Serial.print(F("\n#hola ")); numero(VERSION_FW); Serial.println();
  mostrar();
}

void loop() {
  if (prueba) { correrPrueba(); return; }
  if (!cfg.on) { apagado(); return; }
  ejecutar(elegir());
  saltar = false;
  for (uint8_t k = 0; k < 10 && !prueba; k++) { fundir(160); mostrar(); }   // transicion suave
}
