---
title: Git Basics
slug: git-basics
tags: git, version-control, collaboration
---

# The three areas

Git is a distributed version control system that records snapshots of a project so any earlier state can be recovered. The working tree is the directory of files you actually edit, and it is where every change starts. The staging area is a holding space that stores exactly what will go into the next commit, which lets you commit part of your work and leave the rest. The command `git add` moves changes from the working tree into the staging area, and it accepts individual paths so a commit can stay focused. A commit is an immutable snapshot of the staged content together with an author, a timestamp, a message, and a pointer to its parent. The command `git commit -m "message"` writes the staged snapshot into the repository history. The command `git status` reports which files are modified, staged, or untracked, and `git diff` shows the actual line changes.

# History and undo

The command `git log` lists commits from newest to oldest, and options such as `--oneline` and `--graph` compress that history into a readable shape. HEAD is a reference to the commit you currently have checked out, and `HEAD~1` names its parent. The command `git restore` discards changes in the working tree, while `git restore --staged` unstages a file without discarding the edit. The command `git revert` creates a new commit that undoes an earlier one, which is the safe way to undo history that others already have. The command `git reset` moves a branch pointer and can rewrite local history, so it should be avoided on branches that have been pushed and shared.

# Branching and merging

A branch is a movable pointer to a commit, so creating a branch is cheap and instant in Git. The command `git switch -c feature-x` creates a branch and checks it out, letting parallel work proceed without disturbing the main line. A merge is the operation that joins the history of two branches, and `git merge feature-x` brings the named branch into the current one. A fast-forward merge happens when the target branch has no new commits, so Git simply advances the pointer instead of creating a merge commit. A merge conflict occurs when the same lines changed differently on both branches, and Git marks the disputed region in the file for you to resolve. Resolving a conflict means editing the file to the intended content, removing the conflict markers, staging it, and completing the merge with a commit. A rebase replays your commits on top of another branch to produce a linear history, at the cost of rewriting commit identifiers.

# Remotes and review

A remote is a named reference to another copy of the repository, and `origin` is the conventional name for the one you cloned from. The command `git push` uploads local commits to the remote, and `git pull` fetches remote commits and merges them into your branch. The command `git fetch` downloads remote commits without merging, which lets you inspect incoming work before integrating it. A pull request is a request to merge one branch into another that gives teammates a place to review and comment before integration. A meaningful commit message with a short imperative summary line makes history searchable, which matters far more on a team than alone. A `.gitignore` file lists paths Git should never track, such as virtual environments, build output, and files holding secrets.
