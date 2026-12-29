"""Wait, at most 10 minutes, until other processes use under 0.35 cores for 20 s."""

import time

from bench.contention import cores_before

start = time.monotonic()
while (used := cores_before(20)) >= 0.35 and time.monotonic() - start < 600:
    print(f"busy: {used:.2f} cores", flush=True)
    time.sleep(10)
print(f"waited {time.monotonic() - start:.0f} s, {used:.2f} cores busy", flush=True)
