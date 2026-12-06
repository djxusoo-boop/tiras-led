// Adaptación de los periféricos del Uno para ejecutar el sketch en macOS y Linux.
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <poll.h>
#include <thread>
#include <unistd.h>
#include <vector>
#include <string>
#include "EEPROM.h"

#define PRISON_SIMULADOR 1
#define PROGMEM
#define F(s) s
#define pgm_read_byte(p) (*(p))
#define pgm_read_dword(p) (*(p))
#define pgm_read_ptr(p) (*(p))
#define memcpy_P memcpy
#define _BV(n) (1 << (n))
static uint8_t PORTD, DDRD, SREG, TCCR1A, TCCR1B;
static constexpr uint8_t CS10 = 0, CS12 = 2, PIND = 0xff;
static constexpr uint16_t TCNT1 = 0; // El reloj del host sigue durante el envío.
static void cli() {}
static uint8_t __builtin_avr_swap(uint8_t v) { return (v << 4) | (v >> 4); }

using Reloj = std::chrono::steady_clock;
static const auto inicio = Reloj::now();
static unsigned long micros() {
  return std::chrono::duration_cast<std::chrono::microseconds>(Reloj::now() - inicio).count();
}
static unsigned long millis() { return micros() / 1000; }
static void delayMicroseconds(unsigned us) { std::this_thread::sleep_for(std::chrono::microseconds(us)); }

class PuertoSerie {
public:
  void begin(unsigned) {}
  bool available() {
    pollfd entrada{STDIN_FILENO, POLLIN, 0};
    if (poll(&entrada, 1, 0) <= 0) return false;
    if (entrada.revents & POLLIN) return true;
    if (entrada.revents & (POLLERR | POLLHUP | POLLNVAL)) std::exit(0);
    return false;
  }
  int read() {
    if (!available()) { delayMicroseconds(250); return -1; }
    uint8_t c;
    if (::read(STDIN_FILENO, &c, 1) != 1) std::exit(0);
    return c;
  }
  void write(char c) { fputc(c, stdout); }
  void write(const char *s, size_t n) { fwrite(s, 1, n, stdout); }
  void print(char c) { write(c); }
  void print(const char *s) { fputs(s, stdout); }
  void print(int n) { fprintf(stdout, "%d", n); }
  void println() { fputc('\n', stdout); fflush(stdout); }
  template <class T> void println(T v) { print(v); println(); }
};
static PuertoSerie Serial;

static std::vector<uint8_t> trama;
static void simByte(uint8_t b) { trama.push_back(b); }
static void simImagen(uint8_t nt, uint8_t nl, uint8_t orden, bool inmediata = false);
static void simNegro();
uint16_t pilaLibre(); // Arduino genera este prototipo al compilar el .ino.

#include "../tiras_control/tiras_control.ino"

static uint8_t tirasAnteriores, largoAnterior, ordenAnterior;

static void simImagen(uint8_t nt, uint8_t nl, uint8_t orden, bool inmediata) {
  // Se leen los bytes después de gamma, limitador, apagón y ordenado del cable.
  static unsigned long ultimo = 0;
  if (trama.size() != static_cast<size_t>(3 * nt * nl)) {
    fputs("Trama con longitud incorrecta\n", stderr);
    std::abort();
  }
  tirasAnteriores = nt; largoAnterior = nl; ordenAnterior = orden;
  if (inmediata || millis() - ultimo >= 100) {
    ultimo = millis();
    const char hex[] = "0123456789ABCDEF";
    std::string linea = "#pix [";
    linea.reserve(12 + nt * (2 + nl * 9));
    size_t i = 0;
    for (unsigned q = 0; q < nt; q++) {
      if (q) linea += ',';
      linea += '[';
      for (unsigned j = 0; j < nl; j++) {
        uint8_t rgb[3];
        for (unsigned k = 0; k < 3; k++) rgb[ORDENES[orden][k]] = trama[i++];
        if (j) linea += ',';
        linea += '"';
        for (auto v : rgb) { linea += hex[v >> 4]; linea += hex[v & 15]; }
        linea += '"';
      }
      linea += ']';
    }
    linea += ']';
    Serial.println(linea.c_str());
  }
  trama.clear();
}

static void simNegro() {
  // El pulso de limpieza puede cubrir más LED que la instalación activa.
  if (trama.size() != MAX_PUNTOS * 3) std::abort();
  for (auto v : trama) if (v != 0) std::abort();
  if (tirasAnteriores) {
    // Muestra el negro sobre la geometría anterior, incluidos los LED retirados.
    trama.resize(3 * tirasAnteriores * largoAnterior);
    simImagen(tirasAnteriores, largoAnterior, ordenAnterior, true);
  } else trama.clear();
}

int main(int argc, char **argv) {
  if (argc != 2) return 2;
  try {
    EEPROM.abrir(argv[1]);
    setup();
    while (true) loop();
  } catch (const std::exception &e) {
    fprintf(stderr, "Simulador: %s\n", e.what());
    return 1;
  }
}
