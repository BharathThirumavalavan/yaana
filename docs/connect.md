# Connect

## Claude Code

1. Run `yaana open` and choose **Assistant**.
2. Copy the line it shows and run it once in a terminal. It looks like this:

```
claude mcp add --scope user yaana -- <python> <yaana folder>/yaana.py mcp
```

To disconnect it: `claude mcp remove --scope user yaana`.

The assistant then has these tools:

| Tool | What it does |
|---|---|
| `about_user` | Reads what is in use about you, your words, and how you work in this project |
| `search_project_facts` | Searches the facts of a project |
| `save_project_fact` | Saves a goal, limit, decision or state you stated |
| `remember_about_user` | Notes a hint about how you like to work |
| `remember_word` | Notes a hint about what a word means to you |

## Another program

`yaana setup` writes `app.json` in Yaana's data folder, `~/.yaana` or the one named in `YAANA_HOME`:

```json
{"command": ["<python>", "<yaana folder>/yaana.py"], "version": 1}
```

Add one of these to that command:

| Added | Result |
|---|---|
| `context --folder <project folder>` | Prints `{"text": "..."}`, ready to add to a prompt, at most 18,000 characters. It includes how you work in that project. The text is empty when nothing is in use. A `problem` says what went wrong |
| `mcp --folder <project folder>` | The tool server, over standard input and output |
| `mcp --folder <project folder> --no-instructions` | The same, for a program that already uses the text from `context` |
