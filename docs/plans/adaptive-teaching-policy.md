# Phase 1 — adaptive teaching and assessment corrections

Keep the lesson flow, question cards and Practice controls. Align the default instructions with
demonstrated understanding. Allow a tutor to correct an invalid assessment without rewriting history.

## Agreed behavior

- In both teaching modes, accept sound reasoning and independent solutions as evidence across
  several concepts. Check important decisions when evidence is missing. Avoid quotas and redundant
  checks. Keep open predictions and collapsed checks. Start from known facts with explicit conditions,
  fix local slips inline, check minor uncertainty on the current node, and revise the map only for
  structural gaps. Return to the original task. Reserve ungraded questions for preferences.
- Treat uncertainty and declining to guess as inconclusive. Credit valid work and equivalent
  reasoning. Diagnose the first meaningful error. Require a substantive justification for overturning
  a faulty key. Disagreement or a valid alternative alone does not invalidate a sound question.
- Prober and Teacher may invalidate any previously answered graded question within the same lesson,
  including earlier probes. Preserve the original and the learner's response, show the correction
  and explanation on the card and in conversation, and exclude the invalid verdict from subsequent
  judgments including saved evidence. Corrections must follow history on reload, sync and rewind.
- Escalate Practice hints when progress stalls, up to demonstrating the blocked step. Return control
  to the learner, record assistance and revisit on a fresh problem. Never automatically reveal a
  whole solution. Keep manual controls. Adapt Side Chat depth while protecting open questions.
- Existing overrides stay in effect. Mixed Practice, durable learning metrics, structured detour
  tracking and real-model pedagogy evaluations are separate phases.

## Implementation and verification

Compare LearnHarness 069a6a11 src/agent/prompts/{teacher,shared,practice,side-chat}, src/agent/tools.ts,
src/agent/tools/plan.ts and src/core/question-core.ts. Update corresponding teaching prompts, question
validation and tool descriptions, plan tool, Practice instructions, prompt guards and composition
fixtures. Add a validated correction tool using existing session history and successful tool results,
then project corrections into model context, saved evidence and the answered card. Preserve raw entries.
Cover valid and rejected calls, later corrections, evidence and replay in backend tests. Test card
rendering and add a teaching verify flow for correction and reload. Update feature map, teaching
architecture, decisions and status. Run scoped checks and flows, then full pre-PR verification.

![A corrected probe with the original key expanded](assets/assessment-correction.png)
