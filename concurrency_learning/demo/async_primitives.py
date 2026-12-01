"""asyncio versions of Lock / Semaphore / Queue, and the per-chat lock fix."""
import asyncio, time
from collections import defaultdict

start = time.perf_counter()
def t(): return f"{time.perf_counter()-start:4.1f}s"

# One asyncio.Lock PER chat: same chat = one turn at a time; different chats = concurrent
chat_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
history: dict[int, list[str]] = defaultdict(list)
llm_slots = asyncio.Semaphore(2)             # at most 2 LLM calls in flight overall

async def call_llm(ctx, text):
    async with llm_slots:                    # 'async with': waiting for a permit YIELDS to the loop
        await asyncio.sleep(1)               # the network call
    return f"reply to {text!r} (saw {len(ctx)} earlier msgs)"

async def handle(chat_id, text):
    # 'async with lock' = await lock.acquire() ... lock.release(), even on error
    async with chat_locks[chat_id]:
        history[chat_id].append(text)
        reply = await call_llm(list(history[chat_id][:-1]), text)
        history[chat_id].append(reply)
        print(f"{t()} chat {chat_id}: {reply}")

async def main():
    await asyncio.gather(
        handle(1, "hi"),                     # chat 1, turn 1
        handle(1, "how are you?"),           # chat 1, turn 2 -> waits for turn 1, sees its reply
        handle(2, "hello"),                  # chat 2 -> runs alongside chat 1
    )

asyncio.run(main())