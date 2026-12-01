"""A tiny LOCAL imitation of the Telegram Bot API (enough for getUpdates + sendMessage),
so the demos run without a real bot token or internet. Behaviour copied from the docs:
- getUpdates(offset): every update with update_id < offset is CONFIRMED and deleted
- timeout>0 = long polling: hold the request until an update arrives or time runs out
- only ONE getUpdates at a time: a second one ends the first with 409 Conflict"""
import asyncio
from aiohttp import web

class FakeTelegram:
    def __init__(self, token="TEST:TOKEN"):
        self.token = token
        self.pending = []            # unconfirmed updates
        self.next_id = 1000
        self.sent = []               # messages the bot sent
        self.new_update = asyncio.Event()
        self.active_poll = None      # the currently waiting getUpdates request

    def inject(self, chat_id, text):
        self.next_id += 1
        self.pending.append({"update_id": self.next_id,
                             "message": {"chat": {"id": chat_id}, "text": text}})
        self.new_update.set()

    async def get_updates(self, request):
        body = await request.json() if request.can_read_body else {}
        offset = body.get("offset")
        timeout = body.get("timeout", 0)
        limit = body.get("limit", 100)
        if offset is not None:       # CONFIRM: drop everything below offset
            self.pending = [u for u in self.pending if u["update_id"] >= offset]

        # single-consumer rule
        if self.active_poll and not self.active_poll.done():
            self.active_poll.set_result("conflict")
        me = asyncio.get_running_loop().create_future()
        self.active_poll = me

        deadline = asyncio.get_running_loop().time() + timeout
        while not self.pending:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            self.new_update.clear()
            waiter = asyncio.ensure_future(self.new_update.wait())
            done, _ = await asyncio.wait({waiter, me}, timeout=remaining,
                                         return_when=asyncio.FIRST_COMPLETED)
            waiter.cancel()
            if me in done:
                return web.json_response({"ok": False, "error_code": 409,
                    "description": "Conflict: terminated by other getUpdates request; "
                                   "make sure that only one bot instance is running"}, status=409)
        if not me.done():
            me.set_result("finished")
        return web.json_response({"ok": True, "result": self.pending[:limit]})

    async def send_message(self, request):
        body = await request.json()
        self.sent.append((body["chat_id"], body["text"]))
        return web.json_response({"ok": True, "result": {"message_id": len(self.sent)}})

    def app(self):
        a = web.Application()
        a.router.add_post(f"/bot{self.token}/getUpdates", self.get_updates)
        a.router.add_post(f"/bot{self.token}/sendMessage", self.send_message)
        return a

async def start_server(app, port):
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner