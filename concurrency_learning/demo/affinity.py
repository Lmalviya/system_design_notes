"""Thread affinity: some objects must only be used by the thread that created them.
Shows the problem with sqlite3, then the fix: a single-worker 'owner' executor."""
import asyncio, sqlite3, threading
from concurrent.futures import ThreadPoolExecutor

def where():
    return threading.current_thread().name

# ---------------- 1) The problem ----------------
async def problem():
    conn = sqlite3.connect(":memory:")            # created on the MAIN thread
    print("1) connection created on:", where())
    try:
        # to_thread runs the function on a thread from asyncio's DEFAULT pool
        await asyncio.to_thread(conn.execute, "SELECT 1")
    except sqlite3.ProgrammingError as e:
        print("   used on another thread ->", e)
    conn.close()

# ---------------- 2) Default pool = different threads ----------------
async def default_pool_threads():
    names = await asyncio.gather(*(asyncio.to_thread(where) for _ in range(6)))
    print("\n2) default pool ran 6 calls on:", sorted(set(names)))

# ---------------- 3) The fix: one owner thread ----------------
class DbWorker:
    """Every DB call runs on ONE dedicated thread that created (and owns) the connection."""

    def __init__(self, path):
        self._conn = None
        # max_workers=1 -> exactly one thread, so every job runs on the SAME thread, one at a time.
        # initializer runs ONCE, inside that worker thread, before any job.
        self._pool = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="db-owner",
            initializer=self._open, initargs=(path,),
        )

    def _open(self, path):                         # runs ON the owner thread
        self._conn = sqlite3.connect(path)
        self._conn.execute("CREATE TABLE msgs (chat INTEGER, text TEXT)")

    # --- sync functions: only ever executed on the owner thread ---
    def _insert(self, chat, text):
        self._conn.execute("INSERT INTO msgs VALUES (?, ?)", (chat, text))
        self._conn.commit()
        return where()

    def _count(self):
        return self._conn.execute("SELECT COUNT(*) FROM msgs").fetchone()[0], where()

    def _close(self):
        self._conn.close()                         # close on the SAME thread that opened it

    # --- async API for the event loop: offload to the owner thread and await ---
    async def insert(self, chat, text):
        loop = asyncio.get_running_loop()
        # run_in_executor(executor, fn, *args): positional args only (use functools.partial for kwargs)
        return await loop.run_in_executor(self._pool, self._insert, chat, text)

    async def count(self):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._pool, self._count)

    async def close(self):
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._pool, self._close)
        self._pool.shutdown(wait=True)             # then stop the thread

async def fixed():
    db = DbWorker(":memory:")
    try:
        # 20 concurrent inserts from the loop: all funnel into the ONE owner thread
        threads = await asyncio.gather(*(db.insert(i % 3, f"m{i}") for i in range(20)))
        n, t = await db.count()
        print(f"\n3) 20 inserts ran on: {sorted(set(threads))}; rows = {n}; count ran on {t}")
        print("   main/event-loop thread is:", where())
    finally:
        await db.close()                           # deterministic teardown, even on error

async def main():
    await problem()
    await default_pool_threads()
    await fixed()

asyncio.run(main())