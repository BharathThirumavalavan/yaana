# Privacy

## What is kept

Everything is in one SQLite database, `yaana.db`, in `~/.yaana` or the folder named in `YAANA_HOME`. It holds short statements,
dates, project names and how far each conversation was read. It never holds your messages.

**Erase everything** on the page deletes all of it, including the copies made before an upgrade.

## What leaves the computer

| When | What is sent, and to whom |
|---|---|
| You run `yaana read`, or press **Read new conversations** | The text of every unread conversation, also those in ai_sloth, to Anthropic through your own Claude Code |
| Background reading is on | The same, each time a Claude Code session starts |
| Yaana is attached to an assistant | What is in use, to the company that runs that assistant |

Nothing else is sent. The page is only reachable from your own computer.

Before a reading, Yaana takes out pasted text, code blocks, and the secrets and personal details it recognises.

## What is refused

Yaana does not keep passwords, keys, email addresses, long numbers, paths, or the account names on your computer. It also
refuses words about a person's health, beliefs, money, mood or character, and text over 200 characters.

## What it cannot catch

These checks look for patterns of words. They miss:

- other people's names
- a secret that looks like ordinary words
- a sensitive remark in other words, or in another language

They also refuse some harmless sentences.

The limits on what an assistant may note guard against mistakes. They do not guard against a program that runs as you and
changes Yaana's files.
