[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Phase 4](phase-4-production-hardening.md) · [Glossary](glossary.md)

# Glossary (grows as we go)

> If I use a term that isn't here and wasn't explained, call it out.

| Term | Plain meaning | Where |
|---|---|---|
| **409 Conflict** | Telegram's error when two `getUpdates` calls compete for one bot token | 3.1 |
| **ACID** | Atomic, Consistent, Isolated, Durable: the guarantees a transaction gives | 2.3 |
| **Ack (acknowledgement)** | Telling the sender "I've got it, don't resend" (Telegram: the next `getUpdates` offset, or a 2xx webhook response) | 2.4 |
| **Actor / single-owner pattern** | One thread owns some state; others change it only by sending messages through a queue | 2.1d |
| **Allowlist** | An explicit list of who or what is permitted; everything else is denied | 4.3, 4.4 |
| **`async with`** | The asyncio form of `with`. Entering may `await` (e.g. waiting for a lock) without blocking the loop | 2.1d |
| **At-least-once** | Every message is delivered, possibly more than once | 2.4 |
| **At-most-once** | Messages are never duplicated, but some may be lost | 2.4 |
| **Atomic operation** | Happens all at once: no other thread can see it half-done | 1.2, 2.1a |
| **Audit log** | An append-only record of sensitive actions: who, what, when, result | 4.4 |
| **Backpressure** | Slowing or queueing incoming work when downstream is at capacity, instead of overloading it | 2.1b, Phase 4 |
| **`BEGIN IMMEDIATE`** | Start a transaction and take the write lock right away (vs `DEFERRED`: at the first write) | 2.3 |
| **Blast radius** | How much of the system breaks when one part fails | 4.1 |
| **Blocking call** | A call that holds the thread until it finishes (`time.sleep`, `requests.get`, `sqlite3`) | 1.3 |
| **Busy timeout** | How long SQLite keeps retrying for a lock before raising "database is locked" | 2.3 |
| **Bytecode** | The low-level instructions Python compiles your code into (`dis.dis(fn)` shows them). `x += 1` is ~4 of them | 1.4 |
| **C extension** | A module written in C (NumPy, Pillow) that Python calls into. It can release the GIL while working | 1.4 |
| **`CancelledError`** | The exception raised *inside* a task when someone calls `task.cancel()`. Catch it only to clean up, then re-raise | 1.3 |
| **Cascading failure** | One slow or failing part ties up resources until everything fails | 4.3 |
| **Chat action** | A temporary status like "typing…" shown under the bot's name (`sendChatAction`), lasting ≤5 s | 3.2 |
| **Checkpoint** | Copying WAL pages back into the main database file | 2.3 |
| **Chunking** | Splitting a long reply into pieces within the 4,096-char `sendMessage` limit | 3.2 |
| **Circuit breaker** | After repeated failures, fail fast for a cool-down period instead of calling a broken dependency | 4.3 |
| **Co-hosting** | Running several components (web server, poller, workers) in one process | 3.3 |
| **Command injection** | Input that makes a shell run extra commands (`; rm -rf`). Prevent with argument lists and no shell | 4.4 |
| **Constant-time comparison** | Comparing secrets in a way that always takes the same time (`hmac.compare_digest`), defeating timing attacks | 3.1 |
| **Context switch** | The OS pausing one thread, saving its state, and resuming another | 1.2 |
| **Coroutine** | The object an `async def` function returns. It runs only when awaited or wrapped in a Task | 1.1, 1.3 |
| **Correlation id** | An id stamped on every log line of one request or turn, so you can follow it end to end | 4.2 |
| **CPU-bound** | Time spent computing. Speeds up with more cores | 1.1, 1.4 |
| **Crash loop** | A component that crashes right after every restart; contain it with backoff | 4.1 |
| **Critical section** | The code between acquiring and releasing a lock: the part only one thread may run at a time | 2.1a |
| **Daemon thread** | A thread killed instantly at interpreter exit, without running `finally` | 3.3 |
| **Deadline / time budget** | One time limit for a whole operation; each step gets the remaining time | 4.3 |
| **Deadlock** | Threads each waiting on something another holds, so none ever continues | 2.1c |
| **Decoupling** | Separating receiving from processing with a queue, so slow work never blocks intake | 3.2 |
| **Default executor** | The shared thread pool asyncio uses for `to_thread` / `run_in_executor(None, ...)` | 2.2 |
| **Deterministic teardown** | Releasing resources at a known point (`finally`, `with`), not "whenever GC runs" | 2.3 |
| **Drain** | Letting already-accepted work finish before shutting down | 3.3 |
| **Effectively-once** | At-least-once delivery + idempotent processing: the practical version of "exactly-once" | 2.4 |
| **Endpoint** | A specific URL on a server that accepts requests, e.g. `/webhook` | 3.1 |
| **Environment variable** | A named setting given to a process by its environment; the usual place for secrets | 4.2 |
| **`epoll` / `kqueue` / selectors** | OS facilities that let one thread say "wake me when any of these 10,000 sockets has data". asyncio's event loop is built on them | 1.3 |
| **Error boundary** | A place that catches errors, handles them, and stops them spreading | 4.1 |
| **Event (threading)** | A True/False flag threads can block on until it's set | 2.1b |
| **Event loop** | One thread running a scheduler that switches between tasks at `await` points | 1.3 |
| **Exception chaining** | `raise NewError(...) from e`: keeps the original cause in the traceback | 4.1 |
| **Executor** | Something that runs callables for you on workers: thread pool or process pool | 1.5 |
| **Exit code** | The number a process returns when it ends: 0 = success, non-zero = failure | 3.3 |
| **Exponential backoff** | Waiting longer after each failed retry: 1 s, 2 s, 4 s, ... | 2.4 |
| **Fail fast** | Stop immediately and loudly when continuing can't work (bad config, invalid token) | 4.1 |
| **Fallback reply** | A generic message sent to the user when their turn fails | 4.1 |
| **`functools.partial`** | Pre-fills some arguments of a function: `partial(f, key=1)` is a new callable. Used to pass kwargs to `run_in_executor` | 2.2 |
| **Future** | A placeholder for a result that will exist later | 1.5 |
| **Garbage collection** | Python freeing objects nothing refers to anymore | 1.3b |
| **GIL** | The lock in standard CPython that lets one thread at a time run Python bytecode | 1.4 |
| **Grace period** | Time between SIGTERM and SIGKILL (Docker 10 s, Kubernetes 30 s by default) | 3.3 |
| **Graceful degradation** | Losing a feature or one request instead of the whole service | 4.1 |
| **Graceful shutdown** | Stop intake, finish or safely abandon work, close resources cleanly, then exit | 2.1b, 3.3 |
| **Head-of-line blocking** | Items behind a stuck item wait, even though they could proceed | 3.2 |
| **Heap / stack** | Heap: shared memory for objects. Stack: per-thread memory for local variables and calls | 1.2 |
| **I/O-bound** | Time spent waiting on network, disk or DB. Speeds up with concurrency, not cores | 1.1 |
| **Idempotency key** | A unique, stable ID for an event used to detect duplicates (Telegram's `update_id`) | 2.4 |
| **Idempotent** | Doing it twice has the same effect as doing it once | 2.4 |
| **`if __name__ == "__main__":`** | Code under it runs only when the file is executed directly, not when imported (e.g. by process-pool children) | 1.5 |
| **IPC** | How separate processes exchange data (pipes, sockets, shared memory) | 1.5 |
| **Jitter** | Random variation added to retry delays so clients don't retry in sync | 2.4 |
| **Journal** | SQLite's crash-safety log that makes transactions atomic | 2.3 |
| **Lease** | A time limit after which an unfinished "processing" claim is assumed dead and can be retried | 2.4 |
| **Least privilege** | Give each component only the permissions it strictly needs | 4.4 |
| **Livelock** | Threads keep reacting to each other and stay busy, but make no progress | 2.1c |
| **Load shedding** | Deliberately rejecting some work when overloaded, so the rest stays fast | 4.3 |
| **Log injection** | User input forging fake log lines (e.g. via newlines); prevented by structured logs | 4.2 |
| **Long polling** | A request the server holds open until data arrives or a timeout passes | 3.1 |
| **Mutex** | "Mutual exclusion" lock, the general name for what `threading.Lock` is | 2.1a |
| **Offloading** | Sending a blocking call to another thread or process so the event loop stays free | 2.2 |
| **`offset` (Telegram)** | `getUpdates` parameter: every update with a lower `update_id` is confirmed and deleted | 3.1 |
| **Outbox** | Save the outgoing result first, then send it, so a crash can't lose it | 2.4 |
| **Owner thread** | The one thread allowed to touch a thread-affine resource; everything else goes through it | 2.2 |
| **Path traversal** | Escaping an allowed folder with `../` or symlinks. Prevent with `resolve()` + `is_relative_to()` | 4.4 |
| **Permit** | One "slot" in a semaphore's counter | 2.1b |
| **Pickling** | Converting an object to bytes and back, so it can travel between processes | 1.5 |
| **PII** | Personally identifiable information: names, messages, phone numbers | 4.2 |
| **Polling** | Repeatedly checking for something on a timer ("any new messages?") | 2.1b, Phase 3 |
| **PRAGMA** | A SQLite command to read or change a setting (`PRAGMA journal_mode=WAL`) | 2.3 |
| **Process** | A running program with its own private memory | 1.2 |
| **Producer / consumer** | One side creates work and puts it in a queue; the other side takes it out and processes it | 2.1d |
| **Prompt injection** | Text (from a user or fetched content) that steers an LLM to follow an attacker's instructions | 4.4 |
| **Race condition** | The result depends on unlucky timing between threads, typically a lost update | 1.2 |
| **Rate limit** | A cap on how many actions are allowed per time period | 4.3 |
| **Redaction** | Replacing secrets in text (logs, errors) with a placeholder like `[REDACTED]` | 4.2 |
| **Reference counting** | Each object counts who points to it and is freed at 0. The reason the GIL exists | 1.4 |
| **Resource leak** | Acquiring something (permit, connection, file) and never giving it back, so the supply slowly runs out | 2.1b |
| **Reverse proxy / ingress** | A front server (nginx, Caddy, load balancer) that handles the public domain and TLS, then forwards to your app | 3.1 |
| **Rollback** | Undo every change in the current transaction | 2.3 |
| **`run_coroutine_threadsafe`** | Schedule a coroutine on an event loop from another thread; returns a Future | 3.3 |
| **Sandbox** | A restricted environment (process, container, VM) that limits what executed code can do | 4.4 |
| **Secret rotation** | Replacing a credential with a new one and revoking the old | 4.2 |
| **Secret token (webhook)** | A shared secret Telegram sends in a header so you can reject forged webhook calls | 3.1 |
| **Semaphore** | A counter of permits that limits how many threads use something at once | 2.1b |
| **Sentinel (poison pill)** | A special value put in a queue to tell a consumer "stop now" | 2.1d |
| **Side effect** | Anything visible outside your function: a message sent, money charged, a file written | 2.4 |
| **Signal** | An OS notification to a process: SIGINT (Ctrl+C), SIGTERM (please stop), SIGKILL (die now, uncatchable) | 3.3 |
| **Snapshot** | A copy of shared data taken under a lock, used safely after releasing it | 2.1a |
| **SQL injection** | User input changing your SQL command because it was pasted into the string. Prevent with `?` placeholders | 2.3, Phase 4 |
| **SSRF** | Server-side request forgery: tricking your server into fetching internal URLs | 4.4 |
| **Starvation** | One thread never gets the resource while others keep getting it | 2.1c |
| **State machine** | A fixed set of states and the allowed moves between them | 2.4 |
| **Status code** | The number in an HTTP response: 2xx success, 4xx client error, 5xx server error | 3.1 |
| **Structured logging** | Logs as machine-readable records (JSON), not free text | 4.2 |
| **Supervisor** | Code or a tool that restarts a crashed component or process (with backoff) | 4.1 |
| **Task (asyncio)** | A coroutine scheduled on the loop to run concurrently (`create_task`, `gather`) | 1.3b |
| **`TaskGroup`** | Python 3.11+ structured way to run tasks together: if one fails, the rest are cancelled | 1.3b |
| **Thread affinity** | An object must only be used by the thread that created it | 2.2 |
| **Thread** | A worker inside a process. Shares the heap, has its own stack | 1.2 |
| **Thread-safe** | Correct even when called from many threads at once | 2.1a |
| **Timeout** | The maximum time to wait for something before giving up | 4.3 |
| **Timing attack** | Guessing a secret by measuring how long comparisons take | 3.1 |
| **TLS / HTTPS** | Encryption for network connections; HTTPS is HTTP over TLS and needs a certificate | 3.1 |
| **Token bucket** | Rate-limit algorithm: tokens refill at a fixed rate, each action spends one, bursts up to capacity | 4.3 |
| **Tool / function calling** | The LLM asks your code to run a named function with arguments | 4.4 |
| **Transaction** | A group of statements that succeed or fail as one unit | 2.3 |
| **Transient / permanent error** | Might succeed on retry (timeouts, 429, 5xx) vs will fail the same way (400, 403) | 4.1 |
| **WAL (write-ahead log)** | Journal mode where changes are appended to a `-wal` file, so readers and the writer don't block each other | 2.3 |
| **Weak reference** | A reference that doesn't keep an object alive. The loop holds tasks weakly, so keep your own reference | 1.3b |
| **Webhook** | The server pushes events to a URL you registered, instead of you polling for them | 3.1 |

---

[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Phase 4](phase-4-production-hardening.md) · [Glossary](glossary.md)