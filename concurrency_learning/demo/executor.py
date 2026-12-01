"""Thread pool vs process pool: the API, the differences, the gotchas."""
import os, time
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed

def slow_io(n):
    time.sleep(1)                 # pretend: HTTP call / DB query (releases the GIL)
    return f"io-{n}"

def cpu_heavy(n):
    total = 0
    for i in range(3_000_000):    # pure-Python math (holds the GIL)
        total += i % 7
    return n

def tiny(n):
    return n * 2                  # almost no work at all

STATE = []                        # module-level "shared" list

def remember(x):
    STATE.append(x)               # mutate a global inside the worker
    return len(STATE)

if __name__ == "__main__":        # REQUIRED for process pools (children re-import this file)

    # --- 1) The core API: submit() returns a Future immediately ---------------
    print("1) submit / Future / as_completed")
    with ThreadPoolExecutor(max_workers=3) as pool:      # 'with' = shutdown(wait=True) at the end
        futures = [pool.submit(slow_io, n) for n in range(3)]   # non-blocking: just queued
        print("   submitted, futures done?", [f.done() for f in futures])
        for f in as_completed(futures):                  # yields each future as it FINISHES
            print("   got", f.result())                  # result() blocks until ready (re-raises errors)

    # --- 2) map(): like built-in map, but in parallel; results IN INPUT ORDER --
    print("\n2) map, timing")
    t = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(slow_io, range(4)))
    print(f"   4 x 1s I/O,   thread pool : {time.perf_counter()-t:.2f}s")

    t = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(cpu_heavy, range(2)))
    print(f"   2 x CPU job,  thread pool : {time.perf_counter()-t:.2f}s  (GIL: no gain)")

    t = time.perf_counter()
    with ProcessPoolExecutor(max_workers=2) as pool:     # includes process start-up cost
        list(pool.map(cpu_heavy, range(2)))
    print(f"   2 x CPU job,  process pool: {time.perf_counter()-t:.2f}s  (incl. start-up)")
    t = time.perf_counter()
    for n in range(2): cpu_heavy(n)
    print(f"   2 x CPU job,  sequential  : {time.perf_counter()-t:.2f}s")

    # --- 3) Overhead: tiny tasks are SLOWER in a process pool ------------------
    print("\n3) 20,000 tiny tasks")
    t = time.perf_counter(); [tiny(n) for n in range(20_000)]
    print(f"   plain loop  : {time.perf_counter()-t:.3f}s")
    with ProcessPoolExecutor(max_workers=2) as pool:
        t = time.perf_counter(); list(pool.map(tiny, range(20_000)))
        print(f"   process pool: {time.perf_counter()-t:.3f}s  (pickling + IPC per task)")
        t = time.perf_counter(); list(pool.map(tiny, range(20_000), chunksize=1000))
        print(f"   + chunksize : {time.perf_counter()-t:.3f}s  (batch tasks to cut overhead)")

    # --- 4) Memory: threads SHARE globals, processes get their OWN copy --------
    print("\n4) shared state")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(remember, range(3)))
    print("   after thread pool,  STATE in main =", STATE)
    STATE.clear()
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(remember, range(3)))
    print("   after process pool, STATE in main =", STATE, "(changes stayed in the children)")

    # --- 5) Pickling: process pools can only send picklable things -------------
    print("\n5) pickling")
    with ProcessPoolExecutor(max_workers=1) as pool:
        try:
            pool.submit(lambda x: x + 1, 1).result()     # lambdas can't be pickled
        except Exception as e:
            print("   lambda ->", type(e).__name__, "-", str(e)[:60])

    print("\nCPU cores:", os.cpu_count())