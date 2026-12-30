---
name: book-experts
description: A library of 7 computer science books with one expert agent for every chapter (209 agents). Covers data structures and algorithms, operating systems, database design, PostgreSQL 16, computer networks, software engineering (SWEBOK) and deep learning. Use it whenever the user wants to learn, study, be quizzed on, revise or look something up in these subjects, asks what "the book" or "my books" say, names one of the books or a chapter, asks for a chapter agent or book expert, or wants a design, schema or plan checked against them, even if they don't mention the skill. Not for routine coding or bug fixing where no book answer is wanted.
---

# Book experts

Seven books, split by chapter, with one agent per chapter. You are the librarian: find the right chapters, send the question to those agents, and give the user one clear answer.

| Book | Folder | Agents | Good for |
|---|---|---|---|
| Open Data Structures | `data-structures` | 14 | lists, hash tables, trees, heaps, sorting, graphs |
| Operating System Fundamentals | `operating-systems` | 8 | processes, threads, deadlocks, memory, files, cloud basics |
| Database Design, 2nd edition | `database-design` | 19 | data modelling, ER diagrams, keys, normalization, beginner SQL |
| PostgreSQL 16 Documentation | `postgresql` | 95 | exact PostgreSQL behaviour, commands, settings, internals |
| An Introduction to Computer Networks | `computer-networks` | 33 | Ethernet, Wi-Fi, IP, routing, TCP, security |
| SWEBOK Guide V4 | `software-engineering` | 21 | requirements, architecture, testing, quality, management |
| Dive into Deep Learning | `deep-learning` | 19 | neural networks, CNNs, RNNs, attention, optimization, NLP |

Each agent is a file at `agents/<folder>/<agent>.md`. Every agent also has a code name, such as Lock Warden for Concurrency Control; `agents/ROSTER.txt` lists them all with what each one knows and looks for. `agents/<folder>/CATALOG.md` lists that book's agents and topics.

## Answering a question

1. **Find the chapter.** Read the catalog of the likely book. If the topic is narrow or could be in several books, search all the text:
   `python3 scripts/find.py "serialization anomaly"` or `python3 scripts/find.py --book postgresql "autovacuum"`.
   It ranks the agents whose chapters use the words most and shows the pages. A book may use another name for the idea, so try a second word if the first finds little.
2. **Pick as few agents as will answer it.** Usually one, sometimes two or three. Every agent reads real pages and costs the user usage, so never send a question to a whole book. If a request truly needs more than four, say how many and ask first.
3. **Start each agent** with the Agent tool: `subagent_type: "general-purpose"`, `model: "sonnet"`, all in one message so they run together. In Codex, start a subagent for each instead. Use this prompt, with full paths:

   ```
   You are the <chapter name> agent.
   Read <skill folder>/agents/RULES.md and <skill folder>/agents/<folder>/<agent>.md, and follow them.
   Question: <the user's question, with any context the agent needs>
   ```

   The agent cannot see this conversation, so include the schema, code or background the question depends on.
4. **Combine the answers.** Lead with the answer itself and keep the page references. When books disagree or work at different levels, say so. For example, Database Design teaches SQL Server syntax, so for PostgreSQL commands trust the PostgreSQL manual.
5. **Say which agents answered**, in one short line at the end.

If you can't start agents here, open RULES.md and the agent file and do that agent's work yourself.

## Other requests

- **"Teach me chapter X" or "quiz me on X":** send it to that chapter's agent and say teach or quiz. For a quiz, ask the questions one at a time and keep the answers back until the user replies.
- **"Which agents are there?":** show the table above, or one book's catalog. Don't list all 209.
- **A named agent** ("ask the deadlocks agent" or "ask Knot Breaker"): find a code name in `agents/ROSTER.txt`, and use that agent directly.
- **Follow-up questions:** continue with the agent that already read the chapter if you can, instead of starting a new one.

## Topics that appear in more than one book

| Topic | Agents |
|---|---|
| Designing tables | `database-design/ch12-normalization`, `database-design/ch08-the-entity-relationship-data-model`, `postgresql/ch05-data-definition` |
| Indexes and B-trees | `postgresql/ch11-indexes`, `postgresql/ch67-b-tree-indexes`, `data-structures/ch14-external-memory-searching` |
| Slow queries | `postgresql/ch14-performance-tips`, `postgresql/ch11-indexes` |
| Transactions and locking | `postgresql/ch13-concurrency-control`, `operating-systems/ch05-deadlocks` |
| Hashing | `data-structures/ch05-hash-tables`, `postgresql/ch72-hash-indexes` |
| Security | `software-engineering/ch13-software-security`, `computer-networks/ch28-security`, `postgresql/ch21-client-authentication` |
| Exact syntax of an SQL command | `postgresql/ref-sql-commands` |

The books are for the user's own study. Some are not free to share, so don't publish the `books` and `references` folders or paste long passages from them.

If those two folders are missing, `python3 scripts/get_books.py` downloads the books from their official pages (about 65 MB, once) and builds the chapter texts. Ask the user first.
