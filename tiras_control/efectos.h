// =====================================================================
//  efectos.h  -  Biblioteca de efectos para tiras LED paralelas
//
//  Aqui no hay nada de hardware: los efectos dibujan en luz[][] y llaman
//  a mostrar() para enviar cada imagen a las tiras (eso esta en el .ino).
//
//  Cada LED ocupa 1 byte:  2 bits = color (uno de los 4 de la paleta)
//                          6 bits = intensidad (0-63)
//  Coordenadas: columna t = 0 .. nT-1, posicion i = 0 .. nL-1.
//  i = 0 es el mismo lado fisico para todas las tiras: el .ino da la vuelta
//  a las que estan montadas al reves (zigzag) y las ordena.
//
//  Zonas: cada tira puede estar en una zona (paredes, techo...). El efecto
//  dibuja en un "lienzo": todas las tiras juntas o solo las de una zona, y
//  las demas se pintan solas segun el modo (ver "zonas" mas abajo).
//
//  Pared y techo: cada tira puede empezar en la pared (los primeros LED desde
//  el inicio) y seguir por el techo, haciendo una L. Si la pared va por su
//  cuenta, el lienzo es solo el techo (nL es mas corto) y la pared se pinta
//  sola (vumetro, pulso...: ver "la pared" mas abajo). El lienzo tambien puede
//  ir al reves: entonces los efectos vienen desde el final hacia la pared.
// =====================================================================
#pragma once

#define MAX_TIRAS  8
#define MAX_LEDS   150
#define MAX_PUNTOS 1050    // LED en total: no hay memoria para mas (7 tiras de 150)
#define ZONAS      3

uint8_t nTiras = 5;      // tiras conectadas, empalmadas una detras de otra
uint8_t nT = 5;          // columnas del lienzo de ahora (todas o las de una zona)
uint8_t nLT = 150;       // LED por tira
uint8_t nL = 150;        // LED de cada columna del lienzo (la tira entera, o solo el techo)
uint8_t nPared = 0;      // LED de pared al inicio de cada tira que no son del lienzo
bool lienzoInv = false;  // el lienzo va al reves (los efectos salen del final de la tira)
uint8_t mitad = 75;      // LED central de cada columna
uint8_t centro = 2;      // columna central
uint8_t posCol[MAX_TIRAS] = {0, 1, 2, 3, 4, 5, 6, 7};   // tira del cable -> columna (entre todas)
uint8_t zonaDe[MAX_TIRAS];                             // tira del cable -> zona (0-2)
uint8_t revMask = 0x0A;  // tiras del cable montadas al reves (zigzag: la 2 y la 4)
inline int16_t totalLeds() { return (int16_t)nT * nL; }

// Lo pone el programa principal (.ino)
unsigned long ahora();     // milisegundos
void mostrar();            // envia las tiras y marca el ritmo

// Memoria de los LED: una tira detras de otra, en el orden del cable.
// Los efectos dibujan en luz[t][i]: cada columna t del lienzo apunta a su tira.
uint8_t mem[MAX_PUNTOS];
uint8_t *luz[MAX_TIRAS];
inline uint8_t *tiraMem(uint8_t q) { return mem + (uint16_t)q * nLT; }
uint8_t PAL[4][3];         // paleta actual: 4 colores (R, G, B)
unsigned long finEf = 0;   // cuando termina el efecto actual
bool saltar = false;       // hay que pasar al siguiente (boton u orden de la app)
bool soloAzul = false;     // modo "solo azul"
bool paletaBloqueada = false;   // el usuario ha elegido colores: los efectos no los cambian

// ===================== ritmo de la musica =====================
// El .ino cuenta los golpes (beats): con Traktor o TAP son los de la musica; si no
// hay musica, el Arduino marca los suyos (120 por minuto a velocidad 100 %).
bool golpe = false;        // true solo en la imagen en la que llega un golpe
uint8_t nGolpe = 0;        // numero del golpe: (nGolpe & 3) == 0 es "el uno" del compas
uint8_t faseGolpe();       // 0 justo en el golpe .. 255 justo antes del siguiente (en el .ino)
bool sigue();              // false cuando el efecto tiene que acabar (en el .ino)

// ===================== colores =====================
#define AZUL     0x0000FFUL
#define CELESTE  0x0050FFUL
#define CIAN     0x00FFFFUL
#define TURQUESA 0x00FF60UL
#define VERDE    0x00FF00UL
#define LIMA     0x70FF00UL
#define AMARILLO 0xFFB000UL
#define NARANJA  0xFF4000UL
#define ROJO     0xFF0000UL
#define ROSA     0xFF1050UL
#define MAGENTA  0xFF00FFUL
#define VIOLETA  0x7000FFUL
#define BLANCO   0xFFFFFFUL
#define CALIDO   0xFF9329UL   // blanco calido

// ===================== temas (combinaciones de 4 colores) =====================
// Orden de cada tema: color principal, secundario, acento, destello.
// (la app tiene la misma lista: si se cambia aqui, cambiarla tambien alli)
const uint32_t TEMAS[][4] PROGMEM = {   // colores vecinos: de uno a otro, degradados bonitos
  {0x0030FFUL, 0x0090FFUL, 0x00E0FFUL, 0xC0F0FFUL},   //  1 hielo
  {0x1A00FFUL, 0x7A00FFUL, 0x0080FFUL, 0xE0E0FFUL},   //  2 noche
  {0x00C0FFUL, 0x0040FFUL, 0x00FFB0UL, 0xFFFFFFUL},   //  3 oceano
  {0xFF0000UL, 0xFF3000UL, 0xFF8000UL, 0xFFC060UL},   //  4 fuego
  {0xFF00A0UL, 0x00E0FFUL, 0x8000FFUL, 0xFFFFFFUL},   //  5 neon
  {0x00FF40UL, 0x00FFC0UL, 0xC0FF00UL, 0xFFF0A0UL},   //  6 selva
  {0xFF4000UL, 0xFF0060UL, 0xA000FFUL, 0xFFB040UL},   //  7 atardecer
  {0xFF0000UL, 0x0020FFUL, 0x8000FFUL, 0xFFFFFFUL},   //  8 policia
  {0xFF0000UL, 0x00FF00UL, 0xFFB000UL, 0xFFD080UL},   //  9 navidad
  {0xFFA020UL, 0xFFD040UL, 0xFF6000UL, 0xFFF0C0UL},   // 10 dorado
  {0xFF0000UL, 0xFF0080UL, 0xFF40C0UL, 0xFFFFFFUL},   // 11 pasion
  {0x70FF00UL, 0x00FF40UL, 0xFFD000UL, 0xFFFFFFUL},   // 12 acido
  {0x6000FFUL, 0xFF00C0UL, 0x0040FFUL, 0xFFFFFFUL},   // 13 galaxia
};
#define NUM_TEMAS (sizeof(TEMAS) / sizeof(TEMAS[0]))

// ===================== utilidades =====================
uint16_t semilla = 0xACE1;
uint8_t rnd8() {                       // numeros al azar rapidos (xorshift)
  semilla ^= semilla << 7;
  semilla ^= semilla >> 9;
  semilla ^= semilla << 8;
  return (uint8_t)semilla;
}
uint8_t azar(uint8_t n) { return ((uint16_t)rnd8() * n) >> 8; }   // 0 .. n-1

// Seno: solo se guarda un cuarto de la onda (0..64); el resto sale por simetria
const uint8_t SENO_CUARTO[65] PROGMEM = {
  128, 131, 134, 137, 140, 144, 147, 150, 153, 156, 159, 162, 165, 168, 171, 174,
  177, 179, 182, 185, 188, 191, 193, 196, 199, 201, 204, 206, 209, 211, 213, 216,
  218, 220, 222, 224, 226, 228, 230, 232, 234, 235, 237, 239, 240, 241, 243, 244,
  245, 246, 248, 249, 250, 250, 251, 252, 253, 253, 254, 254, 254, 255, 255, 255,
  255
};
uint8_t seno(uint8_t x) {                       // 1..255, como una tabla de 256
  uint8_t i = x & 127;
  if (i > 64) i = 128 - i;
  uint8_t v = pgm_read_byte(&SENO_CUARTO[i]);
  return (x & 128) ? 256 - v : v;
}
inline uint8_t tri(uint8_t x) { return x < 128 ? x << 1 : (255 - x) << 1; }   // triangulo 0..254
inline uint8_t cuad(uint8_t v) { return (uint16_t)v * v >> 8; }               // mas contraste
inline int16_t absi(int16_t x) { return x < 0 ? -x : x; }
inline uint8_t codificar(uint8_t v, uint8_t c) { v >>= 2; return v ? (uint8_t)((c << 6) | v) : 0; }

void paleta(uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
  uint32_t cs[4] = {a, b, c, d};
  for (uint8_t k = 0; k < 4; k++) {
    uint32_t x = soloAzul ? AZUL : cs[k];
    PAL[k][0] = x >> 16; PAL[k][1] = x >> 8; PAL[k][2] = x;
  }
}
// colores propios de un efecto (fuego, aurora...): solo si el usuario no ha fijado otros
bool coloresPropios = false;    // el efecto actual esta usando sus propios colores
void paletaPropia(uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
  if (paletaBloqueada) return;
  paleta(a, b, c, d);
  coloresPropios = true;
}
uint8_t temaActual = 0;
void usarTema(uint8_t n) {
  temaActual = n;
  paleta(pgm_read_dword(&TEMAS[n][0]), pgm_read_dword(&TEMAS[n][1]),
         pgm_read_dword(&TEMAS[n][2]), pgm_read_dword(&TEMAS[n][3]));
}
void temaAzar() {
  uint8_t n = azar(NUM_TEMAS - 1);
  if (n >= temaActual) n++;
  usarTema(n);
}

// ===================== dibujo =====================
void limpiar() { memset(mem, 0, sizeof(mem)); }
void todo(uint8_t v, uint8_t c = 0) { uint8_t x = codificar(v, c); for (uint8_t t = 0; t < nT; t++) memset(luz[t], x, nL); }
void columna(int t, uint8_t v, uint8_t c = 0) {
  if (t >= 0 && t < nT) memset(luz[t], codificar(v, c), nL);
}
// fija un LED (sustituye lo que haya)
void fijar(int t, int i, uint8_t v, uint8_t c = 0) {
  if (t >= 0 && t < nT && i >= 0 && i < nL) luz[t][i] = codificar(v, c);
}
// pone un LED solo si queda mas brillante que lo que habia
void poner(int t, int i, uint8_t v, uint8_t c = 0) {
  if (t < 0 || t >= nT || i < 0 || i >= nL) return;
  uint8_t nv = v >> 2;
  if (nv > (luz[t][i] & 63)) luz[t][i] = (c << 6) | nv;
}
void segmento(int t, int a, int b, uint8_t v, uint8_t c = 0) {
  if (t < 0 || t >= nT) return;
  if (a < 0) a = 0;
  if (b >= nL) b = nL - 1;
  uint8_t x = codificar(v, c);
  for (int i = a; i <= b; i++) luz[t][i] = x;
}
// punto en posicion con decimales (pos16 = posicion * 16): se mueve suave
void puntoSuave(int t, int16_t pos16, uint8_t v, uint8_t c, uint8_t ancho = 1) {
  int16_t i = pos16 >> 4;
  uint8_t f = pos16 & 15;
  poner(t, i, (uint16_t)v * (16 - f) >> 4, c);
  for (uint8_t k = 1; k < ancho; k++) poner(t, i + k, v, c);
  poner(t, i + ancho, (uint16_t)v * f >> 4, c);
}
// pulso con forma de campana centrado en pos16
void campana(int t, int16_t pos16, uint8_t radio, uint8_t c) {
  int16_t cen = pos16 >> 4;
  uint16_t escala = 65280U / (radio * 16);
  for (int16_t i = cen - radio; i <= cen + radio + 1; i++) {
    int16_t d = absi(i * 16 - pos16);
    if (d >= radio * 16) continue;
    uint8_t v = 255 - (uint8_t)(((uint32_t)d * escala) >> 8);
    poner(t, i, cuad(v), c);
  }
}
uint8_t estela = 0;              // perilla de la Xone: 0 = la estela de cada efecto; mas = mas larga
void fundirTira(uint8_t t, uint8_t k) {
  k += (uint16_t)(255 - k) * estela >> 8;
  uint8_t *p = luz[t];
  for (uint8_t i = 0; i < nL; i++) {
    uint8_t x = p[i];
    if (!x) continue;
    uint8_t v = (uint16_t)(x & 63) * k >> 8;
    p[i] = v ? (x & 0xC0) | v : 0;
  }
}
// apaga poco a poco todo (k/256 por imagen): deja estelas
void fundir(uint8_t k) { for (uint8_t t = 0; t < nT; t++) fundirTira(t, k); }
// igual pero al azar: estelas que se deshacen en chispas
void fundirAzar(uint8_t k) {
  for (uint8_t t = 0; t < nT; t++) {
    uint8_t *p = luz[t];
    for (uint8_t i = 0; i < nL; i++) {
      uint8_t x = p[i];
      if (!x || (rnd8() & 1)) continue;
      uint8_t v = (uint16_t)(x & 63) * k >> 8;
      p[i] = v ? (x & 0xC0) | v : 0;
    }
  }
}
void cambiarColorTira(uint8_t t, uint8_t de, uint8_t a) {
  uint8_t *p = luz[t];
  for (uint8_t i = 0; i < nL; i++)
    if (p[i] && (p[i] >> 6) == de) p[i] = (a << 6) | (p[i] & 63);
}
void cambiarColor(uint8_t de, uint8_t a) { for (uint8_t t = 0; t < nT; t++) cambiarColorTira(t, de, a); }
// espera refrescando las tiras (si llega un fallo de senal se corrige enseguida)
void esperar(uint16_t ms) { unsigned long f = ahora() + ms; while (sigue() && (long)(ahora() - f) < 0) mostrar(); }
void rampaColumna(uint8_t t, uint8_t c, bool encender) {
  for (uint8_t k = 1; k <= 4 && sigue(); k++) { columna(t, encender ? k * 63 : 255 - k * 63, c); mostrar(); }
}
// ===================== zonas (techo, paredes...) =====================
enum { Z_JUNTAS, Z_TURNOS, Z_IGUALES, Z_ALREVES, Z_AMBIENTE };
uint8_t modoZonas = Z_JUNTAS;
uint8_t zonaLienzo = 255;        // zona en la que dibuja el efecto (255 = todas juntas)
uint8_t colDe[MAX_TIRAS];        // tira del cable -> columna del lienzo (255 = fuera)
uint8_t fuente[MAX_TIRAS];       // tira de fuera -> columna del lienzo que imita
uint8_t camino[MAX_TIRAS];       // tiras del lienzo en el orden del cable
uint8_t reflejo[MAX_TIRAS];      // brillo del reflejo (modo ambiente), suavizado
unsigned long tLienzo = 0;       // cuando empezo el lienzo (para entrar suave)

uint8_t zonasConTiras() {        // bit z = la zona z tiene alguna tira
  uint8_t m = 0;
  for (uint8_t q = 0; q < nTiras; q++) m |= 1 << zonaDe[q];
  return m;
}

// El efecto dibujara en las tiras de esta zona (255 = en todas), de izquierda a derecha,
// desde el LED "inicio" de cada tira (los de antes son la pared, que va por su cuenta)
void montarLienzo(uint8_t zona, uint8_t inicio = 0) {
  if (zona != 255 && !((zonasConTiras() >> zona) & 1)) zona = 255;
  zonaLienzo = zona;
  tLienzo = ahora();
  nPared = inicio;
  nL = nLT - inicio;
  memset(colDe, 255, sizeof(colDe));
  uint8_t n = 0;
  for (uint8_t c = 0; c < nTiras; c++)
    for (uint8_t q = 0; q < nTiras; q++)
      if (posCol[q] == c && (zona == 255 || zonaDe[q] == zona)) { luz[n] = tiraMem(q) + inicio; colDe[q] = n++; }
  if (!n) { luz[0] = mem + inicio; n = 1; }              // no deberia pasar
  for (uint8_t t = n; t < MAX_TIRAS; t++) luz[t] = luz[0];
  nT = n;
  mitad = nL / 2; centro = nT / 2;
  uint8_t k = 0;
  for (uint8_t q = 0; q < nTiras; q++) if (colDe[q] != 255) camino[k++] = q;
  // las tiras de fuera se reparten las columnas del lienzo para imitarlas
  for (uint8_t z = 0; z < ZONAS; z++) {
    uint8_t cuantas = 0, i = 0;
    for (uint8_t q = 0; q < nTiras; q++) if (colDe[q] == 255 && zonaDe[q] == z) cuantas++;
    for (uint8_t c = 0; c < nTiras; c++)
      for (uint8_t q = 0; q < nTiras; q++)
        if (posCol[q] == c && colDe[q] == 255 && zonaDe[q] == z) fuente[q] = (uint16_t)(i++) * n / cuantas;
  }
  memset(reflejo, 0, sizeof(reflejo));
}

// Reflejo: pinta n LED en d con el color que domina en s (ns LED) y su fuerza (r guarda la de
// antes: sube rapido y baja lento). Mas fuerte en d[0], o en d[n - 1] si "arriba".
void reflejar(uint8_t *d, uint8_t n, const uint8_t *s, uint8_t ns, uint8_t &r, bool arriba) {
  uint16_t suma[4] = {0, 0, 0, 0};
  for (uint8_t i = 0; i < ns; i++) suma[s[i] >> 6] += s[i] & 63;
  uint8_t c = 0;
  for (uint8_t k = 1; k < 4; k++) if (suma[k] > suma[c]) c = k;
  uint16_t v = (uint16_t)(suma[0] + suma[1] + suma[2] + suma[3]) * 2 / ns;
  if (v > 40) v = 40;                               // como mucho ~60 %: es un reflejo
  r = v > r ? (uint8_t)((r + v + 1) >> 1) : (uint8_t)(r - ((r - v + 7) >> 3));
  for (uint8_t i = 0; i < n; i++) {                 // se apaga hacia el otro lado
    uint8_t w = (uint16_t)r * (255 - (uint16_t)(arriba ? n - 1 - i : i) * 160 / n) >> 8;
    d[i] = w ? (uint8_t)((c << 6) | w) : 0;
  }
}

// Pinta las tiras que no son del lienzo, segun el modo (se llama antes de enviar cada imagen)
void pintarZonas() {
  if (zonaLienzo == 255) return;
  uint8_t nivel = 0;
  if (modoZonas == Z_TURNOS) {                      // la zona que descansa respira suave
    nivel = 3 + (seno((uint8_t)(ahora() >> 4)) >> 5);   // 3..10 (de 63), unos 4 s
    unsigned long d = ahora() - tLienzo;
    if (d < 1000) nivel = (uint16_t)nivel * d / 1000;  // entra poco a poco
  }
  for (uint8_t q = 0; q < nTiras; q++) {
    if (colDe[q] != 255) continue;
    uint8_t *d = tiraMem(q) + nPared;
    const uint8_t *s = luz[fuente[q]];
    if (modoZonas == Z_IGUALES) memcpy(d, s, nL);
    else if (modoZonas == Z_ALREVES) { for (uint8_t i = 0; i < nL; i++) d[i] = s[nL - 1 - i]; }
    else if (modoZonas == Z_AMBIENTE) reflejar(d, nL, s, nL, reflejo[q], false);   // mas fuerte al inicio
    else memset(d, nivel, nL);                      // por turnos (color principal)
  }
}

// recorre los LED del lienzo en el orden fisico del cable (como una serpiente)
void ponerCamino(int16_t p, uint8_t v, uint8_t c) {
  int16_t tot = totalLeds();
  while (p < 0) p += tot;
  while (p >= tot) p -= tot;
  uint8_t k = p / nL;
  int16_t j = p - (int16_t)k * nL;
  uint8_t q = camino[k];                   // tira del cable
  poner(colDe[q], (((revMask >> q) ^ lienzoInv) & 1) ? nL - 1 - j : j, v, c);
}

// ===================== la pared (cuando va por su cuenta) =====================
// Con nPared LED de pared al inicio de cada tira, el efecto solo dibuja en el techo y la
// pared hace una de estas cosas (se pinta justo antes de enviar cada imagen):
enum { P_SIGUE, P_VUMETRO, P_PULSO, P_REFLEJO, P_FONDO, P_ESTROBO, P_APAGADA, P_VU0 };
// Vumetros con colores propios (no los del techo): 3 colores de la barra (abajo, medio, arriba),
// el de la bola del pico (que se queda arriba y cae despacio) y el estilo:
// 0 normal, 1 degradado (mas luz cuanto mas alto), 2 espejo (desde el centro), 3 chispas, 4 a puntos
// La bola es blanca en todos: flota medio segundo y cae hasta la barra, que la vuelve a subir
#define VU_N 13
const uint8_t VU_COL[VU_N][13] PROGMEM = {
  {0x6D,0x28,0xD9, 0x9D,0x4E,0xF5, 0xC4,0xB5,0xFD, 0xFF,0xFF,0xFF, 1},   // amatista: morado, bola blanca
  {0x1E,0x3A,0x8A, 0x1D,0x4E,0xD8, 0x60,0xA5,0xFA, 0xFF,0xFF,0xFF, 0},   // cobalto
  {0x04,0x78,0x57, 0x05,0x96,0x69, 0x6E,0xE7,0xB7, 0xFF,0xFF,0xFF, 2},   // esmeralda
  {0x9F,0x12,0x39, 0xBE,0x12,0x3C, 0xFB,0x71,0x85, 0xFF,0xFF,0xFF, 3},   // rubi
  {0x92,0x40,0x0E, 0xB4,0x53,0x09, 0xFB,0xBF,0x24, 0xFF,0xFF,0xFF, 1},   // ambar
  {0x6B,0x21,0xA8, 0xA2,0x1C,0xAF, 0xF0,0xAB,0xFC, 0xFF,0xFF,0xFF, 0},   // orquidea
  {0x85,0x4D,0x0E, 0xA1,0x62,0x07, 0xFD,0xE6,0x8A, 0xFF,0xFF,0xFF, 2},   // champan
  {0x0E,0x74,0x90, 0x06,0xB6,0xD4, 0xA5,0xF3,0xFC, 0xFF,0xFF,0xFF, 1},   // turquesa
  {0xB9,0x1C,0x1C, 0xEA,0x58,0x0C, 0xF4,0x72,0xB6, 0xFF,0xFF,0xFF, 0},   // atardecer: rojo, naranja, rosa
  {0x1E,0x40,0xAF, 0x38,0xBD,0xF8, 0xE0,0xF2,0xFE, 0xFF,0xFF,0xFF, 4},   // hielo: a puntos
  {0xDC,0x26,0x26, 0xF9,0x73,0x16, 0xFA,0xCC,0x15, 0xFF,0xFF,0xFF, 3},   // fuego: con chispas
  {0x5B,0x21,0xB6, 0x81,0x8C,0xF8, 0xDD,0xD6,0xFE, 0xFF,0xFF,0xFF, 2},   // lavanda: espejo
  {0x06,0x5F,0x46, 0x0D,0x94,0x88, 0x2D,0xD4,0xBF, 0xFF,0xFF,0xFF, 4},   // oceano: a puntos
};
#define P_CHISPAS (P_VU0 + VU_N)              // chispas de colores que estallan en cada golpe
#define ES_VU (modoPared >= P_VU0 && modoPared < P_CHISPAS)
#define P_MODOS (P_CHISPAS + 1)                // P_SIGUE: no va por su cuenta (el efecto usa la tira entera)
uint8_t modoPared = P_SIGUE;
uint8_t vu[MAX_TIRAS];           // altura del vumetro (o fuerza del reflejo) de cada tira
uint8_t golpePared = 0;          // el ultimo golpe que ha visto la pared
uint16_t pico[MAX_TIRAS];        // bola del pico de los vumetros de color (en 1/16 de LED)
uint8_t esperaPico[MAX_TIRAS];
uint8_t nivelU = 0;              // nivel de la musica (orden U, del oido de la Raspberry); 0 = a golpes al azar   // imagenes que la bola se queda arriba antes de caer

// Vumetro de color: barra de niv LED (color por altura) y la bola del pico, que cae despacio
void vuColor(uint8_t q, uint8_t *d, uint8_t niv, uint8_t est) {
  uint8_t n = nPared;
  uint16_t ni = (uint16_t)niv << 4;
  if (ni >= pico[q]) { pico[q] = ni; esperaPico[q] = 15; }
  else if (esperaPico[q]) esperaPico[q]--;
  else pico[q] = pico[q] > 7 ? pico[q] - 7 : 0;
  uint8_t pk = pico[q] >> 4;
  memset(d, 0, n);
  if (est == 2) {                                   // espejo: desde el centro hacia los dos lados
    uint8_t m = n / 2, h = niv / 2, hp = pk / 2;
    for (uint8_t i = 0; i < h && i < m; i++) {
      uint8_t x = (uint8_t)(((uint16_t)i * 3 / m) << 6) | 63;
      d[m + i] = x; d[m - 1 - i] = x;
    }
    if (hp && hp < m) { d[m + hp] = 0xFF; d[m - 1 - hp] = 0xFF; }
    return;
  }
  for (uint8_t i = 0; i < niv && i < n; i++)
    if (est != 4 || i % 3 != 2) d[i] = (uint8_t)(((uint16_t)i * 3 / n) << 6) | (est == 1 ? 14 + (uint16_t)i * 49 / n : 63);
  if (est == 3 && niv + 2 < n && !azar(3)) d[niv + 1 + azar(n - niv - 1)] = (3 << 6) | 36;   // chispas
  if (pk) for (uint8_t k = pk; k < pk + 2 && k < n; k++) d[k] = 0xFF;
}

// Barra de vumetro en n LED desde d[0]: niv LED en 3 colores (abajo el 0, en medio el 1 y
// arriba el 2) y el pico (color 3) en pic y pic + 1 (pic = 0: sin pico)
void barra(uint8_t *d, uint8_t n, uint8_t niv, uint8_t pic) {
  uint8_t z = niv / 3;
  for (uint8_t i = 0; i < n; i++) d[i] = i < niv ? (uint8_t)((i < z ? 0 : (i < 2 * z ? 1 : 2)) << 6 | 63) : 0;
  if (pic) for (uint8_t k = pic; k < pic + 2 && k < n; k++) d[k] = 0xFF;
}

// Escena autónoma del tramo de pared, comparte únicamente el reloj musical.
uint8_t escenaPared = 0, temaPared = 0, brilloPared = 255;
void paredEscena() {
  uint8_t f = faseGolpe();
  for (uint8_t q = 0; q < nTiras; q++) {
    uint8_t *d = tiraMem(q);
    for (uint8_t i = 0; i < nPared; i++) {
      uint8_t v = 255, c = (q + (nGolpe >> 2)) & 3;
      uint8_t pos = (uint16_t)f * nPared >> 8;
      if (escenaPared == 1) {
        int distancia = absi(2 * i - nPared);
        v = absi(distancia - pos) < 4 ? 255 - f : 0;
      } else if (escenaPared == 2) {
        int destino = (q & 1) ? nPared - 1 - pos : pos;
        v = absi(i - destino) < 3 ? 255 : 0;
      } else if (escenaPared == 4) v = cuad(255 - f);
      else if (escenaPared == 5) v = f >= 128 ? cuad((255 - f) * 2) : 0;
      else if (escenaPared == 6) v = seno(f + i * 8 + q * 32);
      d[i] = codificar((uint16_t)v * brilloPared / 255, c);
    }
  }
}

void pintarPared() {
  if (!nPared) return;
  if (escenaPared) { paredEscena(); return; }
  bool nuevo = nGolpe != golpePared;
  golpePared = nGolpe;
  uint8_t f = faseGolpe(), x = 0;
  if (modoPared == P_PULSO) x = codificar(cuad(255 - f), (nGolpe & 3) ? 0 : 3);       // fogonazo en cada golpe (el uno, color 3)
  else if (modoPared == P_FONDO) x = codificar(40 + (seno((uint8_t)(ahora() >> 5)) >> 2), 0);   // luz de fondo que respira (~8 s)
  else if (modoPared == P_ESTROBO) x = (f & 32) ? 0 : 0xFF;                            // 4 destellos por golpe, color 3
  for (uint8_t q = 0; q < nTiras; q++) {
    uint8_t *d = tiraMem(q);
    if (modoPared == P_CHISPAS) {                   // chispas: se apagan poco a poco y estallan en el golpe
      for (uint8_t i = 0; i < nPared; i++) d[i] = (d[i] & 63) > 3 ? d[i] - 3 : 0;
      for (uint8_t k = f < 40 ? 3 : 1; k; k--) if (azar(255) > f) d[azar(nPared)] = (azar(4) << 6) | 63;
    } else if (ES_VU) {                             // vumetro de color: lo mismo, con su bola que cae despacio
      if (nivelU) { vu[q] = (uint16_t)(nPared - azar(4)) * nivelU >> 8; f = 0; }   // con el oido: la musica de verdad
      else if (nuevo) vu[q] = (uint16_t)nPared * (((nGolpe & 3) ? 110 : 190) + azar(66)) >> 8;
      vuColor(q, d, (uint16_t)vu[q] * (255 - f) >> 8, pgm_read_byte(&VU_COL[modoPared - P_VU0][12]));
    } else if (modoPared == P_VUMETRO) {            // cada golpe, una altura al azar (en el uno, mas alta)
      if (nivelU) { vu[q] = (uint16_t)(nPared - azar(4)) * nivelU >> 8; f = 0; }
      else if (nuevo) vu[q] = (uint16_t)nPared * (((nGolpe & 3) ? 110 : 190) + azar(66)) >> 8;
      barra(d, nPared, (uint16_t)vu[q] * (255 - f) >> 8, (uint16_t)vu[q] * (255 - (f >> 1)) >> 8);
    } else if (modoPared == P_REFLEJO) reflejar(d, nPared, d + nPared, nL, vu[q], true);   // el color del techo, mas fuerte arriba
    else memset(d, x, nPared);                      // pulso, fondo, estrobo o apagada
  }
}

// =====================================================================
//                               EFECTOS
// =====================================================================

// ---------- BARRIDOS Y COMETAS ----------

// Barrido: una franja cruza todas las tiras a la vez, con cabeza blanca y estela de color
void efBarrido() {
  int pos = -3; uint8_t c = 0; bool ida = true;
  while (sigue()) {
    fundir(205);   // estela mas larga y luminosa
    cambiarColor(3, c);
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t k = 0; k < 4; k++) {   // cometa un LED mas larga
        int p = pos - k;
        poner(t, ida ? p : nL - 1 - p, 255, 3);
      }
    mostrar();
    pos += 3;
    if (pos > nL + 45) { pos = -3; ida = !ida; c = (c + 1) % 3; }
  }
}

// Diagonal: barrido en escalera, cada tira de un color, ida y vuelta
void efDiagonal() {
  int pos = 0; bool ida = true;
  while (sigue()) {
    fundir(195);   // estela mas larga
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t k = 0; k < 4; k++) {   // estela de 4 LED
        int p = pos - t * 12 - k;   // mas inclinacion entre tiras
        poner(t, ida ? p : nL - 1 - p, 255, t % 3);
      }
    mostrar();
    pos += 3;
    if (pos > nL + nT * 12 + 30) { pos = 0; ida = !ida; }
  }
}

// Contrarios: tiras impares hacia delante y pares hacia atras, en dos colores
void efContrarios() {
  int pos = 0;
  while (sigue()) {
    fundir(175);
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t k = 0; k < 3; k++) {
        int p = pos - k;
        poner(t, (t & 1) ? nL - 1 - p : p, 255, t & 1);
      }
    mostrar();
    pos += 3;
    if (pos > nL + 30) pos = 0;
  }
}

// Rebotes: cada tira rebota de punta a punta, desfasada de la anterior
void efRebotes() {
  int pos = 0;
  const int ciclo = 2 * nL;
  while (sigue()) {
    fundir(165);
    for (uint8_t t = 0; t < nT; t++) {
      int p = (pos + t * 25) % ciclo;
      if (p >= nL) p = ciclo - 1 - p;
      for (int8_t k = -2; k <= 2; k++) poner(t, p + k, 255, t % 4);
    }
    mostrar();
    pos = (pos + 3) % ciclo;
  }
}

// Pendulos: cada tira oscila a una velocidad un poco distinta;
// salen juntos y van formando olas y dibujos
void efPendulos() {
  uint16_t fase[MAX_TIRAS];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) fase[t] = 0;
  int16_t amp = mitad > 4 ? (mitad - 4) * 16 : 0;      // recorrido del pendulo
  while (sigue()) {
    fundir(160);
    for (uint8_t t = 0; t < nT; t++) {
      fase[t] += 560 + t * 70;
      int16_t s = (int16_t)seno(fase[t] >> 8) - 128;
      int16_t pos16 = mitad * 16 + (int16_t)(((int32_t)s * amp) / 128);
      puntoSuave(t, pos16, 255, t % 4, 3);
    }
    mostrar();
  }
}

// Meteoros: cabeza blanca y cola que se deshace en chispas
void efMeteoros() {
  int16_t pos[MAX_TIRAS]; int8_t vel[MAX_TIRAS]; uint8_t col[MAX_TIRAS];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) { vel[t] = 0; pos[t] = 0; col[t] = 0; }
  while (sigue()) {
    fundirAzar(185);   // las colas duran mas y chisporrotean
    for (uint8_t t = 0; t < nT; t++) {
      cambiarColorTira(t, 3, col[t]);
      if (vel[t] == 0) {
        if (azar(16) == 0) {   // mas meteoros a la vez
          bool atras = rnd8() & 1;
          vel[t] = (2 + azar(3)) * (atras ? -1 : 1);
          pos[t] = atras ? nL - 1 : 0;
          col[t] = azar(3);
        }
        continue;
      }
      int8_t paso = vel[t] > 0 ? 1 : -1;
      for (uint8_t k = 0; k < 4; k++) poner(t, pos[t] - k * paso, 255, 3);   // cabeza mas marcada
      pos[t] += vel[t];
      if (pos[t] < -5 || pos[t] > nL + 5) vel[t] = 0;
    }
    mostrar();
  }
}

// Cruce: un color va hacia delante y otro hacia atras; se cruzan en el centro
void efCruce() {
  int pos = 0;
  while (sigue()) {
    fundir(190);   // estela mas larga
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t k = 0; k < 5; k++) {   // cometas mas largas
        int p = pos - k - t * 8;   // mas desfase entre tiras
        poner(t, p, 255, 0);
        poner(t, nL - 1 - p, 255, 1);
      }
    mostrar();
    pos += 3;
    if (pos > nL + 50) pos = 0;
  }
}

// Serpiente: recorre todas las tiras siguiendo el cable (2 o 3 serpientes)
void efSerpiente() {
  int16_t cab = 0;
  uint8_t n = 2 + azar(2);   // casi siempre 2 o 3, mas juego
  while (sigue()) {
    fundir(225);
    int16_t tot = totalLeds();
    for (uint8_t s = 0; s < n; s++)
      for (uint8_t k = 0; k < 5; k++) ponerCamino(cab + s * (tot / n) - k, 255, s);   // cola mas larga
    mostrar();
    cab += 4;
    if (cab >= tot) cab -= tot;
  }
}

// Bolas que rebotan con gravedad contra el principio de las tiras
void efBolas() {
  // Posición y velocidad en dieciseisavos de LED. Evita emular float en el Uno.
  int16_t h[MAX_TIRAS], v[MAX_TIRAS] = {};
  int16_t tope = nL > 3 ? (nL - 3) * 16 : 0;
  for (uint8_t t = 0; t < nT; t++) {
    int a = nL - 5 - t * 15;
    h[t] = a > 0 ? a * 16 : 0;
  }
  while (sigue()) {
    fundir(175);
    for (uint8_t t = 0; t < nT; t++) {
      v[t] -= 3;
      h[t] += v[t];
      if (h[t] <= 0) {
        h[t] = 0;
        v[t] = -v[t] * 7 / 8;
        if (v[t] < 24) v[t] = 96 + azar(31);
      }
      if (h[t] > tope) { h[t] = tope; v[t] = 0; }
      puntoSuave(t, h[t], 255, t % 4, 4);
    }
    mostrar();
  }
}

// Color solido: todo de un color; en cada compas pasa al siguiente (colores 0, 1, 2) con un
// fundido suave. Con los colores iguales (escena de colores propios) se queda fijo, sin fundido.
void efSolido() {
  while (sigue()) {
    uint8_t f = faseGolpe(), g = nGolpe & 3, c = (nGolpe >> 2) % 3, v = 255;
    bool cambia = memcmp(PAL[c], PAL[(c + 1) % 3], 3);
    if (cambia && g == 3 && f > 128) v = (255 - f) * 2;            // se apaga al final del compas
    else if (g == 0 && f < 128 && memcmp(PAL[c], PAL[(c + 2) % 3], 3)) v = 128 + f;   // y entra el siguiente
    todo(v, c);
    mostrar();
  }
}

// Disparos: rayos rapidos y cortos en calles y sentidos al azar
struct Disparo { int8_t t; int16_t pos; int8_t vel; uint8_t c; };
void efDisparos() {
  const uint8_t N = 10;
  Disparo d[N];
  for (uint8_t k = 0; k < N; k++) d[k].t = -1;
  while (sigue()) {
    fundir(150);   // la estela del rayo dura un poco mas
    if (azar(3) == 0)   // disparan mas a menudo
      for (uint8_t k = 0; k < N; k++) if (d[k].t < 0) {
        bool atras = rnd8() & 1;
        d[k].t = azar(nT);
        d[k].vel = (5 + azar(4)) * (atras ? -1 : 1);
        d[k].pos = atras ? nL - 1 : 0;
        d[k].c = azar(4);
        break;
      }
    for (uint8_t k = 0; k < N; k++) if (d[k].t >= 0) {
      int8_t paso = d[k].vel > 0 ? 1 : -1;
      for (int8_t s = 0; s != d[k].vel; s += paso) poner(d[k].t, d[k].pos + s, 255, d[k].c);
      d[k].pos += d[k].vel;
      if (d[k].pos < 0 || d[k].pos >= nL) d[k].t = -1;
    }
    mostrar();
  }
}

// Colision: dos cometas chocan en el centro y explotan hacia fuera
void efColision() {
  while (sigue()) {
    limpiar();
    for (int pos = 0; pos <= mitad && sigue(); pos += 3) {
      fundir(160);
      for (uint8_t t = 0; t < nT; t++)
        for (uint8_t k = 0; k < 3; k++) {
          poner(t, pos - k, 255, 0);
          poner(t, nL - 1 - pos + k, 255, 1);
        }
      mostrar();
    }
    for (int r = 0; r < mitad + 20 && sigue(); r += 3) {
      fundir(190);
      if (r == 0) for (uint8_t t = 0; t < nT; t++) segmento(t, mitad - 6, mitad + 6, 255, 3);
      for (uint8_t t = 0; t < nT; t++) {
        int rr = r - absi(t - centro) * 5;
        if (rr < 0) continue;
        uint8_t v = rr < 60 ? 255 - rr * 3 : 75;
        for (uint8_t k = 0; k < 3; k++) { poner(t, mitad + rr + k, v, 2); poner(t, mitad - rr - k, v, 2); }
      }
      mostrar();
    }
    for (uint8_t n = 0; n < 12 && sigue(); n++) { fundir(170); mostrar(); }
  }
}

// Pintura: las tiras se van pintando de un color, luego de otro, con borde blanco
void efPintura() {
  uint8_t c = 0, pase = 0; int pos = 0;
  while (sigue()) {
    uint8_t v = (pase & 1) ? 110 : 255;
    for (uint8_t t = 0; t < nT; t++) {
      int p = pos - t * 15;
      for (uint8_t k = 0; k < 3; k++) fijar(t, p + k, v, c);
      for (uint8_t k = 3; k < 6; k++) fijar(t, p + k, 255, 3);
    }
    mostrar();
    pos += 3;
    if (pos > nL + nT * 15 + 3) { pos = 0; pase++; c = (c + 1) % 3; }
  }
}

// Cortina: se abre desde el centro (la tira del medio primero) y se cierra
void efCortina() {
  uint8_t c = 0;
  while (sigue()) {
    for (int r = 0; r <= mitad + 15 && sigue(); r += 3) {
      for (uint8_t t = 0; t < nT; t++) {
        int rr = r - absi(t - centro) * 6;
        if (rr >= 0) { segmento(t, mitad - rr, mitad + rr, 255, c); fijar(t, mitad - rr, 255, 3); fijar(t, mitad + rr, 255, 3); }
      }
      mostrar();
    }
    for (uint8_t t = 0; t < nT; t++) columna(t, 255, c);
    esperar(250);
    for (int r = mitad + 15; r >= -3 && sigue(); r -= 3) {
      for (uint8_t t = 0; t < nT; t++) {
        int rr = r - absi(t - centro) * 6;
        if (rr < 0) { columna(t, 0); continue; }
        segmento(t, 0, mitad - rr - 1, 0);
        segmento(t, mitad + rr + 1, nL - 1, 0);
      }
      mostrar();
    }
    esperar(150);
    c = (c + 1) % 3;
  }
}

// Pulsos: ondas suaves que viajan por las tiras en los dos sentidos
struct Pulso { int8_t t; int16_t pos; int8_t vel; uint8_t c; };
void efPulsos() {
  const uint8_t N = 10;
  Pulso p[N];
  for (uint8_t k = 0; k < N; k++) p[k].t = -1;
  while (sigue()) {
    limpiar();
    if (azar(4) == 0)   // salen mas ondas
      for (uint8_t k = 0; k < N; k++) if (p[k].t < 0) {
        bool atras = rnd8() & 1;
        p[k].t = azar(nT);
        p[k].vel = (24 + azar(32)) * (atras ? -1 : 1);
        p[k].pos = atras ? (nL + 10) * 16 : -10 * 16;
        p[k].c = azar(3);
        break;
      }
    for (uint8_t k = 0; k < N; k++) if (p[k].t >= 0) {
      campana(p[k].t, p[k].pos, 12, p[k].c);   // ondas mas anchas y visibles
      p[k].pos += p[k].vel;
      if (p[k].pos < -12 * 16 || p[k].pos > (nL + 12) * 16) p[k].t = -1;
    }
    mostrar();
  }
}

// ---------- COLUMNAS (tiras enteras) ----------

// Una a una: se enciende una tira entera y se apaga, de la primera a la ultima y vuelta
void efUnaAUna() {
  int8_t t = 0, dir = 1; uint8_t c = 0;
  while (sigue()) {
    columna(t, 255, c);
    mostrar();
    for (uint8_t f = 0; f < 6 && sigue(); f++) { fundir(178); mostrar(); }
    if (nT < 2) { c = (c + 1) % 3; continue; }
    t += dir;
    if (t >= nT - 1 || t <= 0) { dir = -dir; c = (c + 1) % 3; }
  }
}

// Llenar y vaciar: se van quedando encendidas una tras otra, y se apagan
void efLlenarVaciar() {
  bool alReves = false;
  while (sigue()) {
    for (uint8_t n = 0; n < nT && sigue(); n++) {
      uint8_t t = alReves ? nT - 1 - n : n;
      rampaColumna(t, t % 4, true); esperar(130);
    }
    esperar(350);
    for (uint8_t n = 0; n < nT && sigue(); n++) {
      uint8_t t = alReves ? nT - 1 - n : n;
      rampaColumna(t, t % 4, false); esperar(130);
    }
    esperar(250);
    alReves = !alReves;
  }
}

// Centro hacia fuera: tira del medio, luego las de al lado, luego los extremos
void efCentroFuera() {
  int8_t dmax = centro > nT - 1 - centro ? centro : nT - 1 - centro;
  int8_t d = 0, dir = 1;
  while (sigue()) {
    columna(centro - d, 255, d); columna(centro + d, 255, d);
    mostrar();
    for (uint8_t f = 0; f < 7 && sigue(); f++) { fundir(178); mostrar(); }
    if (dmax == 0) continue;
    d += dir;
    if (d >= dmax || d <= 0) dir = -dir;
  }
}

// Ola de columnas: el brillo pasa suave de tira en tira
void efOlaColumnas() {
  uint16_t fase = 0;
  bool multi = rnd8() & 1;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++)
      columna(t, cuad(seno((uint8_t)((fase >> 8) - t * 40))), multi ? t % 4 : 0);
    mostrar();
    fase += 1800;
  }
}

// Relampagos: fogonazos en tiras al azar
void efRelampagos() {
  while (sigue()) {
    fundir(185);   // el fogonazo deja una estela corta
    if (azar(4) == 0) {   // relampaguea algo mas
      uint8_t t = azar(nT);
      uint8_t c = azar(3) == 0 ? azar(3) : 3;
      columna(t, 255, c);
      if (azar(2) == 0) columna(t + ((rnd8() & 1) ? 1 : -1), 190, c);   // vecina mas brillante
    }
    mostrar();
  }
}

// Sirena: tiras pares e impares en dos colores que se alternan
void efSirena() {
  bool turno = false;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) columna(t, 255, (t & 1) ^ turno);
    mostrar();
    for (uint8_t f = 0; f < 7 && sigue(); f++) { fundir(185); mostrar(); }
    turno = !turno;
  }
}

// Respiracion: todo se enciende y apaga suave; cada respiracion cambia de color
void efRespiracion() {
  uint32_t fase = 0;
  bool alterna = rnd8() & 1;   // tiras pares e impares a contratiempo
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint32_t f = fase + ((alterna && (t & 1)) ? 32768UL : 0);
      uint8_t v = cuad(seno((uint8_t)(f >> 8) + 192));
      columna(t, v, (uint8_t)((f >> 16) % 3));
    }
    mostrar();
    fase += 650;
  }
}

// Latido: "pum-pum" de corazon que sale de la tira central
uint8_t latidoGolpe(int16_t d, uint8_t pico) {
  if (d < 0 || d >= 260) return 0;
  if (d < 50) return (uint16_t)pico * (uint16_t)d / 50;
  return (uint16_t)pico * (uint16_t)(260 - d) / 210;
}
void efLatido() {
  paletaPropia(ROJO, ROSA, MAGENTA, BLANCO);
  unsigned long ini = ahora();
  while (sigue()) {
    int16_t ms = (ahora() - ini) % 1000;
    for (uint8_t t = 0; t < nT; t++) {
      int16_t m = ms - absi(t - centro) * 45;
      if (m < 0) m += 1000;
      uint8_t a = latidoGolpe(m, 255), b = latidoGolpe(m - 230, 170);
      columna(t, cuad(a > b ? a : b), absi(t - centro) >= 2 ? 1 : 0);
    }
    mostrar();
  }
}

// Ecualizador: barras que saltan como con musica, con marca de pico
void efEcualizador() {
  uint8_t nivel[MAX_TIRAS], pico[MAX_TIRAS], espera[MAX_TIRAS];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) { nivel[t] = 0; pico[t] = 0; espera[t] = 0; }
  uint8_t z1 = (uint16_t)nL * 2 / 5, z2 = (uint16_t)nL * 3 / 4;   // tres zonas mas equilibradas
  uint8_t compas = 0;
  while (sigue()) {
    compas++;
    bool bombo = (compas & 7) == 0;   // salto general mas a menudo
    limpiar();
    for (uint8_t t = 0; t < nT; t++) {
      if (bombo || azar(5) == 0) { uint8_t n = nL / 3 + azar(nL * 2 / 3); if (n > nivel[t]) nivel[t] = n; }   // barras mas nerviosas
      else nivel[t] = nivel[t] > 5 ? nivel[t] - 5 : 0;   // bajan un poco mas rapido
      if (nivel[t] >= pico[t]) { pico[t] = nivel[t]; espera[t] = 20; }
      else if (espera[t]) espera[t]--;
      else if (pico[t]) pico[t]--;
      for (uint8_t i = 0; i < nivel[t] && i < nL; i++) luz[t][i] = codificar(255, i < z1 ? 0 : (i < z2 ? 1 : 2));
      fijar(t, pico[t], 255, 3); fijar(t, pico[t] + 1, 255, 3);
    }
    mostrar();
  }
}

// Barras de carga: cada tira se va llenando a su ritmo y destella al completarse
void efCarga() {
  int16_t prog[MAX_TIRAS]; uint8_t vel[MAX_TIRAS];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) { prog[t] = -(int16_t)azar(200); vel[t] = 10 + azar(22); }
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      prog[t] += vel[t];
      if (prog[t] < 0) { fundirTira(t, 215); continue; }
      int16_t L = prog[t] >> 4;
      if (L >= nL) { columna(t, 255, 3); prog[t] = -500; vel[t] = 10 + azar(22); continue; }
      segmento(t, 0, L - 1, 150, t % 3);
      fijar(t, L, 255, 3);
    }
    mostrar();
  }
}

// ---------- DIBUJOS Y TEXTURAS ----------

// Teatro: lucecitas que avanzan a saltos, como las de los carteles de cine
void efTeatro() {
  uint8_t paso = 0, sub = 0;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t m = (t & 1) ? (6 - paso) % 6 : paso;
      for (uint8_t i = 0; i < nL; i++) {
        luz[t][i] = m == 0 ? codificar(255, 0) : (m == 3 ? codificar(255, 1) : 0);
        if (++m >= 6) m = 0;
      }
    }
    mostrar();
    if (++sub >= 3) { sub = 0; if (++paso >= 6) paso = 0; }
  }
}

// Rayas diagonales que avanzan (como un poste de barberia)
void efRayas() {
  uint8_t desp = 0;
  int8_t incl = (rnd8() & 1) ? 16 : -16;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t f = desp + t * incl;
      for (uint8_t i = 0; i < nL; i++) {
        luz[t][i] = codificar(cuad(tri((f & 127) << 1)), f >> 7);
        f += 8;
      }
    }
    mostrar();
    desp -= 5;
  }
}

// Bandas: bloques de los 4 colores que se deslizan; tiras alternas al reves
void efBandas() {
  uint8_t desp = 0, sub = 0;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t k = (t & 1) ? (60 - desp) % 60 : desp;
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t banda = k < 15 ? 0 : (k < 30 ? 1 : (k < 45 ? 2 : 3));
        uint8_t dentro = k - banda * 15;
        luz[t][i] = codificar((dentro == 0 || dentro == 14) ? 40 : 255, banda);
        if (++k >= 60) k = 0;
      }
    }
    mostrar();
    if (++sub >= 2) { sub = 0; if (++desp >= 60) desp = 0; }
  }
}

// Plasma: manchas de colores que se mueven como lava (a veces en espejo = caleidoscopio)
void efPlasma() {
  uint8_t t1 = 0, t2 = 0, t3 = 0;
  bool espejo = rnd8() & 1;
  while (sigue()) {
    t1 += 3; t2 += 2; t3 += 5;
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t tt = espejo ? absi(t - centro) : t;
      uint8_t ph = seno((uint8_t)(tt * 45 + t2)) >> 1;
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t x = espejo ? absi(i - mitad) : i;
        uint8_t s = ((uint16_t)seno((uint8_t)(x * 2 + t1)) + seno((uint8_t)(x * 3 + ph - t3))) >> 1;
        uint8_t d = absi((int16_t)(s & 63) - 32);          // distancia al centro de la mancha
        uint8_t v = d < 22 ? 255 : (32 - d) * 25;           // borde oscuro fino entre colores
        luz[t][i] = codificar(v, s >> 6);
      }
    }
    mostrar();
  }
}

// Aurora boreal: ondas lentas y suaves en verdes, turquesas y violetas
void efAurora() {
  paletaPropia(VERDE, TURQUESA, CIAN, VIOLETA);
  uint16_t fa = 0, fb = 0;
  while (sigue()) {
    fa += 3; fb += 2;
    for (uint8_t t = 0; t < nT; t++) {
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t a = seno((uint8_t)(i * 2 + fa + t * 23));
        uint8_t b = seno((uint8_t)(i * 3 - fb + t * 41));
        uint8_t v = cuad((uint16_t)a * b >> 8);
        uint8_t s = seno((uint8_t)(i + (fa >> 1) + t * 30));
        uint8_t c = s < 125 ? 0 : (s < 180 ? 1 : (s < 220 ? 2 : 3));   // mas turquesa y violeta
        luz[t][i] = codificar(v, c);
      }
    }
    mostrar();
  }
}

// Fuego: llamas que suben desde el principio de cada tira
uint8_t colorCalor(uint8_t q) {
  if (q < 60) return codificar((q * 7) >> 1, 0);   // rojo mas bajo y profundo
  if (q < 130) return codificar(255, 1);
  if (q < 200) return codificar(255, 2);   // mas amarillo antes de la punta
  return codificar(255, 3);
}
void efFuego() {
  paletaPropia(ROJO, NARANJA, AMARILLO, CALIDO);
  uint8_t calor[MAX_PUNTOS / 5 + MAX_TIRAS];     // 1 celda cada 5 LED
  memset(calor, 0, sizeof(calor));
  while (sigue()) {
    uint8_t celdas = (nL + 4) / 5;
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t *h = calor + t * celdas;
      for (uint8_t k = 0; k < celdas; k++) { uint8_t e = azar(28); h[k] = h[k] > e ? h[k] - e : 0; }   // llamas mas altas
      for (uint8_t k = celdas - 1; k >= 2; k--) h[k] = ((uint16_t)h[k - 1] + h[k - 2] + h[k - 2]) * 85 >> 8;
      if (azar(255) < 160) { uint8_t k = azar(celdas < 6 ? celdas : 6); uint16_t n = h[k] + 150 + azar(100); h[k] = n > 255 ? 255 : n; }   // mas chispas en la base
      for (uint8_t k = 0; k < celdas; k++) {
        uint8_t a = h[k], b = k + 1 < celdas ? h[k + 1] : 0;
        for (uint8_t s = 0; s < 5; s++) {
          uint8_t i = k * 5 + s;
          if (i >= nL) break;
          uint8_t w = s * 51;
          luz[t][i] = colorCalor(((uint16_t)a * (256 - w) + (uint16_t)b * w) >> 8);
        }
      }
    }
    mostrar();
  }
}

// Lluvia digital: gotas con cabeza blanca y cola verde que caen hacia el principio
void efMatrix() {
  paletaPropia(VERDE, LIMA, TURQUESA, BLANCO);
  int16_t pos[MAX_TIRAS][3]; uint8_t vel[MAX_TIRAS][3];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) for (uint8_t g = 0; g < 3; g++) { pos[t][g] = -1; vel[t][g] = 1; }
  while (sigue()) {
    fundir(235);   // colas verdes mas largas
    cambiarColor(3, 0);
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t g = 0; g < 3; g++) {
        if (pos[t][g] < 0) {
          if (azar(34) == 0) { pos[t][g] = nL - 1; vel[t][g] = 1 + azar(3); }   // gotas mas frecuentes
          continue;
        }
        for (uint8_t k = 0; k < vel[t][g]; k++) fijar(t, pos[t][g] - k, 255, 3);
        pos[t][g] -= vel[t][g];
      }
    mostrar();
  }
}

// Brasas: brillo calido que se aviva y se apaga a trozos
uint8_t colorBrasa(uint8_t q) {
  if (q < 110) return codificar(q * 2, 0);
  if (q < 180) return codificar(q + 40, 1);
  if (q < 230) return codificar(240, 2);
  return codificar(255, 3);
}
void efBrasas() {
  paletaPropia(ROJO, NARANJA, AMARILLO, CALIDO);
  uint8_t b[MAX_PUNTOS / 5 + MAX_TIRAS];         // 1 celda cada 5 LED
  for (uint8_t k = 0; k < sizeof(b); k++) b[k] = 22 + azar(40);
  while (sigue()) {
    uint8_t celdas = (nL + 4) / 5;
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t *h = b + t * celdas;
      for (uint8_t k = 0; k < celdas; k++) {
        if (azar(60) == 0) h[k] = 160 + azar(95);
        else if (h[k] > 34) h[k] -= ((h[k] - 30) >> 3) + 1;
        else h[k] = 22 + azar(12);
      }
      for (uint8_t k = 0; k < celdas; k++) {
        uint8_t a = h[k], c = k + 1 < celdas ? h[k + 1] : h[k];
        for (uint8_t s = 0; s < 5; s++) {
          uint8_t i = k * 5 + s;
          if (i >= nL) break;
          uint8_t w = s * 51;
          luz[t][i] = colorBrasa(((uint16_t)a * (256 - w) + (uint16_t)c * w) >> 8);
        }
      }
    }
    mostrar();
  }
}

// Titilar: cielo suave con estrellas que se encienden y apagan despacio
struct Estrella { uint8_t t; uint8_t i; uint8_t fase; uint8_t vel; };
void efTitilar() {
  const uint8_t N = 45;
  Estrella e[N];
  for (uint8_t k = 0; k < N; k++) {
    e[k].t = azar(nT) | (azar(4) << 4); e[k].i = azar(nL);
    e[k].fase = rnd8(); e[k].vel = 4 + azar(7);
  }
  while (sigue()) {
    todo(28, 0);   // fondo algo mas visible con la gamma
    for (uint8_t k = 0; k < N; k++) {
      uint8_t antes = e[k].fase;
      e[k].fase += e[k].vel;
      if (e[k].fase < antes) {
        e[k].t = azar(nT) | (azar(4) << 4); e[k].i = azar(nL); e[k].vel = 4 + azar(7);   // titileo mas variado
      }
      poner(e[k].t & 15, e[k].i, cuad(tri(e[k].fase)), e[k].t >> 4);
    }
    mostrar();
  }
}

// Purpurina: color de fondo con destellos que brillan y vuelven al fondo
void efPurpurina() {
  const uint8_t BASE = 60;
  todo(BASE, 0);
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t *p = luz[t];
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t x = p[i];
        if ((x >> 6) == 0) continue;
        uint8_t v = (uint16_t)(x & 63) * 215 >> 8;
        p[i] = v <= (BASE >> 2) ? codificar(BASE, 0) : (x & 0xC0) | v;
      }
    }
    for (uint8_t k = 0; k < 5; k++) fijar(azar(nT), azar(nL), 255, 1 + azar(3));
    mostrar();
  }
}

// Onda expansiva: anillos que salen del centro de las tiras
void efOnda() {
  uint16_t fase = 0;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t dy = absi(t - centro) * 10;
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t dx = absi(i - mitad);
        uint8_t d = dx > dy ? dx + (dy >> 1) : dy + (dx >> 1);
        uint16_t a = (uint16_t)d * 7 - fase;
        uint8_t s = seno((uint8_t)a);
        uint8_t v = s > 128 ? (s - 128) * 2 : 0;
        v = (uint16_t)cuad(v) * (255 - d * 2) >> 8;
        luz[t][i] = codificar(v, (a >> 8) & 3);
      }
    }
    mostrar();
    fase += 10;
  }
}

// Gotas: caen gotas al azar y las ondas se abren a los lados y a las tiras vecinas
struct Gota { int8_t t; uint8_t i; uint8_t r; uint8_t c; };
void efGotas() {
  const uint8_t N = 6;
  Gota g[N];
  for (uint8_t k = 0; k < N; k++) g[k].t = -1;
  while (sigue()) {
    fundir(175);   // las ondas dejan un rastro mas largo
    if (azar(5) == 0)   // caen mas gotas
      for (uint8_t k = 0; k < N; k++) if (g[k].t < 0) {
        g[k].t = azar(nT); g[k].i = azar(nL); g[k].r = 0; g[k].c = azar(3);
        break;
      }
    for (uint8_t k = 0; k < N; k++) if (g[k].t >= 0) {
      Gota &q = g[k];
      uint8_t v = 255 - q.r * 4;
      if (q.r == 0) segmento(q.t, q.i - 1, q.i + 1, 255, 3);
      poner(q.t, q.i + q.r, v, q.c); poner(q.t, q.i - q.r, v, q.c);
      if (q.r >= 8) {
        int r2 = q.r - 8; uint8_t v2 = v >> 1;
        poner(q.t - 1, q.i + r2, v2, q.c); poner(q.t - 1, q.i - r2, v2, q.c);
        poner(q.t + 1, q.i + r2, v2, q.c); poner(q.t + 1, q.i - r2, v2, q.c);
      }
      q.r += 2;
      if (q.r >= 60) q.t = -1;
    }
    mostrar();
  }
}

// Fuegos artificiales: cohetes que suben y explotan en chispas que caen
struct Chispa { uint8_t tc; int16_t pos; int16_t vel; uint8_t vida; };   // tc: tira+1 (4 bits) y color (2 bits)
void efFuegosArtificiales() {
  const uint8_t NCH = 36;
  Chispa ch[NCH];
  for (uint8_t k = 0; k < NCH; k++) ch[k].vida = 0;
  int8_t ct[2] = {-1, -1}; int16_t cp[2] = {0, 0}, cv[2] = {0, 0}; uint8_t espera[2] = {3, 24};
  while (sigue()) {
    fundir(195);   // las chispas dejan estela
    for (uint8_t r = 0; r < 2; r++) {
      if (ct[r] < 0) {
        if (espera[r]) espera[r]--;
        else { ct[r] = azar(nT); cp[r] = 0; cv[r] = 85 + azar(35); }
        continue;
      }
      int16_t antes = cp[r] >> 4;
      cv[r] -= 3;
      cp[r] += cv[r];
      int16_t ya = cp[r] >> 4;
      for (int16_t i = antes; i <= ya; i++) poner(ct[r], i, 120, 3);
      if (cv[r] <= 12 || ya >= nL - 4) {
        uint8_t c = azar(3);
        segmento(ct[r], ya - 3, ya + 3, 255, 3);
        uint8_t n = 0;
        for (uint8_t k = 0; k < NCH && n < 22; k++) if (!ch[k].vida) {   // explosion mas generosa
          int8_t t = ct[r] + (int8_t)azar(3) - 1;
          ch[k].pos = cp[r];
          ch[k].vel = (int16_t)azar(180) - 90;
          if (t != ct[r]) ch[k].vel /= 2;
          ch[k].tc = (uint8_t)(t + 1) | ((azar(5) == 0 ? 3 : c) << 4);
          ch[k].vida = 20 + azar(25);
          n++;
        }
        ct[r] = -1; espera[r] = 10 + azar(40);
      }
    }
    for (uint8_t k = 0; k < NCH; k++) if (ch[k].vida) {
      Chispa &s = ch[k];
      s.vel -= 2;
      s.vel -= s.vel / 16;
      s.pos += s.vel;
      s.vida--;
      if (s.pos < 0) { s.vida = 0; continue; }
      poner((int8_t)(s.tc & 15) - 1, s.pos >> 4, s.vida > 15 ? 255 : s.vida * 17, s.tc >> 4);
    }
    mostrar();
  }
}

// Billar: bolas que cruzan en diagonal por las tiras y rebotan en los bordes
struct Bola { int16_t x, vx, y, vy; };
void efBillar() {
  const int16_t XMAX = (nL - 2) * 16, YMAX = (nT - 1) * 64;
  Bola b[3];
  for (uint8_t k = 0; k < 3; k++) {
    b[k].x = 16 * (int16_t)azar(nL - 2); b[k].vx = (32 + azar(40)) * ((rnd8() & 1) ? 1 : -1);
    b[k].y = YMAX ? azar(YMAX > 255 ? 255 : YMAX) : 0;
    b[k].vy = YMAX ? (2 + azar(4)) * ((rnd8() & 1) ? 1 : -1) : 0;
  }
  while (sigue()) {
    fundir(195);
    for (uint8_t k = 0; k < 3; k++) {
      Bola &q = b[k];
      q.x += q.vx;
      if (q.x < 0) { q.x = -q.x; q.vx = -q.vx; } else if (q.x > XMAX) { q.x = 2 * XMAX - q.x; q.vx = -q.vx; }
      q.y += q.vy;
      if (q.y < 0) { q.y = -q.y; q.vy = -q.vy; } else if (q.y > YMAX) { q.y = 2 * YMAX - q.y; q.vy = -q.vy; }
      uint8_t t = q.y >> 6, f = q.y & 63;
      puntoSuave(t, q.x, 255 - f * 4, k, 2);
      if (f) puntoSuave(t + 1, q.x, f * 4, k, 2);
    }
    mostrar();
  }
}

// Tormenta: lluvia azul y relampagos blancos que parpadean
void efTormenta() {
  paletaPropia(AZUL, CELESTE, AZUL, BLANCO);
  static const uint8_t RAYOS[4] = {0x0B, 0x35, 0x67, 0x05};
  const uint8_t N = 16;
  int8_t gt[N]; int16_t gp[N];
  for (uint8_t k = 0; k < N; k++) { gt[k] = -1; gp[k] = 0; }
  uint8_t patron = 0, sub = 0, rt = 0; int r0 = 0, r1 = 0;
  while (sigue()) {
    fundir(165);   // la lluvia deja rastro
    if (azar(2) == 0)
      for (uint8_t k = 0; k < N; k++) if (gt[k] < 0) { gt[k] = azar(nT); gp[k] = nL - 1; break; }
    for (uint8_t k = 0; k < N; k++) if (gt[k] >= 0) {
      poner(gt[k], gp[k], 110, 1); poner(gt[k], gp[k] - 1, 110, 1);
      gp[k] -= 3;
      if (gp[k] < 0) gt[k] = -1;
    }
    if (!patron && azar(50) == 0) {   // relampaguea mas a menudo
      patron = RAYOS[azar(4)]; rt = azar(nT); r0 = azar(nL / 2 + 1); r1 = r0 + nL / 4 + azar(nL / 2 + 1); sub = 0;
    }
    if (patron) {
      if (patron & 1) { segmento(rt, r0, r1, 255, 3); if (rt > 0) segmento(rt - 1, r0 + 10, r1 - 20, 160, 3); }
      if (++sub >= 2) { sub = 0; patron >>= 1; }
    }
    mostrar();
  }
}

// Olas del mar: azules con crestas de espuma blanca
void efOlas() {
  paletaPropia(AZUL, CELESTE, CIAN, BLANCO);
  uint16_t f1 = 0, f2 = 0;
  while (sigue()) {
    f1 += 5; f2 += 3;
    for (uint8_t t = 0; t < nT; t++) {
      for (uint8_t i = 0; i < nL; i++) {
        uint8_t a = seno((uint8_t)(i * 4 - f1 + t * 30));
        uint8_t b = seno((uint8_t)(i * 7 + f2 - t * 20));
        uint8_t s = ((uint16_t)a * 3 + b) >> 2;
        uint8_t c = s < 140 ? 0 : (s < 188 ? 1 : (s < 228 ? 2 : 3));   // mas espuma en las crestas
        luz[t][i] = codificar(48 + ((uint16_t)s * 207 >> 8), c);   // fondo azul algo mas visible
      }
    }
    mostrar();
  }
}

// Apilar: bloques que viajan y se amontonan al final hasta llenar la tira
void efApilar() {
  const uint8_t BLOQUE = 10;
  uint8_t alto[MAX_TIRAS], vel[MAX_TIRAS], flash[MAX_TIRAS]; int16_t pos[MAX_TIRAS];
  for (uint8_t t = 0; t < MAX_TIRAS; t++) { alto[t] = 0; flash[t] = 0; vel[t] = 3 + azar(3); pos[t] = -BLOQUE - t * 8; }
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      if (flash[t]) {
        flash[t]--;
        columna(t, (flash[t] & 4) ? 255 : 40, 3);
        if (!flash[t]) { columna(t, 0); alto[t] = 0; pos[t] = -BLOQUE; }
        continue;
      }
      columna(t, 0);
      uint8_t nb = alto[t] / BLOQUE;
      for (uint8_t k = 0; k < nb; k++)
        segmento(t, nL - (k + 1) * BLOQUE + 1, nL - k * BLOQUE - 1, 255, k % 3);
      int16_t limite = nL - alto[t] - BLOQUE + 1;
      pos[t] += vel[t];
      if (pos[t] >= limite) {
        alto[t] += BLOQUE; pos[t] = -BLOQUE;
        if (alto[t] + BLOQUE > nL) flash[t] = 16;
        continue;
      }
      segmento(t, pos[t], pos[t] + BLOQUE - 2, 255, nb % 3);
    }
    mostrar();
  }
}

// Alterno: tiras salteadas en dos colores (0 y 1) que se cambian en cada golpe
void efAlterno() {
  while (sigue()) {
    uint8_t v = 255 - (faseGolpe() >> 2), b = nGolpe & 1;
    for (uint8_t t = 0; t < nT; t++) columna(t, v, (t & 1) ^ b);
    mostrar();
  }
}

// Estrellas: destellos rapidos por todas partes
void efEstrellas() {
  while (sigue()) {
    fundir(200);
    for (uint8_t n = 0; n < 3; n++) poner(azar(nT), azar(nL), 255, azar(4));
    mostrar();
  }
}

// =====================================================================
//              AL RITMO DE LA MUSICA  (golpe / nGolpe / faseGolpe)
//  Con Traktor (o TAP) van con los golpes de la musica; sin musica, con el
//  ritmo del propio Arduino (120 por minuto a velocidad 100 %).
// =====================================================================

// Golpes: todo se enciende en cada golpe y se apaga antes del siguiente;
// cambia de color en cada golpe y "el uno" de cada compas va en el color 3
void efGolpes() {
  while (sigue()) {
    uint8_t c = (nGolpe & 3) == 0 ? 3 : (nGolpe % 3);
    todo(cuad(255 - faseGolpe()), c);
    mostrar();
  }
}

// Persecucion: en cada golpe se enciende la siguiente tira y las demas se apagan
// poco a poco; cambia de sentido en cada compas (con una sola tira, 4 tramos)
void efPersecucion() {
  uint8_t total = nT > 1 ? nT : 4, vuelta = 2 * total - 2;
  while (sigue()) {
    fundir(165);   // la persecucion deja una estela mas larga
    uint8_t c = (nGolpe >> 2) & 3, t = nGolpe % vuelta;   // un compas de cada cuatro va en blanco
    if (t >= total) t = vuelta - t;
    if (nT > 1) columna(t, 255, c);
    else {
      int16_t a = (int16_t)t * nL / 4, b = (int16_t)(t + 1) * nL / 4 - 1;
      if (b < a) b = a;
      segmento(0, a, b, 255, c);
    }
    mostrar();
  }
}

// Barrido al ritmo: una franja cruza las tiras en un golpe exacto, en todas a la
// vez; cambia de sentido en cada golpe y de color en cada compas
void efBarridoRitmo() {
  while (sigue()) {
    bool ida = nGolpe & 1;
    uint8_t c = (nGolpe >> 2) % 3, f = faseGolpe();
    uint16_t p = (uint16_t)(ida ? f : 255 - f) * (uint16_t)(nL - 1) / 255;
    limpiar();
    for (uint8_t t = 0; t < nT; t++)
      for (uint8_t k = 0; k < 5; k++)
        poner(t, (int16_t)p + (ida ? -k : k), k ? 190 : 255, k ? c : 3);
    mostrar();
  }
}

// Estrobo al compas: fondo suave que respira, fogonazos en los golpes 2 y 4
// y estrobo rapido en el ultimo golpe de cada frase de 4 compases
void efEstroboCompas() {
  uint8_t par = 0;
  while (sigue()) {
    uint8_t k = nGolpe & 15;
    todo(20 + (seno((uint8_t)(ahora() >> 3)) >> 4), 0);   // fondo que respira, visible con la gamma
    if (k == 15 ? (par & 1) : ((k & 1) && faseGolpe() < 24)) todo(255, 3);
    par++;
    mostrar();
  }
}

// Subida: en 4 compases las tiras se llenan a saltos, un escalon por golpe;
// al final parpadean cada vez mas rapido y en "el uno" siguiente, fogonazo
void efSubida() {
  uint8_t par = 0;
  while (sigue()) {
    uint8_t k = nGolpe & 15, c = (nGolpe >> 4) % 3;          // golpe dentro de la frase; color por frase
    uint8_t alto = (uint16_t)(k + 1) * nL / 16;
    if (k >= 12 && !((par >> (15 - k)) & 1)) c = 3;          // el ultimo compas parpadea, cada vez mas rapido
    limpiar();
    if (!k && faseGolpe() < 40) todo(255, 3);                // fogonazo en "el uno" de la frase
    else for (uint8_t t = 0; t < nT; t++) { segmento(t, 0, alto - 1, 255, c); fijar(t, alto, 255, 3); }
    par++;
    mostrar();
  }
}

// Ondas al ritmo: en cada golpe sale una onda del centro de cada tira hacia
// los dos extremos y llega justo en el golpe siguiente; los colores van rotando
void efOndasRitmo() {
  while (sigue()) {
    uint8_t c = nGolpe & 3;
    int16_t r = (uint16_t)faseGolpe() * mitad / 255;
    fundir(165);   // la onda deja rastro entre golpes
    for (uint8_t t = 0; t < nT; t++) {
      campana(t, (int16_t)mitad * 16 + r * 16, 6, c);   // ondas mas anchas
      campana(t, (int16_t)mitad * 16 - r * 16, 6, c);
    }
    mostrar();
  }
}

// Vumetro: en cada golpe las barras saltan a una altura al azar y bajan suave;
// el punto de arriba (color 3) cae mas despacio
void efVumetro() {
  uint8_t alto[MAX_TIRAS] = {0};
  uint8_t ult = nGolpe;
  uint8_t minH = (uint16_t)nL * 3 / 5, ran = nL - minH;
  while (sigue()) {
    if (nGolpe != ult) {
      ult = nGolpe;
      for (uint8_t t = 0; t < nT; t++) alto[t] = minH + azar(ran + 1);
    }
    uint8_t f = faseGolpe();
    limpiar();
    for (uint8_t t = 0; t < nT; t++)                  // abajo, medio y arriba: 3 colores; el pico, el 4o
      barra(luz[t], nL, (uint16_t)alto[t] * (255 - f) >> 8, (uint16_t)alto[t] * (255 - (f >> 1)) >> 8);
    mostrar();
  }
}

// Laser: en cada golpe cruzan 2 o 3 rayos rapidos por tiras al azar (en un
// cuarto de golpe); en "el uno" disparan todas a la vez
void efLaser() {
  uint8_t cols = 0, ult = nGolpe, c = 0;
  while (sigue()) {
    if (nGolpe != ult) {
      ult = nGolpe;
      c = (c + 1) % 3;
      if ((nGolpe & 3) == 0) cols = 0xFF;
      else {
        cols = 0;
        uint8_t n = 2 + azar(2);
        for (uint8_t k = 0; k < n; k++) cols |= 1 << azar(nT);
      }
    }
    uint8_t f = faseGolpe();
    limpiar();
    if (f < 128) {                                // el rayo cruza en medio golpe, con estela
      int16_t p = (uint16_t)f * (nL + 12) / 128 - 6;
      for (uint8_t t = 0; t < nT; t++) {
        if (!((cols >> t) & 1)) continue;
        for (uint8_t k = 0; k < 8; k++)   // estela un LED mas larga
          poner(t, p - k, 255 - k * 34, k ? c : 3);
      }
    }
    mostrar();
  }
}

// Alternas: tiras pares en los golpes 1 y 3, impares en el 2 y el 4
void efAlternas() {
  while (sigue()) {
    uint8_t b = nGolpe & 3;
    uint8_t ini = ((b & 1) && nT > 1) ? 1 : 0;
    uint8_t v = cuad(255 - faseGolpe());
    limpiar();
    for (uint8_t t = ini; t < nT; t += 2) columna(t, v, b);   // los 4 golpes usan los 4 colores (el 4o, blanco)
    mostrar();
  }
}

// Cuatro tiempos: la tira en 4 tramos; cada golpe del compas enciende el
// suyo y se quedan hasta el final del compas; luego, otro color
void efCuatroTiempos() {
  while (sigue()) {
    uint8_t b = nGolpe & 3, c = (nGolpe >> 2) % 3;
    limpiar();
    for (uint8_t k = 0; k <= b; k++) {
      int16_t a = (int16_t)k * nL / 4, fin = (int16_t)(k + 1) * nL / 4 - 1;
      if (fin < a) fin = a;
      for (uint8_t t = 0; t < nT; t++) segmento(t, a, fin, 255, c);
    }
    mostrar();
  }
}

// =====================================================================
//         PRUEBAS  (para organizar las tiras desde la app)
// =====================================================================

// Identificar: cada tira de un color (rojo, verde, azul, rojo, verde...) y al
// INICIO de cada una tantas marcas blancas como su numero de columna (1 a 5)
void pruebaIdentificar() {
  paleta(ROJO, VERDE, AZUL, BLANCO);
  uint8_t k = 0;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      columna(t, 70, t % 3);
      for (uint8_t m = 0; m <= t; m++) segmento(t, m * 4, m * 4 + 1, (k & 16) ? 255 : 110, 3);
    }
    mostrar();
    k++;
  }
}

// Barra recta: una barra blanca va del inicio al final por todas las tiras a la vez.
// Si en alguna tira va al reves, esa tira esta "al reves" en la app.
void pruebaBarra() {
  paleta(ROJO, VERDE, AZUL, BLANCO);
  int pos = 0;
  while (sigue()) {
    for (uint8_t t = 0; t < nT; t++) {
      columna(t, 22, t % 3);
      segmento(t, pos - 8, pos - 3, 200, t % 3);
      segmento(t, pos - 2, pos, 255, 3);
    }
    mostrar();
    pos += 2;
    if (pos > nL + 12) pos = 0;
  }
}

// Recorrido del cable: un punto blanco recorre los LED en el orden en que les llegan
// los datos, desde el Arduino hasta el final de la ultima tira
void pruebaCamino() {
  paleta(ROJO, VERDE, AZUL, BLANCO);
  int16_t p = 0;
  while (sigue()) {
    fundir(210);
    for (uint8_t k = 0; k < 3; k++) ponerCamino(p - k, 255, 3);
    mostrar();
    p += 3;
    if (p >= totalLeds()) p = 0;
  }
}

// Colores: cada tira en tres tramos ROJO - VERDE - AZUL desde el inicio
// (si se ven otros colores, hay que cambiar el orden de color en la app)
void pruebaColores() {
  paleta(ROJO, VERDE, AZUL, BLANCO);
  uint8_t a = nL / 3, b = (uint16_t)nL * 2 / 3;
  for (uint8_t t = 0; t < nT; t++) {
    segmento(t, 0, a - 1, 200, 0);
    segmento(t, a, b - 1, 200, 1);
    segmento(t, b, nL - 1, 200, 2);
  }
  while (sigue()) mostrar();
}

// Blanco a media potencia en todas las tiras: si el final se ve amarillento o
// rojizo, a esa parte le falta alimentacion (+5V y GND tambien por ese lado)
void pruebaBlanco() {
  paleta(BLANCO, BLANCO, BLANCO, BLANCO);
  todo(128, 0);
  while (sigue()) mostrar();
}

// Pared y techo: la pared en rojo y el techo en azul; los dos LED de la esquina, en blanco.
// (El .ino monta el lienzo desde el primer LED del techo.)
void pruebaTramos() {
  paleta(ROJO, VERDE, AZUL, BLANCO);
  todo(90, 2);
  for (uint8_t t = 0; t < nT; t++) fijar(t, 0, 255, 3);
  for (uint8_t q = 0; q < nTiras; q++) {
    uint8_t *d = tiraMem(q);
    memset(d, codificar(90, 0), nPared);
    if (nPared) d[nPared - 1] = 0xFF;
  }
  while (sigue()) mostrar();
}

// =====================================================================
// Dos cabezas salen del centro al bombo. En el contratiempo aparece un eco
// más corto y oscuro. El primer golpe de cada compás abre todas las calles.
void efMartillo() {
  while (sigue()) {
    uint8_t f = faseGolpe(), ataque = f & 127;
    int radio = (uint16_t)ataque * mitad >> 7;
    bool eco = f >= 128;
    fundir(158);
    for (uint8_t t = 0; t < nT; t++) {
      if ((nGolpe & 3) && ((t ^ nGolpe) & 1)) continue;
      int r = eco ? radio / 2 : radio;
      uint8_t v = eco ? 120 : 255 - ataque;
      segmento(t, mitad - r - 2, mitad - r, v, nGolpe & 3);
      segmento(t, mitad + r, mitad + r + 2, v, nGolpe & 3);
    }
    mostrar();
  }
}

// Pares e impares intercambian la salida y el retorno cada compás.
void efRiel() {
  while (sigue()) {
    uint8_t f = faseGolpe();
    fundir(182);
    for (uint8_t t = 0; t < nT; t++) {
      uint8_t fase = f + ((t & 1) ? 128 : 0);
      int pos = (uint16_t)fase * nL >> 8;
      if ((t ^ (nGolpe >> 2)) & 1) pos = nL - 1 - pos;
      segmento(t, pos - 4, pos, 255, (t + (nGolpe >> 2)) & 3);
    }
    mostrar();
  }
}

//              LISTA DE EFECTOS (funcion, segundos por defecto)
//  El Arduino los numera en este orden y control_tiras.py saca de aqui sus nombres
//  (la app los reconoce por el nombre). Los nuevos, siempre al final.
// =====================================================================
#define EFECTOS(X) \
  X(efBarrido, 8)     X(efDiagonal, 8)      X(efContrarios, 8)   X(efRebotes, 8)     \
  X(efPendulos, 12)   X(efMeteoros, 9)      X(efCruce, 8)        X(efSerpiente, 9)   \
  X(efBolas, 10)      X(efSolido, 12)       X(efDisparos, 8)     X(efColision, 9)    \
  X(efPintura, 10)    X(efCortina, 9)       X(efPulsos, 8)       X(efUnaAUna, 8)     \
  X(efLlenarVaciar, 8) X(efCentroFuera, 8)  X(efOlaColumnas, 8)  X(efRelampagos, 7)  \
  X(efSirena, 6)      X(efRespiracion, 9)   X(efLatido, 8)       X(efEcualizador, 10) \
  X(efCarga, 10)      X(efTeatro, 8)        X(efRayas, 8)        X(efBandas, 8)      \
  X(efPlasma, 10)     X(efAurora, 10)       X(efFuego, 10)       X(efMatrix, 9)      \
  X(efBrasas, 9)      X(efTitilar, 9)       X(efPurpurina, 8)    X(efOnda, 9)        \
  X(efGotas, 9)       X(efFuegosArtificiales, 12) X(efBillar, 9) X(efTormenta, 10)   \
  X(efOlas, 10)       X(efApilar, 12)       X(efAlterno, 9)      X(efEstrellas, 7)   \
  X(efGolpes, 8)      X(efPersecucion, 8)   X(efBarridoRitmo, 8) X(efEstroboCompas, 8) \
  X(efSubida, 10)     X(efOndasRitmo, 8)    X(efVumetro, 8)      X(efLaser, 8)       \
  X(efAlternas, 8)    X(efCuatroTiempos, 8)    \
  X(efMartillo, 8)     X(efRiel, 8)

typedef void (*Efecto)();
struct Entrada { Efecto f; uint8_t segundos; };
#define ENTRADA(f, s) {f, s},
const Entrada LISTA[] PROGMEM = { EFECTOS(ENTRADA) };
#define NUM_EF (sizeof(LISTA) / sizeof(LISTA[0]))

// Los nombres no van en el Arduino (no caben): control_tiras.py los lee de esta lista.
#ifndef __AVR__
#define NOMBRE(f, s) #f,
const char *NOMBRES[] = { EFECTOS(NOMBRE) };
#endif
