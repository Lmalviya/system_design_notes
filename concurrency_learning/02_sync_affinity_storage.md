[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Glossary](glossary.md)

# Phase 2: Synchronization, Thread Affinity & Storage

## Bridge from Phase 1: does `3.14t` let you drop the lock?

**Q:** on `python3.14t`, can you remove the lock around the shared `chat_id → history` dict?

**Your answer:** "if `chat_id` is local, yes; if shared, no." The rule (local = safe, shared = lock) is **right**, but it was applied to the wrong thing:
- `chat_id` is just a **key**, an int each thread holds in its own local variable. It was never the problem.
- The thing that's shared is the **dict itself**, a global on the heap that every thread writes to.

**Correct answer: No, keep the lock.**
- Free-threading removes the **GIL**. It doesn't remove **races in your logic**.
- On `3.14t`, a *single* operation like `d[k] = v` won't corrupt the dict, thanks to small internal per-object locks.
- **Multi-step** logic still races, and *more often*, because threads now truly run at the same moment:
  - check-then-act: `if k not in d: d[k] = []`
  - read-modify-write: `d[k] = d[k] + [msg]`
  - iterating while another thread inserts
- The only way to drop the lock: **each thread owns its own dict** (nothing shared), or **one thread owns the dict** and others send it messages via a queue (2.1b).

---

## 2.1a `threading.Lock`, `with`, `RLock` & deadlocks

**One line:** a **lock** makes a group of steps *indivisible*. Only one thread can be inside the locked section at a time; everyone else waits at the door.

### Visual: the 1.2 race, now with a lock

```mermaid
sequenceDiagram
    participant T1 as Thread 1
    participant L as Lock
    participant C as counter (heap)
    participant T2 as Thread 2
    T1->>L: acquire (got it)
    T1->>C: read 5
    Note over T1,T2: OS switches to T2
    T2->>L: acquire, BLOCKED (T1 holds it)
    Note over T1,T2: switch back to T1
    T1->>C: write 6
    T1->>L: release
    L-->>T2: now you have it
    T2->>C: read 6
    T2->>C: write 7
    T2->>L: release
    Note over C: 7: no lost update
```

### Code: `demos/lock_basics.py` (output: `counter: 4000`, `messages stored: 2000`, every run)

```python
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


# ---------- 2) The shared chat-history dict, done safely ----------
class HistoryStore:
    """All access to the shared dict goes through methods that take the lock."""

    def __init__(self):
        self._data = {}                     # shared state, private by convention (_)
        self._lock = threading.Lock()       # guards _data, and ONLY _data

    def append(self, chat_id, msg):
        with self._lock:
            # check-then-act is now ONE indivisible step
            history = self._data.setdefault(chat_id, [])
            history.append(msg)

    def snapshot(self):
        with self._lock:
            # copy under the lock; iterate the copy OUTSIDE the lock
            return {k: list(v) for k, v in self._data.items()}
```

**Design pattern:** put the data **and** its lock inside one class, and only touch the data through its methods. Then nobody can "forget" the lock.

### Why `with` and never bare `acquire()` / `release()`

```python
# BAD: if do_work() raises, release() never runs, so the lock stays held
# forever and every other thread waits forever.
lock.acquire()
do_work()
lock.release()

# GOOD: release is guaranteed, exception or not (it's a try/finally under the hood)
with lock:
    do_work()
```

### Lock rules of thumb
1. **Short sections:** never hold a lock across slow work (an LLM call, an HTTP request, `sleep`). Copy what you need, release, then do the slow part.
2. **One lock per piece of state** you want to protect, and write down which lock guards what.
3. **Don't call unknown code while holding a lock** (callbacks, user functions). It might try to take another lock, which leads to a deadlock.

### Deadlock: two threads waiting for each other forever

```mermaid
flowchart LR
    T1["Thread 1<br/>holds Lock A"] -- "waits for" --> B["Lock B"]
    B -- "held by" --> T2["Thread 2<br/>holds Lock B"]
    T2 -- "waits for" --> A["Lock A"]
    A -- "held by" --> T1
```

A cycle means nobody can ever move. **Fix: strict lock ordering.** Every thread that needs both always takes **A first, then B**. Then a cycle can't form.

### Code: `demos/deadlock_demo.py`

```python
import threading, time

lock_a = threading.Lock()   # e.g. guards the history store
lock_b = threading.Lock()   # e.g. guards the rate-limit counters

def task_1():
    with lock_a:                         # T1 holds A ...
        time.sleep(0.1)                  # (give T2 time to grab B)
        # ... and now wants B. timeout so the demo ends instead of hanging forever
        if lock_b.acquire(timeout=2):
            lock_b.release()
            print("task_1 ok")
        else:
            print("task_1: DEADLOCK (holding A, waiting for B)")

def task_2_bad():
    with lock_b:                         # T2 holds B ...
        time.sleep(0.1)
        if lock_a.acquire(timeout=2):    # ... and wants A: OPPOSITE order!
            lock_a.release()
            print("task_2 ok")
        else:
            print("task_2: DEADLOCK (holding B, waiting for A)")

def task_2_good():
    with lock_a:                         # SAME order as task_1: A, then B
        with lock_b:
            print("task_2 ok (same lock order)")
```

**Output:**
```
--- opposite order ---
task_1: DEADLOCK (holding A, waiting for B)
task_2 ok          <- only because task_1 gave up after its 2s timeout and released A
--- same order ---
task_1 ok
task_2 ok (same lock order)
```
Without the `timeout=2`, the "opposite order" case would hang **forever** with no error, which is exactly how deadlocks look in production. `acquire(timeout=...)` is a useful **safety net** (log loudly and bail out), but **ordering is the real fix**.

### `RLock`: a lock the same thread can re-enter

```python
lock = threading.Lock()
def outer():
    with lock:
        inner()          # inner also takes the lock...
def inner():
    with lock:           # ...plain Lock: this thread waits on ITSELF, so it deadlocks
        ...

rlock = threading.RLock()   # "re-entrant" lock
# Same thread may acquire it again; it keeps a count and frees it
# only when released the same number of times. Other threads still wait.
```

Use `RLock` when locked methods call other locked methods of the same object. A cleaner fix is often: public methods take the lock, then call private `_helpers` that assume the lock is already held.

| Primitive | Blocks other threads | Same thread can re-acquire | Use for |
|---|---|---|---|
| `Lock` | Yes | **No** (self-deadlock) | Default choice. Simple, fast |
| `RLock` | Yes | Yes (counted) | Nested calls that each take the same lock |

---

## 2.1c (gap-fill) Deadlocks in depth

> **New terms:** deadlock, Coffman conditions, mutual exclusion, hold-and-wait, preemption, circular wait, livelock, starvation, pool-starvation deadlock.

### Definition
A **deadlock** is when two or more threads (or tasks or processes) are each **waiting for something that another one in the group holds**, so **none of them can ever continue**. Nothing crashes and there's no error. The program just **hangs at 0% CPU**.

Real-world picture: a 4-way intersection where every car waits for the car on its right to go first.

### The 4 Coffman conditions (interview favourite)
A deadlock can only happen if **all four** hold at once. **Break any one and deadlock becomes impossible.**

| # | Condition | Meaning | How to break it |
|---|---|---|---|
| 1 | **Mutual exclusion** | The resource can be held by only one at a time (that's what a lock is) | Don't share: give each thread its own data, or have **one owner thread** that others message via a queue |
| 2 | **Hold and wait** | A thread holds one resource while waiting for another | Take **all** needed locks at once, or never hold a lock while waiting on something else |
| 3 | **No preemption** | Nobody can forcibly take a lock away from its holder | **Try-lock with timeout**: `acquire(timeout=…)`, and on failure **release what you hold**, back off, retry |
| 4 | **Circular wait** | A cycle: T1 waits for T2, which waits for T1 | **Global lock ordering**: always acquire in the same fixed order (A before B) |

```mermaid
flowchart LR
    T1["Thread 1"] -- "holds" --> A["Lock A"]
    T1 -- "WAITS for" --> B["Lock B"]
    T2["Thread 2"] -- "holds" --> B
    T2 -- "WAITS for" --> A
    style A fill:#f9d5d3
    style B fill:#f9d5d3
```
*Circular wait: follow the "waits for" and "holds" arrows and you come back to where you started.*

### Types of deadlock you'll meet in practice

| Type | What happens | Example in a bot | Fix |
|---|---|---|---|
| **1. Lock-ordering (ABBA)** | T1 takes A then B, T2 takes B then A | One path locks history then rate-limits, another the reverse | One global lock order |
| **2. Self-deadlock** | A thread re-acquires a non-reentrant `Lock` it already holds | `save()` holds the lock and calls `flush()`, which also takes it | `RLock`, or split into public (locks) and private `_helpers` (assume locked) |
| **3. Pool-starvation** | A job running in a pool waits for **another job in the same pool**, but every worker is busy waiting | Handler on a 1-worker executor submits a sub-task to the same executor and waits | Never block on the same pool from inside it: use a separate pool, or just call the function directly |
| **4. Communication** | Two parties each wait to **receive** before they **send** | Worker waits for a "start" event that the main thread only sends after the worker reports "ready" | One side speaks first by design; use timeouts |
| **5. Join / wait cycle** | A thread `join()`s a thread that is waiting for it | Main thread holds a lock and joins a worker that needs that lock to finish | Never hold locks while joining or waiting |
| **6. Event-loop deadlock** | A coroutine **blocks** the loop thread waiting for work that needs the **same loop** | Calling `future.result()` (blocking) on the loop thread for something scheduled on that loop | Inside the loop, always `await`, never block |
| **7. Database deadlock** | Two transactions lock rows or tables in opposite order | SQLite: two connections each start a write. One gets `database is locked` | Short transactions, `busy_timeout`, WAL (2.3) |

### Pool-starvation, visualized

```mermaid
sequenceDiagram
    participant P as Pool (max_workers=1)
    participant O as outer() job
    participant I as inner() job
    P->>O: worker 1 runs outer()
    O->>P: submit(inner)
    Note over P: inner queued, but no free worker
    O->>I: f.result() waits for inner...
    Note over O,I: outer waits for inner.<br/>inner waits for a worker.<br/>The only worker is outer. Stuck forever.
```

### Code: `demos/deadlock_types_demo.py` (every wait has a timeout so it finishes)

```
2) self-deadlock with Lock : STUCK (waiting on itself)
   same thing with RLock  : ok
3) pool starvation       : STUCK (inner waiting for a free worker that is me)
4) comms deadlock: A STUCK waiting for B
   comms deadlock: B STUCK waiting for A
```

```python
# Type 3: pool starvation
pool = ThreadPoolExecutor(max_workers=1)          # ONE worker

def inner():
    return "inner done"

def outer():
    f = pool.submit(inner)       # inner is queued behind... outer itself
    return f.result(timeout=1)   # outer holds the only worker while waiting: stuck

pool.submit(outer).result()
```

### Relatives of deadlock (often asked together)

| Problem | Threads are... | Progress? | Picture | Fix |
|---|---|---|---|---|
| **Deadlock** | Blocked, waiting | None, ever | Cars frozen at an intersection | Break a Coffman condition |
| **Livelock** | **Active**, busy reacting to each other | None (but CPU is busy) | Two people in a corridor both stepping aside the same way, again and again | **Random** back-off (jitter) before retrying |
| **Starvation** | One thread never gets its turn | Others progress, one never does | A quiet customer never served while loud ones keep cutting in | Fair queues, priority aging, bounded waits |
| **Race condition** | Not blocked at all | Yes, but the **result is wrong** | Two people editing the same sentence | Locks / atomic operations |

Livelock note: the "try-lock with timeout, release, retry" fix for condition 3 can itself cause livelock if both threads retry in lockstep. Add a **random** sleep before retrying.

### Spotting a deadlock in a running program
- **Symptom:** the process is alive, CPU is near 0%, and nothing happens. (Busy CPU with no progress points to livelock or an infinite loop.)
- **See where every thread is stuck:**
  ```python
  import faulthandler, sys
  faulthandler.dump_traceback_later(30, exit=False)  # if still running in 30s, print ALL thread stacks
  # or on demand (Linux/macOS): faulthandler.register(signal.SIGUSR1)  then  kill -USR1 <pid>
  ```
  Or from outside: `py-spy dump --pid <pid>` (a pip package) prints every thread's stack. Look for threads all sitting in `acquire()` / `result()` / `get()`.
- **Prevent hangs from becoming outages:** use timeouts on `acquire`, `Future.result`, `queue.get` and network calls, and **log loudly** when one fires.

### Interview answer (about 30 seconds)
> "A deadlock is when a set of threads each wait for a resource another member of the set holds, so none can proceed. It requires all four **Coffman conditions**: mutual exclusion, hold-and-wait, no preemption, and circular wait. Break any one to prevent it. The most practical fix is a **global lock ordering**, which kills circular wait. Others: acquire with timeouts and back off, never hold a lock while doing blocking calls or waiting on another thread, and prefer a single owner thread plus a queue over shared locks. Common forms are ABBA lock ordering, self-deadlock on a non-reentrant lock, and thread-pool starvation where a pool job waits on another job in the same full pool. Related: **livelock** (active but no progress) and **starvation** (one thread never gets the resource)."

---

### 2.1a check question

**Check question:**
```python
def handle(chat_id, text):
    with store_lock:
        history = store[chat_id]
        reply = call_llm(history, text)   # takes ~5 seconds
        store[chat_id].append(reply)
```
What's wrong with this, and how would you restructure it?


**Answer (yours, correct):** the lock is held during a ~5 s network call, so **every** thread that needs the store waits, for **every** chat, not just this one. In Coffman terms that's **hold-and-wait**, and it breaks rule #1 (short critical sections). Fix: **lock, read, unlock → slow call → lock, write, unlock.**

```python
def handle(chat_id, text):
    with store_lock:                                  # critical section 1: tiny
        history = list(store.get(chat_id, []))        # COPY (a snapshot), not a reference
    reply = call_llm(history, text)                   # slow I/O, NO lock held
    with store_lock:                                  # critical section 2: tiny
        store.setdefault(chat_id, []).append(reply)
```

Two refinements:
1. **Copy, don't reference.** `history = store[chat_id]` hands `call_llm` the *same* list other threads keep appending to, which it may read mid-change. `list(...)` takes a snapshot.
2. **A new, subtler issue: stale context.** If the same user sends a second message during those 5 s, both turns read the *same old* history, both call the LLM, and replies can land out of order. No data is corrupted, but the conversation is wrong. The fix is to **serialize per chat**: one turn at a time per `chat_id`, while different chats still run in parallel (a per-chat lock, or a per-chat queue, coming in 2.1d and Phase 3).

```mermaid
sequenceDiagram
    participant A as Turn 1 (chat 42)
    participant S as store (locked briefly)
    participant B as Turn 2 (chat 42)
    A->>S: lock, copy history [m1], unlock
    B->>S: lock, copy history [m1], unlock
    Note over A,B: both call the LLM with the SAME old history
    B->>S: lock, append reply2, unlock
    A->>S: lock, append reply1, unlock
    Note over S: reply2 before reply1, and neither saw the other turn
```

---

## 2.1b `Semaphore`, `BoundedSemaphore`, `Event`

> **New terms:** permit, counting semaphore, binary semaphore, `BoundedSemaphore`, signal, flag, `wait(timeout)`, polling, graceful shutdown.

### Semaphore: "at most N at a time"
A lock lets **1** thread in. A **semaphore** lets **N** in. It holds a counter of **permits**:
- `acquire()`: if permits > 0, take one (counter − 1) and continue. If 0, **wait** until someone releases.
- `release()`: give a permit back (counter + 1) and wake one waiter.
- `with sem:` does acquire and release for you, even on exceptions.

Picture a parking lot with N spaces and a counter at the gate.

```mermaid
flowchart LR
    U1["user1"] --> G{"Semaphore(2)<br/>permits left?"}
    U2["user2"] --> G
    U3["user3"] --> G
    U4["user4"] --> G
    G -- "yes: take one" --> R["Running LLM call<br/>(max 2 here)"]
    G -- "no: WAIT" --> W[["Waiting line"]]
    R -- "release() on exit" --> G
```

**Why your bot needs one:** your LLM provider allows maybe 5 concurrent requests, a DB copes with 10 connections, or your machine can't run 50 heavy turns at once. A semaphore **caps concurrency** at a safe number and queues the rest. That's a simple form of **backpressure** (Phase 4).

| | `Lock` | `Semaphore(n)` |
|---|---|---|
| How many inside at once | 1 | n |
| Purpose | Protect shared **data** (correctness) | Limit use of a **resource** (capacity) |
| Who releases | The thread that acquired it (by convention) | Anyone can (it's just a counter) |
| `Semaphore(1)` | Acts like a lock, sometimes called a *binary semaphore* | |

**`BoundedSemaphore`:** a plain `Semaphore` lets you `release()` more than you acquired, so the counter silently grows past N and your limit is broken. `BoundedSemaphore` raises `ValueError` instead. **Use the bounded one by default.**

### Code: `demos/semaphore_event_demo.py`, part 1

```python
import threading, time

llm_slots = threading.BoundedSemaphore(2)   # 2 permits; Bounded = error if over-released

def fake_llm_call(user):
    # acquire a permit (wait if none left) ... release on exit, even on error
    with llm_slots:
        print(f"{user} calling LLM")
        time.sleep(1)                        # the slow network call
    print(f"{user} done")

users = [threading.Thread(target=fake_llm_call, args=(f"user{i}",)) for i in range(1, 7)]
for u in users: u.start()
for u in users: u.join()
```

**Output (cleaned up):** calls run in waves of 2. Total **3.0 s** for 6 one-second calls. `in flight` never exceeds 2.
```
0.0s user1 calling LLM (in flight: 1)
0.0s user2 calling LLM (in flight: 2)
1.0s user1 done / user2 done
1.0s user3, user4 calling ...
2.0s user5, user6 calling ...
total: 3.0s
BoundedSemaphore over-release -> Semaphore released too many times
```

**Bonus race you can see in the raw output:** lines like `2.0s user4 done 2.0s user3 done` got glued together. `print()` writes the text and the newline as **separate** steps, so another thread's print slipped in between. `print` is not atomic across threads. In real code use the `logging` module, which locks internally.

### Event: a flag threads can wait on
An `Event` is a **True/False flag** with a waiting room:
- `set()`: flag = True, **wake everyone** waiting.
- `clear()`: flag = False.
- `is_set()`: check the flag without waiting.
- `wait(timeout=None)`: block until the flag is True (or the timeout passes). Returns `True` if set, `False` on timeout.

Picture a starting pistol: runners wait at the line until it fires, and then everyone goes at once.

**Typical uses:**
1. **Stop signal / graceful shutdown:** "workers, finish what you're doing and exit."
2. **Ready signal:** "the DB connection is open, workers may start."

**Why `stop.wait(0.4)` beats `time.sleep(0.4)` in a loop:** `sleep` can't be interrupted, so on shutdown you wait for the whole sleep to finish (imagine a 30 s polling interval). `wait` returns **immediately** when the event is set.

### Code: part 2, graceful stop

```python
stop = threading.Event()                     # starts unset (False)

def poller():
    while not stop.is_set():                 # check the flag without waiting
        print("poller: checking for messages")
        stop.wait(timeout=0.4)               # sleep 0.4s, OR wake at once on stop.set()
    print("poller: stop seen, cleaning up and exiting")

t = threading.Thread(target=poller)
t.start()
time.sleep(1.0)
stop.set()                                   # flag = True, wakes the poller immediately
t.join()                                     # wait for it to finish cleaning up
```

```mermaid
sequenceDiagram
    participant M as Main thread
    participant E as Event "stop"
    participant P as Poller thread
    P->>E: is_set()? no, do work
    P->>E: wait(0.4)...
    E-->>P: timeout, loop again
    M->>E: set()
    E-->>P: wakes IMMEDIATELY
    P->>P: cleanup, exit loop
    M->>P: join(): done
```

**Event caveats:**
- It's a **level**, not a counter: setting it 3 times is the same as once. To count things, use a semaphore or a queue.
- It **carries no data**, only "it happened". To pass data, use a queue (next).

### Interview answer
> "A **semaphore** is a counter of permits. `acquire` takes one or waits, `release` returns one. It limits how many threads use a resource at once, like 5 concurrent API calls, whereas a lock protects data with exactly one holder. Use `BoundedSemaphore` so an extra release raises instead of silently raising the limit. An **Event** is a boolean flag threads can block on: `set` wakes all waiters, `wait(timeout)` blocks until set. It's typical for shutdown or ready signals, and using `event.wait(interval)` instead of `sleep` makes shutdown immediate."

**Check question:**
1. Your bot allows at most 3 concurrent LLM calls. A developer writes `sem.acquire()` at the start of the handler and `sem.release()` at the end, without `with` and without `try/finally`. The LLM call raises an exception 3 times today. What happens to the bot?
2. Would you use a `Lock`, `Semaphore` or `Event` for: (a) telling 4 worker threads "config loaded, you can start", (b) protecting a shared `dict`, (c) limiting to 10 concurrent DB connections?


**Answers (you skipped these with "next", so here they are for review):**
1. Each failed call skipped `release()`, so **3 permits leaked**. After the third failure the counter is 0 **forever**, and every new message waits at `acquire()`. The bot looks alive but never answers: a deadlock-like hang caused by a **resource leak**. Fix: `with sem:` (or `try/finally`).
2. (a) **Event**: one-time "go" signal to many waiters. (b) **Lock**: protecting data. (c) **Semaphore(10)** (bounded): capacity limit.

---

## 2.1d `queue.Queue`, the single-owner pattern & asyncio primitives

> **New terms:** producer/consumer, `maxsize`, `task_done()` / `join()`, sentinel (poison pill), single-owner (actor) pattern, `async with`, per-key lock.

### `queue.Queue`: pass DATA safely between threads
Locks protect data that stays in place. A **queue** *moves* data from one thread to another, and it's **thread-safe**: it has its own lock inside, so you never lock around it.

| Method | Does |
|---|---|
| `put(item)` | Add an item. If `maxsize` is reached, **wait** until there's room (backpressure) |
| `get()` | Remove and return the oldest item (FIFO). If empty, **wait** |
| `put(item, timeout=…)` / `get(timeout=…)` | Same, but raise `queue.Full` / `queue.Empty` after the timeout |
| `task_done()` | Consumer says "the item I got is fully processed" |
| `join()` | Wait until every item ever `put` has had a matching `task_done()` |
| `qsize()` | Approximate size. Only a hint, since it may change the moment you read it |

Variants: `LifoQueue` (stack, newest first), `PriorityQueue` (smallest item first, e.g. `(priority, n, job)`).

### Producer / consumer
**Producers** create work and `put` it. **Consumers** (worker threads) `get` and process it. The queue in between decouples them: neither needs to know about the other, and `maxsize` stops a fast producer from flooding slow consumers.

```mermaid
flowchart LR
    P["Producer<br/>(Telegram poller)"] -- "put(msg)<br/>waits if full" --> Q[["Queue(maxsize=3)"]]
    Q -- "get()<br/>waits if empty" --> W1["Worker 1"]
    Q -- "get()" --> W2["Worker 2"]
    W1 -. "task_done()" .-> Q
    W2 -. "task_done()" .-> Q
```

**Shutting down consumers with a sentinel ("poison pill"):** workers sit in `get()` forever, so how do they know to stop? Put a special value (often `None`) into the queue, **one per consumer**. When a worker receives it, it exits cleanly. Because the queue is FIFO, all real work queued before the sentinel gets processed first.

### Code: `demos/queue_demo.py`, part 1

```python
import queue, threading, time, random

jobs = queue.Queue(maxsize=3)   # put() WAITS when 3 items are already waiting
SENTINEL = None                 # special value meaning "no more work, exit"

def producer():
    for i in range(1, 7):
        jobs.put(f"msg{i}")     # blocks while the queue is full
    for _ in range(2):          # one sentinel PER consumer
        jobs.put(SENTINEL)

def consumer(name):
    while True:
        msg = jobs.get()        # blocks until an item is available
        try:
            if msg is SENTINEL:
                return          # clean exit
            time.sleep(random.uniform(0.2, 0.4))   # process it (e.g. LLM call)
            print(f"{name}: handled {msg}")
        finally:
            jobs.task_done()    # ALWAYS mark done, even if processing failed

workers = [threading.Thread(target=consumer, args=(f"worker{n}",)) for n in (1, 2)]
for w in workers: w.start()
producer()
jobs.join()                     # wait until every item got task_done()
for w in workers: w.join()
```

Output: the producer pauses at `queue size 3` until a worker frees a slot; 2 workers share 6 messages; each exits on its sentinel.

### The single-owner (actor) pattern: no lock at all
Remember Coffman condition 1 (mutual exclusion)? You can avoid locks entirely: **only one thread ever touches the data**, and everyone else **sends it messages** through a queue.

```python
updates = queue.Queue()

def history_owner():
    history = {}                          # LOCAL to this thread: nobody else can see it
    while True:
        item = updates.get()
        if item is SENTINEL:
            return
        chat_id, text = item
        history.setdefault(chat_id, []).append(text)   # safe: only this thread

def handler(chat_id, text):
    updates.put((chat_id, text))          # handlers only SEND, never touch the dict
```

```mermaid
flowchart LR
    H1["handler thread 1"] -- "put((chat, text))" --> Q[["updates queue"]]
    H2["handler thread 2"] -- "put(...)" --> Q
    H3["handler thread 3"] -- "put(...)" --> Q
    Q --> O["Owner thread<br/>(only one that touches history)"]
    O --- D[("history dict<br/>local to owner")]
```

| | Shared data + lock | Single owner + queue |
|---|---|---|
| Who touches the data | Every thread (carefully) | Exactly one thread |
| Deadlock risk | Yes, if you get the ordering wrong | Very low (no locks to order) |
| Reading results back | Easy (just read under the lock) | Harder: need a reply queue or a `Future` |
| Seen in | Most code | Actor systems, GUI main threads, **SQLite owner threads (2.2)** |

### asyncio has its own primitives
Inside asyncio code, **never** use `threading.Lock` / `Semaphore` / `queue.Queue` waits. They **block the thread**, which freezes the whole event loop (1.3). Use the asyncio versions, whose waiting **yields** to the loop:

| Threading | asyncio | Waiting looks like |
|---|---|---|
| `threading.Lock` | `asyncio.Lock` | `async with lock:` |
| `threading.Semaphore` / `BoundedSemaphore` | `asyncio.Semaphore` / `BoundedSemaphore` | `async with sem:` |
| `threading.Event` | `asyncio.Event` | `await event.wait()` |
| `queue.Queue` | `asyncio.Queue` | `await q.put(x)` / `await q.get()` |

**Two important facts:**
1. **asyncio primitives are NOT thread-safe.** They're meant for tasks on **one** loop. Don't share them with other threads (Phase 3 shows how to pass work between threads and the loop safely).
2. **Do you even need a lock in asyncio?** Tasks only switch at `await`. Code with **no `await` inside** is already atomic with respect to other tasks. You need an `asyncio.Lock` only when the critical section **contains an `await`**, like "read history → `await call_llm` → write history".

### Fixing the stale-context problem: one lock per chat
```python
import asyncio
from collections import defaultdict

chat_locks = defaultdict(asyncio.Lock)   # a separate lock per chat_id, created on first use
history = defaultdict(list)
llm_slots = asyncio.Semaphore(2)         # global cap: max 2 LLM calls in flight

async def call_llm(ctx, text):
    async with llm_slots:                # waiting for a permit YIELDS, so the loop stays free
        await asyncio.sleep(1)           # the network call
    return f"reply to {text!r} (saw {len(ctx)} earlier msgs)"

async def handle(chat_id, text):
    async with chat_locks[chat_id]:      # same chat: one turn at a time
        history[chat_id].append(text)
        reply = await call_llm(list(history[chat_id][:-1]), text)
        history[chat_id].append(reply)

await asyncio.gather(handle(1, "hi"), handle(1, "how are you?"), handle(2, "hello"))
```

**Measured output (`demos/async_primitives_demo.py`):**
```
1.0s chat 1: reply to 'hi' (saw 0 earlier msgs)
1.0s chat 2: reply to 'hello' (saw 0 earlier msgs)          <- different chat ran alongside
2.0s chat 1: reply to 'how are you?' (saw 2 earlier msgs)   <- waited, saw turn 1 + its reply
```

Here, holding the lock across the slow call is **correct**, unlike 2.1a. The lock is **per chat**, so it only makes *the same user's* turns wait, which is exactly the ordering we want. Other chats are unaffected.

**Caveat:** `defaultdict(asyncio.Lock)` grows forever, one lock per chat ever seen (a slow memory leak). Production fix: remove a chat's lock when nobody holds or waits on it, or use a bounded/LRU structure.

### Interview answer
> "`queue.Queue` is a thread-safe FIFO for handing data between threads, the standard producer/consumer tool. `maxsize` gives backpressure, `task_done`/`join` track completion, and a sentinel per consumer gives clean shutdown. A strong alternative to locks is the single-owner pattern: one thread owns the state and others message it via a queue, which removes mutual exclusion and with it most deadlock risk. In asyncio, use `asyncio.Lock`/`Semaphore`/`Queue`, never threading ones, because threading waits block the event loop. They're not thread-safe, and a lock is only needed when the critical section contains an `await`."

**Check question:**
1. In asyncio code, is a lock needed here? Why or why not?
   ```python
   async def add_message(chat_id, text):
       history[chat_id].append(text)
       count[chat_id] = count.get(chat_id, 0) + 1
   ```
2. In `queue_demo.py`, why is `task_done()` inside a `finally` block? What would happen to `jobs.join()` if it weren't, and processing raised an exception?


**Answers (skipped, for review):**
1. **No lock needed.** There's no `await` inside, so the task can't be switched out mid-function, and the two lines run as one uninterruptible block relative to other tasks. (If this were called from *threads*, you'd need a `threading.Lock`.)
2. If processing raises and `task_done()` is skipped, the queue's "unfinished" count never reaches zero, so **`jobs.join()` waits forever**, a hang. `finally` guarantees every `get()` is matched by a `task_done()`.

---

## 2.2 Thread affinity & executor offloading

> **New terms:** thread affinity, thread-affine object, owner thread, offloading, default executor, `asyncio.to_thread`, `loop.run_in_executor`, `initializer`, `thread_name_prefix`, `functools.partial`, `check_same_thread`.

### What is thread affinity?
An object has **thread affinity** when it must only be used by **the thread that created it**. Using it from any other thread raises an error, or worse, silently corrupts state. The library usually keeps per-thread internal state or isn't thread-safe inside.

Common thread-affine things:
| Object | What happens on the wrong thread |
|---|---|
| `sqlite3.Connection` (default) | `ProgrammingError: SQLite objects created in a thread can only be used in that same thread` |
| GUI toolkits (Tkinter, Qt widgets) | Crashes or random glitches. Only the "main/UI thread" may touch widgets |
| asyncio loop objects (tasks, futures, `asyncio.Lock`) | Not thread-safe. Other threads must use `loop.call_soon_threadsafe` / `asyncio.run_coroutine_threadsafe` (Phase 3) |
| Some SDKs / C libraries (browser automation sync APIs, some ML runtimes) | Errors or deadlocks |

### Offloading: running sync code without freezing the loop
**Offloading** means sending a blocking call to another thread so the event loop stays free (1.3). Two tools:

| Tool | Runs on | Notes |
|---|---|---|
| `await asyncio.to_thread(fn, *args, **kwargs)` | asyncio's **default executor**, a shared thread pool | Simplest. Accepts kwargs |
| `await loop.run_in_executor(executor, fn, *args)` | **The executor you choose** (or `None` = default) | Positional args only. For kwargs use `functools.partial(fn, key=val)` |

### The problem: the default pool uses *many* threads
Each `to_thread` call lands on **whichever pool thread is free**. Create a SQLite connection on one thread and use it from another, and it fails.

**Measured (`demos/affinity_demo.py`):**
```
1) connection created on: MainThread
   used on another thread -> SQLite objects created in a thread can only be used
   in that same thread...
2) default pool ran 6 calls on: ['asyncio_0', 'asyncio_1']     <- different threads
```

### The fix: a single-worker "owner" executor
`ThreadPoolExecutor(max_workers=1)` has **exactly one thread**, so:
1. **Affinity is satisfied:** every job runs on the same thread, the one that opened the connection.
2. **Jobs are serialized for free:** one at a time, in submission order, so there are no lock bugs inside the DB code.
3. It's the **single-owner pattern** from 2.1d, with the executor's queue as the message queue and `Future`s carrying replies back.

```mermaid
flowchart LR
    subgraph Loop["Event loop thread"]
        H1["handler A<br/>await db.insert()"]
        H2["handler B<br/>await db.count()"]
    end
    H1 -- "run_in_executor" --> Q[["executor queue<br/>(FIFO)"]]
    H2 -- "run_in_executor" --> Q
    Q --> O["db-owner_0<br/>(the ONLY thread that<br/>touches the connection)"]
    O --- C[("sqlite3<br/>connection")]
    O -. "Future result<br/>back to the loop" .-> Loop
```

### Code: `DbWorker` from `demos/affinity_demo.py`

```python
import asyncio, sqlite3, threading
from concurrent.futures import ThreadPoolExecutor

class DbWorker:
    """Every DB call runs on ONE dedicated thread that created (and owns) the connection."""

    def __init__(self, path):
        self._conn = None
        self._pool = ThreadPoolExecutor(
            max_workers=1,                    # exactly one thread
            thread_name_prefix="db-owner",    # readable names in logs and stack dumps
            initializer=self._open,           # runs ONCE, inside the worker thread
            initargs=(path,),
        )

    def _open(self, path):                    # runs ON the owner thread
        self._conn = sqlite3.connect(path)

    # sync functions: only ever executed on the owner thread
    def _insert(self, chat, text):
        self._conn.execute("INSERT INTO msgs VALUES (?, ?)", (chat, text))
        self._conn.commit()

    def _close(self):
        self._conn.close()                    # close on the SAME thread that opened it

    # async API for the event loop
    async def insert(self, chat, text):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._pool, self._insert, chat, text)

    async def close(self):
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._pool, self._close)   # 1. close the conn on its thread
        self._pool.shutdown(wait=True)                         # 2. then stop the thread

async def main():
    db = DbWorker("bot.db")
    try:
        await asyncio.gather(*(db.insert(i % 3, f"m{i}") for i in range(20)))
    finally:
        await db.close()                      # deterministic teardown, even on error
```

**Measured:**
```
3) 20 inserts ran on: ['db-owner_0']; rows = 20; count ran on db-owner_0
   main/event-loop thread is: MainThread
```
20 concurrent requests from the loop, one owner thread, zero errors.

### Trade-offs
| Pro | Con |
|---|---|
| Affinity always satisfied | **All DB calls are serialized.** One slow query delays the rest |
| No locks needed in DB code | Throughput is capped at one thread |
| Simple, predictable ordering | Must shut down in the right order: close the connection, then the executor |

For SQLite this con barely matters: SQLite allows **only one writer at a time** anyway (2.3). For a server DB like Postgres, use an async driver or a connection pool instead.

### Why not just `check_same_thread=False`?
`sqlite3.connect(path, check_same_thread=False)` turns off the safety check, so any thread may use the connection. But then **you** must make sure two threads never use it at once (a lock around every call), or transactions from different threads get mixed. The owner-thread design gets that serialization automatically and keeps the check on as a safety net. Use `check_same_thread=False` only when you've deliberately added your own locking.

### Interview answer
> "Thread affinity means an object may only be used on the thread that created it: SQLite connections by default, GUI widgets, asyncio loop objects, some SDKs. From asyncio I offload blocking calls with `asyncio.to_thread` or `run_in_executor`, but the default executor is a multi-thread pool, so consecutive calls can land on different threads and violate affinity. The fix is a dedicated `ThreadPoolExecutor(max_workers=1)` that creates the resource in its `initializer` and runs every call. That pins the object to one owner thread, serializes access without locks, and gives deterministic teardown by closing the resource on that thread before shutting the executor down."

**Check question:**
1. Someone "fixes" the SQLite error by creating a **new connection inside every `to_thread` call**. It works. What did they lose or risk compared with the owner-thread design? (Think: cost per call, transactions spanning two calls.)
2. In `DbWorker.close()`, what goes wrong if you call `self._pool.shutdown()` **before** running `_close` on the pool?


**Answers (for review):**
1. **New connection per call:** opening a connection costs a file open, schema read and PRAGMA setup on *every* call. Settings like `PRAGMA foreign_keys` are per-connection and easy to forget. Most importantly, **a transaction can't span two calls** ("read history, then write reply" atomically), because each call has a different connection. Calls aren't serialized either, so you're back to SQLite lock contention (`database is locked`, 2.3).
2. **`shutdown()` first:** the executor stops accepting jobs, so submitting `_close` raises `RuntimeError: cannot schedule new futures after shutdown`. The connection is never closed on its owner thread, and uncommitted work or the WAL may not be cleaned up properly.

---

## 2.3 SQLite in production

> **New terms:** PRAGMA, journal, rollback journal, WAL (write-ahead log), checkpoint, `-wal` / `-shm` files, `synchronous`, lock / `SQLITE_BUSY` / "database is locked", busy timeout, transaction, ACID, commit, rollback, autocommit, `isolation_level`, `DEFERRED` vs `IMMEDIATE`, snapshot, deterministic teardown.

### SQLite in one paragraph
SQLite is a database **in a single file**, run as a library inside your process (no server). Many connections (threads or processes) can open the same file. It allows **many readers but only ONE writer at a time**, coordinated with file locks. Almost every production SQLite problem is about that one-writer rule.

**PRAGMA** = a SQLite command that reads or changes a setting: `PRAGMA journal_mode=WAL`. Most are **per connection** (set them every time you connect). `journal_mode=WAL` is stored **in the file** and sticks.

### Transactions & ACID
A **transaction** is a group of statements that succeed or fail **as one unit**.
- `BEGIN` … `COMMIT`: make all the changes permanent.
- `BEGIN` … `ROLLBACK`: undo all of them, as if nothing happened.

**ACID** (interview classic):
| Letter | Means | Example in the bot |
|---|---|---|
| **A**tomic | All or nothing | User message + bot reply saved together, or neither |
| **C**onsistent | Constraints (keys, NOT NULL, foreign keys) always hold | No reply row pointing to a missing chat |
| **I**solated | Concurrent transactions don't see each other's half-done work | A reader never sees a turn half-saved |
| **D**urable | After COMMIT, it survives a crash or power loss | A restart doesn't lose committed history |

### Journal modes: rollback journal vs WAL
The **journal** is how SQLite guarantees atomicity if it crashes mid-write.

```mermaid
flowchart TB
    subgraph RJ["Rollback journal (DELETE mode, the old default)"]
        direction LR
        R1["Copy ORIGINAL pages<br/>to bot.db-journal"] --> R2["Write changes<br/>straight into bot.db"] --> R3["Delete journal<br/>= committed"]
    end
    subgraph WL["WAL mode"]
        direction LR
        W1["Append NEW pages<br/>to bot.db-wal"] --> W2["Commit = a marker<br/>in the WAL"] --> W3["Later: checkpoint copies<br/>WAL pages into bot.db"]
    end
```

| | Rollback journal (`DELETE`) | **WAL** |
|---|---|---|
| Readers while a writer commits | **Blocked** (writer needs exclusive access to the file) | **Not blocked.** Readers keep reading their snapshot |
| Writer while readers are open | **Blocked** until readers finish | **Not blocked** |
| Writers at once | 1 | Still **1** |
| Extra files | `bot.db-journal` (temporary) | `bot.db-wal` + `bot.db-shm` (keep them with the DB; don't delete while open) |
| Network filesystems (NFS/SMB) | Risky | **Don't**. WAL needs shared memory on one machine |
| Best for | Rare writes, network drives | **Almost every app/bot** with concurrent reads and writes |

- **Checkpoint:** moving WAL pages back into the main file. Automatic (around every 1000 pages); you can force it with `PRAGMA wal_checkpoint(TRUNCATE)`, e.g. at shutdown.
- **`PRAGMA synchronous=NORMAL`** with WAL: fewer disk flushes, much faster. A power cut may lose the last few commits but **never corrupts** the DB. (`FULL` = safest, slower.)

**Measured (`demos/sqlite_demo.py`, part 1):** a reader holds an open transaction while a writer commits:
```
1) journal_mode=DELETE reader open, writer commits -> FAILED: database is locked (0.50s)
1) journal_mode=WAL    reader open, writer commits -> write OK (0.00s)
```

### "database is locked" & the busy timeout
When a connection needs a lock that someone else holds, SQLite returns **`SQLITE_BUSY`**, which Python raises as `OperationalError: database is locked`. The **busy timeout** tells SQLite to **keep retrying for up to N seconds** before giving up.

- Python: `sqlite3.connect(path, timeout=5.0)` (seconds; **default 5.0**)
- SQL: `PRAGMA busy_timeout = 5000` (milliseconds, same thing)

**Measured (part 2):** writer 1 holds the write lock for 0.5 s:
```
2) busy timeout=0s -> second writer FAILED: database is locked after 0.00s
2) busy timeout=2s -> second writer OK after 0.53s      <- waited politely, then succeeded
```

### How Python's `sqlite3` handles transactions
| Setting | Behavior |
|---|---|
| Default (`isolation_level=""`) | Python silently sends `BEGIN` before your first INSERT/UPDATE/DELETE. **You must call `commit()`**, or the change is lost when the connection closes |
| `isolation_level=None` | **Autocommit**: every statement commits instantly, unless *you* write `BEGIN` … `COMMIT`. Full manual control. Recommended when you want `BEGIN IMMEDIATE` |
| `isolation_level="IMMEDIATE"` | Python's automatic `BEGIN` becomes `BEGIN IMMEDIATE` |
| Python 3.12+: `autocommit=False` | The newer, standards-style option; same idea, cleaner semantics |

**`with conn:` commits or rolls back, but does NOT close the connection.** This is a very common misunderstanding.

**Measured (part 3):**
```python
with conn:                         # COMMIT on success, ROLLBACK on exception
    conn.execute("INSERT ... 'user message'")
    raise RuntimeError("LLM call failed before we saved the reply")
# -> rows saved: 0   (the insert was rolled back: atomic)
```

### The read-then-write trap: `DEFERRED` vs `IMMEDIATE`
| `BEGIN` type | Takes the write lock... |
|---|---|
| `BEGIN` / `BEGIN DEFERRED` (default) | Only at the **first write**. Starts as a reader |
| `BEGIN IMMEDIATE` | **Right away.** Waits (busy timeout) if another writer has it |

The trap: two transactions both **read** first, then both try to **write**. In WAL, B's read snapshot is now outdated after A commits, so SQLite **refuses B's upgrade instantly** ("database is locked") **and the busy timeout doesn't help**, because waiting can't fix a stale snapshot. This is the *database deadlock* from 2.1c.

```mermaid
sequenceDiagram
    participant A as Turn A
    participant DB as SQLite (WAL)
    participant B as Turn B
    A->>DB: BEGIN (deferred), SELECT count = 0
    B->>DB: BEGIN (deferred), SELECT count = 0
    A->>DB: INSERT (takes write lock), COMMIT
    B->>DB: INSERT (wants write lock)
    DB-->>B: database is locked (snapshot is stale, instant fail)
    Note over A,B: With BEGIN IMMEDIATE, B waits at BEGIN until A commits,<br/>then reads the FRESH data (count = 1) and succeeds.
```

**Measured (part 4):** busy timeout = 5 s in both runs:
```
4) BEGIN           -> ['A OK (saw 0 rows)', 'B FAILED: database is locked']  (0.35s)
4) BEGIN IMMEDIATE -> ['A OK (saw 0 rows)', 'B OK (saw 1 rows)']             (0.68s)
```
**Rule: any transaction that reads and then writes starts with `BEGIN IMMEDIATE`.**

### Deterministic teardown
**Deterministic** = resources are released at a known point, not "whenever the garbage collector gets to it". An unclosed connection can leave a transaction open (holding the write lock, blocking everyone), leave a large `-wal` file, or lose uncommitted data.

```python
conn = open_db("bot.db")
try:
    ...                      # use it
finally:
    conn.close()             # ALWAYS runs: success, exception, or Ctrl+C (KeyboardInterrupt)

# equivalent one-liner, since `with conn:` alone does NOT close:
from contextlib import closing
with closing(open_db("bot.db")) as conn:
    ...
```

### Production recipe

```python
import sqlite3
from contextlib import contextmanager

def open_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(
        path,
        timeout=5.0,              # busy timeout: wait up to 5s for locks
        isolation_level=None,     # autocommit; we write BEGIN/COMMIT explicitly
    )
    conn.row_factory = sqlite3.Row             # rows behave like dicts: row["text"]
    conn.execute("PRAGMA journal_mode=WAL")    # readers and the writer don't block each other
    conn.execute("PRAGMA synchronous=NORMAL")  # safe with WAL, much faster
    conn.execute("PRAGMA foreign_keys=ON")     # enforce FK constraints (off by default!)
    return conn

@contextmanager
def write_tx(conn: sqlite3.Connection):
    """All-or-nothing write that takes the write lock up front."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:          # includes KeyboardInterrupt / CancelledError
        conn.execute("ROLLBACK")
        raise                      # never swallow the error
    else:
        conn.execute("COMMIT")

# usage, inside the DbWorker owner thread from 2.2:
with write_tx(conn):
    conn.execute("INSERT INTO msgs (chat, text) VALUES (?, ?)", (chat_id, user_text))
    conn.execute("INSERT INTO msgs (chat, text) VALUES (?, ?)", (chat_id, reply))
```

**Always use `?` placeholders**, never f-strings, to put values into SQL. That prevents SQL injection, where a user's text like `'); DROP TABLE msgs;--` becomes part of your command (Phase 4).

**Real bug from writing this demo:** the first version created connections in the main thread and used them in worker threads, and got exactly the 2.2 error: `SQLite objects created in a thread can only be used in that same thread`. The fix was opening each connection **inside** its own thread.

### How it fits the bot
- **One owner thread** (2.2) holds the write connection: serialized writes, no `database is locked` among your own threads.
- WAL lets **other connections** (a dashboard, a backup script, a second process) **read while you write**.
- **Short transactions:** never hold `BEGIN IMMEDIATE` across an LLM call. Same rule as locks (2.1a): read → release → call LLM → write in one short transaction.
- On shutdown: finish the queue, `PRAGMA wal_checkpoint(TRUNCATE)` (optional), `conn.close()` on the owner thread, then `executor.shutdown()`.

### Interview answer
> "SQLite allows many readers but one writer. In production I enable **WAL**, so readers and the writer don't block each other (still one writer), set `synchronous=NORMAL` for speed with crash safety, and set a **busy timeout** so lock contention waits instead of failing with `database is locked`. Any read-then-write transaction uses `BEGIN IMMEDIATE`: with deferred transactions, two readers upgrading to writers produce a stale-snapshot error the busy timeout can't fix. Transactions stay short and never span network calls, and I close connections deterministically with `try/finally`. Note that `with conn:` commits or rolls back but doesn't close. In an async app all writes go through one owner thread, which respects SQLite's thread affinity and its single-writer model."

**Check questions** (answers hidden; click to open):
1. Your bot's dashboard (a separate process) runs a 3-second report query every minute. Users complain that replies sometimes fail with "database is locked" exactly then. What's the most likely setting to change, and why does it help?
2. A teammate wraps the whole turn in one transaction: `BEGIN IMMEDIATE` → read history → `await` LLM (5 s) → write reply → `COMMIT`. What breaks under load?

<details>
<summary>Answers</summary>

1. The DB is probably in **rollback-journal mode**: the long-running reader blocks the writer's commit. Switch to **`PRAGMA journal_mode=WAL`**, so readers no longer block the writer. Also make sure there's a reasonable **busy timeout**.
2. The write lock is held for ~5 s per turn, and SQLite has **one writer**, so every other turn's write waits: throughput drops to about 1 turn per 5 s, and waits past the busy timeout fail with "database is locked". Fix: a short read, then the LLM call with no transaction open, then a short `BEGIN IMMEDIATE` write. Handle concurrent turns in the same chat with the per-chat lock (2.1d).
</details>


---

## 2.4 State & idempotency

> **New terms:** idempotent, side effect, duplicate delivery, retry, at-most-once / at-least-once / exactly-once (effectively-once), acknowledgement (ack), idempotency key, deduplication, `INSERT OR IGNORE`, state machine, outbox, lease, exponential backoff, jitter.

### The problem: the same event arrives more than once
Networks fail **in the middle**. Your bot can do the work and then crash, or time out, *before* telling Telegram "got it". Telegram doesn't know you finished, so it **delivers the update again**.

Where duplicates come from in a Telegram bot:
- **Polling:** you confirm updates by calling `getUpdates` with `offset = last update_id + 1`. Crash before that call and the same updates come back after restart.
- **Webhooks:** if your server doesn't answer 2xx quickly (slow handler, timeout, 500), Telegram **retries** the request.
- **Your own retries:** you retry a failed `sendMessage`, but the first attempt actually reached Telegram, and only the response got lost.
- **Users:** a double-tap on a button sends two identical callback queries.

### Delivery guarantees (interview classic)
| Guarantee | How you get it | Risk |
|---|---|---|
| **At-most-once** | Ack **before** processing | A crash mid-work **loses** the message. Never duplicated |
| **At-least-once** | Ack **after** processing | A crash after work, before the ack, **duplicates** it. Never lost |
| **Exactly-once** | Doesn't truly exist across a network. You build **effectively-once** = at-least-once delivery + **idempotent processing** | |

For a bot, losing a user's message is worse than seeing it twice, so choose **at-least-once + idempotency**.

### Idempotent = doing it twice has the same effect as once
| Idempotent ✅ | NOT idempotent ❌ |
|---|---|
| `SET balance = 100` | `balance = balance + 10` |
| `DELETE FROM turns WHERE id = 5` | `INSERT` a new row without a unique key |
| HTTP `PUT` / `DELETE` (by design) | HTTP `POST` (usually) |
| Saving a reply *for update 1001* | **`sendMessage`**: twice = two messages the user sees |
| | Calling the LLM: twice = double cost |

A **side effect** is anything visible outside your function: a message sent, money charged, a file written, an API called. Side effects are what duplicates make dangerous.

### The tool: an idempotency key + an atomic claim
1. Every event needs a **unique, stable ID**: the **idempotency key**. Telegram gives you one: **`update_id`**.
2. Record it with a **UNIQUE / PRIMARY KEY** constraint, and **claim it atomically**:
   ```sql
   INSERT OR IGNORE INTO turns (update_id, ...) VALUES (?, ...)
   ```
   `cursor.rowcount == 1` means you're first, so process it. `0` means a duplicate, so skip it.
3. **Don't** do `SELECT` to check, then `INSERT`. That's **check-then-act**, the race from 1.2. Two threads both see "not there". The database's unique constraint makes the check and the claim **one atomic step**.

### Persisted turn state machine
A **state machine** is a fixed set of states plus the allowed moves between them. Saving the state in SQLite means a restart knows exactly where every turn stopped.

```mermaid
stateDiagram-v2
    [*] --> processing: INSERT OR IGNORE claims update_id
    processing --> reply_ready: LLM answered, reply SAVED
    processing --> failed: error, or lease expired too many times
    reply_ready --> replied: sendMessage OK
    reply_ready --> reply_ready: send failed, retry later
    replied --> [*]
    failed --> [*]: send a fallback "sorry" message
```

**Outbox idea:** save the reply (`reply_ready`) **before** sending it. If you crash before sending, recovery sends the **saved** reply. No second LLM call, no lost answer.

**Lease:** a turn stuck in `processing` (the process died mid-LLM call) needs a rule: "if `updated_at` is older than 60 s, someone crashed; retry it (with an `attempts` limit) or mark it `failed`."

### Where can a crash happen, and what then?
| Crash happens... | What recovery does | Result |
|---|---|---|
| Before the claim | Update redelivered and claimed normally | ✅ |
| After the claim, during the LLM call | Lease expires, so retry | ✅ (LLM called twice; acceptable) |
| After saving `reply_ready`, before `sendMessage` | Recovery sends the saved reply | ✅ (no second LLM call) |
| **After `sendMessage`, before marking `replied`** | Recovery sends **again** | ⚠️ **Duplicate message.** Telegram's `sendMessage` has no idempotency key, so this tiny window can't be fully closed. Keep it small: mark `replied` right after sending |

Honest truth for interviews: with a non-idempotent external API, you can **shrink** the duplicate window but not remove it. That's why "exactly-once" is really "effectively-once".

### Code: `demos/idempotency_demo.py` (key parts)

```python
def handle(update, crash_before_send=False):
    conn = connect()
    try:
        # STEP 1: atomically CLAIM the update (PK on update_id = idempotency key)
        cur = conn.execute(
            "INSERT OR IGNORE INTO turns (update_id, chat_id, text, state, updated_at) "
            "VALUES (?, ?, ?, 'processing', ?)",
            (update["update_id"], update["chat_id"], update["text"], time.time()))
        if cur.rowcount == 0:
            return "duplicate: ignored"

        # STEP 2: slow work, with NO transaction held open (2.3)
        reply = call_llm(update["text"])

        # STEP 3: persist the result BEFORE the side effect (outbox)
        conn.execute("UPDATE turns SET state='reply_ready', reply=?, updated_at=? "
                     "WHERE update_id=?", (reply, time.time(), update["update_id"]))

        # STEP 4: side effect, then mark done immediately
        deliver(conn, update["update_id"])
        return "processed"
    finally:
        conn.close()                                   # deterministic teardown

def recover():
    """Run at startup: finish turns a crash left behind."""
    conn = connect()
    try:
        for (uid,) in conn.execute(
                "SELECT update_id FROM turns WHERE state='reply_ready'").fetchall():
            deliver(conn, uid)                         # saved reply: NO new LLM call
    finally:
        conn.close()
```

**Measured:**
```
A) naive handler, same update delivered 3 times
   LLM calls: 3, messages sent: 3            <- user gets 3 replies, you pay 3x

B) idempotent handler, same update delivered 3 times
   ['processed', 'duplicate: ignored', 'duplicate: ignored']
   LLM calls: 1, messages sent: 1

C) 5 threads receive the SAME update at the same moment
   4 x 'duplicate: ignored', 1 x 'processed'
   LLM calls: 1, messages sent: 1            <- the atomic claim beat the race

D) crash after the LLM answered but before sending, then restart + redelivery
   redelivered update -> duplicate: ignored
   recover() sends the saved reply
   LLM calls: 1, messages sent: [(42, 'echo: hello')]
```

### Retries need idempotency, and backoff
When something fails (Telegram 429/5xx, network timeout), you retry. Only **retry operations that are safe to repeat** (idempotent, or guarded by a key as above).
- **Exponential backoff:** wait 1 s, 2 s, 4 s, 8 s... so you don't hammer a struggling service.
- **Jitter:** add randomness (`delay * random.uniform(0.5, 1.5)`), so 1,000 clients don't all retry at the same instant. This is the livelock fix from 2.1c.
- **Cap it:** a maximum number of attempts, then mark the turn `failed` and log it.
- If Telegram answers 429 (rate limit), respect its `retry_after` value instead of your own delay.

### Interview answer
> "Over a network, exactly-once delivery isn't achievable: you choose at-most-once (may lose) or at-least-once (may duplicate). For a bot I choose at-least-once and make processing **idempotent**. Each update has a stable idempotency key, Telegram's `update_id`, and I claim it atomically with a unique constraint (`INSERT OR IGNORE`, check `rowcount`), never select-then-insert, which races. Turn state is persisted as a state machine (processing → reply_ready → replied/failed), and the LLM result is saved **before** the non-idempotent `sendMessage`, so recovery resends the saved reply without re-calling the LLM. The window between send and marking 'replied' can't be fully closed, so I keep it tiny. Retries use exponential backoff with jitter and an attempt cap."

**Check questions:**
1. A webhook handler takes 70 s per message (a slow LLM call) before returning 200 to Telegram. Users report receiving the same reply 2–3 times. Explain why, and give two fixes.
2. Why is `SELECT ... WHERE update_id=?` followed by `INSERT` not a safe duplicate check, even inside one process, when handlers run concurrently?

<details>
<summary>Answers</summary>

1. Telegram's webhook request **times out** waiting for your 70 s handler, decides delivery failed, and **retries** the same update, so the handler runs again. Fixes: (a) **acknowledge fast**: return 200 immediately, then process in a background task or queue (Phase 3); (b) make processing **idempotent** on `update_id` so retries are ignored. Do both.
2. It's **check-then-act**: two concurrent handlers can both run the SELECT, both see "not processed", and both insert and process. Making the claim one atomic step with a unique constraint (`INSERT OR IGNORE` + `rowcount`) lets the database decide exactly one winner.
</details>

---

## Phase 2 cheat sheet

| Need | Tool | Watch out for |
|---|---|---|
| Protect shared data (threads) | `threading.Lock` + `with` | Short sections; never hold during I/O |
| Same thread re-enters | `RLock` | Often a sign to split into `_helpers` |
| Limit concurrency | `BoundedSemaphore(n)` / `asyncio.Semaphore` | Always `with`, or permits leak |
| Signal start / stop | `Event` (`wait(timeout)` instead of `sleep`) | Carries no data, doesn't count |
| Hand data between threads | `queue.Queue(maxsize)` | `task_done()` in `finally`; one sentinel per consumer |
| No locks at all | Single owner thread + queue | Getting replies back needs a Future / reply queue |
| Locks in async code | `asyncio.Lock` / `Semaphore` / `Queue` | Not thread-safe; only needed if the section has an `await` |
| Order turns per chat | `defaultdict(asyncio.Lock)` keyed by `chat_id` | Clean up locks for idle chats |
| Avoid deadlock | Global lock order, timeouts, no locks during waits | Coffman: break any one of the 4 |
| Thread-affine resource | `ThreadPoolExecutor(max_workers=1, initializer=...)` | Close on the owner thread, *then* `shutdown()` |
| SQLite | WAL + busy timeout + `BEGIN IMMEDIATE` + short tx + `try/finally close` | `with conn:` doesn't close |
| Duplicates / retries | Idempotency key + `INSERT OR IGNORE` + state machine + outbox | Send → mark-replied window; backoff with jitter |

---

[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Glossary](glossary.md)