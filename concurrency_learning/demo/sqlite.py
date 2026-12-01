"""SQLite in production: journal modes, busy timeout, transactions, BEGIN IMMEDIATE, teardown."""
import sqlite3, tempfile, os, time, threading

def fresh_db(mode):
    path = os.path.join(tempfile.mkdtemp(), "bot.db")
    # isolation_level=None -> Python sends NO automatic BEGIN; we write BEGIN/COMMIT ourselves
    c = sqlite3.connect(path, isolation_level=None)
    c.execute(f"PRAGMA journal_mode={mode}")      # WAL is persistent: stored in the file
    c.execute("CREATE TABLE msgs (id INTEGER PRIMARY KEY, chat INTEGER, text TEXT)")
    c.close()
    return path

def connect(path, timeout):
    # timeout = busy timeout in seconds: how long to WAIT for a lock before "database is locked"
    return sqlite3.connect(path, timeout=timeout, isolation_level=None)

# ---------- 1) Rollback journal vs WAL: an open reader vs a writer ----------
for mode in ("DELETE", "WAL"):          # DELETE = the classic default rollback journal
    path = fresh_db(mode)
    reader, writer = connect(path, 0.5), connect(path, 0.5)
    reader.execute("BEGIN")
    reader.execute("SELECT COUNT(*) FROM msgs").fetchone()   # reader holds a read snapshot/lock
    t0 = time.perf_counter()
    try:
        writer.execute("INSERT INTO msgs (chat, text) VALUES (1, 'hi')")  # autocommit write
        result = "write OK"
    except sqlite3.OperationalError as e:
        result = f"FAILED: {e}"
    print(f"1) journal_mode={mode:<6} reader open, writer commits -> {result} "
          f"({time.perf_counter()-t0:.2f}s)")
    reader.execute("COMMIT"); reader.close(); writer.close()

# ---------- 2) Busy timeout: second writer waits instead of failing ----------
# Each thread opens ITS OWN connection (thread affinity, 2.2!)
path = fresh_db("WAL")
w1_holding = threading.Event()

def first_writer(hold_seconds):
    w1 = connect(path, 5)
    w1.execute("BEGIN IMMEDIATE")            # take the WRITE lock now
    w1.execute("INSERT INTO msgs (chat, text) VALUES (1, 'from w1')")
    w1_holding.set()                         # tell main: "I hold the lock"
    time.sleep(hold_seconds)
    w1.execute("COMMIT")                     # releases the write lock
    w1.close()

def try_second_writer(timeout):
    w2 = connect(path, timeout)
    t0 = time.perf_counter()
    try:
        w2.execute("INSERT INTO msgs (chat, text) VALUES (2, 'from w2')")
        r = "OK"
    except sqlite3.OperationalError as e:
        r = f"FAILED: {e}"
    print(f"2) busy timeout={timeout}s -> second writer {r} after {time.perf_counter()-t0:.2f}s")
    w2.close()

for timeout in (0, 2):
    w1_holding.clear()
    t = threading.Thread(target=first_writer, args=(0.5,))
    t.start()
    w1_holding.wait()                        # make sure w1 holds the lock first
    try_second_writer(timeout)
    t.join()

# ---------- 3) Transactions: all-or-nothing ----------
path = fresh_db("WAL")
conn = sqlite3.connect(path)             # default mode: Python opens transactions for you
try:
    with conn:                           # commit on success, ROLLBACK on exception (does NOT close!)
        conn.execute("INSERT INTO msgs (chat, text) VALUES (1, 'user message')")
        raise RuntimeError("LLM call failed before we saved the reply")
except RuntimeError as e:
    print(f"3) {e} -> rows saved:", conn.execute("SELECT COUNT(*) FROM msgs").fetchone()[0])
conn.close()

# ---------- 4) DEFERRED vs IMMEDIATE: the read-then-write trap ----------
for begin in ("BEGIN", "BEGIN IMMEDIATE"):
    path = fresh_db("WAL")
    log = []
    def turn(name, delay):
        conn = connect(path, 5)                  # own connection per thread
        try:
            time.sleep(delay)
            conn.execute(begin)
            n = conn.execute("SELECT COUNT(*) FROM msgs").fetchone()[0]   # read...
            time.sleep(0.3)                                               # ...think...
            conn.execute("INSERT INTO msgs (chat, text) VALUES (?, ?)", (1, f"{name} saw {n}"))  # ...write
            conn.execute("COMMIT")
            log.append(f"{name} OK (saw {n} rows)")
        except sqlite3.OperationalError as e:
            conn.execute("ROLLBACK")
            log.append(f"{name} FAILED: {e}")
        finally:
            conn.close()                         # deterministic teardown
    ts = [threading.Thread(target=turn, args=("A", 0)), threading.Thread(target=turn, args=("B", 0.05))]
    t0 = time.perf_counter()
    for t in ts: t.start()
    for t in ts: t.join()
    print(f"4) {begin:<15} -> {log}  ({time.perf_counter()-t0:.2f}s)")