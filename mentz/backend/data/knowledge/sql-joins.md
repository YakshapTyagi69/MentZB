---
title: SQL Joins
slug: sql-joins
tags: sql-joins, relational-model, queries
---

# The relational model

A relational database is a store that keeps data in tables of rows and columns with declared types. A primary key is a column or set of columns that uniquely identifies every row in a table, so no two rows share the same value. A foreign key is a column that references the primary key of another table, and it is how relationships between tables are recorded. Normalisation means splitting data across several tables so that each fact is stored exactly once, which prevents contradictory duplicates. Because normalisation spreads related facts across tables, most useful queries must recombine those tables again, and that recombination is the job of a join.

# Inner joins

A join is an operation that combines rows from two tables based on a condition, producing a single result set. An inner join returns only the row pairs where the join condition is true in both tables, so unmatched rows on either side disappear from the result. The condition is written with the `ON` keyword, as in `SELECT o.id, c.name FROM orders o INNER JOIN customers c ON o.customer_id = c.id`. The keyword `JOIN` on its own means an inner join, because inner is the default join type in standard SQL. Joining on a foreign key to a primary key is the most common case, and it is the one that reads most naturally.

# Outer joins

An outer join keeps rows that have no match on the other side and fills the missing columns with NULL. A left join returns every row from the left table plus the matching rows from the right table, which answers questions like customers who have never placed an order. A right join is the mirror image of a left join, keeping every row from the right table instead. A full outer join keeps unmatched rows from both tables at once, which is useful when reconciling two independent sources. A cross join returns the Cartesian product of both tables, pairing every left row with every right row, and it is almost never what you want by accident.

# Join pitfalls

Row multiplication is the effect where joining a one-to-many relationship repeats the parent row once per child row, which silently inflates sums and counts. Aggregating after such a join therefore requires either a `DISTINCT` or an aggregation performed in a subquery before the join. Putting a condition on the right table in the `WHERE` clause of a left join quietly converts it into an inner join, because NULL fails every comparison. Conditions meant to filter the optional side belong in the `ON` clause instead. A self join is a join of a table to itself using two aliases, and it answers questions such as finding each employee together with their manager. Joining on columns without an index is the usual cause of slow joins, so the join keys are the first place to add indexes.
