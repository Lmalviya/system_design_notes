# Binary Trees — Theory Notes

---

## 1. Binary Tree

A **Binary Tree** is a tree where every node has **at most 2 children** (left and right).

| Type | Description |
|---|---|
| **Full** | Every node has 0 or 2 children |
| **Complete** | All levels filled L→R, last level may be partial |
| **Perfect** | All internal nodes have 2 children, all leaves at same level |
| **Balanced** | `|height(L) - height(R)| ≤ 1` at every node |
| **Degenerate** | Every node has 1 child (like a linked list) |

| Property | Formula |
|---|---|
| Max nodes at level `l` | 2^l |
| Max nodes (height `h`) | 2^(h+1) − 1 |
| Min height for N nodes | ⌊log₂ N⌋ |

---

## 2. Binary Search Tree (BST)

**BST property:** left subtree values < root < right subtree values (recursively).

> **Key Insight:** Inorder traversal of a BST gives elements in **sorted order**.

| Operation | Average | Worst (Skewed) |
|---|---|---|
| Search / Insert / Delete | O(log N) | O(N) |

### BST Delete — 3 Cases
1. **Leaf node** → remove directly.
2. **One child** → replace node with its child.
3. **Two children** → replace value with **inorder successor** (min of right subtree), then delete that successor.

---

## 3. Tree Traversals

### DFS

| Traversal | Order | Use Case |
|---|---|---|
| **Preorder** | Root → L → R | Serialize, copy tree |
| **Inorder** | L → Root → R | Sorted order from BST |
| **Postorder** | L → R → Root | Delete tree, evaluate expressions |

```python
def inorder(node):
    if not node: return
    inorder(node.left)
    visit(node)
    inorder(node.right)
```

### BFS — Level Order

```python
from collections import deque

def level_order(root):
    if not root: return []
    q = deque([root])
    result = []
    while q:
        level = []
        for _ in range(len(q)):        # snapshot current level size
            node = q.popleft()
            level.append(node.val)
            if node.left:  q.append(node.left)
            if node.right: q.append(node.right)
        result.append(level)
    return result
```

### Morris Traversal (Inorder — O(1) Space)

Avoids stack/recursion by temporarily threading the tree.

**Algorithm:**
```
current = root
while current is not None:
    if current.left is None:
        VISIT current
        current = current.right
    else:
        # find inorder predecessor (rightmost in left subtree)
        pred = current.left
        while pred.right and pred.right != current:
            pred = pred.right

        if pred.right is None:
            # first visit: create temporary link
            pred.right = current
            current = current.left
        else:
            # second visit: left subtree done, remove link
            pred.right = None
            VISIT current
            current = current.right
```

**Key points:**
- Time: O(N) | Space: **O(1)** (no stack, no recursion)
- Each node is visited at most twice (once to set link, once to remove)
- The temporary links are always cleaned up → tree is restored

---

## 4. Build Binary Tree from Preorder + Inorder

**Why it works:**
- **Preorder[0]** is always the root.
- Find that root in **inorder** → everything to its left = left subtree, right = right subtree.
- Recurse.

```python
def buildTree(preorder, inorder):
    if not inorder: return None

    root_val = preorder[0]
    root = TreeNode(root_val)
    mid = inorder.index(root_val)      # split point

    root.left  = buildTree(preorder[1 : 1+mid], inorder[:mid])
    root.right = buildTree(preorder[1+mid:],    inorder[mid+1:])
    return root
```

**Optimized** (use index map to avoid O(N) `.index()` each time):
```python
def buildTree(preorder, inorder):
    idx_map = {val: i for i, val in enumerate(inorder)}
    pre_iter = iter(preorder)

    def helper(lo, hi):
        if lo > hi: return None
        root_val = next(pre_iter)
        root = TreeNode(root_val)
        mid = idx_map[root_val]
        root.left  = helper(lo, mid - 1)
        root.right = helper(mid + 1, hi)
        return root

    return helper(0, len(inorder) - 1)
```
Time: O(N) | Space: O(N) for map + O(H) recursion stack

---

## 5. Height, Depth & Diameter

| Term | Definition |
|---|---|
| **Height of node** | Longest path from node down to a leaf |
| **Depth of node** | Distance from root to that node |
| **Diameter** | Longest path between any two nodes (may not pass through root) |

### Diameter (single DFS pass)
```python
def diameterOfBinaryTree(root):
    diameter = [0]
    def height(node):
        if not node: return 0
        l, r = height(node.left), height(node.right)
        diameter[0] = max(diameter[0], l + r)
        return 1 + max(l, r)
    height(root)
    return diameter[0]
```

---

## 6. AVL Tree (Self-Balancing BST)

Invariant: `|height(L) - height(R)| ≤ 1` at every node. Guaranteed O(log N).

| Imbalance Case | Fix |
|---|---|
| Left-Left (LL) | Right Rotation |
| Right-Right (RR) | Left Rotation |
| Left-Right (LR) | Left Rotate child → Right Rotate root |
| Right-Left (RL) | Right Rotate child → Left Rotate root |

---

## 7. Lowest Common Ancestor (LCA)

> Deepest node that is an ancestor of both `p` and `q`.

```python
def lca(node, p, q):
    if not node or node == p or node == q: return node
    left  = lca(node.left, p, q)
    right = lca(node.right, p, q)
    if left and right: return node   # p and q on opposite sides
    return left or right
```
Time: O(N) | Space: O(H)

---

## 8. Serialization & Deserialization

```
Preorder with null markers:
  Tree:   1
         / \
        2   3
Serialized: "1,2,null,null,3,null,null"
```
- Unique reconstruction needs **null markers** (one traversal) OR **two traversals** (e.g., preorder + inorder, but no duplicates allowed).

---

## 9. 🧠 BFS Brain Map — When to Use Level Order vs DFS

### ✅ Use BFS (Level Order) when:
- Problem is **explicitly level-based** → right side view, level averages, zigzag level order
- You need **shortest path / minimum steps** in an **unweighted graph/grid** → Rotten Oranges, Word Ladder
- **State spreads simultaneously** from multiple sources → Rotten Oranges (multi-source BFS)
- You need **distance from a source** → 0-1 BFS, walls and gates

### ✅ Use DFS when:
- You need to **explore all paths** → path sum, max path, all root-to-leaf paths
- Problem needs **backtracking** → subsets, permutations on tree structure  
- Counting **connected components / islands** → Number of Islands (DFS floods each island fully before moving on — BFS also works but DFS is simpler)
- **Tree structure problems** → height, diameter, LCA, validate BST

### The Rotten Oranges vs Number of Islands Split

| | Rotten Oranges | Number of Islands |
|---|---|---|
| **Why BFS** | Rotting spreads in **equal time steps** — level = 1 minute. BFS naturally tracks minutes. | ❌ BFS works but you don't need levels |
| **Why DFS** | ❌ DFS can't track simultaneous multi-source spreading | ✅ Just need to flood-fill each island; order doesn't matter |
| **Key difference** | You care about **time / distance** | You only care about **reachability / grouping** |

> **Rule of thumb:** If the problem asks *"how many steps / minutes / levels"* → BFS.  
> If it asks *"how many groups / is it connected / does a path exist"* → DFS (or BFS, either works).

---

## Quick Reference

| Structure | Guarantee | Search | Insert | Delete |
|---|---|---|---|---|
| Binary Tree | None | O(N) | O(N) | O(N) |
| BST (avg) | BST property | O(log N) | O(log N) | O(log N) |
| BST (worst) | Skewed | O(N) | O(N) | O(N) |
| AVL Tree | Height balanced | O(log N) | O(log N) | O(log N) |
| Heap | Heap property | O(N) | O(log N) | O(log N) |

| Traversal | Space | Notes |
|---|---|---|
| Recursive DFS | O(H) call stack | Simple, standard |
| Iterative DFS | O(H) explicit stack | Avoids stack overflow |
| BFS | O(W) queue (W = max width) | Level-by-level |
| Morris | **O(1)** | Modifies tree temporarily, restores it |
