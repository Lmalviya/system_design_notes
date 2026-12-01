# Graph Theory — Notes

---

## 1. Graph Fundamentals

A **Graph** G = (V, E) where V = vertices (nodes), E = edges (connections).

| Term | Meaning |
|---|---|
| **Directed (Digraph)** | Edges have direction (A → B ≠ B → A) |
| **Undirected** | Edges go both ways (A — B) |
| **Weighted** | Edges have a cost/distance |
| **Cyclic / Acyclic** | Contains / doesn't contain a cycle |
| **Connected** | Path exists between every pair of nodes |
| **Disconnected** | Some nodes can't reach others |
| **DAG** | Directed Acyclic Graph — used for ordering/dependency |

### Representations

**Adjacency List** — preferred for sparse graphs
```python
graph = {0: [1, 2], 1: [2], 2: [3], 3: []}
```
Space: O(V + E)

**Adjacency Matrix** — for dense graphs or fast edge lookup
```python
matrix[i][j] = 1  # edge from i to j
```
Space: O(V²)

### BFS/DFS on Graphs — Time & Space

> **Always loop over all nodes** to handle disconnected graphs.

```python
visited = set()
for node in range(n):
    if node not in visited:
        bfs_or_dfs(node)   # start new component
```

| | Time | Space |
|---|---|---|
| BFS / DFS | **O(V + E)** | **O(V)** |

**Why O(V + E)?**
- Every vertex enters the queue / stack **exactly once** → O(V)
- When a vertex is popped, we scan all its edges. Each undirected edge is scanned **twice** (from both endpoints) → 2E total → O(E)
- Total: O(V + 2E) = **O(V + E)**

**Why O(V) space?**
- `visited` set holds at most V nodes.
- Queue/stack holds at most V nodes in worst case.

---

## 2. Bipartite Graph

A graph is **bipartite** if nodes can be split into two groups such that **no edge connects nodes within the same group**.

- Equivalent to: the graph is **2-colorable** (color with 2 colors, no adjacent same color).
- A graph is bipartite **if and only if it has no odd-length cycles**.

### Detection: BFS Coloring
```python
def isBipartite(graph):
    color = {}
    for start in range(len(graph)):
        if start in color: continue
        q = deque([start])
        color[start] = 0
        while q:
            node = q.popleft()
            for nb in graph[node]:
                if nb not in color:
                    color[nb] = 1 - color[node]
                    q.append(nb)
                elif color[nb] == color[node]:
                    return False   # same color → not bipartite
    return True
```
Time: O(V + E) | Space: O(V)

---

## 3. Topological Sort (DAG only)

**Topological order**: linear ordering of vertices such that for every directed edge u → v, u comes before v.
- Only possible on **DAGs** (Directed Acyclic Graphs).
- Used for: course prerequisites, build systems, task scheduling.

### Approach 1: DFS + Stack
```python
def topoSort(graph, n):
    visited = set()
    stack = []

    def dfs(node):
        visited.add(node)
        for nb in graph[node]:
            if nb not in visited:
                dfs(nb)
        stack.append(node)   # add AFTER all descendants are done

    for i in range(n):
        if i not in visited:
            dfs(i)
    return stack[::-1]   # reverse = topo order
```

### Approach 2: Kahn's Algorithm (BFS, using in-degree)
```python
def topoSort(graph, n):
    in_degree = [0] * n
    for u in range(n):
        for v in graph[u]:
            in_degree[v] += 1

    q = deque([i for i in range(n) if in_degree[i] == 0])
    order = []
    while q:
        node = q.popleft()
        order.append(node)
        for nb in graph[node]:
            in_degree[nb] -= 1
            if in_degree[nb] == 0:
                q.append(nb)

    return order if len(order) == n else []  # empty → cycle exists
```
> **Cycle detection bonus**: if `len(order) != n`, the graph has a cycle.

Time: O(V + E) | Space: O(V)

---

## 4. Cycle Detection

| Graph Type | Method |
|---|---|
| Undirected | DFS — node is visited AND is not the parent |
| Directed | DFS — node is in the **current recursion stack** (not just visited) |
| Directed (BFS) | Kahn's algorithm — if topo sort doesn't include all nodes → cycle |

### Directed Graph Cycle (DFS)
```python
def hasCycle(graph, n):
    visited = set()
    rec_stack = set()   # nodes in current DFS path

    def dfs(node):
        visited.add(node)
        rec_stack.add(node)
        for nb in graph[node]:
            if nb not in visited:
                if dfs(nb): return True
            elif nb in rec_stack:
                return True        # back edge → cycle
        rec_stack.remove(node)
        return False

    return any(dfs(i) for i in range(n) if i not in visited)
```

---

## 5. Shortest Path Algorithms

### 5.1 BFS — Unweighted Graph

- BFS naturally finds the **shortest path** in an **unweighted** graph (each edge = cost 1).
- Distance from source to all nodes in O(V + E).

```python
def bfs_shortest(graph, src):
    dist = {src: 0}
    q = deque([src])
    while q:
        node = q.popleft()
        for nb in graph[node]:
            if nb not in dist:
                dist[nb] = dist[node] + 1
                q.append(nb)
    return dist
```

---

### 5.2 Dijkstra's Algorithm — Weighted Graph (Non-negative weights)

**Idea:** Greedily pick the unvisited node with the smallest known distance and relax its neighbors.

**Why a priority queue?** Always process the cheapest unvisited node next — min-heap gives this in O(log V).

```python
import heapq

def dijkstra(graph, src, n):
    # graph[u] = [(cost, v), ...]
    dist = [float('inf')] * n
    dist[src] = 0
    min_heap = [(0, src)]   # (cost, node)

    while min_heap:
        cost, u = heapq.heappop(min_heap)
        if cost > dist[u]: continue   # stale entry, skip

        for w, v in graph[u]:
            if dist[u] + w < dist[v]:
                dist[v] = dist[u] + w
                heapq.heappush(min_heap, (dist[v], v))

    return dist
```

### Component-wise Complexity

| Component | Cost | Why |
|---|---|---|
| Initial heap push | O(log V) | one push |
| Each node popped | O(log V) | heap pop |
| Each edge relaxed → push | O(log V) | heap push |
| **Total** | **O((V + E) log V)** | E pushes, V pops |

Space: O(V + E) — dist array O(V), heap up to O(E) entries

### ⚠️ Limitation: Negative Weights
Dijkstra **fails** with negative edge weights because:
- Once a node is "settled" (popped from heap), Dijkstra assumes its distance is final.
- A negative edge found later could give a shorter path to an already-settled node.

**Use Bellman-Ford for graphs with negative edges** (see §5.3).

### Print Shortest Path (track predecessors)
```python
prev = [-1] * n   # parent of each node in shortest path

# inside dijkstra, when relaxing:
if dist[u] + w < dist[v]:
    dist[v] = dist[u] + w
    prev[v] = u
    heapq.heappush(min_heap, (dist[v], v))

# reconstruct path to destination `dst`
path = []
node = dst
while node != -1:
    path.append(node)
    node = prev[node]
path.reverse()   # path from src to dst
```

---

### 5.3 Bellman-Ford — Negative Weights / Hop Restriction

**Idea:** Relax **all edges** V−1 times. After k iterations, we know shortest paths using **at most k edges**.

```python
def bellman_ford(n, edges, src):
    # edges = [(u, v, w), ...]
    dist = [float('inf')] * n
    dist[src] = 0

    for _ in range(n - 1):        # V-1 rounds
        for u, v, w in edges:
            if dist[u] + w < dist[v]:
                dist[v] = dist[u] + w

    # V-th relaxation → negative cycle check
    for u, v, w in edges:
        if dist[u] + w < dist[v]:
            return None   # negative cycle detected

    return dist
```
Time: **O(V × E)** | Space: O(V)

### 🧠 Mental Model: Hop-Restricted Problems (e.g., LeetCode 787)

> *"Cheapest flight with at most K stops"* = shortest path using **at most K+1 edges**.

**How to identify:**
- Problem says "at most K hops / stops / steps / transfers"
- → You cannot use Dijkstra directly (it doesn't limit edge count)
- → Use **Bellman-Ford with exactly K+1 rounds** (one round = one hop)

**Key trick — use a copy of distances each round:**
```python
def findCheapestPrice(n, flights, src, dst, k):
    dist = [float('inf')] * n
    dist[src] = 0

    for _ in range(k + 1):     # k stops = k+1 edges
        temp = dist[:]          # snapshot: can only use prices from PREVIOUS round
        for u, v, w in flights:
            if dist[u] + w < temp[v]:
                temp[v] = dist[u] + w
        dist = temp

    return dist[dst] if dist[dst] != float('inf') else -1
```
> **Why copy?** Without a copy, within one round you might chain multiple edges — violating the "at most K hops" constraint.

---

## 6. Union-Find (Disjoint Set Union — DSU)

Used for: detecting cycles in undirected graphs, grouping connected components, Kruskal's MST.

```python
class DSU:
    def __init__(self, n):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x):
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])  # path compression
        return self.parent[x]

    def union(self, x, y):
        px, py = self.find(x), self.find(y)
        if px == py: return False   # already same component → cycle!
        if self.rank[px] < self.rank[py]: px, py = py, px
        self.parent[py] = px        # union by rank
        if self.rank[px] == self.rank[py]: self.rank[px] += 1
        return True
```
Time: O(α(N)) per operation (nearly O(1)) | Space: O(N)

---

## 7. Minimum Spanning Tree (MST)

An MST connects all V nodes with exactly V−1 edges at minimum total cost (undirected, weighted).

| Algorithm | Approach | Time |
|---|---|---|
| **Kruskal's** | Sort edges, greedily add smallest if no cycle (uses DSU) | O(E log E) |
| **Prim's** | Grow MST from a node, greedily pick cheapest edge to new node (uses min-heap) | O((V+E) log V) |

**Kruskal's in brief:**
```
Sort all edges by weight.
For each edge (u, v, w) in sorted order:
    if find(u) != find(v):   # no cycle
        add edge to MST
        union(u, v)
```

---

## 8. 🧠 Algorithm Selection Brain Map

```
Is the graph weighted?
├── NO  → BFS (shortest path, level problems)
│         DFS (connected components, cycle, topo sort)
└── YES → Are weights negative?
          ├── NO  → Is there a hop/stop restriction?
          │         ├── NO  → Dijkstra  O((V+E) log V)
          │         └── YES → Bellman-Ford (K+1 rounds)
          └── YES → Bellman-Ford  O(VE)
                    (negative cycle? → no solution)

Need ordering of tasks / detect cycle in directed graph?
→ Topological Sort (Kahn's BFS or DFS+stack)

Need to group nodes / detect cycle in undirected graph?
→ Union-Find (DSU)

Need minimum cost to connect all nodes?
→ MST: Kruskal's or Prim's
```

---

## Quick Reference

| Algorithm | Graph Type | Time | Space | Use Case |
|---|---|---|---|---|
| BFS | Any | O(V+E) | O(V) | Shortest path (unweighted), level order |
| DFS | Any | O(V+E) | O(V) | Components, cycle, topo sort |
| Dijkstra | Weighted, non-neg | O((V+E) log V) | O(V+E) | Shortest path |
| Bellman-Ford | Weighted (neg ok) | O(VE) | O(V) | Shortest path, K-hop limit |
| Kahn's (Topo) | DAG | O(V+E) | O(V) | Ordering, cycle detection |
| DSU | Undirected | O(α(N)) | O(V) | Components, cycle, MST |
| Kruskal's MST | Undirected weighted | O(E log E) | O(V) | Min spanning tree |
