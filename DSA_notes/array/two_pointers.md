# Two Pointers (Array)

> **Quick Revision Core**: Two Pointers leverage monotonicity, sorted order, or bidirectional structural constraints to eliminate nested loops, reducing $O(N^2)$ brute-force search space to $O(N)$ with $O(1)$ auxiliary memory.

---

## 🧠 How to Identify & Think (Pattern Recognition Guide)

### 1. 🔍 Recognition Triggers (When to suspect Two Pointers)
- **Sorted (or Sortable) Array**: Finding pairs, triplets, or subarrays meeting target conditions without a hash map (e.g., 2Sum II, 3Sum).
- **Converging Boundaries / Min-Bottlenecks**: When the outcome at the edges depends on the smaller of two boundaries (e.g., Trapping Rain Water, Container With Most Water).
- **In-place Reversals / Partitions**: Rearranging sections of an array without extra space (e.g., Reverse String, Next Permutation suffix reverse, Dutch National Flag).
- **Shrinking Search Space**: When examining element `i` and `j` gives a definitive directional clue: moving one pointer guarantees all discarded pairs would be invalid or suboptimal.

---

### 2. 🧩 The 3 Core Archetypes of Two Pointers

| Archetype | Pointer Movement | When to Use | Classic Problems |
| :--- | :--- | :--- | :--- |
| **1. Converging (Opposite Ends)** | `left -> ... <- right` | Sorted arrays; boundary bottleneck decisions; palindrome checks. | LC 11 (Container With Most Water), LC 42 (Trapping Rain Water), LC 167 (Two Sum II) |
| **2. Fast & Slow (Same Direction)** | `slow` & `fast` move right | In-place filtering/deduplication; cycle detection; sliding window. | LC 26 (Remove Duplicates), LC 283 (Move Zeroes), LC 141 (Linked List Cycle) |
| **3. Bidirectional Scan & Reverse** | Scan backwards, then 2-pointer reverse | Lexicographical ordering, monotonic suffix rearrangements. | LC 31 (Next Permutation), LC 556 (Next Greater Element III) |

---

### 3. 🎯 4-Step Mental Framework

1. **Step 1: Check Sortedness & Monotonicity**
   - Is the array sorted? If not, does sorting break anything (like index requirements)?
   - If unsorted and order matters, can we identify a monotonic prefix or suffix (like the decreasing tail in Next Permutation)?
2. **Step 2: Identify the Pointer Movement Rule**
   - What condition strictly dictates moving `left++` vs. `right--`?
   - *Crucial*: Ensure that incrementing/decrementing never accidentally skips a valid optimal answer.
3. **Step 3: Recognize the Bottleneck (For Boundary Problems)**
   - When calculating volume/water/area, which side is limiting? Always advance the pointer pointing to the **smaller/shorter boundary**.
4. **Step 4: Watch for Edge & Duplicate Traps**
   - Are duplicates present? (Do you need `>=` vs. `>`? Do you need to skip consecutive identical values?).
   - Empty arrays or arrays of size $\le 2$.

---

## 📋 Problem Template (Copy for new problems)

```markdown
## [Problem Name] (LC #xxx)
- **Problem**: <1-line summary>
- **Approaches**:
  | Approach | Time | Space | Key Idea |
  | :--- | :--- | :--- | :--- |
- **Optimal Intuition**: <1-2 bullet points>
- **Code**: <concise snippet>
- **Gotchas / Follow-ups**: <edge cases or variations>
```

---

## 1. Next Permutation (LC 31)

- **Problem**: Rearrange numbers into the lexicographically next greater permutation. If no greater permutation is possible, rearrange into ascending order (lowest permutation). Must be done in-place with $O(1)$ extra memory.

### Approaches Comparison

| Approach | Time | Space | Key Takeaway |
| :--- | :--- | :--- | :--- |
| **Brute Force** | $O(N! \cdot N)$ | $O(N!)$ | Generate all permutations, sort lexicographically, find the next one $\implies$ TLE & OOM. |
| **Single Pass + Reverse** *(Optimal)* | $O(N)$ | $O(1)$ | Find rightmost dip (pivot), swap with next greater successor, reverse the descending tail. |

### 💡 Optimal Intuition
- **Core Concept**: To get the *minimally larger* permutation, modify the suffix as far to the right as possible. A suffix that is monotonically decreasing (`5 -> 4 -> 3 -> 1`) is already at its maximum possible permutation and cannot be made larger without altering the element preceding it.
- **Algorithm (3 Steps)**:
  1. **Find Pivot (`i`)**: Scan right-to-left for the first index where `nums[i] < nums[i + 1]`.
     - *Edge case*: If no such `i` exists (array is entirely descending, e.g. `[3, 2, 1]`), reverse the whole array and return.
  2. **Find Successor (`j`) & Swap**: Scan right-to-left to find the first element where `nums[j] > nums[i]`. Swap `nums[i]` and `nums[j]`.
  3. **Reverse Suffix**: The suffix from `i + 1` to `end` is still sorted in descending order. Reverse it in-place with two pointers (`left = i + 1, right = n - 1`) to turn it into ascending order (the smallest possible suffix).

### 💻 Code

```cpp
void nextPermutation(vector<int>& nums) {
    int n = nums.size();
    int i = n - 2;

    // Step 1: Find first dip from right
    while (i >= 0 && nums[i] >= nums[i + 1]) {
        i--;
    }

    // Step 2: Find next greater element and swap
    if (i >= 0) {
        int j = n - 1;
        while (nums[j] <= nums[i]) {
            j--;
        }
        swap(nums[i], nums[j]);
    }

    // Step 3: Reverse the suffix to make it smallest (ascending)
    reverse(nums.begin() + i + 1, nums.end());
}
```

### ⚠️ Gotchas & Follow-ups
- **Duplicates Trap**: Use `>=` and `<=` in while loops (`nums[i] >= nums[i + 1]` and `nums[j] <= nums[i]`). Strict inequalities will fail on inputs with duplicates like `[1, 5, 1]`.
- **Follow-up (LC 556 - Next Greater Element III)**: Same logic applied to the digits of a 32-bit integer (watch out for 32-bit signed integer overflow).
- **Follow-up (LC 1053 - Previous Permutation With One Swap)**: Reverse logic: find first ascending step from right, swap with largest smaller element.

---

## 2. Trapping Rain Water (LC 42)

- **Problem**: Given $n$ non-negative integers representing an elevation map where width of each bar is 1, compute how much water it can trap after raining.

### Approaches Comparison

| Approach | Time | Space | Key Takeaway |
| :--- | :--- | :--- | :--- |
| **Brute Force** | $O(N^2)$ | $O(1)$ | For each index, iterate left and right to find maximum walls. |
| **Prefix & Suffix Arrays** | $O(N)$ | $O(N)$ | Precompute `left_max[i]` and `right_max[i]`; water = $\min(\text{left\_max}, \text{right\_max}) - \text{height}[i]$. |
| **Two Pointers** *(Optimal)* | $O(N)$ | $O(1)$ | Converging pointers: process from the side with the smaller bounding wall. |
| **Monotonic Stack** | $O(N)$ | $O(N)$ | Computes water horizontally (layer by layer) instead of vertical columns. |

### 💡 Optimal Intuition (Two Pointers)
- **Bottleneck Rule**: The water trapped above column `i` is strictly governed by:
  $$\text{Water}[i] = \max(0, \min(\text{left\_max}, \text{right\_max}) - \text{height}[i])$$
- **Why Two Pointers Eliminates $O(N)$ Space**:
  - Place `left = 0`, `right = n - 1`, tracking running `left_max` and `right_max`.
  - If `height[left] <= height[right]`:
    - We know for a fact that `left_max <= height[right] <= right_max`.
    - Because the right wall is already taller than or equal to `left_max`, the **true bottleneck for `left` is guaranteed to be `left_max`** (unseen inner bars can only make the right wall taller, never shorter than `height[right]`).
    - Hence, water at `left` depends *only* on `left_max`. We calculate it and advance `left++`.
  - Else (`height[left] > height[right]`):
    - By symmetric logic, `right_max` is guaranteed to be the limiting bottleneck. Process and advance `right--`.

### 💻 Code

```cpp
int trap(vector<int>& height) {
    int left = 0, right = height.size() - 1;
    int leftMax = 0, rightMax = 0;
    int trappedWater = 0;

    while (left < right) {
        if (height[left] <= height[right]) {
            if (height[left] >= leftMax) {
                leftMax = height[left];
            } else {
                trappedWater += leftMax - height[left];
            }
            left++;
        } else {
            if (height[right] >= rightMax) {
                rightMax = height[right];
            } else {
                trappedWater += rightMax - height[right];
            }
            right--;
        }
    }
    return trappedWater;
}
```

### ⚠️ Gotchas & Follow-ups
- **No Water on Peaks**: When `height[left] >= leftMax`, the current bar is a new peak—it cannot hold water above itself; it only updates `leftMax`.
- **Related (LC 11 - Container With Most Water)**: In LC 11, area is width $\times \min(h[L], h[R])$. Moving the taller wall can never increase area; moving the shorter wall is the only hope of finding a larger area.
- **Follow-up (LC 407 - Trapping Rain Water II)**: 3D version on a matrix—cannot use simple two pointers; requires Min-Heap / PriorityQueue starting from matrix borders (Dijkstra-style BFS).

---