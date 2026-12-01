import threading, time

# ---------- 1) The 1.2 race, fixed with a Lock ----------
counter = 0
counter_lock = threading.Lock()      # one lock guarding ONE piece of shared state

def safe_increment(times):
    global counter
    for _ in range(times):
        # 'with lock:' = acquire() on entry, release() on exit,
        # EVEN IF an exception is raised inside. Never forget to release.
        with counter_lock:
            tmp = counter            # read
            time.sleep(0)            # a switch here is now harmless: others must wait
            counter = tmp + 1        # write
        # lock released here: keep the locked section as SHORT as possible

threads = [threading.Thread(target=safe_increment, args=(1000,)) for _ in range(4)]
for t in threads: t.start()
for t in threads: t.join()
print("counter:", counter)          # always 4000 now


# ---------- 2) The shared chat-history dict, done safely ----------
class HistoryStore:
    """All access to the shared dict goes through methods that take the lock."""

    def __init__(self):
        self._data = {}                     # shared state (heap), private by convention
        self._lock = threading.Lock()       # guards _data

    def append(self, chat_id, msg):
        with self._lock:
            # check-then-act is now ONE indivisible step
            history = self._data.setdefault(chat_id, [])
            history.append(msg)

    def snapshot(self):
        with self._lock:
            # copy under the lock; iterate the copy OUTSIDE the lock
            return {k: list(v) for k, v in self._data.items()}

store = HistoryStore()

def worker(name):
    for i in range(500):
        store.append(chat_id=i % 3, msg=f"{name}-{i}")

ws = [threading.Thread(target=worker, args=(f"w{n}",)) for n in range(4)]
for w in ws: w.start()
for w in ws: w.join()
print("messages stored:", sum(len(v) for v in store.snapshot().values()))  # always 2000