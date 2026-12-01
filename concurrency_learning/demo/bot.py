"""Bot v1: decoupled task execution.

    poller ──put──▶ asyncio.Queue ──get──▶ N worker tasks ──▶ sendMessage
     (fast)          (bounded)              (slow LLM turns)

Each turn: per-chat lock (ordering) + "typing..." heartbeat + global LLM semaphore
+ reply split into <=4096-char chunks. Runs against fake_telegram.py."""
import asyncio, time, random, logging
from collections import defaultdict
import aiohttp
from fake_telegram import FakeTelegram, start_server

logging.basicConfig(level=logging.INFO, format="%(asctime)s.%(msecs)03d %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("bot")

TOKEN = "TEST:TOKEN"
API = f"http://127.0.0.1:8082/bot{TOKEN}"
MAX_LEN = 4096                     # Telegram sendMessage limit
NUM_WORKERS = 4

class TelegramClient:
    def __init__(self, session):
        self.s = session
    async def call(self, method, **params):
        async with self.s.post(f"{API}/{method}", json=params) as r:
            data = await r.json()
        if not data.get("ok"):
            raise RuntimeError(f"{method} failed: {data.get('description')}")
        return data["result"]

# -------------------------------------------------- helpers
def chunk_text(text: str, limit: int = MAX_LEN) -> list[str]:
    """Split text into pieces <= limit, preferring paragraph, then line, then word breaks."""
    chunks = []
    while len(text) > limit:
        window = text[:limit]
        cut = -1
        for sep in ("\n\n", "\n", " "):    # best break first: paragraph > line > word
            pos = window.rfind(sep)
            if pos >= limit // 2:          # only accept breaks in the second half
                cut = pos
                break
        if cut == -1:                      # no good break point: hard cut
            cut = limit
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks

async def keep_typing(tg: TelegramClient, chat_id: int, every: float = 4.0):
    """Background task: Telegram shows 'typing...' for <=5s, so refresh it every 4s."""
    while True:
        try:
            await tg.call("sendChatAction", chat_id=chat_id, action="typing")
        except Exception as e:                       # cosmetic: never kill the turn over it
            log.warning("typing indicator failed: %s", e)
        await asyncio.sleep(every)

async def fake_llm(text: str) -> str:
    await asyncio.sleep(random.uniform(4.5, 5.5) if "long" not in text else 9)
    if "long" in text:                                # a very long answer
        para = ("This is a long paragraph from the model. " * 25).strip()
        return "\n\n".join(f"[{i}] {para}" for i in range(1, 11))   # ~10k chars
    return f"reply to: {text}"

# -------------------------------------------------- the bot
class Bot:
    def __init__(self, tg: TelegramClient):
        self.tg = tg
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=100)   # bounded = backpressure
        self.chat_locks = defaultdict(asyncio.Lock)               # per-chat ordering (2.1d)
        self.llm_slots = asyncio.Semaphore(3)                     # global LLM concurrency cap
        self.seen: set[int] = set()       # update_id dedup (2.4). Production: SQLite table
        self.stats = {"queued_at": {}, "llm_calls": 0}

    # ---- the WRONG way, for comparison: process inside the poller ----
    async def inline_poller(self, stop: asyncio.Event):
        offset = None
        while not stop.is_set():
            updates = await self.tg.call("getUpdates", offset=offset, timeout=1)
            for u in updates:
                offset = u["update_id"] + 1
                self.queue.put_nowait(u)          # only so queue.join() works
                await self.handle(u)              # poller is STUCK here for ~5s per message
                self.queue.task_done()

    # ---- producer: receives and ACKs fast, never does slow work ----
    async def poller(self, stop: asyncio.Event):
        offset = None
        while not stop.is_set():
            updates = await self.tg.call("getUpdates", offset=offset, timeout=1)
            for u in updates:
                offset = u["update_id"] + 1               # confirmed on the next call
                if u["update_id"] in self.seen:
                    continue                              # duplicate delivery
                self.seen.add(u["update_id"])
                self.stats["queued_at"][u["update_id"]] = time.perf_counter()
                await self.queue.put(u)                   # waits only if 100 are backed up
                log.info("poller  : queued update %s (queue=%d)", u["update_id"], self.queue.qsize())

    # ---- consumers: do the slow work ----
    async def worker(self, name: str):
        while True:
            update = await self.queue.get()
            try:
                await self.handle(update)
            except Exception:
                # one failed turn must not kill the worker (error boundary, Phase 4)
                log.exception("%s: turn %s failed", name, update["update_id"])
            finally:
                self.queue.task_done()

    async def handle(self, update):
        chat_id = update["message"]["chat"]["id"]
        text = update["message"]["text"]
        async with self.chat_locks[chat_id]:              # same chat: one turn at a time
            typing = asyncio.create_task(keep_typing(self.tg, chat_id))
            try:
                async with self.llm_slots:                # at most 3 LLM calls in flight
                    self.stats["llm_calls"] += 1
                    reply = await fake_llm(text)
            finally:
                typing.cancel()                           # stop "typing..." whatever happened
            parts = chunk_text(reply)
            for i, part in enumerate(parts, 1):           # send IN ORDER, one after another
                await self.tg.call("sendMessage", chat_id=chat_id, text=part)
            log.info("worker  : chat %s answered %r in %d message(s)", chat_id, text, len(parts))

async def main(inline=False):
    tg_server = FakeTelegram(TOKEN)
    runner = await start_server(tg_server.app(), 8082)
    stop = asyncio.Event()
    async with aiohttp.ClientSession() as session:
        bot = Bot(TelegramClient(session))
        if inline:
            workers = []
            poller = asyncio.create_task(bot.inline_poller(stop))
        else:
            workers = [asyncio.create_task(bot.worker(f"w{i}")) for i in range(NUM_WORKERS)]
            poller = asyncio.create_task(bot.poller(stop))

        t0 = time.perf_counter()
        # 6 messages from 3 users arrive within 0.3s; chat 1 sends two in a row
        for chat, text in [(1, "hi"), (1, "and a follow-up"), (2, "hello"),
                           (3, "please write something long"), (2, "second q"), (4, "hey")]:
            tg_server.inject(chat, text)
            await asyncio.sleep(0.05)
        tg_server.inject(1, "one more")                 # chat 1's third message
        await asyncio.sleep(1.5)
        while bot.queue.qsize() or (inline and len(tg_server.sent) < 10):
            await asyncio.sleep(0.2)                    # inline mode: wait for all replies
        await bot.queue.join()                          # wait until every queued turn is done
        total = time.perf_counter() - t0

        stop.set()
        await poller
        for w in workers: w.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    await runner.cleanup()
    print(f"\nMODE: {'INLINE (process inside poller)' if inline else 'DECOUPLED (queue + workers)'}")
    print(f"Total wall time for 7 turns (~5s LLM each, long one ~9s): {total:.1f}s")
    print(f"LLM calls: {bot.stats['llm_calls']}")
    print(f"typing actions sent: {len(tg_server.actions)}")
    print("messages sent (time, chat, length):")
    for t, chat, txt in tg_server.sent:
        print(f"   {t:5.1f}s  chat {chat}  {len(txt):5d} chars  {txt[:40]!r}")

if __name__ == "__main__":
    import sys
    asyncio.run(main(inline="--inline" in sys.argv))