---
title: Data Structures and Complexity
slug: data-structures
tags: data-structures, complexity, algorithms
---

# Complexity analysis

Big O notation is a way of describing how the cost of an algorithm grows as its input size grows, ignoring constant factors. Time complexity is the number of basic operations an algorithm performs as a function of input size, and space complexity is the extra memory it needs. Constant time, written O(1), means the cost does not depend on the input size at all, as with indexing an array. Linear time, written O(n), means the cost grows in proportion to the input, as with scanning a list once. Logarithmic time, written O(log n), means each step discards a fixed fraction of the remaining input, which is why binary search stays fast on huge inputs. Quadratic time, written O(n squared), usually comes from a loop nested inside another loop and becomes unusable well before a million items. Amortised complexity is the average cost per operation across a long sequence of operations, which is why appending to a dynamic array counts as constant time despite occasional resizes.

# Linear structures

An array is a block of contiguous memory holding elements of the same size, which gives constant-time access by index. A linked list is a chain of nodes where each node stores a value and a pointer to the next node, so insertion at a known position is cheap but access by index requires walking the chain. A stack is a last-in first-out collection with push and pop operations, and it is the structure behind function call frames and undo features. A queue is a first-in first-out collection with enqueue and dequeue operations, and it models waiting lines and task pipelines. A hash table is a structure that maps keys to values by hashing the key to a bucket index, giving constant-time average lookup and insertion. A hash collision is what happens when two different keys hash to the same bucket, and it is handled by chaining entries or probing for another slot.

# Trees and graphs

A tree is a hierarchical structure of nodes in which every node except the root has exactly one parent and there are no cycles. A binary search tree is a tree where each node's left subtree holds smaller keys and the right subtree holds larger keys, giving logarithmic search when the tree stays balanced. A balanced tree is one whose height stays proportional to the logarithm of the node count, which is what keeps its operations fast in the worst case. A heap is a tree that keeps the smallest or largest element at the root, and it is the usual implementation of a priority queue. A graph is a set of vertices connected by edges, and it models networks such as prerequisites, roads, or social links. A directed acyclic graph is a graph whose edges have direction and which contains no cycles, which is exactly the shape of a learning roadmap with prerequisites.

# Traversal and search

Traversal means visiting every node of a structure in a defined order. Breadth-first search explores a graph level by level using a queue, so it finds the shortest path in an unweighted graph. Depth-first search explores as far as possible along one branch before backtracking, and it is naturally expressed with recursion or an explicit stack. The difference between BFS and DFS is the order of exploration: BFS uses a queue and expands the nearest nodes first, while DFS uses a stack and dives deep first. A topological sort is an ordering of a directed acyclic graph in which every node appears before all the nodes that depend on it, which is how a roadmap decides what can be studied next. Cycle detection is the check that no node can reach itself along directed edges, and a graph that fails it cannot be topologically sorted at all.
