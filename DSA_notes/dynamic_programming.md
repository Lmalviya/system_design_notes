problem: find longest strictly increasing subsequence

approach 1: using recursion with include / exclude logic
write brain model how to identiy or this is the time to use the include / exclude approach because it is subsequence problem 
issue with this approch it work but get Time Limit Excide because it is pure recurion without memorization
Because this is pure recursion without memoization, it recomputes the same subproblems repeatedly. The time complexity is $O(2^n)$, which will result in a Time Limit Exceeded on LeetCode for larger arrays.

approach 2: add memoziartion to the recursion where key is (index, previous_index)
$$\text{Total Time} = (\text{Total Number of Unique States}) \times (\text{Work Done Per State})$$Total Number of Unique States:What are the inputs to your function? indx and previous_indx.indx can range from 0 to N (about $N$ possibilities).previous_indx can range from -1 to N-1 (about $N$ possibilities).Therefore, the total number of unique input combinations (states) is $N \times N = \mathbf{O(N^2)}$.Work Done Per State:Inside the function, once the recursive calls return (or hit the cache), the actual work being done is just a couple of comparisons, an if statement, and a max() function, which takes $O(1)$ constant time.$$\text{Total Time} = O(N^2) \times O(1) = \mathbf{O(N^2)}$$By caching, you transform an overlapping, exploding tree into a grid of size $N \times N$ where each cell is computed only once!

apporach 3: using iteration and using previous values to calculate current value 
this is tabulation
time complexity = O(N^2)
space complexity = O(N) * 2 (only store last two rows rather the fun matrix)

approach 4: from current index to check can it be part of previous element if yes then their length + 1 and take the max of all
time complexity = O(N^2)
space complexity = O(N)
also show here how to print the longest increasing subsequence


approach 5: optimized approach using binary search
time complexity = O(N log N)
space complexity = O(N)

---

 0/1 Knapsack: explain what it is, use cases and how to identify this pattern 

brain model like if uniformity is not there can not apply greedy approach
if use recursion for this problem you have to think 3 things
1. experce in terms of index like func(i, w) where i is array index and w is remaining capacity
2. explore all possibility: use include / exclude patter with DP is possible 
3. take max of all possible answer
then discuss about time complexity: O(N*W) space: O(N*W + N(recurison))
 

 problem: coin change problem (coin can be used infinite number of times)
 approach 1: top down or bottom up approach
 approach 2: Breath first search by considering the problem as shortest-path graph traversal

---

problem: edit distance (do not change the given string also look how to increase indices for each operation, like insert element which is match to second string so increase j+1 but insertion increase the length and does not remove current charactor so i is same, (i+1, j+1) for replacement, (i+1, j) for deletion)

---
problem: best time to buy and sell stock III
approach 1: split the array into two parts for all possible comination and find the left and right array profit and sum them at last take the max of all including single array profit (no split)
time complexity: O(n^2)
space complexity: O(N)

approach 2: 
---
