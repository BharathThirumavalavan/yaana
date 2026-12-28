# How it learns

## What it looks for

| Type | What it holds | Where it can be true |
|---|---|---|
| Want | What you ask an assistant for: the cause, the risks, open items | One project, then every project |
| Debug | How you go about finding a fault | One project, then every project |
| View | The form you want things in: tables, diagrams, length | One project, then every project |
| Understanding | How to explain things so that you follow | One project, then every project |
| Word | What you mean by a word you use in your own sense | One project, then every project |
| Action | How the work is done: planning, testing, approval, commits | Its own project only |
| Goal, limit, decision, state | What is being built | Its own project only |

The first four include what you avoid, and what settled a misunderstanding, so that it need not happen again.

It writes each of these down in new, short words. A short exact quote from your message proves that the idea is yours. The quote
is compared, and never kept.

Leaving out a safeguard for one task, such as "skip the tests here", is never remembered. It counts only when you say it as a
rule for the project.

## When something becomes a fact

It takes two things: Yaana is at least 90% sure of it, and it showed on **3 different days in one project**. Until then it is
"still learning", and your assistant is not told.

| Seen | It is | Your assistant is told |
|---|---|---|
| On fewer than 3 days | Still learning | Nothing |
| On 3 days in one project | A fact of that project | In that project |
| Then on 1 day in another project | True in every project, on trial | Everywhere, as "probably true" |
| Then on 2 or more days in other projects | True in every project | Everywhere |

The moment something becomes a fact, Claude reads its messages together, beside others of yours that could go against it. A day
that does not show it no longer counts, so it can go back to "still learning". A fact that says more than you did is narrowed.

These do not wait for 3 days:

- What you confirm with **Right**, or answer in a question.
- A plain statement in a file you import.

Only your own messages count, and only they make a day. What an assistant saves adds none. What it says is for reference: it shows
what a wish was about, so that a one-off can be left out. The same goes for what other sessions and programs type into a
conversation.

Several folders for the same work count as several projects. `yaana join 2115 sense` makes them one, and `yaana split 2115`
takes that back. A folder that holds nothing but git worktrees belongs to the folder of their repositories by itself.

## How sure it is

How sure Yaana is comes from the conversations a memory showed in. One conversation counts once, however often it came up there.

| Kind of sign | After 1 conversation | 2 | 3 | 4 |
|---|---|---|---|---|
| You stated a fact, or a wish with a word like "always" | **90%** | | | |
| You asked for something, perhaps for one task only | 70% | **91%** | | |
| It showed clearly | 55% | 80% | **91%** | |
| It was hinted at | 45% | 70% | 83% | **91%** |

- Something that contradicts a memory lowers it. A newer plain statement replaces it.
- A word with two possible meanings is used only when one is clearly ahead.
- What an assistant notes during a conversation stops at 89% until a sign comes from your own messages or your click.
- **Wrong** removes a memory for good. The same thing in clearly different words can still come back.

## Reading

`yaana read` goes through every unread conversation, oldest first. It asks Claude about three pieces at once, from one
conversation or several, and saves the answers oldest first. It keeps a checkpoint after each piece, so a pause, a crash or a
new message in an old conversation loses nothing and saves nothing twice. After a pause, up to three pieces are asked about again.

With each piece Claude gets up to 120 known memories, those that share words with it first, so that it can recognise a repeat.

Then Claude gets a second question about what it found, and nothing else. It takes each message apart and compares it with up to
6 known memories:

| Part | The question |
|---|---|
| Behaviour | Would following the known memory have given you what you ask for here? |
| Object | Is it done to the same kind of thing? |
| Situation | Does the known memory hold in this situation? |
| Intent | Is it for the same purpose? |

- Only four times yes counts as the same. In doubt it is a new memory, because a day counted for the wrong fact is worse than a
  day missed.
- What your message does not really show, and what can never hold again after the task, is left out.
- The type is decided here too, with questions in a fixed order.

Pieces are asked about at once, so what another piece saved meanwhile is compared once more before saving. The same thing can
still become two memories now and then.

Three conversations in a row that cannot be read stop the reading. They are tried again next time.
