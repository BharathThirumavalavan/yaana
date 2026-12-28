# Yaana

Yaana learns how you work from your Claude Code conversations and tells your AI assistant, so you do not have to repeat
yourself. It learns by itself: nothing waits for you to confirm it. The name is from the Tamil word for knowledge.

| It keeps | Example |
|---|---|
| **About you**: what you ask for, how you find faults, how you like to see things, how to explain things to you | "Prefers short answers" |
| **Actions**: how you want the work done in one project, told only there | "Plan before writing code" |
| **Your words**: what you mean by words you use in your own sense | "shelved": set aside for later, do not work on it now |
| **Project facts**: dated goals, limits, decisions and current state | "Logs expire after 7 days; error logs never do" |

It never keeps your messages. Something becomes a fact once it showed on 3 different days in one project. What is about you
becomes true in every project once it shows in another one too. [How it decides](docs/how-it-learns.md)

## Install

You need Python 3.12 or newer and [Claude Code](https://claude.com/claude-code), on Windows or Linux. There is nothing else to install.

```
git clone https://github.com/BharathThirumavalavan/yaana.git
cd yaana
python yaana.py setup
```

Setup adds the `yaana` command and `/init-yaana` for Claude Code. Keep the folder where it is, because both point to it. If
you move it, run setup again.

## Use

1. **Read your conversations.** `yaana read` says how many it will send to Claude, and asks once before it starts.
2. **See what it learned.** `yaana list` in the terminal, or `yaana open` for a page with a map.
3. **Remove what is wrong.** `yaana wrong <number>`; `yaana undo` takes that back.
4. **Attach it to Claude Code**, so that it is told what is in use. [How to attach it](docs/connect.md)

`yaana` alone opens a menu. [All commands](docs/commands.md)

## Privacy

What Yaana learned stays in one database on your computer. Reading sends the text of your conversations to Anthropic through your
own Claude Code, after secrets and personal details it recognises are taken out. It cannot recognise all of them.
[What is kept, sent and refused](docs/privacy.md)

## Documents

| Document | For |
|---|---|
| [Commands](docs/commands.md) | Every command, and the import file |
| [How it learns](docs/how-it-learns.md) | What it looks for, and when something is used |
| [Connect](docs/connect.md) | Claude Code, and other programs |
| [Privacy](docs/privacy.md) | What is kept, sent and refused |
| [Architecture](docs/architecture.md) | How the code fits together |
| [Contributing](CONTRIBUTING.md) | Running the tests, and the rules for a change |
| [Changelog](CHANGELOG.md) | What changed |
