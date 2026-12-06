// Cada efecto avanza con un reloj virtual de 175 BPM. Recorre decenas de
// miles de fotogramas sin esperar a que pasen minutos de música real.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#define PROGMEM
#define pgm_read_byte(p) (*(p))
#define pgm_read_dword(p) (*(p))
#include "../tiras_control/efectos.h"

static constexpr unsigned limite = 256;
static unsigned fotograma, iluminados, ultimoGolpe;
unsigned long ahora() { return fotograma * 30UL; }
bool sigue() { return fotograma < limite; }
uint8_t faseGolpe() { return ((ahora() * 175) % 60000) * 256 / 60000; }

void mostrar() {
  pintarZonas();
  pintarPared();
  unsigned total = nTiras * nLT;
  for (unsigned i = total; i < MAX_PUNTOS; ++i) {
    if (mem[i]) { fprintf(stderr, "Escritura fuera de la geometría, LED %u\n", i); std::abort(); }
  }
  for (unsigned i = 0; i < total; ++i) {
    if (mem[i] & 63) { ++iluminados; break; }
  }
  ++fotograma;
  unsigned n = ahora() * 175 / 60000;
  nGolpe = n;
  golpe = n != ultimoGolpe;
  ultimoGolpe = n;
}

static bool probarModosPared() {
  nTiras = 4;
  nLT = 150;
  for (uint8_t q = 0; q < nTiras; ++q) posCol[q] = q;
  montarLienzo(255, 36);
  for (escenaPared = 1; escenaPared <= 6; ++escenaPared) {
    memset(mem, 0x7f, sizeof(mem));
    bool hayLuz = false, hayMovimiento = false;
    uint8_t anterior[MAX_LEDS] = {};
    for (fotograma = 0; fotograma < limite; ++fotograma) {
      nGolpe = ahora() * 175 / 60000;
      pintarPared();
      for (uint8_t q = 0; q < nTiras; ++q) {
        const auto tira = tiraMem(q);
        for (uint8_t i = 0; i < nPared; ++i) hayLuz |= (tira[i] & 63) != 0;
        for (uint8_t i = nPared; i < nLT; ++i) if (tira[i] != 0x7f) return false;
      }
      if (fotograma && memcmp(anterior, mem, nPared)) hayMovimiento = true;
      memcpy(anterior, mem, nPared);
    }
    if (!hayLuz || !hayMovimiento) return false;
  }
  return true;
}

int main() {
  struct Montaje { uint8_t tiras, largo, pared; };
  const Montaje montajes[] = {{1,1,0}, {2,8,0}, {4,150,0}, {4,150,36}, {7,150,0}, {8,131,12}};
  for (const auto m : montajes) {
    nTiras = m.tiras;
    nLT = m.largo;
    for (unsigned e = 0; e < NUM_EF; ++e) {
      for (uint8_t t = 0; t < nTiras; ++t) { posCol[t] = nTiras - 1 - t; zonaDe[t] = t % 3; }
      semilla = 157 + e;
      modoPared = m.pared ? P_REFLEJO : P_SIGUE;
      modoZonas = Z_IGUALES;
      revMask = 0xaa; lienzoInv = true;
      fotograma = iluminados = ultimoGolpe = 0;
      nGolpe = 0; golpe = true;
      limpiar();
      montarLienzo(m.pared ? 0 : 255, m.pared);
      usarTema(1);
      LISTA[e].f();
      if (fotograma < limite || (m.largo >= 131 && !iluminados)) {
        fprintf(stderr, "%s: %u fotogramas, %u con luz (%u x %u)\n",
                NOMBRES[e], fotograma, iluminados, m.tiras, m.largo);
        return 1;
      }
    }
  }
  if (!probarModosPared()) return 2;
  printf("%zu efectos, %zu montajes, %u fotogramas por efecto y montaje\n",
         NUM_EF, sizeof(montajes) / sizeof(*montajes), limite);
}
