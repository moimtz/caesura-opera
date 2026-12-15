# LRC contract

How the engine turns the phrases of one section into its `.lrc` file. The goal is to read "in real time" who
sings what, ensembles included: **every time the text of any voice changes, a new block starts**, with a full
snapshot of the current group of voices, so the display never jumps.

The test cases are in `lrc_cases.json`. Both the engine (`engine/caesura_engine/lyrics/`) and the app's preview
must give exactly their `lrc` output.

## Input

- `phrases`: the section's phrases, each with `character` (a cast id), `start`, `end` (seconds on the work
  timeline) and `text` (one string per language).
- `section_start`: the start of the section on the work timeline. Every time in the file is relative to it.
- `cast`: the characters in their fixed order, each with its `lrc_label` (`D. ANNA`, `LEPORELLO`, `CORO`).
- `languages`: the languages to write, in order (`["it"]`, `["it", "es"]`).
- `group_ms` (default 300) and `merge_ms` (default 50).

A phrase with `end <= start` is ignored. Times before `section_start` count as `section_start`.

## Algorithm

1. **Events.** Each phrase gives a *start* event at `start` and an *end* event at `end`. They are sorted by time,
   and at the same time *start* goes before *end*.
2. **Event groups.** Walking the sorted events, an event joins the current group when it is at most `group_ms`
   after the group's **first** event; otherwise it opens a new group. The time of a group is the time of its
   first event.
3. **Active phrases.** Each group's events are applied in order to the set of active phrases (one per
   character at most):
   - *start*: the phrase becomes the character's active phrase (it replaces the previous one, if any);
   - *end*: the character stops being active **only if its active phrase is the one that ends**. (Fix over the
     earlier editor: there, a phrase ending at the same instant as the next phrase of the same character
     silenced the new one.)
4. **States.** After each group, if at least one phrase is active, a state is recorded: the group's time and the
   active phrases, in cast order. When nothing is active, no state is recorded: the previous block stays on the
   display until the next one.
5. **Merge.** A state less than `merge_ms` after the previous one is merged into it (its phrases replace those of
   the same characters). With the default thresholds this cannot happen; it matters only if `group_ms` is set
   below `merge_ms`.
6. **Voice groups.** States are gathered in voice groups. The first state opens a group whose characters are the
   state's characters. A later state stays in the current group when all its characters belong to the group;
   otherwise it opens a new group with **its own** characters. A group's characters are listed in cast order.
7. **Blocks.** Each state is written as one block, all lines with the state's timestamp. For each character of
   its voice group, in order:
   - a name line `LABEL:`;
   - then one line per language: the active phrase's text in that language, `-` when the character is silent
     in this state, or `-` when the phrase has no text in that language.

   **A solo group** (one character) writes the name line only in its first block.
8. **Timestamps.** `[m:ss.mmm]`: minutes without padding, seconds with two digits and milliseconds with three.
   The time is rounded to the millisecond first (so 59.9996 s is `[1:00.000]`).
9. **File.** Lines joined with `\n`, UTF-8 without BOM, ending with a single `\n`. Nothing else (no `[ti:]`
   or `[ar:]` headers).

## Example

Cast order: D. ANNA, LEPORELLO. Languages: Italian, Spanish.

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
[1:57.656]LEPORELLO:
[1:57.656]-
[1:57.656]-
```

## Open points (to confirm with the user)

- The thresholds (300 ms, 50 ms).
- Name only in the first block of a solo group.
- `-` for a missing translation (instead of leaving the line out), so every block has the same number of lines.
