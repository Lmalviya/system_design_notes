import time, sys
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

def cpu_work(n=6_000_000):
    # Pure-Python loop: holds the GIL the whole time (no I/O to release it)
    total = 0
    for i in range(n):
        total += i * i
    return total

def io_work(_=None):
    # time.sleep releases the GIL while waiting, like a network call
    time.sleep(1)

def timed(label, fn):
    t0 = time.perf_counter()
    fn()
    print(f"{label:<28} {time.perf_counter() - t0:5.2f}s")

if __name__ == "__main__":   # required: process pools re-import this file
    # sys._is_gil_enabled() exists on 3.13+; False on a free-threaded build
    gil = sys._is_gil_enabled() if hasattr(sys, "_is_gil_enabled") else True
    print(f"Python {sys.version.split()[0]}, GIL enabled: {gil}\n")

    print("CPU-bound, 2 jobs:")
    timed("  sequential", lambda: [cpu_work() for _ in range(2)])
    # ThreadPoolExecutor: a pool of OS threads; map() hands one job to each
    with ThreadPoolExecutor(max_workers=2) as ex:
        timed("  2 threads", lambda: list(ex.map(lambda _: cpu_work(), range(2))))
    # ProcessPoolExecutor: separate processes, each with its OWN interpreter + GIL
    with ProcessPoolExecutor(max_workers=2) as ex:
        list(ex.map(cpu_work, [10]))  # warm up: process start-up isn't timed
        timed("  2 processes", lambda: list(ex.map(cpu_work, [6_000_000] * 2)))

    print("\nI/O-bound, 2 jobs of 1s:")
    timed("  sequential", lambda: [io_work() for _ in range(2)])
    with ThreadPoolExecutor(max_workers=2) as ex:
        timed("  2 threads", lambda: list(ex.map(io_work, range(2))))