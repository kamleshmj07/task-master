# Feature ideas

Ideas the user wants kept for later. Nothing here is built or designed yet:
each one needs a mockup and agreed design questions before building (see
the working agreements in `CLAUDE.md`).

## 1. "Suggest again after…" for a task (noted 2026-12-01)

A task can carry an optional **"Suggest again after"** period: a quarter,
6 months, 9 months or 12 months.

- When the period has passed, the app **suggests** the same task again. It
  is only a suggestion, in the same spirit as the morning suggestions: the
  task is added only if the user accepts (adds or ticks) the suggestion.
  Nothing is created or carried over on its own.
- Unlike a repeating task (recurring goal work on a fixed schedule), this
  is a one-off reminder that the task may be worth doing again, for things
  like a health check-up, a yearly review of insurance, or renewing a
  habit.
- Open questions: is the period counted from when the task was done or
  from its due date; can the user change or remove the period on the
  suggestion itself; what happens if a suggestion is declined (ask again
  later, or drop it); where suggestions appear (Today, a section in
  Tasks).

## 2. Optional daily review, linked to the tasks done (noted 2026-12-01)

At the end of a day the user can, **if they choose**, write a short
review of what they did.

- The review is **linked to the tasks** done that day (a real link in the
  database, not copied text), so a task shows its reviews and a review
  shows its tasks.
- Later, an optional **LLM integration** can read the reviews and their
  tasks to find insights (patterns in what gets postponed, what goes well,
  how goals move). This fits the premium ideas already listed (postponement
  insights, weekly review, LLM review).
- Both parts are optional: no reminder nags the user to review, and the
  LLM analysis runs only if the user turns it on.
- Open questions: privacy and consent for sending review text to an LLM
  provider (what is sent, where, and how to opt out and delete); whether a
  review can also link to goals and routines; how a review is edited or
  deleted later; and whether the data export includes reviews.
- **Parked (2026-12-03): research first.** Before designing this in
  detail, look at how other apps handle daily and weekly reviews, and
  decide between daily, weekly or both. Sending review text to an LLM would
  also need the privacy policy (`/#privacy`) updated first.

## 3. Fuller Goals and Routines layout (parked 2026-12-03)

Goals and Routines use the "First light" colours and type, but their
layout was never redesigned the way Today and Tasks were. Parked by the
user: not needed now. When it comes back, it starts with a mockup, like
the other pages.
