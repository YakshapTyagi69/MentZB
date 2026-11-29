---
title: Python Basics
slug: python-basics
tags: python-basics, variables, control-flow, functions
---

# Variables and types

A variable is a name bound to an object in memory, and assignment with the equals sign creates that binding. Python is dynamically typed, which means a name can be rebound to a value of a different type at any time. The built-in scalar types are int for whole numbers, float for decimal numbers, str for text, and bool for True and False. The function `type(value)` reports the type of any object, and `isinstance(value, int)` checks membership in a type. Integers in Python have arbitrary precision, so they never overflow the way fixed-width integers do in C or Java. Strings are immutable, which means every operation that looks like it edits a string actually returns a new string object.

# Lists, tuples, dictionaries and sets

A list is an ordered, mutable sequence written with square brackets, so items can be appended, replaced, or removed after creation. A tuple is an ordered, immutable sequence written with parentheses, which makes it safe to use as a dictionary key and cheaper to copy. The difference between a list and a tuple is mutability: use a list when the collection will change, and a tuple when the collection is a fixed record. A dictionary is a mapping from unique keys to values, and lookups by key run in constant time on average. A set is an unordered collection of unique elements, and it supports fast membership tests plus union, intersection and difference operations. Indexing starts at zero, and negative indices count backwards from the end of the sequence.

# Control flow

Control flow refers to the order in which statements execute, and Python expresses it with `if`, `elif`, `else`, `for` and `while`. Indentation is significant in Python, which means the block belonging to a statement is defined purely by its leading whitespace. A `for` loop iterates over any iterable object, such as a list, a string, a dictionary, or the lazy sequence produced by `range(n)`. The `break` statement leaves the innermost loop immediately, while `continue` skips to the next iteration without leaving the loop. A list comprehension is a compact expression that builds a new list from an iterable in a single line, optionally filtering items with an `if` clause. Truthiness means that empty containers, zero, and None evaluate as false in a boolean context, while most other values evaluate as true.

# Functions and error handling

A function is a reusable block of code defined with the `def` keyword that takes parameters and returns a value. Parameters can have default values, and callers may pass arguments positionally or by keyword, which makes call sites easier to read. Scope means that names assigned inside a function are local to that function unless they are declared global or nonlocal. An exception is an object raised when an error occurs, and it propagates up the call stack until something handles it. The `try` and `except` blocks catch exceptions so the program can recover, `else` runs when no exception was raised, and `finally` always runs for cleanup. Catching a specific exception class such as ValueError is better practice than catching bare Exception, because a broad handler hides real bugs.
