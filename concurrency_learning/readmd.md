# Concurrency & Gateway Engineering: Study Notes

> **Viewing tip (VS Code):** install the extension **"Markdown Preview Mermaid Support"** (by Matt Bierner), then press `Ctrl+Shift+V` on any file to see the diagrams. On GitHub they render automatically.

## Files

| File | Covers |
|---|---|
| [phase-1-runtime-concurrency.md](phase-1-runtime-concurrency.md) | 1.1 Concurrency vs parallelism · 1.2 Threads & memory · 1.3 Event loop & asyncio · 1.3b await / gather / create_task · 1.4 GIL & free-threading · 1.5 Thread vs process pools · Phase 1 cheat sheet |
| [phase-2-sync-affinity-storage.md](phase-2-sync-affinity-storage.md) | 2.1a Locks · 2.1b Semaphore & Event · 2.1c Deadlocks in depth · 2.1d Queues & asyncio primitives · 2.2 Thread affinity · 2.3 SQLite in production · 2.4 State & idempotency · Phase 2 cheat sheet |
| [phase-3-gateway-transport.md](phase-3-gateway-transport.md) | 3.1 Polling vs webhooks · 3.2 Decoupled task execution · 3.3 Co-hosting & graceful shutdown · Phase 3 cheat sheet |
| [phase-4-production-hardening.md](phase-4-production-hardening.md) | 4.1 Layered error boundaries · 4.2 Secret redaction & safe logging · 4.3 Timeouts, backpressure & rate limits · 4.4 Sandboxing & tool safety · Phase 4 cheat sheet |
| [glossary.md](glossary.md) | Every term so far, A–Z, with the section it came from |
| `../demos/*.py` | Runnable, tested code for each lesson (Phase 3 demos need `pip install aiohttp`) |

## Progress

- [x] **Phase 1: Runtime & concurrency foundations**
    - [x] 1.1 Concurrency vs. parallelism
    - [x] 1.2 OS threads & process memory
    - [x] 1.3 Event loops & `asyncio` (+ 1.3b `await` vs `gather` vs `create_task`)
    - [x] 1.4 CPython GIL & free-threaded builds
    - [x] 1.5 Thread pools vs process pools
    - [x] Phase 1 cheat sheet
- [x] **Phase 2: Synchronization, thread affinity & storage**
    - [x] 2.1a `Lock`, `with`, `RLock`, lock ordering
    - [x] 2.1b `Semaphore`, `BoundedSemaphore`, `Event`
    - [x] 2.1c Deadlocks in depth
    - [x] 2.1d `queue.Queue`, single-owner pattern, asyncio primitives
    - [x] 2.2 Thread affinity & executor offloading
    - [x] 2.3 SQLite in production
    - [x] 2.4 State & idempotency
    - [x] Phase 2 cheat sheet
- [x] **Phase 3: Gateway transport, async tasks & isolation**
    - [x] 3.1 Polling vs webhooks
    - [x] 3.2 Decoupled task execution
    - [x] 3.3 Process & thread co-hosting, graceful shutdown
    - [x] Phase 3 cheat sheet
- [x] **Phase 4: Production hardening, observability & security**
    - [x] 4.1 Layered error boundaries
    - [x] 4.2 Secret redaction & safe logging
    - [x] 4.3 Timeouts, backpressure & rate limits
    - [x] 4.4 Sandboxing & tool safety
    - [x] Phase 4 cheat sheet

## Suggested additions (found along the way, not in the original roadmap)

Not covered yet. Pick any, or skip them.

- [ ] **4.5 Metrics, tracing & health checks:** the roadmap says "observability", but so far only logs are covered. Counters and histograms (turn latency, queue depth, LLM error rate, 429 count), `/healthz` vs `/readyz` endpoints, OpenTelemetry traces across poller → worker → LLM → send, and alerting on what matters.
- [ ] **5.1 Testing concurrent & async code:** `pytest-asyncio`, fakes like `fake_telegram.py`, fault injection (forced 429 / timeouts / crashes), testing cancellation and shutdown, and making race-condition tests repeatable.
- [ ] **5.2 Debugging asyncio in practice:** asyncio debug mode (slow-callback warnings, never-awaited coroutines), `py-spy dump` for live stacks, finding what blocks the loop.
- [ ] **5.3 Streaming LLM replies:** stream tokens and update one Telegram message with `editMessageText`, rate-limited, then switch to chunked messages past 4,096 chars.
- [ ] **5.4 Scaling beyond one instance:** moving state from SQLite to Postgres/Redis, distributed per-chat locks, leader election so only one poller runs, horizontally scaled webhooks.
- [ ] **5.5 Deployment basics:** Dockerfile and systemd unit for the bot, config via env, restart policies, grace periods, log shipping.
- [ ] **5.6 LLM cost & quota control:** per-user token budgets, prompt/history trimming, caching, and graceful degradation when the budget runs out.