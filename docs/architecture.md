# Architecture

Yaana is Python's standard library, one SQLite database, and a page served on your own computer. It has no dependencies.

```
yaana.py               starts it; other programs and the installed command point here
yaana/
  cli.py               the commands
  terminal.py          what the terminal shows, and the menu
  files.py             the data folder, locks, and saving a file safely
  learning/            conversations in, memories out
    sources.py         finds the conversations of Claude Code and ai_sloth, and cleans the text
    extract.py         asks Claude what a piece shows, and checks the answer
    align.py           the second question: is it shown, which type, and is it a known memory
    confirm.py         the last look at what just became a fact
    reading.py         one reading, from start to end
    journal.py         checkpoints and history
    background.py      reading by itself when a session starts
  memory/              what is known
    store.py           memories, confidence, search, and the text for the assistant
    schema.py          the tables, and upgrading them
    old_files.py       takes in the JSON files used before the database
    check.py           what may not be kept: secrets, personal details
    wording.py         whether two sentences say the same
    repository.py      which project a folder belongs to
    memory_map.py      the picture on the page
  assistant/           ways in for Claude Code
    tools.py           the tool server (MCP)
    command_file.py    the yaana command and /init-yaana
  web/
    page.py            the page's server
    static/            the page itself, and its fonts
tests/                 one file for each part
docs/                  these documents
```

## From a conversation to the assistant

1. `sources` finds conversations with something unread, and takes out pasted and private parts.
2. `extract` sends a piece to `claude -p`, which has no tools and saves no session. It checks each item in the answer.
3. `align` asks a second time, only about what was found: does the message show it, which type is it, and is it a known memory.
4. `store` adds the item as a sign for a new or known memory, and works out the confidence again.
5. `journal` saves the checkpoint in the same transaction, so a piece is either fully saved or read again.
6. `confirm` checks what just became a fact against all its messages, and against others of the user's.
7. `store.context_text` is what the assistant is told: only facts, and those of one project only in that project. `is_settled` and `scope_of` decide.

## Rules that hold it together

| Rule | Why |
|---|---|
| Confidence is worked out in code from the signs, never by the model | The same signs always give the same number |
| Every change to the memories goes through `store.changing()` | It writes the history and keeps the change whole |
| Every reading goes through `reading.run()` | The terminal, the page and the background share one lock and one checkpoint |
| Text is checked by `check` before it is saved, whoever sends it | A tool or an import file cannot get around it |
| `yaana.py`, `app.json` and the answers of `context` stay as they are | Installed commands and other programs depend on them |
| Looking never makes a file | An unused Yaana leaves nothing behind |

## The database

| Table | Holds |
|---|---|
| `memories` | Statements, words, actions and project facts, and your answer to each |
| `sightings` | Which conversation showed a memory, when, and how clearly |
| `days` | On which days a memory showed, and in which project |
| `topics` | One to three topics for a memory, for the map |
| `projects` | The projects facts belong to, and which of them are joined |
| `conversations` | How far each conversation was read |
| `readings`, `events` | The history |

A change to the tables raises `VERSION` in `schema.py` and needs a step in `upgrade`, which copies the database first.
