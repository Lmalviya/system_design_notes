"""Semaphore = limit HOW MANY at once.  Event = one-time/on-off SIGNAL between threads."""
import threading, time

# ===================== 1) Semaphore: max 2 LLM calls at once =====================
llm_slots = threading.BoundedSemaphore(2)   # 2 "permits"; Bounded = error if over-released
start = time.perf_counter()
active = 0
active_lock = threading.Lock()              # protects the 'active' counter (shared!)

def fake_llm_call(user):
    global active
    # 'with sem:' = acquire a permit (wait if none left) ... release it on exit
    with llm_slots:
        with active_lock:
            active += 1
            now_active = active
        print(f"{time.perf_counter()-start:4.1f}s  {user} calling LLM   (in flight: {now_active})")
        time.sleep(1)                        # the slow network call
        with active_lock:
            active -= 1
    print(f"{time.perf_counter()-start:4.1f}s  {user} done")

print("=== Semaphore(2), 6 users ===")
users = [threading.Thread(target=fake_llm_call, args=(f"user{i}",)) for i in range(1, 7)]
for u in users: u.start()
for u in users: u.join()
print(f"total: {time.perf_counter()-start:.1f}s  (6 calls, 2 at a time -> about 3s)\n")

# BoundedSemaphore catches the bug of releasing more than you acquired
try:
    llm_slots.release()                      # nobody acquired this one
except ValueError as e:
    print("BoundedSemaphore over-release ->", e, "\n")

# ===================== 2) Event: graceful shutdown signal =====================
stop = threading.Event()                     # starts "unset" (False)

def poller():
    n = 0
    # is_set() checks the flag without waiting
    while not stop.is_set():
        n += 1
        print(f"  poller: checking for messages (round {n})")
        # wait(timeout) = sleep up to 0.4s, but wake IMMEDIATELY if stop is set.
        # Much better than time.sleep(0.4): shutdown isn't delayed.
        stop.wait(timeout=0.4)
    print("  poller: stop seen, cleaning up and exiting")

print("=== Event as a stop signal ===")
t = threading.Thread(target=poller)
t.start()
time.sleep(1.0)
print("main: asking poller to stop")
stop.set()                                   # flip flag to True; wakes every waiter
t.join()
print("main: poller finished cleanly")