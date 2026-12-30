# Code Guardians

A code review skill for Claude Code. 209 named agents, one for every chapter of 7 computer science books, check a code folder against their chapter. Captains and special agents then look for what was missed. Every problem is judged by independent checkers and shown by running it in a copy of the code, and its fix is tested there. The reviewed code itself is never changed.

The result is two PDFs with one column per agent: one explains the problems in plain paragraphs, the other explains how to fix them, with a detailed prompt for each.

## What is in here

| Folder | What it is |
|---|---|
| `code-guardians` | The review skill: instructions, agent roles, workflows, the script, and rules learned so far |
| `book-experts` | The 209 chapter agents and their code names (`agents/ROSTER.txt`), which the review needs |

## What is not in here

The seven books and their chapter texts (`book-experts/books` and `book-experts/references`) are left out, because some of them are not free to share. **The review does not start without them.** Keep your own copy of those two folders and put them back when you install the skill on another computer.

The books: Open Data Structures, Operating System Fundamentals, Database Design (2nd edition), PostgreSQL 16 Documentation, An Introduction to Computer Networks, SWEBOK Guide V4, Dive into Deep Learning.

## Install

1. Copy `code-guardians` and `book-experts` into `~/.claude/skills/`, next to each other.
2. Put your copy of `books` and `references` inside `~/.claude/skills/book-experts/`.
3. In Claude Code, type `/code-guardians` and name the code folder.

It needs Python 3.9 or newer, and an installed browser such as Chrome to make the PDFs.

## Before you start a review

A full review calls several hundred agents. It takes many hours and can reach the usage limit of a plan; it then continues later from where it stopped. It cannot promise to find every problem.
