# Station Practice

## Overview

**What changes.** A new **Station Practice** page turns each lesson's plan into a practice
checklist. A *station* is one node of a Teaching session's current plan. The page shows which ideas
(graph propositions) each station taught, how often each was solved in practice, and starts a
Practice session on a station's ideas. LearnHarness has no such page; it follows the community
plugin [station-practice](https://github.com/yummy2212cookie/learnharness/tree/feat/station-practice/plugins/station-practice)
(AGPL-3.0; behavior reimplemented, not copied or installed).

**Structure afterwards.**

```
entries (plan_init, quiz/explain tags) ─┐
graph ledger (node provenance) ─────────┼─► StationService ─► GET /api/stations[/{id}] ─► /stations
practice entries (problem, conclude) ───┤   (session/stations.py)
graph-context marker (station link) ────┘
                                  ▲
POST /api/sessions {graph_context: {propositions, station}} ◄── Practice button
```

**What the learner notices.** A sidebar button and the page. Lessons, practice, and the graph
behave as before.

**Non-obvious effects.** Everything is derived on read; nothing is cached. The one new saved value is
`station` in the details of the practice session's `graph-context` marker, so it syncs with the
session and is deleted with it. No migration: marker details are free-form JSON.

## Behavior

**Stations.** From `current_plan(entries)` of a `teach` session. Order: prerequisites first, then
plan order.

**Placing ideas.** For every merged graph node (`get_graph`) with provenance in the session, take
its provenance points for that session in order; the first whose `message_id` places wins. An
assistant entry places as follows, counting only `quiz`/`explain` tags (`tagged_node_ids`) that are
in the current plan:

1. tagged: its first tag;
2. otherwise, up to and including the first successful `plan_init` result: not placed;
3. otherwise the next tag after it, or, with none after, the last tag before it;
4. otherwise (no tags, unknown or empty `message_id`): not placed.

An idea is at one station or under **Not placed**.

**Solved count.** Over all Practice sessions: a clean (`is_error` false) `problem` result sets the
active targets (`resolve_target_id` against the graph; unknown targets dropped; no target means
none). A clean `conclude` with outcome `solved` or `solvedWithHints` adds one to each distinct
target; `movedOn` and `surrendered` count as attempted; `dismissed` counts as neither. A conclude
or a `problem-dismissed` marker clears the targets. Arguments may be a JSON string.

**Station status**, first match:

| Status | When |
|---|---|
| `upcoming` | it has no ideas |
| `completed` | every idea solved at least once; shows `min(solved)` as `Completed · N×` when N > 1 |
| `in_progress` | any idea attempted or solved, or a linked Practice session exists; shows `solved/total` |
| `ready` | otherwise |

**Resume.** The newest-updated existing Practice session whose marker links this session and
station. Shown only while `in_progress`.

**Practice.** Same steps as `new-session.svelte`'s send (models loaded, setup dialog when slots are
incomplete, `createSession`, `stashOpening`, navigate): kind `practice`, title
`Practice: {station title}`, the station's ideas as `propositions`, `station: {session_id,
station_id}`, and opening message `Let's practice the concepts from "{station title}". Start with
a targeted problem.`, sent automatically as the Chat launch card does. Keep one
`client_request_id` per attempt so a retry makes no second session. Label: `Practice again` once
completed. No Practice button without ideas. Share the launch steps with `prepare-session-card`
or `new-session` if that is simpler than a third copy.

**Page** (`/stations`, `?session=<id>` selects a plan):
- left: lessons with a plan, newest first, title only; right: the plan's title, a
  `n of m stations practiced` line, then station cards in order (number or check, title, status,
  idea count, buttons); a card expands to its plan summary and ideas (name, statement, `N×`);
  **Not placed** last, without buttons, only when it has ideas.
- phone: the list, then the plan full-width with a way back to the list.
- states: loading, failed with Retry, no lessons with a plan (`No lesson plans yet.`), none selected
  (`Choose a lesson plan.`), unknown session id (`This lesson plan no longer exists.`).
- refetches on `verstehen:graph-changed` and `verstehen:sessions-changed`; a slower older response
  never overwrites a newer one. Works on remote clients.
- math and Markdown in idea names and statements render as elsewhere on the graph page.

**Not in scope.** AI sorting, moving ideas, pinning, settings, hiding stations, grading or mastery.

## Tasks

1. **Backend.** `graph/context.py`: optional `station` on `GraphContext`, left out of the marker's
   details when absent; the marker's `content` (what the model reads) is unchanged.
   `session/stations.py`: pure derivation functions and `StationService`. `store/entries.py`: one
   query for the sessions with a successful plan, one for all practice sessions' deciding entries;
   the list must not parse whole transcripts. `api/stations.py`: `GET /api/stations`,
   `GET /api/stations/{session_id}` (404 for a missing session, a non-teaching one, or no plan).
   Wire in `app.py`; regenerate `schema.d.ts`.
2. **Frontend.** `lib/stations/`, the route `(lesson)/stations`, the sidebar button under
   **Knowledge graph**, and the layout's heading, right panel, and `aria-current` handling.
   `VITEST_GLOBS`: `src/lib/stations/*.test.ts` under `teaching`.
3. **Docs.** Area docs (`teaching.md`, `api-and-events.md`, `frontend-shell.md`), feature map,
   decisions (the difference from LearnHarness; the review queue below), status.

## Tests

- `backend/tests/teaching/test_stations.py`: station order; each placing rule; a replaced plan;
  multi-session provenance; solved, hints, moved on, dismissed, failed calls, named and unknown
  targets, several targets; each status; the link saved in the marker and gone with its session;
  the model-visible marker text unchanged; API list, detail, and 404s.
- `app/src/lib/stations/*.test.ts`: statuses and buttons, expanding, launch payload, launch failure
  and retry, setup dialog, Resume, stale responses, empty and error states.
- Flow `app/verify/teaching/station-practice.flow.ts`: seed a planned lesson and graph nodes, open
  the page from the sidebar, see a ready station, start practice, solve the problem, return and see
  the count and status. Screenshots before and after, plus one phone-width.

## Waiting for review

- **The opening message is sent automatically.** The plugin's default waits for the learner to
  type. Consequence: clicking Practice spends a model turn. Follows our Chat launch card.
- **Resume uses only the saved link.** The plugin also guesses from overlapping ideas. Consequence:
  practice started elsewhere counts toward solved but is not offered by Resume.
- **A station without ideas is always upcoming**, even when it was taught but not yet extracted.
- **The lesson list shows titles only.** The plugin shows counts per plan, which would read every
  lesson's transcript each time the page opens.
