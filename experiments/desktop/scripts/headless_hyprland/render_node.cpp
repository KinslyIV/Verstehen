// Gives aquamarine's headless backend a render node, so Hyprland can start with no seat or parent.
#include <cstdlib>
#include <fcntl.h>

namespace Aquamarine {
class CHeadlessBackend {
  public:
    int drmFD();
};
}

int Aquamarine::CHeadlessBackend::drmFD() {
    static const int fd = open(std::getenv("BENCH_RENDER_NODE"), O_RDWR | O_CLOEXEC);
    return fd;
}
