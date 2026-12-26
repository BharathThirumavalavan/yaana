# Yaana

The name is from the Tamil word for knowledge.

A small program that learns how you work from your Claude Code conversations and tells your AI assistant. It learns by itself:
nothing waits for you to confirm it. It keeps three things:

- **About you**: short statements about how you like to work.
- **Ways of working**: how you want the work done in one project, such as planning, testing and commits. Told only in that project.
- **Your words**: what you mean by words you use in your own sense.
- **Project facts**: short dated sentences about each project's goals, limits, decisions and current state, found by searching.

## When something is used

Each memory counts the conversations it showed in. One plain fact, or a wish with a word like "always", makes it 90% sure. Any other wish may be for one task, so it takes a second conversation (70, 91). Leaving out a safeguard for one task ("skip the tests here, merge it right away") is never kept, unless you say it as a rule for the project. Clear signs need three
conversations (55, 80, 91) and hints need four (45, 70, 83, 91). At 90% your assistant is told. Below that it is kept as
"still learning", and not told. Something that contradicts it lowers it, and a newer plain statement replaces it. A word with
two possible meanings is used only when one is clearly ahead. **Wrong**, on any memory, removes it for good.

## Start

It needs Python 3.12 or newer and nothing else, on Windows or Linux.
```
python yaana.py setup      # once: adds the yaana command, /init-yaana, and app.json so other programs can find Yaana
yaana                      # how much it knows, how far it has read, and a menu
```
| Command | What it does |
|---|---|
| `yaana read` | Reads every unread conversation, oldest first. Ctrl+C pauses, and the next start goes on from there |
| `yaana background on` | Does the same by itself, each time a Claude Code session starts. Off until you turn it on; `yaana background off` ends it |
| `yaana list` | What it knows, with a number for each, and what it is still learning |
| `yaana wrong <number>`, `yaana undo` | Removes one for good, and takes that back |
| `yaana history` | What happened when |
| `yaana open` | The page with the map; it stops after 15 unused minutes |
| `yaana status` | What is stored and where |

The first reading says how many conversations go to Claude and asks once. Afterwards Yaana may ask one or two questions; skip
them and later conversations settle it. `yaana setup --undo` removes what setup added, and never a file you changed.

## Attach it to your assistant

This is a separate choice. Open the page, choose **Assistant**, and run the line it shows once in a terminal:
```
claude mcp add --scope user yaana -- <python> <this folder>/yaana.py mcp
```
The assistant can then read what is in use, search and save project facts, and note hints about you. Hints alone never reach
90%: at least one sign must come from your own messages or your click. This guards against mistakes, not against a
program that runs as you and changes Yaana's files. `mcp --no-instructions` is for a program that already uses the text from `context`.

## Where your data lives

In one SQLite database, `yaana.db`, in the folder `.yaana` in your home folder or the one named in `YAANA_HOME`. It holds short
statements and dates, never your messages. It also keeps how far each
conversation was read. An older database is copied to `yaana-before-version-2.db` before it is changed, and JSON files of a still older Yaana
are moved in once and kept in `before-database`. **Erase
everything** on the page deletes all of it.

## What leaves the computer

Yaana sends nothing by itself unless you turn on background reading, which does what `yaana read` does. Your assistant passes what it is told to the company that runs it. **Read new conversations** and
`yaana read` send the text of every unread conversation, after secrets and personal details are taken out, to Anthropic through your own Claude Code.

## What is refused, and what is not caught

Yaana refuses passwords, keys, email addresses, long numbers, paths and account names on this computer, text over 200
characters, and words about a person's health, beliefs, money, mood or character. Being word patterns, this cannot catch other
people's names, a secret that looks like ordinary words, a sensitive remark in other words or another language, or something you marked
Wrong that comes back in clearly different words. It also refuses some harmless sentences. To run the tests: `python -m unittest`, or all at once
with `sh run_tests.sh python`.
The fonts in `page/fonts` are under the SIL Open Font License, which is beside them.
