# Concurrency & Gateway Engineering: Study Notes

> **Viewing tip (VS Code):** install the extension **"Markdown Preview Mermaid Support"** (by Matt Bierner), then press `Ctrl+Shift+V` to open the preview. The diagrams render there. On GitHub they render automatically.

## Progress

- [x] 1.1 Concurrency vs. parallelism
- [x] 1.2 OS threads & process memory
- [x] 1.3 Event loops & `asyncio` (+ 1.3b `await` vs `gather` vs `create_task`)
- [x] 1.4 CPython GIL & free-threaded builds
- [x] Phase 1 cheat sheet
- [x] 1.5 (gap-fill) Thread pools vs process pools
- [ ] Phase 2: Synchronization, thread affinity & storage
    - [x] 2.1a `Lock`, `with`, `RLock`, deadlocks & lock ordering
    - [x] 2.1c (gap-fill) Deadlocks in depth
    - [ ] 2.1b `Semaphore`, `Event`, `queue.Queue`, `asyncio.Lock`
- [ ] Phase 3: Gateway transport, async tasks & isolation
- [ ] Phase 4: Production hardening, observability & security

---

# Phase 1: Runtime & Concurrency Foundations

## 1.1 Concurrency vs. parallelism

**One line:** concurrency means *dealing with* many tasks by switching while they wait. Parallelism means *doing* many tasks at the same instant on several CPU cores.

**Analogy:** one cook running three dishes and switching to another while the rice boils is **concurrency**. Three cooks each making one dish at the same time is **parallelism**.

### Visual: concurrency (one thread, waits overlap)

```mermaid
gantt
    title Concurrency - 1 thread runs A, B, C (not to scale)
    dateFormat X
    axisFormat %S
    section Task A
    run          :a1, 0, 1
    wait on I/O  :active, a2, 1, 20
    section Task B
    run          :b1, 1, 2
    wait on I/O  :active, b2, 2, 21
    section Task C
    run          :c1, 2, 3
    wait on I/O  :active, c2, 3, 22
```

The thread does a tiny bit of work for A, starts A's network wait, then does B, and then C. All three waits overlap, so the total time is about one wait instead of three.

### Visual: parallelism (several cores, all computing at once)

```mermaid
flowchart LR
    subgraph CPU
        C1[Core 1] --> T1[Task A computing]
        C2[Core 2] --> T2[Task B computing]
        C3[Core 3] --> T3[Task C computing]
    end
```

| | Concurrency | Parallelism |
|---|---|---|
| Core idea | Overlap the waiting | Do more work at once |
| Needs multiple cores? | No | Yes |
| Best for | I/O-bound work (network, disk, sleep) | CPU-bound work (math, image processing) |
| Python tools | `asyncio`, threads | `multiprocessing`, free-threaded builds |

### Code: 3 waits of 2 s each finish in about 2 s

```python
import asyncio, time

async def fake_api_call(name, seconds):
    # 'async def' makes a COROUTINE FUNCTION. Calling it returns a
    # coroutine object; nothing runs until the event loop schedules it.
    print(f"{name}: started")
    # 'await' pauses THIS coroutine and gives control back to the
    # event loop, which runs other tasks while we wait.
    await asyncio.sleep(seconds)
    print(f"{name}: done")

async def main():
    start = time.perf_counter()  # high-precision timer
    # gather():
    #   1. wraps each coroutine in a Task (= scheduled on the loop)
    #   2. runs them all concurrently
    #   3. waits until EVERY one finishes
    #   4. returns their results as a list, in the order passed in
    await asyncio.gather(
        fake_api_call("A", 2),
        fake_api_call("B", 2),
        fake_api_call("C", 2),
    )
    print(f"Total: {time.perf_counter() - start:.1f}s")  # about 2.0s

# asyncio.run(): creates an event loop, runs main() to completion,
# then closes the loop. Call it once, at the program's entry point.
asyncio.run(main())
```

**Blocking trap:** replace `await asyncio.sleep(seconds)` with `time.sleep(seconds)` and the total becomes about **6 s**. `time.sleep` blocks the whole thread, so the loop can't switch.

**Check question:** 50 Telegram messages, each needing a 5 s LLM call. Concurrency or parallelism?
**Answer:** concurrency. The thread is idle during each network wait, so the event loop runs other ready **tasks** (coroutines, not OS processes) in that time. More cores wouldn't help.

---

## 1.2 OS threads & process memory

**One line:** threads inside one process **share the heap** but each has **its own stack**. Sharing makes threads cheap, and it also makes them dangerous.

### Visual: memory layout of one process

```mermaid
flowchart TB
    subgraph P["Process (one running program)"]
        direction TB
        H["HEAP (shared)<br/>globals, objects, dicts,<br/>lists, DB connections"]
        subgraph T1["Thread 1"]
            S1["Stack 1 (private)<br/>local vars, call chain"]
        end
        subgraph T2["Thread 2"]
            S2["Stack 2 (private)<br/>local vars, call chain"]
        end
        T1 -- "read / write" --> H
        T2 -- "read / write" --> H
    end
```

| Part | Shared between threads? | Holds |
|---|---|---|
| Heap | Yes | Objects, globals, lists, dicts, DB connections |
| Call stack | No, one per thread | Local variables, which function called which |
| Code | Yes | The program's instructions |
| Registers / instruction pointer | No, saved and restored per thread | Where this thread is right now |

**Context switch:** the OS pauses a thread at almost any instruction, saves where it was, and resumes another. **You don't choose when.**

### Visual: how a race condition loses an update

```mermaid
sequenceDiagram
    participant T1 as Thread 1
    participant C as counter (heap)
    participant T2 as Thread 2
    T1->>C: read counter = 5
    Note over T1,T2: OS switches threads here
    T2->>C: read counter = 5
    T2->>C: write 5 + 1 = 6
    Note over T1,T2: switch back
    T1->>C: write 5 + 1 = 6
    Note over C: Two increments ran, but counter = 6 instead of 7.<br/>One update was LOST.
```

### Code: race condition demo

```python
import threading, time

counter = 0  # lives on the HEAP: every thread sees the same object

def unsafe_increment(times):
    global counter
    for _ in range(times):
        tmp = counter      # 1. READ shared value into a local (own stack)
        time.sleep(0)      # 2. invite the OS to switch threads right here
        counter = tmp + 1  # 3. WRITE back, may overwrite another thread's write

# threading.Thread creates an OS thread; 'target' is the function it runs
threads = [threading.Thread(target=unsafe_increment, args=(1000,)) for _ in range(4)]

for t in threads:
    t.start()   # start(): the OS begins running the thread
for t in threads:
    t.join()    # join(): block here until that thread finishes

print(counter)  # expected 4000, prints far less: lost updates
```

`time.sleep(0)` only makes the bug visible. Without it the bug still exists; it just appears rarely and at random, which is worse.

**Key rule:** **shared + mutable + more than one thread = needs synchronization** (Phase 2). Locals are safe, because each thread has its own stack.

**Check question:** a global `dict` maps `chat_id` to history, and two worker threads write to it. Where does it live, and what can go wrong?

**Answer (yours, refined):**
- It lives on the **heap**, because it's a global object that both threads reference. ✅
- **Same `chat_id`:** updates can be lost or interleaved. ✅
- **Different `chat_id` is *not* automatically safe.** Three cases still break:
  1. **Check-then-act on a new chat:** `if chat_id not in d: d[chat_id] = []`. Two threads both see "missing", both create a list, and the second overwrites the first along with any message the first thread appended.
  2. **Iterating while another thread writes:** a "save all histories" loop over `d.items()` while a writer adds a new `chat_id` raises `RuntimeError: dictionary changed size during iteration`.
  3. **Read-modify-write:** `d[chat_id] = d[chat_id] + [msg]` is a read, then a write, which is the same pattern as the counter.
- **Nuance:** in standard CPython, a *single* operation like `d[k] = v` or `lst.append(x)` happens all at once (it's atomic) because of the GIL (topic 1.4). That is an implementation detail, not a guarantee, and it never protects **multi-step** logic. When in doubt, lock it.

---

## 1.3 Event loops & `asyncio`

**One line:** an event loop is **one thread** running a scheduler. It runs one task until that task hits an `await` that has to wait, parks it, and runs the next ready task. Switching is **cooperative**: tasks *choose* where they yield (`await`), unlike threads, where the OS decides.

### Visual: what the event loop does

```mermaid
flowchart TD
    A["Pick next READY task<br/>from the ready queue"] --> B["Run it until it hits<br/>await on something not ready"]
    B --> C["Park the task and register:<br/>'wake me when this socket/timer is ready'"]
    C --> D{"Any I/O or timers<br/>finished? (OS tells loop<br/>via epoll/kqueue)"}
    D -- yes --> E["Move those tasks back<br/>to the ready queue"]
    D -- no, nothing ready --> F["Sleep until the OS<br/>reports an event"]
    F --> D
    E --> A
```

### Visual: one handler blocks, and everyone waits

```mermaid
sequenceDiagram
    participant L as Event loop (1 thread)
    participant U1 as User 1 handler
    participant U2 as User 2 handler
    L->>U1: run
    U1->>L: await httpx call (yields)
    L->>U2: run (U1 is waiting, fine)
    U2->>L: await httpx call (yields)
    Note over L: Both waits overlap. Good.
    L->>U1: response arrived, resume
    U1-->>L: time.sleep(5) BLOCKS, never yields
    Note over L,U2: Loop frozen for 5s.<br/>U2's response sits unprocessed,<br/>new messages are not read.
```

### Key vocabulary

| Term | Meaning |
|---|---|
| Coroutine function | Defined with `async def` |
| Coroutine object | What calling it returns. Nothing runs yet |
| `await x` | "Pause me until `x` is done, and let the loop run others meanwhile" |
| Task | A coroutine scheduled on the loop, created with `asyncio.create_task()` or `gather()`. Runs concurrently |
| Blocking call | Anything that holds the thread without yielding: `time.sleep`, `requests.get`, `sqlite3` queries, heavy CPU loops |

**Important:** `await` only yields if the awaited thing actually waits. `await some_coroutine()` that never awaits real I/O inside runs straight through without giving other tasks a turn.

### Code: heartbeat shows whether the loop is free

```python
import asyncio, time

async def heartbeat():
    # Prints every 0.5s. If the prints stop, the loop is BLOCKED.
    while True:
        print(f"  heartbeat {time.strftime('%X')}")
        await asyncio.sleep(0.5)   # yields to the loop each time

async def bad_handler():
    print("bad handler: calling slow thing (blocking)")
    time.sleep(3)                  # BLOCKS the only thread: heartbeat freezes
    print("bad handler: done")

async def good_handler():
    print("good handler: calling slow thing (non-blocking)")
    await asyncio.sleep(3)         # yields: heartbeat keeps going
    print("good handler: done")

async def main():
    # create_task(): schedule heartbeat to run concurrently in the background
    hb = asyncio.create_task(heartbeat())

    await good_handler()   # watch: heartbeats continue during the 3s
    await bad_handler()    # watch: heartbeats STOP for 3s

    hb.cancel()            # stop the background task (raises CancelledError inside it)

asyncio.run(main())
```

### How to fix a blocking call

| Blocking thing | Fix |
|---|---|
| `time.sleep(n)` | `await asyncio.sleep(n)` |
| `requests.get(...)` | An async client: `httpx.AsyncClient` or `aiohttp` |
| A sync library you can't replace (e.g. `sqlite3`) | `await asyncio.to_thread(func, args)` runs it on a worker thread (Phase 2) |
| Heavy CPU work | A process pool (`ProcessPoolExecutor`), see 1.4 |

**Check question:** inside an `async def` Telegram handler you call `requests.post(llm_url, ...)`, which takes 5 s. What happens to other users' messages during those 5 s, and name two ways to fix it.

**Answer:** `async def` doesn't make the code inside it non-blocking. `requests.post` is synchronous, so it holds the loop's only thread for 5 s, the same as `time.sleep`, and every other task freezes. **Fixes:**
1. Switch to an async HTTP client: `async with httpx.AsyncClient() as c: r = await c.post(llm_url, json=...)`
2. Keep `requests` but run it on a worker thread: `r = await asyncio.to_thread(requests.post, llm_url, json=...)`

> Rule: **`async def` is a permission to yield, not a guarantee.** The code only yields at an `await` on something async.

---

## 1.3b `await` vs `gather()` vs `create_task()`

All three run coroutines. The difference is **when they start** and **whether the caller waits**.

| You write | Starts running | Caller waits? | Use when |
|---|---|---|---|
| `await coro()` | Now | Yes, until it finishes | Steps that must happen **in order** (B needs A's result) |
| `await asyncio.gather(a(), b(), c())` | All now, together | Yes, until **all** finish | Several **independent** jobs whose results you need before continuing |
| `t = asyncio.create_task(coro())` | Scheduled now, runs at the caller's next `await` | **No**, caller continues | **Background** work, or start now and `await t` later |

### Visual: the same three 2 s jobs, three ways

```mermaid
gantt
    title await one by one vs gather / create_task (seconds)
    dateFormat X
    axisFormat %S
    section await, sequential (6s)
    A :s1, 0, 2
    B :s2, 2, 4
    C :s3, 4, 6
    section gather or create_task (2s)
    A :g1, 0, 2
    B :g2, 0, 2
    C :g3, 0, 2
```

### Code: timing all three styles

```python
import asyncio, time

async def job(name, seconds=2):
    await asyncio.sleep(seconds)   # pretend network call
    return f"{name} done"

async def main():
    # 1) Plain await, one after another: SEQUENTIAL, about 6s
    t0 = time.perf_counter()
    await job("A")                 # wait for A to finish...
    await job("B")                 # ...then start B...
    await job("C")                 # ...then C
    print(f"sequential: {time.perf_counter() - t0:.1f}s")

    # 2) gather(): start all together, wait for all, collect results: about 2s
    t0 = time.perf_counter()
    results = await asyncio.gather(job("A"), job("B"), job("C"))
    print(results, f"gather: {time.perf_counter() - t0:.1f}s")

    # 3) create_task(): start in the background, keep going, await later: about 2s
    t0 = time.perf_counter()
    ta = asyncio.create_task(job("A"))   # scheduled, NOT waited on
    tb = asyncio.create_task(job("B"))
    print("tasks started, main() is free to do other work here")
    ra = await ta                        # now collect the results
    rb = await tb
    print(ra, rb, f"create_task: {time.perf_counter() - t0:.1f}s")

asyncio.run(main())
```

### Why the heartbeat example used each one
- `asyncio.create_task(heartbeat())`: the heartbeat never ends, so `await`-ing it would block `main()` forever. It must run **in the background**.
- `await good_handler()` then `await bad_handler()`: **sequential on purpose**, so you can see each one's effect on the heartbeat separately.

### When to use `create_task()` (real bot cases)
- **One task per incoming message:** the polling loop calls `create_task(handle(update))` and immediately goes back to reading new messages instead of waiting 5 s per user (Phase 3).
- **Side work during a slow turn:** keep sending Telegram's "typing..." indicator every few seconds while the LLM call runs, then cancel it.
- **Start early, await later:** begin fetching user history while you're also building the prompt.

### Two `create_task()` gotchas
1. **Keep a reference.** The loop holds tasks only weakly, so a task nobody references can be garbage-collected mid-run. Store it in a set, for example `tasks.add(t); t.add_done_callback(tasks.discard)`.
2. **Exceptions hide.** If a background task crashes and nobody `await`s it, you only see `Task exception was never retrieved` in the log, often much later. Await it, or add a done-callback that logs errors (Phase 4).

> Python 3.11+ also has `async with asyncio.TaskGroup() as tg: tg.create_task(...)`, which works like `gather` but cancels the other tasks cleanly if one fails. It's a good default for "run these together".

**Check question:** load history (a) and fetch weather (b) are independent; the LLM call (c) needs both. Which tool for each?

**Answer (yours, correct):** `gather(a, b)`, then `await c`. Polished version:

```python
async def handle_message(chat_id, text):
    # (a) and (b) are independent, so run them CONCURRENTLY and wait for both.
    # Unpacking names the results instead of output[0] / output[1].
    history, weather = await asyncio.gather(
        load_user_history(chat_id),
        get_weather(),
    )
    # (c) depends on both results, so it runs only after gather() returns
    return await llm_call(history, weather, text)
```

- **Wording:** this is *concurrent*, not *parallel*. Both run on one thread and overlap their waits (1.1).
- **Catch:** if `load_user_history` uses plain `sqlite3`, it **blocks** the loop. Wrap it with `await asyncio.to_thread(...)`, or `gather` won't overlap anything.
- **If one fails:** `gather` raises the first exception while the other keeps running unobserved. Use `gather(..., return_exceptions=True)` to get errors back as values, or `TaskGroup` to cancel the rest.

---

## 1.4 CPython GIL & free-threaded builds

**One line:** on a standard build, the **GIL (Global Interpreter Lock)** lets only **one thread run Python bytecode at a time**. Threads still help with **waiting** (I/O releases the GIL) but not with **pure-Python computing**.

**Why it exists:** CPython tracks object lifetimes with reference counts. Without one big lock, two threads changing the same count at once would corrupt memory. The GIL was the simple fix.

### When a thread gives up the GIL
1. **Blocking I/O:** socket reads, file reads, `time.sleep`, waiting on a DB. The thread releases the GIL while it waits.
2. **Many C extensions** release it during heavy work (`hashlib`, `zlib`, NumPy, Pillow).
3. **Forced switch:** a thread holding it for too long (default **5 ms**, `sys.getswitchinterval()`) is asked to hand it over.

### Visual: 2 threads, CPU-bound work, GIL vs free-threaded

```mermaid
gantt
    title CPU-bound - 2 threads (not to scale)
    dateFormat X
    axisFormat %S
    section GIL build T1
    run    :a1, 0, 1
    run    :a2, 2, 3
    run    :a3, 4, 5
    section GIL build T2
    run    :b1, 1, 2
    run    :b2, 3, 4
    run    :b3, 5, 6
    section Free-threaded T1
    run    :c1, 0, 3
    section Free-threaded T2
    run    :d1, 0, 3
```

With the GIL, the threads **take turns**, so the total equals running them one after another. Free-threaded builds let them **overlap on two cores**.

### Visual: I/O-bound threads overlap even with the GIL

```mermaid
sequenceDiagram
    participant T1 as Thread 1
    participant G as GIL
    participant T2 as Thread 2
    T1->>G: acquire, run Python
    T1->>G: release (starts network wait)
    T2->>G: acquire, run Python
    T2->>G: release (starts network wait)
    Note over T1,T2: Both waiting at the same time.<br/>Waiting needs no GIL.
    T1->>G: reply arrived, acquire, continue
```

### Measured (Python 3.13, GIL on, 2 cores)

| Workload | Sequential | 2 threads | 2 processes |
|---|---|---|---|
| CPU-bound (pure-Python loop) | 0.41 s | 0.48 s (no gain, slightly worse) | 0.22 s (about 2x) |
| I/O-bound (2 x 1 s sleep) | 2.00 s | 1.00 s (2x) | n/a |

### Code: `demos/gil_demo.py`

```python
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
```

Try it on a free-threaded build too (`python3.14t gil_demo.py`): "2 threads" for CPU-bound work then drops to about the "2 processes" time.

### Myth: "the GIL makes my code thread-safe"

**False.** The GIL guarantees one *bytecode instruction* runs at a time, but a switch can happen **between** instructions. `counter += 1` is several instructions (load, add, store), which is why the race in 1.2 happened on a GIL build.

### Free-threaded builds (`3.13t`, `3.14t`, ...)

| | Standard build | Free-threaded build |
|---|---|---|
| Status | Default | 3.13: experimental. **3.14: officially supported but optional** (PEP 779). Not the default yet |
| CPU-bound threads | Take turns | Run truly in parallel on several cores |
| Single-thread speed | Baseline | Somewhat slower (PEP 779 allowed up to 15%) |
| Built-in `dict` / `list` | Protected by the GIL | Protected by internal per-object locks, so they won't corrupt |
| **Your multi-step logic** | **Needs your locks** | **Still needs your locks.** Races get *more* frequent, because threads truly overlap |
| C extensions | All work | Must declare support, or importing them turns the GIL back on |

### Choosing a tool

| Work type | Best tool |
|---|---|
| Lots of waiting (HTTP, Telegram API, LLM calls) | `asyncio` |
| Waiting inside a sync-only library (`requests`, `sqlite3`) | Threads, via `asyncio.to_thread` |
| Heavy pure-Python CPU work | `ProcessPoolExecutor` (or threads on a free-threaded build) |
| CPU work in NumPy / C libraries | Threads often work fine (the GIL is released) |

**Check question:**
1. Your bot runs a pure-Python function that takes 2 s of CPU per message. 4 messages arrive and you use 4 threads on a standard build with 4 cores. Roughly how long until all 4 are done, and what would you change?
2. You move to `python3.14t`. Can you now remove the lock around your shared `chat_id → history` dict?

**Answer to Q1 (yours: about 8 s on the GIL build, about 2 s on 3.14t, correct).** One correction to *why*:

The GIL is **not** held until a message is fully processed. Every **~5 ms** the running thread is forced to hand it over, so the 4 threads **interleave in tiny slices**. The total is still about 8 s, but **all four finish near the end** instead of at 2, 4, 6 and 8 s.

```mermaid
gantt
    title 4 CPU-bound threads under the GIL (slices not to scale)
    dateFormat X
    axisFormat %S
    section What you might expect
    msg1 :e1, 0, 2
    msg2 :e2, 2, 4
    msg3 :e3, 4, 6
    msg4 :e4, 6, 8
    section What actually happens
    msg1, msg2, msg3, msg4 take turns every 5ms :active, r1, 0, 8
    all four finish here :milestone, m1, 8, 8
```

Measured with `demos/gil_finish_times.py` (one job alone = 0.17 s):

| Thread | Finished at |
|---|---|
| msg2 | 0.65 s |
| msg1 | 0.66 s |
| msg4 | 0.74 s |
| msg3 | 0.75 s |

**Why it matters:** with the GIL, **every user waits the full ~8 s**, even the first one. Running them strictly one after another would at least answer user 1 after 2 s.

**Fixes on a standard build:**
- Run the CPU work in a **process pool** from your async bot:
  ```python
  from concurrent.futures import ProcessPoolExecutor
  pool = ProcessPoolExecutor(max_workers=4)          # create ONCE at startup

  async def handle(msg):
      loop = asyncio.get_running_loop()
      # run_in_executor: run heavy_fn(msg) in another process; await its result
      # without blocking the event loop. Args/results must be picklable.
      result = await loop.run_in_executor(pool, heavy_fn, msg)
  ```
- Or use **threads on `3.14t`**, as long as every C library you use supports free-threading.

**Q2 answer:** see the start of Phase 2.

---

## Phase 1 cheat sheet

| Question | Answer |
|---|---|
| Waiting or computing? | Waiting → concurrency (asyncio or threads). Computing → parallelism (processes, or 3.14t threads) |
| Where does shared data live? | The heap. Locals live on each thread's own stack and are safe |
| When can a thread switch? | Any time (OS decides). Writes in multiple steps can race |
| When can an asyncio task switch? | Only at an `await` on something that really waits |
| What freezes the event loop? | Any sync call: `time.sleep`, `requests`, `sqlite3`, CPU loops |
| `await` / `gather` / `create_task`? | In order / together, wait for all / background, don't wait |
| Does the GIL make code thread-safe? | **No.** Only one bytecode at a time. Switches happen between bytecodes |
| Does 3.14t remove the need for locks? | **No.** It removes the GIL, not your race conditions |

---

## 1.5 (gap-fill) Thread pools vs process pools

> **New terms in this section:** executor, pool, worker, task queue, `Future`, `submit`, `map`, `as_completed`, pickling, IPC, start method (`fork` / `spawn` / `forkserver`), `chunksize`.

### Why pools exist
Creating a thread or process for every job is wasteful (start-up cost), and if you get 10,000 jobs it would create 10,000 workers and crash the machine. A **pool** is:
- a **fixed set of reusable workers** (threads or processes), created once,
- a **task queue** where submitted jobs wait,
- a **`Future`** handed back for each job, which you use to collect the result later.

It also **caps concurrency**: with `max_workers=4`, at most 4 jobs run at once and the rest wait in the queue. That cap is a form of *backpressure* (Phase 4).

```mermaid
flowchart LR
    M["Your code"] -- "submit(fn, arg)" --> Q[["Task queue"]]
    M -. "gets back a Future<br/>(an IOU for the result)" .-> F(("Future"))
    Q --> W1["Worker 1"]
    Q --> W2["Worker 2"]
    Q --> W3["Worker 3"]
    W1 -- "sets result<br/>or exception" --> F
    F -- "result() / await" --> M
```

### Key vocabulary
| Term | Meaning |
|---|---|
| **Executor** | The `concurrent.futures` interface for "run this callable somewhere else". `ThreadPoolExecutor` and `ProcessPoolExecutor` both implement it, so switching between them is one line |
| **Worker** | One thread (thread pool) or one OS process (process pool) that pulls jobs off the queue |
| **`Future`** | A placeholder for a result that isn't ready yet. `.done()`, `.result(timeout=)` (blocks, re-raises the job's exception), `.exception()`, `.cancel()`, `.add_done_callback(fn)` |
| `submit(fn, *args)` | Queue one job and get its `Future` **immediately** (doesn't wait) |
| `map(fn, iterable)` | Queue many jobs and yield results **in input order** |
| `as_completed(futures)` | Yield futures **in finishing order**, so you can handle whichever is ready first |
| `shutdown(wait=True)` | Stop accepting jobs and wait for running ones. A `with` block does this for you |

### The two pools side by side

```mermaid
flowchart TB
    subgraph TP["ThreadPoolExecutor: ONE process"]
        direction LR
        TH["Shared heap<br/>(globals, objects)<br/>ONE GIL"]
        t1["thread 1"] --- TH
        t2["thread 2"] --- TH
        t3["thread 3"] --- TH
    end
    subgraph PP["ProcessPoolExecutor: MANY processes"]
        direction LR
        P0["Main process<br/>heap + GIL"]
        P1["Worker process 1<br/>OWN heap + OWN GIL"]
        P2["Worker process 2<br/>OWN heap + OWN GIL"]
        P0 -- "pickled args (pipe)" --> P1
        P1 -- "pickled result" --> P0
        P0 -- "pickled args" --> P2
        P2 -- "pickled result" --> P0
    end
```

| | `ThreadPoolExecutor` | `ProcessPoolExecutor` |
|---|---|---|
| Workers are | Threads inside your process | Separate OS processes |
| Memory | **Shared.** Workers see and change the same objects | **Isolated.** Each worker has its own copy, and changes don't come back |
| GIL (standard build) | One GIL shared by all, so pure-Python CPU work doesn't speed up | One GIL **per process**, so true CPU parallelism |
| Start-up cost | Very low | High: a new interpreter starts and imports your modules |
| Per-task cost | Almost nothing (pass a reference) | **Pickle** args → send over a pipe → unpickle → run → pickle the result back |
| What you can pass | Anything | Only **picklable** things: no lambdas, open sockets, DB connections or locks; functions must be top-level |
| Shared-state bugs | Race conditions possible, so locks are needed | No shared state, so far fewer races (but no sharing either) |
| A crash in a worker | Exception is stored in the `Future` | A hard crash (segfault) kills the worker, raising `BrokenProcessPool` |
| Default `max_workers` | `min(32, cpus + 4)` | Number of CPUs |
| Best for | **I/O-bound** work, sync-only libraries (`requests`, `sqlite3`), C code that releases the GIL | **CPU-bound pure-Python** work with small inputs and outputs |

### Terms used above
- **Pickling:** turning a Python object into bytes (`pickle.dumps`) so it can travel to another process, and back again (`pickle.loads`). Lambdas, nested functions, open files, sockets and locks can't be pickled.
- **IPC (inter-process communication):** how processes exchange data, since they don't share memory: pipes, sockets, shared-memory blocks. Process pools use pipes plus pickling.
- **Start method:** how a child process is created.
  - `fork`: copy the parent process. Fast, but unsafe when the parent has threads, because it can copy a lock that's mid-use and the child deadlocks.
  - `spawn`: start a fresh interpreter that re-imports your file. Slow but clean. Default on Windows and macOS.
  - `forkserver`: a small clean server process forks the workers. **The default on Linux since Python 3.14.**
  - With `spawn` / `forkserver`, children **re-import your main file**, which is why you must wrap start-up code in `if __name__ == "__main__":`. Otherwise every child would start its own pool, and so on.
- **`chunksize`** (process pool `map`): send jobs in batches to cut the per-task pickling overhead.

### Code: `demos/executors_demo.py`, measured output (2 cores)

```
1) submit / Future / as_completed
   submitted, futures done? [False, False, False]     <- submit() returned instantly
2) map, timing
   4 x 1s I/O,   thread pool : 1.00s                  <- I/O overlaps: great
   2 x CPU job,  thread pool : 0.17s  (GIL: no gain)  <- same as sequential
   2 x CPU job,  process pool: 0.10s  (incl. start-up)
   2 x CPU job,  sequential  : 0.17s
3) 20,000 tiny tasks
   plain loop  : 0.001s
   process pool: 2.493s   <- 2,500x SLOWER: overhead >> work
   + chunksize : 0.007s   <- batching fixes most of it
4) shared state
   after thread pool,  STATE in main = [0, 2, 1]      <- shared (note the random order!)
   after process pool, STATE in main = []             <- changes stayed in the children
5) pickling
   lambda -> PicklingError
```

Key parts of the code (full file in `demos/`):

```python
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed

if __name__ == "__main__":                 # REQUIRED for process pools
    with ThreadPoolExecutor(max_workers=3) as pool:   # 'with' = shutdown(wait=True)
        futures = [pool.submit(slow_io, n) for n in range(3)]  # queued, returns at once
        for f in as_completed(futures):    # each future as soon as it FINISHES
            print(f.result())              # blocks until ready; re-raises the job's error

    with ProcessPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(cpu_heavy, range(2)))  # results in INPUT order
```

### Using pools from asyncio (your bot)
```python
import asyncio
from concurrent.futures import ProcessPoolExecutor

cpu_pool = ProcessPoolExecutor(max_workers=4)        # create ONCE at startup, reuse

async def handle(msg):
    loop = asyncio.get_running_loop()
    # Run heavy_fn(msg) in the pool; 'await' frees the event loop meanwhile.
    result = await loop.run_in_executor(cpu_pool, heavy_fn, msg)

    # Shortcut for the THREAD case: uses asyncio's built-in default thread pool
    rows = await asyncio.to_thread(sqlite_query, msg.chat_id)
```

### Decision flow

```mermaid
flowchart TD
    A{"What does the job<br/>spend its time on?"} -->|"Waiting: network,<br/>disk, DB"| B{"Is there an async<br/>library for it?"}
    B -->|Yes| C["asyncio<br/>(httpx, aiohttp, aiosqlite)"]
    B -->|No| D["Thread pool<br/>asyncio.to_thread"]
    A -->|"Computing"| E{"Pure Python, or a C library<br/>that releases the GIL?"}
    E -->|"C library (NumPy, hashlib, Pillow)"| D
    E -->|"Pure Python"| F{"Is each job big enough<br/>to beat pickling overhead?"}
    F -->|Yes| G["Process pool<br/>(or threads on 3.14t)"]
    F -->|"No, tiny jobs"| H["Batch with chunksize,<br/>or keep it sequential"]
```

### Interview answer (about 30 seconds)
> "Both are `concurrent.futures` executors: a fixed set of reusable workers fed from a task queue, returning `Future`s. A **thread pool** runs workers as threads in one process. They share memory and start cheaply, but on standard CPython the GIL lets only one run Python bytecode at a time, so it's ideal for **I/O-bound** work or blocking libraries, not pure-Python CPU work. A **process pool** runs separate processes, each with its own interpreter and GIL, so it gives **true CPU parallelism**. The cost is start-up time, no shared memory, and every argument and result must be **pickled** and sent over IPC, so tiny tasks can be *slower*. Rule: I/O → threads or asyncio; CPU-heavy pure Python → processes; free-threaded 3.14t lets threads do CPU parallelism too."

**Common follow-ups:** *Why `if __name__ == "__main__"`?* Children re-import the main module under spawn/forkserver. *Why can't I pass a lambda?* It can't be pickled. *Why did my global change vanish?* Each process has its own memory.

---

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

### 2.1a check question (still open)

**Check question:**
```python
def handle(chat_id, text):
    with store_lock:
        history = store[chat_id]
        reply = call_llm(history, text)   # takes ~5 seconds
        store[chat_id].append(reply)
```
What's wrong with this, and how would you restructure it?


---

# Glossary (grows as we go)

> If I use a term that isn't here and wasn't explained, call it out.

| Term | Plain meaning | Where |
|---|---|---|
| **Atomic operation** | Happens all at once: no other thread can see it half-done | 1.2, 2.1a |
| **Bytecode** | The low-level instructions Python compiles your code into (`dis.dis(fn)` shows them). `x += 1` is ~4 of them | 1.4 |
| **Blocking call** | A call that holds the thread until it finishes (`time.sleep`, `requests.get`, `sqlite3`) | 1.3 |
| **C extension** | A module written in C (NumPy, Pillow) that Python calls into. It can release the GIL while working | 1.4 |
| **`CancelledError`** | The exception raised *inside* a task when someone calls `task.cancel()`. Catch it only to clean up, then re-raise | 1.3 |
| **Context switch** | The OS pausing one thread, saving its state, and resuming another | 1.2 |
| **Coroutine** | The object an `async def` function returns. It runs only when awaited or wrapped in a Task | 1.1, 1.3 |
| **CPU-bound** | Time spent computing. Speeds up with more cores | 1.1, 1.4 |
| **Critical section** | The code between acquiring and releasing a lock: the part only one thread may run at a time | 2.1a |
| **Deadlock** | Threads each waiting on something another holds, so none ever continues | 2.1c |
| **`epoll` / `kqueue` / selectors** | OS facilities that let one thread say "wake me when any of these 10,000 sockets has data". asyncio's event loop is built on them | 1.3 |
| **Event loop** | One thread running a scheduler that switches between tasks at `await` points | 1.3 |
| **Executor** | Something that runs callables for you on workers: thread pool or process pool | 1.5 |
| **Future** | A placeholder for a result that will exist later | 1.5 |
| **Garbage collection** | Python freeing objects nothing refers to anymore | 1.3b |
| **GIL** | The lock in standard CPython that lets one thread at a time run Python bytecode | 1.4 |
| **Heap / stack** | Heap: shared memory for objects. Stack: per-thread memory for local variables and calls | 1.2 |
| **`if __name__ == "__main__":`** | Code under it runs only when the file is executed directly, not when imported (e.g. by process-pool children) | 1.5 |
| **I/O-bound** | Time spent waiting on network, disk or DB. Speeds up with concurrency, not cores | 1.1 |
| **IPC** | How separate processes exchange data (pipes, sockets, shared memory) | 1.5 |
| **Livelock** | Threads keep reacting to each other and stay busy, but make no progress | 2.1c |
| **Mutex** | "Mutual exclusion" lock, the general name for what `threading.Lock` is | 2.1a |
| **Pickling** | Converting an object to bytes and back, so it can travel between processes | 1.5 |
| **Process** | A running program with its own private memory | 1.2 |
| **Race condition** | The result depends on unlucky timing between threads, typically a lost update | 1.2 |
| **Reference counting** | Each object counts who points to it and is freed at 0. The reason the GIL exists | 1.4 |
| **Starvation** | One thread never gets the resource while others keep getting it | 2.1c |
| **Task (asyncio)** | A coroutine scheduled on the loop to run concurrently (`create_task`, `gather`) | 1.3b |
| **`TaskGroup`** | Python 3.11+ structured way to run tasks together: if one fails, the rest are cancelled | 1.3b |
| **Thread** | A worker inside a process. Shares the heap, has its own stack | 1.2 |
| **Thread-safe** | Correct even when called from many threads at once | 2.1a |
| **Weak reference** | A reference that doesn't keep an object alive. The loop holds tasks weakly, so keep your own reference | 1.3b |