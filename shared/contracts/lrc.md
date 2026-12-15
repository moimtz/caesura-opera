# LRC contract

How the engine turns the phrases of one section into its `.lrc` file. The goal is to read "in real time" who
sings what, ensembles included. A block (one timestamp with the voices that sing) is written **only when the set
of active voices changes, or when the text of a voice that stays active changes**.

The test cases are in `lrc_cases.json`. Both the engine (`engine/caesura_engine/lyrics/lrc.py`) and the app's
preview must give exactly their `lrc` output.

## Input

- `phrases`: the section's phrases, each with `character` (a cast id), `start`, `end` (seconds on the work
  timeline) and `text` (one string per language).
- `section_start`: the start of the section on the work timeline. Every time in the file is relative to it.
- `cast`: the characters in their fixed order, each with its `lrc_label` (`D. ANNA`, `LEPORELLO`, `CORO`).
- `languages`: the languages to write, in order (`["it"]`, `["it", "es"]`).
- `group_ms` (default **50**) and `min_state_ms` (default **150**; the user's range is 100–200).

A phrase with `end <= start` is ignored. Times before `section_start` count as `section_start`.

## Algorithm

1. **Events.** Each phrase gives a *start* event at `start` and an *end* event at `end`. They are sorted by time,
   and at the same time *start* goes before *end*.
2. **One change per group of events.** Walking the sorted events, an event joins the current group when it is at
   most `group_ms` after the group's **first** event; otherwise it opens a new group. A group is one change of
   state, at the time of its first event.
3. **States.** Each group's events are applied in order to the active phrases (one per character at most):
   - *start*: the phrase becomes the character's active phrase (it replaces the previous one, if any);
   - *end*: the character stops being active **only if its active phrase is the one that ends** (so a phrase that
     starts exactly when the previous one of the same character ends is not lost).

   After each group there is a state: its time, its active phrases in cast order, and its duration (until the
   next group).
4. **Silence.** A state with no active phrase writes no block (the previous block stays on the display) and is
   **not** a change of state: the next state is compared with the last block written. So the breaths between
   the phrases of an aria do not rewrite the singer's name.
5. **Short states.** A state that lasts `min_state_ms` or less is omitted: the previous block stays.
6. **Blocks.** A remaining state becomes a block unless it equals the last block written (same characters, same
   phrases), which can happen after an omitted state.
   - When its **set of characters differs** from the last block's (or it is the first block), the block writes
     every active character: a name line `LABEL:`, then its text lines.
   - When the set is the **same** and only a phrase changed, the block writes only the text lines of every
     active character, in the same order (no name lines).
   - Characters that are not singing do not appear.
7. **Text lines.** For each active character, one line per language: the phrase's text in that language, or `-`
   when it has none, so every character always takes the same number of lines.
8. **Timestamps.** `[m:ss.mmm]`: minutes without padding, seconds with two digits and milliseconds with three.
   The time is rounded to the millisecond first (59.9996 s is `[1:00.000]`).
9. **File.** Lines joined with `\n`, UTF-8 without BOM, ending with a single `\n`. No `[ti:]` or `[ar:]` headers.

## Example

Cast order: D. ANNA, LEPORELLO. Languages: Italian, Spanish. Leporello enters 37 ms after Donna Anna (one
change), and stops while she goes on (a new state: only she is written, with her name).

```
[1:56.663]D. ANNA:
[1:56.663]Non sperar, se non m'uccidi,
[1:56.663]No esperes, si no me matas,
[1:56.663]LEPORELLO:
[1:56.663]Che tumulto!
[1:56.663]¡Qué tumulto!
[1:57.656]D. ANNA:
[1:57.656]Non sperar, se non m'uccidi,
[1:57.656]No esperes, si no me matas,
```

## Notes

- A whole phrase shorter than `min_state_ms` (a very short "Ah!") disappears with rule 5. Lower `min_state_ms`
  for a section where that matters.
- These rules replace the earlier "voice group" design, where a silent voice stayed on screen with `-`
  (decided by the user on 2026-12-14).
