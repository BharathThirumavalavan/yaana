# How it learns

## What it looks for

- How you want to be answered and understood: what you like, want and avoid.
- How you want the work done in a project: planning, testing, reviews, commits, and how freely the assistant may act.
- What settled a misunderstanding, so that it need not happen again.
- Words you use in your own sense.
- Goals, limits, decisions and the current state of each project.

It writes each of these down in new, short words. A short exact quote from your message proves that the idea is yours. The quote
is compared, and never kept.

Leaving out a safeguard for one task, such as "skip the tests here", is never remembered. It counts only when you say it as a
rule for the project.

## When something is used

Each memory counts the conversations it showed in. One conversation counts once, however often it came up there.

| Kind of sign | After 1 conversation | 2 | 3 | 4 |
|---|---|---|---|---|
| You stated a fact, or a wish with a word like "always" | **90%** | | | |
| You asked for something, perhaps for one task only | 70% | **91%** | | |
| It showed clearly | 55% | 80% | **91%** | |
| It was hinted at | 45% | 70% | 83% | **91%** |

At 90% your assistant is told. Below that it is "still learning", and your assistant is not told.

- How you want the work done is told only in the project you said it in.
- Something that contradicts a memory lowers it. A newer plain statement replaces it.
- A word with two possible meanings is used only when one is clearly ahead.
- What an assistant notes during a conversation stops at 89% until a sign comes from your own messages or your click.
- **Wrong** removes a memory for good. The same thing in clearly different words can still come back.

## Reading

`yaana read` goes through every unread conversation, oldest first. It keeps a checkpoint after each piece, so a pause, a
crash or a new message in an old conversation loses nothing and repeats nothing.

Three conversations in a row that cannot be read stop the reading. They are tried again next time.
