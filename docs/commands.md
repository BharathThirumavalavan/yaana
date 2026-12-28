# Commands

| Command | What it does |
|---|---|
| `yaana` | How much it knows, how far it has read, and a menu |
| `yaana read [--yes]` | Reads every unread conversation, oldest first. Ctrl+C pauses, and the next start goes on from there. `--yes` skips the question before it starts |
| `yaana background [on\|off]` | Does the same by itself, each time a Claude Code session starts. Off until you turn it on. `on --yes` skips the question |
| `yaana list` | What it knows and what it is still learning, with a number for each |
| `yaana wrong <number>` | Removes one that is wrong |
| `yaana undo` | Takes the last "wrong" back |
| `yaana join <project> <into>` | Counts two projects as one, such as two folders for the same work. Give a name or a folder |
| `yaana split <project>` | Takes a join back |
| `yaana history [--all]` | What happened when |
| `yaana open` | The page with the map. It stops after 15 unused minutes |
| `yaana status` | What is stored and where |
| `yaana import <file>` | Adds statements and words from a JSON file |
| `yaana setup` | Adds the `yaana` command and `/init-yaana`, and lets other programs find Yaana |
| `yaana setup --command-only` | Only adds `/init-yaana` |
| `yaana setup --undo` | Takes all of these away again, and turns background reading off. What Yaana learned stays |

`yaana context` and `yaana mcp` are for programs: see [Connect](connect.md).

After a reading in the terminal, Yaana may ask one or two questions. Skip them if you like: later conversations settle it.

Setup never removes or replaces a file you changed.

## The import file

```json
{
  "statements": [{"text": "Prefers short answers", "when": "in chat", "except": "in reports"}],
  "words": [{"word": "shelved", "meanings": ["Set aside for later, do not work on it now"], "chats": 4}]
}
```

- A statement counts as said by you, and is used at once, unless `basis` is `asked`, `shown` or `hinted`.
- `kind` is optional for a statement: `want`, `debug`, `view` or `understanding`.
- A word counts as a hint. `chats` is how many conversations it was seen in, and at least four are needed before it is used.
- `first` and `last` are optional dates, such as `2026-01-31`.
