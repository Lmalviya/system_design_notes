[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Glossary](glossary.md)

# Phase 3: Gateway Transport, Async Tasks & Isolation

> **About the demos from here on:** this sandbox can't reach `api.telegram.org`, so `demos/fake_telegram.py` is a small **local imitation** of the Bot API that copies the documented rules for `getUpdates` and `sendMessage`. To use the real API, swap the base URL for `https://api.telegram.org/bot<TOKEN>`.

## 3.1 Polling vs webhooks

> **New terms:** HTTP request / response, endpoint, status code (2xx / 4xx / 5xx), short polling, long polling, `offset`, confirmation, single consumer, `409 Conflict`, webhook, public URL, HTTPS / TLS, certificate, reverse proxy / ingress, secret token, constant-time comparison, timing attack.

### Quick HTTP refresher
- **Request:** a client sends a method (`GET`/`POST`), a URL (the **endpoint**), headers and an optional JSON body.
- **Response:** a **status code** plus a body. **2xx** = success (200 OK). **4xx** = your fault (403 Forbidden, 409 Conflict, 429 Too Many Requests). **5xx** = the server's fault.
- The Telegram Bot API is just HTTP: `POST https://api.telegram.org/bot<TOKEN>/<method>` with JSON.

### Two ways to receive messages

```mermaid
flowchart LR
    subgraph POLL["Polling: YOU ask Telegram"]
        direction LR
        B1["Your bot"] -- "getUpdates(offset, timeout=30)" --> T1["Telegram"]
        T1 -- "updates (or empty after 30s)" --> B1
    end
    subgraph HOOK["Webhook: Telegram calls YOU"]
        direction LR
        T2["Telegram"] -- "HTTPS POST /webhook<br/>+ secret header" --> P["Reverse proxy<br/>(TLS, public domain)"]
        P --> B2["Your bot's<br/>web server"]
        B2 -- "200 OK (fast!)" --> T2
    end
```

### Polling: `getUpdates`
**Short polling** (`timeout=0`) asks "anything new?" and gets an instant answer, usually "no". Looping that wastes requests, and the docs call it testing-only. **Long polling** (`timeout=30`): Telegram **holds the request open** until an update arrives (returns instantly) or 30 s pass (returns empty). That gives low latency with almost no wasted requests.

**`offset` = how you acknowledge.** Pass `offset = highest update_id you've received + 1`. Telegram treats every update below `offset` as **confirmed** and deletes it. Unconfirmed updates are kept (up to 24 h) and **re-sent** on the next call. That's where the duplicates in 2.4 come from.

```mermaid
sequenceDiagram
    participant B as Bot
    participant T as Telegram
    B->>T: getUpdates(timeout=30)
    Note over T: no messages yet, HOLD the request
    T-->>B: [1001 "hello"] (instantly, when it arrives)
    Note over B: crash here, before the next call
    B->>T: getUpdates(timeout=30)   (no offset after restart)
    T-->>B: [1001 "hello"] AGAIN, never confirmed
    B->>T: getUpdates(offset=1002, timeout=30)
    Note over T: 1001 confirmed and deleted
```

**Single consumer:** only **one** `getUpdates` may run per bot token. If you start a second bot instance (or forget an old one running on another machine), they fight. Each new request ends the other with **`409 Conflict: terminated by other getUpdates request`**. Polling can't scale horizontally by just adding instances.

**Measured (`demos/polling_webhook_demo.py`, local fake):**
```
1) LONG POLLING
   empty queue: waited 1.00s, got 0 updates                 <- held open, no busy loop
   message arrived after 0.3s: returned in 0.30s with ids [1001]
   restarted without confirming: got ids [1001] AGAIN       <- at-least-once
   called with offset=1002: 0 updates (previous ones confirmed + deleted)
2) TWO BOT INSTANCES POLLING THE SAME TOKEN
   first poller : ok=False Conflict: terminated by other getUpdates request; ...
   second poller: ok=True
```

### Production-style polling loop

```python
import asyncio, random, aiohttp

async def polling_loop(session, base_url, queue: asyncio.Queue, stop: asyncio.Event):
    offset = None
    delay = 1
    while not stop.is_set():
        try:
            # client timeout MUST be longer than the long-poll timeout,
            # or your HTTP client gives up before Telegram answers
            async with session.post(f"{base_url}/getUpdates",
                                    json={"offset": offset, "timeout": 30,
                                          "allowed_updates": ["message", "callback_query"]},
                                    timeout=aiohttp.ClientTimeout(total=40)) as r:
                data = await r.json()
            if r.status == 409:
                raise SystemExit("another instance is polling this token")   # don't fight it
            for update in data.get("result", []):
                await queue.put(update)                 # hand off; DON'T process here (3.2)
                offset = update["update_id"] + 1        # confirmed on the NEXT call
            delay = 1                                   # success: reset backoff
        except (aiohttp.ClientError, asyncio.TimeoutError):
            await asyncio.sleep(delay * random.uniform(0.5, 1.5))   # backoff + jitter (2.4)
            delay = min(delay * 2, 60)
```
- The poller only **receives and enqueues**. Workers process (3.2), so a slow LLM call never stops the poller.
- `offset` is advanced **after** enqueuing. An update is confirmed by the **next** call, so a crash replays it, and your `update_id` dedup (2.4) absorbs the duplicate.
- `allowed_updates` asks only for the update types you handle.

### Webhooks: `setWebhook`
You run an **HTTPS web server**, register its URL once with `setWebhook`, and Telegram **POSTs each update** to it as JSON.

Requirements:
| Need | Detail |
|---|---|
| **Public HTTPS URL** | Telegram must reach you from the internet. **TLS** (the "S" in HTTPS) encrypts the connection, and needs a **certificate** (Let's Encrypt, or a self-signed one uploaded to `setWebhook`) |
| **Allowed ports** | 443, 80, 88, 8443 |
| **Reverse proxy / ingress** | Usually nginx, Caddy, a cloud load balancer or a tunnel in front: it terminates TLS on the public domain and forwards to your app on localhost |
| **Fast 2xx response** | A non-2xx status (or a timeout) makes Telegram **retry** the update a limited number of times. Answer **within a few seconds**: enqueue and return 200, then process later |
| **`max_connections`** | 1–100 (default 40): how many updates Telegram may send you **in parallel** |
| **`drop_pending_updates`** | Discard the backlog when (re)setting the webhook |
| **Exclusive with polling** | `getUpdates` doesn't work while a webhook is set. Use `deleteWebhook` to switch back |

### Verifying the webhook: secret token
Your `/webhook` URL is public. **Anyone** can POST a fake update to it ("I'm user 42, delete my data"). Protection:
1. Pick a random secret and pass it to `setWebhook(url=..., secret_token=SECRET)`. Allowed: 1–256 chars of `A–Z a–z 0–9 _ -`.
2. Telegram sends it on every request in the **`X-Telegram-Bot-Api-Secret-Token`** header.
3. Your server **rejects (403)** any request without the exact value.

**Use `hmac.compare_digest(a, b)`, not `a == b`.** `==` stops at the first different character, so a wrong guess that matches more characters takes slightly longer. An attacker measuring response times could recover the secret one character at a time: a **timing attack**. `compare_digest` always takes the same time (**constant-time comparison**).

```python
import hmac
from aiohttp import web

SECRET = "s3cr3t_Token-123"          # load from env / secret store in real code (Phase 4)
work_queue: asyncio.Queue = asyncio.Queue()

async def webhook(request: web.Request):
    # 1. VERIFY: only Telegram knows the secret; constant-time compare
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(got, SECRET):
        return web.Response(status=403)
    # 2. ACCEPT FAST: enqueue and answer 200 right away; workers do the slow part
    await work_queue.put(await request.json())
    return web.Response(status=200)
```

**Measured:**
```
3) WEBHOOK RECEIVER
   real Telegram (correct secret): HTTP 200 in 1.1 ms
   attacker (wrong secret)       : HTTP 403
   attacker (no header)          : HTTP 403
```

### Polling vs webhook
| | Long polling | Webhook |
|---|---|---|
| Who starts the connection | Your bot (outbound only) | Telegram (inbound) |
| Needs a public HTTPS URL, TLS, open port | **No**: works on a laptop, behind NAT or a firewall | **Yes** |
| Latency | Very low | Very low |
| Instances | **Exactly one** (409 otherwise) | Several, behind a load balancer (but then shared state like dedup and per-chat locks must live in a shared DB) |
| Idle cost | One open request at a time | Nothing until a message arrives; fits serverless / scale-to-zero |
| Ack mechanism | Next `getUpdates` with higher `offset` | Returning 2xx |
| Duplicates from | Crash before the next `getUpdates` | Slow / failed responses → retries |
| Security surface | Small (no inbound port) | Public endpoint, so **verify the secret token** |
| Best for | Development, single-server bots, private networks | Production at scale, serverless, many bots on one server |

Rule of thumb: **start with long polling.** Move to webhooks when you need several instances, scale-to-zero hosting, or you already run a public HTTPS server.

### Interview answer
> "Telegram offers two delivery modes. **Long polling**: the bot calls `getUpdates` with a timeout, and Telegram holds the request until updates arrive. You acknowledge by passing `offset = last update_id + 1`; unconfirmed updates are redelivered, so it's at-least-once. Only one consumer per token is allowed (a second gets 409 Conflict), but it needs no public endpoint. **Webhooks**: you register an HTTPS URL and Telegram POSTs updates to it. You need TLS, a public domain on an allowed port, and you must return 2xx quickly or Telegram retries. Because the endpoint is public, set a `secret_token` and verify the `X-Telegram-Bot-Api-Secret-Token` header with a constant-time compare. In both modes I only enqueue in the receiver, process in workers, and dedupe on `update_id`."

**Check questions:**
1. You deploy your polling bot to a server but forget it's still running on your laptop. What do you observe, and why?
2. Your webhook handler calls the LLM directly and returns 200 after ~20 s. What two problems does this cause?
3. Why must the HTTP client timeout in the polling loop be **longer** than the `timeout` you send to `getUpdates`?

<details>
<summary>Answers</summary>

1. Both instances call `getUpdates` on the same token. Each new request **terminates the other with 409 Conflict**, so they keep kicking each other off. Updates are split unpredictably between the two (some answered by the laptop's old code), and logs fill with conflict errors. Only one poller per token.
2. (a) Telegram sees a slow or no response, treats it as failed and **retries**, so the update is processed again (duplicate replies unless you dedupe on `update_id`). (b) Each request ties up one of the `max_connections` slots for 20 s, so under load new updates **back up**. Fix: verify, enqueue, return 200 immediately; process in workers.
3. With long polling, Telegram may legitimately hold the request for the full `timeout` (e.g. 30 s). If your client gives up at, say, 10 s, every quiet period looks like a network error: you get spurious errors and backoff delays, and you never actually long-poll. Set the client timeout to the poll timeout plus a margin (30 → 40 s).
</details>


---

## 3.2 Decoupled task execution

> **New terms:** decoupling, acknowledge fast, producer / worker split, head-of-line blocking, chat action (`typing`), heartbeat task, chunking, error boundary (preview).

### The idea in one line
**Receive fast, work slow, separately.** The part that talks to Telegram (poller or webhook) only **receives, dedupes and enqueues**. Worker tasks do the slow LLM turns and send the replies.

```mermaid
flowchart LR
    T["Telegram"] -- "getUpdates / webhook" --> P["Receiver<br/>(poller)<br/>dedupe + enqueue<br/>~1 ms per update"]
    P -- "put()" --> Q[["asyncio.Queue<br/>(maxsize = backpressure)"]]
    Q -- "get()" --> W1["worker 1"]
    Q -- "get()" --> W2["worker 2"]
    Q -- "get()" --> W3["worker N"]
    W1 & W2 & W3 -- "per-chat lock<br/>+ LLM semaphore" --> L["LLM"]
    W1 & W2 & W3 -- "sendChatAction / sendMessage" --> T
```

### Why not process inside the receiver?
| Inline (receiver calls the LLM) | Decoupled (receiver → queue → workers) |
|---|---|
| Poller stuck ~5 s per message, so **everyone waits in line** | Poller keeps receiving; turns run concurrently |
| Webhook answers slowly, so **Telegram retries** and you get duplicates (3.1) | Webhook returns 200 in ~1 ms |
| 7 turns × ~5 s ≈ **39 s** total (sequential) | Same 7 turns: **19.5 s measured** (capped by the LLM semaphore of 3) |

### The four pieces of a turn
1. **Per-chat lock** (2.1d): one turn at a time per chat, so replies stay in order and each turn sees the previous reply. Different chats run in parallel.
2. **Global LLM semaphore** (2.1b): at most N LLM calls in flight, protecting your rate limit and costs.
3. **"typing…" heartbeat:** `sendChatAction(action="typing")` shows the indicator for **5 seconds or less** (it clears when your message arrives). So a background task re-sends it **every ~4 s** until the reply is ready, then gets **cancelled in `finally`**.
4. **Chunking:** `sendMessage` text must be **1–4096 characters**. Longer replies are split, preferring paragraph → line → word boundaries, and sent **in order** (one `await` after another, never `gather`, which could reorder them).

### Core code (`demos/bot_v1.py`)

```python
class Bot:
    def __init__(self, tg):
        self.tg = tg
        self.queue = asyncio.Queue(maxsize=100)          # bounded = backpressure
        self.chat_locks = defaultdict(asyncio.Lock)       # per-chat ordering
        self.llm_slots = asyncio.Semaphore(3)             # global LLM cap
        self.seen = set()                                  # update_id dedup (prod: SQLite, 2.4)

    async def poller(self, stop):                         # PRODUCER: fast only
        offset = None
        while not stop.is_set():
            for u in await self.tg.call("getUpdates", offset=offset, timeout=30):
                offset = u["update_id"] + 1
                if u["update_id"] in self.seen:
                    continue                               # duplicate delivery
                self.seen.add(u["update_id"])
                await self.queue.put(u)

    async def worker(self, name):                         # CONSUMER: slow work
        while True:
            update = await self.queue.get()
            try:
                await self.handle(update)
            except Exception:
                log.exception("%s: turn failed", name)     # one bad turn never kills the worker
            finally:
                self.queue.task_done()

    async def handle(self, update):
        chat_id = update["message"]["chat"]["id"]
        async with self.chat_locks[chat_id]:
            typing = asyncio.create_task(keep_typing(self.tg, chat_id))   # every 4s
            try:
                async with self.llm_slots:
                    reply = await call_llm(update["message"]["text"])
            finally:
                typing.cancel()                            # stop "typing…" no matter what
            for part in chunk_text(reply):                 # <= 4096 chars each
                await self.tg.call("sendMessage", chat_id=chat_id, text=part)   # in order

def chunk_text(text, limit=4096):
    chunks = []
    while len(text) > limit:
        window = text[:limit]
        cut = -1
        for sep in ("\n\n", "\n", " "):                    # paragraph > line > word
            pos = window.rfind(sep)
            if pos >= limit // 2:                           # only "late enough" breaks
                cut = pos
                break
        if cut == -1:
            cut = limit                                     # no break found: hard cut
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks
```

**Measured run** (7 messages from 4 chats, arriving within 0.3 s; LLM ≈ 5 s, the "long" one ≈ 9 s and ~10k chars):
```
poller: all 7 queued within 0.3s of arrival (~1 ms each)
 4.8s  chat 2  'reply to: hello'
 5.2s  chat 1  'reply to: hi'
 9.2s  chat 3  4 messages (3088 + 3088 + 3088 + 1029 chars), split at paragraph breaks
10.3s  chat 2  'reply to: second q'      <- after chat 2's first reply (per-chat order)
10.4s  chat 4  'reply to: hey'
14.2s  chat 1  'reply to: and a follow-up'
19.5s  chat 1  'reply to: one more'       <- chat 1's 3 turns strictly in order
typing actions sent: 16
```

### Two things worth noticing
- **Ordering vs throughput:** chat 1's three turns finish at 5.2 → 14.2 → 19.5 s. Correct order, but that user waits. That's the price of per-chat serialization.
- **Head-of-line blocking:** a worker that picks up chat 1's *second* message just **sits waiting** on chat 1's lock, wasting one of the 4 worker slots while other chats' messages wait in the queue. Fixes: more workers than the LLM cap, or **one queue + one task per active chat**, so a waiting chat never occupies a shared worker.

### Long replies: practical notes
- Chunk on the **raw text before** adding formatting (`parse_mode`), or a split can land inside a `<b>…</b>` tag and Telegram rejects the message.
- Telegram counts some lengths in UTF-16 units, where an emoji can count as 2, so a safety margin (e.g. `limit=4000`) avoids edge-case rejections.
- Alternative for very long output: send a short summary plus the full text as a `.txt` document.

### Interview answer
> "I decouple receiving from processing. The receiver, whether a poller or webhook, only validates, dedupes on `update_id` and puts the update on a bounded `asyncio.Queue`, so the webhook returns 2xx immediately and the poller never stalls. A fixed pool of worker tasks consumes the queue, each turn under a per-chat lock for ordering and a global semaphore capping concurrent LLM calls. While a turn runs, a background task refreshes the `typing` chat action every ~4 s and is cancelled in `finally`. Replies over 4,096 characters are split on paragraph, line or word boundaries and sent sequentially. Every turn is wrapped in try/except so one failure never kills a worker."

<details>
<summary>Practice: why send chunks with sequential <code>await</code> instead of <code>asyncio.gather</code>?</summary>

`gather` sends all chunks **concurrently**, so their HTTP requests can complete in any order and the user may see part 3 before part 1. Sequential `await` guarantees order. Speed barely matters here, since each send takes milliseconds.
</details>


---

## 3.3 Process & thread co-hosting, graceful shutdown

> **New terms:** co-hosting, signal, `SIGINT` / `SIGTERM` / `SIGKILL`, signal handler, graceful vs hard shutdown, grace period, drain, daemon thread, `loop.add_signal_handler`, `call_soon_threadsafe`, `run_coroutine_threadsafe`, lifespan hooks, exit code.

### Co-hosting = running several things in one process
A real bot rarely runs alone: a **web server** (webhook endpoint, health check, admin dashboard) runs next to the **poller and workers**. Three ways to arrange it:

```mermaid
flowchart TB
    A{"What else runs<br/>with the bot?"} --> B["An async web server<br/>(aiohttp, FastAPI/uvicorn)"]
    A --> C["A sync web server<br/>(Flask, Django dev server)"]
    A --> D["Something heavy or unrelated"]
    B --> B1["Option 1: ONE event loop<br/>server + poller + workers as tasks<br/>(recommended)"]
    C --> C1["Option 2: bot loop in a<br/>background THREAD<br/>talk via run_coroutine_threadsafe"]
    D --> D1["Option 3: separate PROCESSES<br/>share state via SQLite WAL<br/>supervisor restarts each"]
```

| Option | How | Pros | Cons |
|---|---|---|---|
| **1. One event loop** | Start poller and workers as tasks in the server's startup hook (aiohttp `on_startup` / `cleanup_ctx`, FastAPI `lifespan`) | Simplest, one shutdown path, no threads | Everything must be async; a blocking call freezes the server too |
| **2. Bot loop in a thread** | `threading.Thread(target=run_bot_loop)` next to a sync server | Works with Flask/Django | Cross-thread calls need the thread-safe bridges below; signals only reach the main thread |
| **3. Separate processes** | Bot process + dashboard process, both on the same SQLite (WAL) | Strong isolation: one crashing doesn't kill the other | Two things to deploy and monitor; no shared memory |

**Classic co-hosting bug:** `gunicorn -w 4` or `uvicorn --workers 4` starts **4 processes**, so you get 4 pollers, and **409 Conflict** (3.1). Same with Flask's debug **auto-reloader**, which runs your code twice. **Run exactly one poller**: in its own process, or only in worker #1, or switch to webhooks.

### Talking to the loop from another thread (option 2)
asyncio objects are not thread-safe (2.1d), so another thread must **ask the loop** to do things:

```python
bot_loop = asyncio.new_event_loop()

def run_bot():                                   # runs in the background thread
    asyncio.set_event_loop(bot_loop)
    bot_loop.run_until_complete(main())

t = threading.Thread(target=run_bot, name="bot-loop")   # NOT daemon (see below)
t.start()

# From a Flask route (a different thread):
# run_coroutine_threadsafe: schedule a coroutine ON the loop, get a concurrent Future back
fut = asyncio.run_coroutine_threadsafe(bot.queue.put(update), bot_loop)
fut.result(timeout=2)                            # wait (in THIS thread) for it to be done

# call_soon_threadsafe: schedule a plain function ON the loop (fire and forget)
bot_loop.call_soon_threadsafe(stop.set)          # e.g. ask the bot to shut down
t.join(timeout=30)
```

### Daemon threads
| | Daemon thread (`daemon=True`) | Normal thread (default) |
|---|---|---|
| At interpreter exit | **Killed instantly**: no `finally`, no flush, no `close()` | Python **waits** for it to finish |
| Risk | Half-written files, uncommitted DB transactions, lost messages | Program **hangs at exit** if the thread never stops |
| Use for | Truly disposable helpers (a metrics ping, a progress spinner) | Anything that writes state: DB owner thread, sender, bot loop |

Best practice: **normal thread + a stop `Event` + `join(timeout)`**. You get cleanup *and* no hanging forever.

### Signals: how the OS asks your process to stop
| Signal | Sent by | Default in Python | Can you handle it? |
|---|---|---|---|
| **SIGINT** | Ctrl+C in a terminal | Raises `KeyboardInterrupt` (`asyncio.run` cancels the main task) | Yes |
| **SIGTERM** | `docker stop`, `systemctl stop`, Kubernetes, `kill <pid>` | **Process dies immediately: no `finally`, no cleanup!** | Yes, and you **must** install a handler |
| **SIGKILL** | `kill -9`, Docker/K8s after the grace period | Instant death | **No.** It can't be caught |

**Grace period:** the time between SIGTERM and SIGKILL. Docker waits **10 s** by default, Kubernetes **30 s** (configurable). Your whole shutdown must fit inside it.

```mermaid
gantt
    title docker stop - your shutdown must fit the grace period
    dateFormat X
    axisFormat %Ss
    section Docker
    SIGTERM sent                 :milestone, m1, 0, 0
    grace period (default 10s)   :active, g1, 0, 10
    SIGKILL if still alive       :milestone, m2, 10, 10
    section Your bot
    stop intake                  :b1, 0, 1
    drain in-flight turns        :b2, 1, 7
    close web, HTTP, DB          :b3, 7, 8
    exit 0                       :milestone, m3, 8, 8
```

Notes:
- Python delivers signals **only to the main thread**. Install handlers there.
- `loop.add_signal_handler(sig, callback)` runs the callback **inside the event loop**, safely (Unix only; on Windows use `signal.signal` + `call_soon_threadsafe`).
- **Exit code:** 0 = clean exit. Non-zero tells supervisors (systemd, Docker restart policies) something went wrong.

### Graceful shutdown: the order matters
**Graceful** = stop taking new work, finish (or safely abandon) current work, close everything cleanly. **Hard** = just die.

```mermaid
flowchart LR
    S["SIGTERM / SIGINT"] --> A["1. Stop intake<br/>poller.cancel()<br/>webhook returns 503"]
    A --> B["2. Drain<br/>await queue.join()<br/>with a deadline"]
    B --> C["3. Cancel leftovers<br/>workers.cancel()<br/>finally blocks run"]
    C --> D["4. Close in REVERSE<br/>order of opening:<br/>web server, HTTP session,<br/>DB owner, executors"]
    D --> E["5. exit 0"]
```

1. **Stop intake first.** Otherwise new messages keep arriving while you drain, and you never finish. Cancel the poller: a pending long poll could otherwise take up to 30 s. Its unconfirmed updates are simply redelivered after restart and caught by dedup (2.4).
2. **Drain with a deadline:** let in-flight turns finish, but never longer than your grace period minus a safety margin.
3. **Cancel what's left.** `task.cancel()` raises `CancelledError` inside the task, so its `finally` blocks run (stop "typing…", release locks). `except Exception` does **not** catch `CancelledError` (it's a `BaseException`), so cancellation isn't swallowed by accident. Turns cut off here stay `processing` in the DB and are recovered on restart by the lease rule (2.4).
4. **Close resources in reverse order of creation:** whatever was opened last is closed first, because later things depend on earlier ones (workers use the DB, so stop workers before closing the DB).
5. **Exit with code 0.**

### Code: graceful shutdown for the bot

```python
import asyncio, signal, logging
log = logging.getLogger("bot")

GRACE = 8          # seconds to drain; must be < Docker's 10s / your platform's limit

async def main():
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)        # signal -> just set a flag, nothing else

    async with aiohttp.ClientSession() as session:    # closed automatically at the end
        db = DbWorker("bot.db")                       # 2.2 owner thread
        bot = Bot(TelegramClient(session), db)
        workers = [asyncio.create_task(bot.worker(f"w{i}")) for i in range(4)]
        poller = asyncio.create_task(bot.poller(stop))
        web = await start_health_server()             # e.g. aiohttp /healthz
        try:
            await stop.wait()                         # run until a signal arrives
            log.info("shutdown: signal received")
        finally:
            # 1. stop intake
            poller.cancel()
            await asyncio.gather(poller, return_exceptions=True)
            # 2. drain, with a deadline
            try:
                await asyncio.wait_for(bot.queue.join(), timeout=GRACE)
                log.info("shutdown: all turns finished")
            except TimeoutError:
                log.warning("shutdown: grace period over, cancelling unfinished turns")
            # 3. cancel leftovers (their finally blocks run)
            for w in workers:
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            # 4. close in reverse order
            await web.cleanup()
            await db.close()                          # conn.close() on its thread, then executor shutdown
    # leaving 'async with' closes the HTTP session; returning from main -> exit code 0

if __name__ == "__main__":
    asyncio.run(main())
```

Signal handlers should **only set a flag** (`stop.set`). Doing real work inside a handler risks running cleanup twice, or while other code is half-way through something.

### Test failure modes on purpose (roadmap advice)
- Press Ctrl+C **during** an LLM call. Does "typing…" stop? Is the turn recovered on restart?
- `docker stop` with a 20 s LLM call and the 10 s default grace. Do you see your "cancelling" log line, or does SIGKILL arrive first?
- Start two copies of the bot. Do you get 409 and a clear error, or silent chaos?
- Make `sendMessage` raise inside a worker. Does the worker survive and take the next message?

### Interview answer
> "I prefer co-hosting everything on one event loop: the web server and the bot's poller and workers start in the server's lifespan hook, so there's one shutdown path. If I must use a sync server, the bot loop runs in a non-daemon thread and other threads talk to it with `run_coroutine_threadsafe` / `call_soon_threadsafe`, since asyncio objects aren't thread-safe. I avoid daemon threads for anything stateful, because they're killed without running `finally`. For shutdown I handle SIGTERM explicitly (Python's default dies without cleanup), and the handler only sets a stop event. Then: stop intake, drain the queue with a deadline inside the platform's grace period, cancel leftover tasks so their `finally` blocks run, close resources in reverse order, exit 0. Anything cut off is recovered on restart through persisted turn state and `update_id` dedup. And I make sure only one poller runs, because multi-worker servers otherwise start several and get 409 Conflict."

<details>
<summary>Practice: your bot runs under <code>docker stop</code>, has no SIGTERM handler, and stores turns in SQLite. What happens to an in-flight turn, and what do you see after restart?</summary>

Without a handler, SIGTERM kills Python **immediately**: no `finally`, no `conn.close()`, no cancel of "typing…". The in-flight turn is left in `processing` (or `reply_ready`) in SQLite. WAL keeps committed data safe, but uncommitted work is lost. After restart: the poller's unconfirmed updates are redelivered and deduped by `update_id`; `recover()` sends any `reply_ready` replies; turns stuck in `processing` are retried or failed once their lease expires (2.4). The design survives, but you lose the chance to finish turns cleanly. Add the SIGTERM handler.
</details>

---

## Phase 3 cheat sheet

| Topic | Rule |
|---|---|
| Receiving | Long polling to start; webhook when you need scale or serverless |
| Polling ack | `offset = last update_id + 1`; one poller per token (409 otherwise) |
| Webhook | HTTPS + allowed port; verify the secret header with `hmac.compare_digest`; return 2xx fast |
| Decoupling | Receiver: dedupe + enqueue only. Workers: slow turns |
| Per turn | Per-chat lock, LLM semaphore, "typing…" every ~4 s (cancel in `finally`), chunk to ≤4096 and send in order |
| Co-hosting | Prefer one event loop; threads need `run_coroutine_threadsafe`; beware multi-worker servers starting N pollers |
| Threads | No daemon threads for stateful work; stop Event + `join(timeout)` |
| Shutdown | Handle SIGTERM → stop intake → drain with deadline → cancel → close in reverse → exit 0; fit inside the grace period |


---

[← Index](README.md) · [Phase 1](phase-1-runtime-concurrency.md) · [Phase 2](phase-2-sync-affinity-storage.md) · [Phase 3](phase-3-gateway-transport.md) · [Glossary](glossary.md)