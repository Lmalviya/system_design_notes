"""Polling vs webhooks, against a local fake Telegram (fake_telegram.py)."""
import asyncio, hmac, time
import aiohttp
from aiohttp import web
from fake_telegram import FakeTelegram, start_server

TOKEN = "TEST:TOKEN"
API = f"http://127.0.0.1:8081/bot{TOKEN}"        # real: https://api.telegram.org/bot<TOKEN>

async def api(session, method, **params):
    async with session.post(f"{API}/{method}", json=params) as r:
        return await r.json()

# ======================= 1) Long polling with offset =======================
async def poll_once(session, offset, timeout=2):
    t0 = time.perf_counter()
    data = await api(session, "getUpdates", offset=offset, timeout=timeout, limit=100)
    return data, time.perf_counter() - t0

async def demo_polling(tg, session):
    print("1) LONG POLLING")
    # nothing pending: the request is HELD open up to timeout, no busy looping
    data, dt = await poll_once(session, offset=None, timeout=1)
    print(f"   empty queue: waited {dt:.2f}s, got {len(data['result'])} updates")

    # an update arrives WHILE we're waiting: returned immediately
    asyncio.get_running_loop().call_later(0.3, tg.inject, 42, "hello")
    data, dt = await poll_once(session, offset=None, timeout=5)
    ids = [u["update_id"] for u in data["result"]]
    print(f"   message arrived after 0.3s: returned in {dt:.2f}s with ids {ids}")

    # we "crash" BEFORE advancing the offset -> same update comes back (at-least-once)
    data, _ = await poll_once(session, offset=None, timeout=0)
    print(f"   restarted without confirming: got ids {[u['update_id'] for u in data['result']]} AGAIN")

    # confirm by asking for offset = last update_id + 1
    offset = ids[-1] + 1
    data, _ = await poll_once(session, offset=offset, timeout=0)
    print(f"   called with offset={offset}: {len(data['result'])} updates (previous ones confirmed + deleted)")
    return offset

# ======================= 2) Two pollers at once =======================
async def demo_conflict(session, offset):
    print("\n2) TWO BOT INSTANCES POLLING THE SAME TOKEN")
    first = asyncio.create_task(api(session, "getUpdates", offset=offset, timeout=3))
    await asyncio.sleep(0.2)
    second = asyncio.create_task(api(session, "getUpdates", offset=offset, timeout=0.5))
    r1, r2 = await asyncio.gather(first, second)
    print(f"   first poller : ok={r1['ok']} {r1.get('description','')}")
    print(f"   second poller: ok={r2['ok']}")

# ======================= 3) Webhook receiver =======================
SECRET = "s3cr3t_Token-123"                  # you choose it and pass it to setWebhook(secret_token=...)
work_queue: asyncio.Queue = asyncio.Queue()

async def webhook(request: web.Request):
    # 1. VERIFY: only Telegram knows the secret; compare in constant time
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(got, SECRET):
        return web.Response(status=403)       # forged / random request: reject
    # 2. ACCEPT FAST: enqueue and return 200 right away (slow work happens elsewhere)
    update = await request.json()
    await work_queue.put(update)
    return web.Response(status=200)

async def demo_webhook():
    print("\n3) WEBHOOK RECEIVER (Telegram -> POST /webhook)")
    app = web.Application()
    app.router.add_post("/webhook", webhook)
    runner = await start_server(app, 8443)
    url = "http://127.0.0.1:8443/webhook"    # real: https://your.domain/webhook (TLS required)
    update = {"update_id": 5001, "message": {"chat": {"id": 7}, "text": "hi"}}
    async with aiohttp.ClientSession() as s:
        t0 = time.perf_counter()
        async with s.post(url, json=update,
                          headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}) as r:
            print(f"   real Telegram (correct secret): HTTP {r.status} in {(time.perf_counter()-t0)*1000:.1f} ms")
        async with s.post(url, json=update, headers={"X-Telegram-Bot-Api-Secret-Token": "guess"}) as r:
            print(f"   attacker (wrong secret)       : HTTP {r.status}")
        async with s.post(url, json=update) as r:
            print(f"   attacker (no header)          : HTTP {r.status}")
    print(f"   updates queued for processing : {work_queue.qsize()}")
    await runner.cleanup()

async def main():
    tg = FakeTelegram(TOKEN)
    runner = await start_server(tg.app(), 8081)
    async with aiohttp.ClientSession() as session:
        offset = await demo_polling(tg, session)
        await demo_conflict(session, offset)
    await runner.cleanup()
    await demo_webhook()

asyncio.run(main())