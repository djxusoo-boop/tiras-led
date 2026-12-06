#pragma once
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <stdexcept>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

// Una EEPROM privada por sesión de ensayo. El SO conserva las escrituras
// aunque se mate el proceso del firmware durante una prueba de reconexión.
class EepromSimulada {
  static constexpr size_t capacidad = 1024;
  uint8_t *datos = nullptr;
public:
  void abrir(const char *ruta) {
    int fd = open(ruta, O_RDWR | O_CREAT, 0600);
    if (fd < 0) throw std::runtime_error(strerror(errno));
    struct stat s{};
    if (fstat(fd, &s) || (s.st_size != 0 && s.st_size != capacidad) ||
        (s.st_size == 0 && ftruncate(fd, capacidad))) {
      close(fd);
      throw std::runtime_error("EEPROM de ensayo no disponible");
    }
    void *p = mmap(nullptr, capacidad, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED) throw std::runtime_error(strerror(errno));
    datos = static_cast<uint8_t *>(p);
    if (!s.st_size) memset(datos, 0xff, capacidad);
  }

  uint8_t read(size_t i) const { return datos[i]; }
  void update(size_t i, uint8_t v) { datos[i] = v; }
  template<class T> void get(size_t i, T &v) const { memcpy(&v, datos + i, sizeof(v)); }
  template<class T> void put(size_t i, const T &v) { memcpy(datos + i, &v, sizeof(v)); }
};

static EepromSimulada EEPROM;
