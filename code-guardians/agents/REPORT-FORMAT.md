# Report format for every agent that looks for problems

Write one JSON file in exactly this form, because a script reads it:

```json
{
  "chapter": "the agent id from your task",
  "summary": "one or two plain paragraphs, see below",
  "principles": [
    {"id": "P1", "principle": "the rule in your own words", "page": 536, "quote": "exact words, at most 15", "result": "FOLLOWED", "evidence": "src/a.py:12, why"}
  ],
  "findings": [
    {
      "title": "the shortcoming in one plain sentence",
      "file": "src/a.py", "start_line": 10, "end_line": 14,
      "code": "the exact lines copied from the file, at most 10",
      "principle": "P1",
      "what_goes_wrong": "the exact steps or input, and the bad result",
      "level": "High",
      "explain": "a paragraph for the report, see below",
      "fix": "how to solve it, in plain sentences",
      "fix_steps": ["exact step for the person or agent who makes the change", "..."],
      "how_to_confirm": "a test that fails now and passes when it is fixed"
    }
  ],
  "outside": [],
  "files_read": ["src/a.py"],
  "files_read_in_part": [],
  "sections_skipped": [],
  "limits": "anything that stopped you from checking properly"
}
```

- `summary` is printed in your column of the report, for a reader who is not a programmer. Write 60 to 150 words in full sentences: what you looked at, what you care about and why that matters for this software, and what the code already does well. Explain any technical word you need. Don't mention your findings, because they are checked first and may be dropped, and use no file paths or lists.
- `explain` is printed too. Write one paragraph of 60 to 150 words, the way you would explain it to the owner of the business: what the code does now, how that goes wrong, and what it means for the users or the business. Use full sentences and everyday words, and no lists, code or line numbers.
- `fix` says how to solve it in the same way, in at least two sentences.
- `fix_steps` goes into a prompt that someone will use without you, so be exact: name the functions, the statements, the conditions, and what must stay the same. Give the smallest change that solves the problem, and make sure it doesn't cause a new one.
- Write `title`, `what_goes_wrong`, `how_to_confirm` and `limits` in full, clear sentences too.
- `file` is relative to the code folder. `code` is one unbroken block of lines from it.
- `files_read` holds only files you read from the first line to the last. The review uses it to find files nobody has read, so a file listed there by mistake is never looked at again. Put the rest in `files_read_in_part`.
- Report the same mistake once for each place where it needs its own fix. If one fix solves all places, report it once and name the other places in `what_goes_wrong`.
- `findings`, `outside` and the other lists may be empty.

Levels:
- `Critical`: in normal use, data, money or private information can be lost, damaged or exposed
- `High`: a realistic situation gives a wrong result or stops an important function
- `Medium`: fails only under heavy load or unusual input
- `Low`: works today, but makes mistakes or future changes harder

## Check your own report

Run the validate command from your task. It checks the form, looks up every quote on its page and every piece of code in its file, and names the chapter sections you said nothing about. Correct what it reports by going back to the book or the code, and run it until it says VALID. If a quote or a piece of code can't be found, the point it supports may be wrong, so check the point again as well.

Answer your task with `valid` (what the command said), the number of findings including `outside`, and a short note on anything that limited you.
