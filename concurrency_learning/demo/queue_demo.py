"""queue.Queue: thread-safe hand-off of DATA between threads (producer/consumer)."""
import queue, threading, time, random

# maxsize=3 -> put() WAITS when 3 items are already waiting (built-in backpressure)
jobs = queue.Queue(maxsize=3)
SENTINEL = None                              # special value meaning "no more work, exit"

def producer():
    for i in range(1, 7):
        msg = f"msg{i}"
        jobs.put(msg)                        # blocks if the queue is full
        print(f"producer: queued {msg:<5} (queue size now {jobs.qsize()})")
    for _ in range(2):                       # one sentinel PER consumer
        jobs.put(SENTINEL)

def consumer(name):
    while True:
        msg = jobs.get()                     # blocks until an item is available
        try:
            if msg is SENTINEL:
                print(f"  {name}: got sentinel, exiting")
                return
            time.sleep(random.uniform(0.2, 0.4))   # pretend to process (LLM call)
            print(f"  {name}: handled {msg}")
        finally:
            jobs.task_done()                 # tell the queue this item is finished

workers = [threading.Thread(target=consumer, args=(f"worker{n}",)) for n in (1, 2)]
for w in workers: w.start()
producer()
jobs.join()                                  # wait until EVERY put() item got task_done()
for w in workers: w.join()
print("all work done, workers exited\n")


# ---- Single-owner pattern: NO lock, because only ONE thread ever touches the dict ----
updates = queue.Queue()

def history_owner():
    history = {}                             # LOCAL to this thread: nobody else can see it
    while True:
        item = updates.get()
        if item is SENTINEL:
            print("owner: final history =", history)
            return
        chat_id, text = item
        history.setdefault(chat_id, []).append(text)   # safe: single thread

owner = threading.Thread(target=history_owner)
owner.start()

def handler(chat_id, text):
    updates.put((chat_id, text))             # handlers only SEND messages to the owner

hs = [threading.Thread(target=handler, args=(i % 2, f"m{i}")) for i in range(6)]
for h in hs: h.start()
for h in hs: h.join()
updates.put(SENTINEL)
owner.join()