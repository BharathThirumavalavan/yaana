# Brain

A small program that learns how you work from your Claude Code conversations and tells your AI assistant. It learns by itself:
nothing waits for you to confirm it. It keeps three things:

- **About you**: short statements about how you like to work.
- **Your words**: what you mean by words you use in your own sense.
- **Project facts**: short dated sentences about each project's goals, limits, decisions and current state, found by searching.

## When something is used

Each memory counts the conversations it showed in. One plain statement of yours makes it 90% sure. Clear signs need three
conversations (55, 80, 91) and hints need four (45, 70, 83, 91). At 90% your assistant is told. Below that it is kept as
"still learning", and not told. Something that contradicts it lowers it, and a newer plain statement replaces it. A word with
two possible meanings is used only when one is clearly ahead. **Wrong**, on any memory, removes it for good.

## Start

It needs Python 3.12 or newer and nothing else.
```
python brain.py setup      # once: adds /init-brain to Claude Code, and app.json so other programs can find Brain
python brain.py open       # the page, also opened by /init-brain; it stops after 15 unused minutes
python brain.py status     # what is stored and where
```
`setup --command-only` adds just the command, and `setup --undo` removes both. On the page, **Read new conversations** starts the
learning. Afterwards it may ask one or two questions; skip them and later conversations settle it.

## Attach it to your assistant

This is a separate choice. Open the page, choose **Assistant**, and run the line it shows once in a terminal:
```
claude mcp add --scope user brain -- <python> <this folder>/brain.py mcp
```
The assistant can then read what is in use, search and save project facts, and note hints about you. Hints alone never reach
90%: at least one sign must come from your own messages or your click. This guards against mistakes, not against a
program that runs as you and changes Brain's files. `mcp --no-instructions` is for a program that already uses the text from `context`.

## Where your data lives

In one SQLite database, `brain.db`, in the folder `.brain` in your home folder or the one named in `BRAIN_HOME`. It holds short
statements and dates, never your messages. JSON files of an older Brain are moved in once and stay as a backup. **Erase
everything** on the page deletes all of it.

## What leaves the computer

Brain sends nothing by itself. Your assistant passes what it is told to the company that runs it. **Read new conversations** sends the
text of up to 20 conversations, after secrets and personal details are taken out, to Anthropic through your own Claude Code.

## What is refused, and what is not caught

Brain refuses passwords, keys, email addresses, long numbers, paths and account names on this computer, text over 200
characters, and words about a person's health, beliefs, money, mood or character. Being word patterns, this cannot catch other
people's names, a secret that looks like ordinary words, a sensitive remark in other words or another language, or something you marked
Wrong that comes back in clearly different words. It also refuses some harmless sentences. To run the tests: `python -m unittest`.
The fonts in `page/fonts` are under the SIL Open Font License, which is beside them.
