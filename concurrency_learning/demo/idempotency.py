"""Idempotency: the same Telegram update delivered many times must cause ONE reply.
Uses a persisted turn state machine:  received -> processing -> reply_ready -> replied"""
import sqlite3, tempfile, os, threading, time

DB = os.path.join(tempfile.mkdtemp(), "bot.db")
SCHEMA = """
CREATE TABLE turns (
    update_id  INTEGER PRIMARY KEY,   -- Telegram's unique id = our IDEMPOTENCY KEY
    chat_id    INTEGER NOT NULL,
    text       TEXT    NOT NULL,
    state      TEXT    NOT NULL,      -- processing | reply_ready | replied | failed
    reply      TEXT,                  -- saved BEFORE sending, so a retry never re-calls the LLM
    attempts   INTEGER NOT NULL DEFAULT 0,
    updated_at REAL    NOT NULL
)"""

def connect():
    c = sqlite3.connect(DB, timeout=5, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    return c

stats = {"llm_calls": 0, "sent": []}
stats_lock = threading.Lock()

def call_llm(text):
    with stats_lock: stats["llm_calls"] += 1
    time.sleep(0.2)                                  # slow + costs money
    return f"echo: {text}"

def send_message(chat_id, reply):                    # NOT idempotent: twice = 2 messages
    with stats_lock: stats["sent"].append((chat_id, reply))

def reset():
    stats["llm_calls"] = 0; stats["sent"].clear()
    c = connect(); c.execute("DROP TABLE IF EXISTS turns"); c.execute(SCHEMA); c.close()

# ---------------------------------------------------------------- naive
def naive_handle(update):
    reply = call_llm(update["text"])
    send_message(update["chat_id"], reply)

# ---------------------------------------------------------------- idempotent
class CrashAfterLLM(Exception): pass

def handle(update, crash_before_send=False):
    conn = connect()
    try:
        # STEP 1: atomically CLAIM the update. INSERT OR IGNORE does nothing if the
        # primary key already exists -> rowcount tells us if WE are the first.
        cur = conn.execute(
            "INSERT OR IGNORE INTO turns (update_id, chat_id, text, state, updated_at) "
            "VALUES (?, ?, ?, 'processing', ?)",
            (update["update_id"], update["chat_id"], update["text"], time.time()))
        if cur.rowcount == 0:
            return "duplicate: ignored"              # someone already has / had it

        # STEP 2: slow work, NO transaction held open (2.3 rule)
        reply = call_llm(update["text"])

        # STEP 3: persist the result BEFORE the side effect (outbox idea)
        conn.execute("UPDATE turns SET state='reply_ready', reply=?, updated_at=? "
                     "WHERE update_id=?", (reply, time.time(), update["update_id"]))
        if crash_before_send:
            raise CrashAfterLLM("process died before sendMessage")

        # STEP 4: side effect, then mark done
        deliver(conn, update["update_id"])
        return "processed"
    finally:
        conn.close()

def deliver(conn, update_id):
    chat_id, reply = conn.execute(
        "SELECT chat_id, reply FROM turns WHERE update_id=?", (update_id,)).fetchone()
    send_message(chat_id, reply)
    # crash HERE (after send, before this UPDATE) = the one unavoidable duplicate window
    conn.execute("UPDATE turns SET state='replied', updated_at=? WHERE update_id=?",
                 (time.time(), update_id))

def recover():
    """Run at startup: finish turns a crash left behind."""
    conn = connect()
    try:
        for (uid,) in conn.execute("SELECT update_id FROM turns WHERE state='reply_ready'").fetchall():
            deliver(conn, uid)                       # reply already saved: NO new LLM call
        # 'processing' rows older than a lease (e.g. 60s) would be retried or marked failed here
    finally:
        conn.close()

upd = {"update_id": 1001, "chat_id": 42, "text": "hello"}

print("A) naive handler, same update delivered 3 times")
reset()
for _ in range(3): naive_handle(upd)
print(f"   LLM calls: {stats['llm_calls']}, messages sent: {len(stats['sent'])}   <- user gets 3 replies\n")

print("B) idempotent handler, same update delivered 3 times")
reset()
print("  ", [handle(upd) for _ in range(3)])
print(f"   LLM calls: {stats['llm_calls']}, messages sent: {len(stats['sent'])}\n")

print("C) 5 threads receive the SAME update at the same moment")
reset()
results = []
ts = [threading.Thread(target=lambda: results.append(handle(upd))) for _ in range(5)]
for t in ts: t.start()
for t in ts: t.join()
print("  ", sorted(results))
print(f"   LLM calls: {stats['llm_calls']}, messages sent: {len(stats['sent'])}\n")

print("D) crash after the LLM answered but before sending, then restart + redelivery")
reset()
try:
    handle(upd, crash_before_send=True)
except CrashAfterLLM as e:
    print("   crash:", e)
print("   redelivered update ->", handle(upd))      # Telegram resends it: ignored (already claimed)
recover()                                           # startup recovery sends the SAVED reply
print(f"   LLM calls: {stats['llm_calls']}, messages sent: {stats['sent']}")