# Code Guardians

<p align="center"><img src="images/code-guardians.png" width="480" alt="A shield made of 209 small guardians in seven team colours, all looking at a red bug in a line of code. Text: 209 agents check your code. They find the bugs and test the fixes."></p>

A code review skill for **Claude Code** and **Codex**. 209 named agents, one for every chapter of 7 computer science books, check your code against their chapter. Captains and special agents then look for what was missed. Every problem is judged by independent checkers and shown by running it in a copy of your code, and its fix is tested there. Your own code is never changed.

You get two PDFs with one column per agent: one explains the problems in plain paragraphs, the other explains how to fix them, with a detailed prompt for each.

## Install

Copy this into Claude Code or Codex:

```text
Install the skill from https://github.com/HafeezUrbino123/code-guardians by following the install steps in its README.
```

Or do it yourself in a terminal:

```bash
git clone https://github.com/HafeezUrbino123/code-guardians.git
cd code-guardians
python3 install.py --for claude
```

Use `--for codex` for Codex, or `--for both`. Then start a new session.

| | Claude Code | Codex |
|---|---|---|
| Installed in | `~/.claude/skills` | `~/.agents/skills` |
| Start a review | `/code-guardians path/to/your/code` | `$code-guardians path/to/your/code` |

### Install steps for an AI assistant

1. Tell the user that this installs two skill folders and downloads seven books (about 65 MB) from their official pages. Asking you to install it from this page counts as a yes to that.
2. Clone this repository into a temporary folder.
3. Run `python3 install.py --for claude` if you are Claude Code, or `--for codex` if you are Codex. It needs internet access and permission to write in the folder in the table above. Don't copy the folders by hand, because the skill does not start without the books.
4. Success ends with `Installed.` If a book fails, run the same command again. If it still fails, give the user the link it printed; they can download that PDF in a browser, and you run the command again with `--from <folder with the PDF>`.
5. Tell the user to start a new session. Don't start a review now.

### What you need

- Python 3.9 or newer, on macOS or Linux. It was tested on macOS. On Windows, use WSL; this has not been tested.
- Chrome or a similar browser, to make the PDFs.
- Optional: `pdftotext` (`brew install poppler` or `apt install poppler-utils`), which reads the books more accurately. Without it, the installer uses `pypdf` in a temporary folder.

## Before you start a review

**A full review is big.** It calls several hundred agents, takes many hours, and can reach the usage limit of your plan or cost a lot if you pay per use. It asks you first, and it can continue later from where it stopped. For a first try, choose a small team or a few agents, for example: `/code-guardians path/to/code, only The Engine Room` (8 agents).

The agents run your project's code and tests in copies on your computer, so only review code that you trust.

It cannot promise to find every problem. In our own test, on a small shop with 24 planted mistakes, 8 chapter agents and the special agents found all 24, using about 14 million tokens. A full run with all 209 agents has not been tested yet.

That test was done in Claude Code. In Codex, the first stages were tested with one agent; the later stages (checking, proving and the PDFs) have not been tested there yet.

## The teams

| Team | Book | Agents |
|---|---|---|
| The Builders | Open Data Structures | 14 |
| The Engine Room | Operating System Fundamentals | 8 |
| The Architects | Database Design | 19 |
| The Vault Keepers | PostgreSQL 16 Documentation | 95 |
| The Messengers | An Introduction to Computer Networks | 33 |
| The Masters | SWEBOK Guide V4 | 21 |
| The Minds | Dive into Deep Learning | 19 |

`book-experts/agents/ROSTER.txt` lists every agent, what its chapter teaches, and what it looks for. You can also ask one agent a question: "ask Lock Warden how to stop double bookings".

## The books

The books are **not** in this repository. The installer downloads each one from its official page, for your own use, and checks that it is the right edition. All credit for them belongs to their authors.

| Book | Authors | Licence |
|---|---|---|
| [Open Data Structures](https://opendatastructures.org/) | Pat Morin | CC BY |
| [Operating System Fundamentals](https://alg.manifoldapp.org/projects/operating-system-fundamentals) | Umar Khokhar, Binh Tran | CC BY 4.0 |
| [Database Design, 2nd edition](https://ecampusontario.pressbooks.pub/databasedesign02/) | Adrienne Watt, Nelson Eng | CC BY 4.0 |
| [PostgreSQL 16 Documentation](https://www.postgresql.org/docs/16/) | The PostgreSQL Global Development Group | PostgreSQL License |
| [An Introduction to Computer Networks](https://intronetworks.cs.luc.edu/) | Peter L. Dordal | CC BY-NC-ND |
| [SWEBOK Guide V4](https://www.computer.org/education/bodies-of-knowledge/software-engineering) | IEEE Computer Society | © IEEE, personal and educational use |
| [Dive into Deep Learning](https://d2l.ai/) | Aston Zhang, Zachary C. Lipton, Mu Li, Alexander J. Smola | CC BY-SA 4.0 |

The authors and publishers of these books have no part in this project. The rules in `code-guardians/checklists` contain short quotes with page numbers.

## Update or remove

To update, get the newest version of this repository and run the install command again. It keeps the books and the rules learned in your own reviews. To remove it, delete the folders `code-guardians` and `book-experts` from the skills folder.

## Licence

Our own work in this repository is under the [MIT licence](LICENSE): you may use, change and share it, also in paid work, if you keep the copyright and licence notice. The licence does not cover the seven books or the short quotes from them, which stay under their own terms (see [The books](#the-books)).
