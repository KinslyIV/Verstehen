# Side Chat prompt settings

Expose Base and Style under Settings → Prompts → Side Chat using the existing prompt override
editor. The helper loads the active version on its next request. The shipped defaults and saved
override format stay in place.

- Return the helper's fragments from the prompt API and accept them on the existing override
  routes. Use the same fragment list the helper loads so the editor and runtime agree.
- Show Base and Style on desktop and remote clients. Include Side Chat in the Shared usage labels
  for Voice, Accuracy, and Formatting.
- Verify that an activated Style override reaches the next Side Chat model call. Extend the
  `chat-settings-proposal` flow to save and activate Style and switch back to the default.
  Record the coverage in the Side chat feature map.

LearnHarness at `069a6a11` exposes Teacher, Prober, and Practice in its per-segment editor.
Verstehen's additional Side Chat section is recorded in [Decisions](../decisions.md#side-chat).
