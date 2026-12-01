# DSA Notes

---

## 1. Heap (Priority Queue)

### What is a Heap?
A **Heap** is a complete binary tree satisfying the **heap property**:
- **Max Heap**: Root ≥ all children (root is the largest)
- **Min Heap**: Root ≤ all children (root is the smallest)

### Time Complexities

| Operation    | Complexity |
|--------------|------------|
| Build Heap   | O(N)       |
| Insert       | O(log N)   |
| Delete (pop) | O(log N)   |

### Heap Construction (Push)

1. Start with an empty heap.
2. Add each new element to the **end** of the heap array.
3. Apply **heapify-up** (bubble-up) to restore the heap property.
4. Repeat for all elements.

### Heap Pop (Extract Root)

1. **Swap** the root with the last element.
2. **Remove** the last element (old root).
3. Apply **heapify-down** from the root to restore the heap property.

### Heapify Algorithm (Heapify-Down)

Used to fix a subtree rooted at a given node after removal:

```
1. Start at the current node (initially the root).
2. Find the smallest (min-heap) or largest (max-heap) among:
   - current node
   - left child
   - right child
3. If current node is NOT the min/max → swap with the appropriate child.
4. Recurse on the swapped child's position.
5. Repeat until the node is in the correct position.
```

---

## 2. Meeting Rooms II

### Problem Statement
> Given an array of meeting intervals `[[start, end], ...]`, find the **minimum number of rooms** required to hold all meetings without conflicts.

---

### Approach 1: Tagged Events (Sweep Line)

**Idea:** Convert each interval into two events — a **start** (+1) and an **end** (−1) — then sweep through time.

**Steps:**
1. Create a flat list of `(time, tag)` tuples:
   - `(start, +1)` for each meeting start
   - `(end, -1)` for each meeting end
2. **Sort** the list by time.
3. Traverse the sorted list:
   - `+1` → a room is needed (increment counter)
   - `−1` → a room is freed (decrement counter)
4. Track the **maximum counter value** — that's the answer.

**Complexities:**
| | Complexity |
|---|---|
| Time | O(N log N) |
| Space | O(N) |

**Example:**
```
intervals = [[0,30],[5,10],[15,20]]

tagged = [(0,+1),(5,+1),(10,-1),(15,+1),(20,-1),(30,-1)]

Sweep:
  t=0  → rooms=1  (max=1)
  t=5  → rooms=2  (max=2)
  t=10 → rooms=1
  t=15 → rooms=2  (max=2)
  t=20 → rooms=1
  t=30 → rooms=0

Answer: 2 rooms
```

---

### Approach 2: Two Sorted Pointers

**Idea:** Separately sort start times and end times, then simulate room allocation with two pointers.

**Steps:**
1. Extract and **sort** `start_times` and `end_times` separately.
2. Use two pointers `s` (starts) and `e` (ends), and a `rooms` counter.
3. For each start time:
   - If `start_times[s] < end_times[e]` → need a **new room** (`rooms++`)
   - Else → one meeting has ended, **reuse room** (`e++`)
4. Track the **maximum rooms** used.

**Complexities:**
| | Complexity |
|---|---|
| Time | O(N log N) |
| Space | O(N) |

**Example:**
```
intervals    = [[0,30],[5,10],[15,20]]
start_times  = [0, 5, 15]
end_times    = [10, 20, 30]

s=0, e=0: start(0)  < end(10) → rooms=1
s=1, e=0: start(5)  < end(10) → rooms=2
s=2, e=0: start(15) ≥ end(10) → reuse, e=1
          start(15) < end(20) → rooms stays 2

Answer: 2 rooms
```

---

## 3. Meeting Rooms III

### Problem Statement
> Given `n` rooms (numbered 0 to n-1) and a list of meetings, assign each meeting to the **lowest-numbered available room**. If no room is free, delay the meeting until the earliest one finishes. Return the room number that hosted the **most meetings**.

---

### Approach: Dual Min-Heap

**Data Structures:**
- `available` min-heap → rooms currently free, ordered by **room number**
- `used` min-heap → rooms in use, ordered by **(end_time, room_number)**

**Algorithm:**
1. Initialize `available` with all room numbers `[0, 1, ..., n-1]`.
2. Sort meetings by start time.
3. For each meeting `(start, end)`:
   - **Free up rooms** from `used` whose `end_time ≤ start` → push them to `available`.
   - If `available` is **empty**:
     - Pop the earliest-ending room `(end_time, room)` from `used`.
     - Extend the meeting: `new_end = end_time + (end - start)`.
     - Push `(new_end, room)` back to `used`.
     - Increment `count[room]`.
   - Else:
     - Pop the lowest-numbered room from `available`.
     - Push `(end, room)` to `used`.
     - Increment `count[room]`.
4. Return the room with the **maximum count**.

**Key Insight:** When no room is available, the meeting is **delayed** (not dropped). Its duration stays the same but its start is pushed to when the earliest room frees up.

---

## Quick Reference

| Topic | Key Data Structure | Time Complexity |
|---|---|---|
| Heap Operations | Binary Tree / Array | O(log N) insert/delete, O(N) build |
| Meeting Rooms II | Sorted Arrays / Events | O(N log N) |
| Meeting Rooms III | Two Min-Heaps | O(N log N) |
