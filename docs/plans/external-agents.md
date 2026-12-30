# Local external agents

Use Claude Code, Codex, pi and Oh My Pi in their own interfaces from any local project.
Each enabled agent can consult Verstehen. The learner chooses which conversations teach
and contribute to the graph. Embedded terminals continue to work. LearnHarness has no
Code session equivalent (see [Code sessions](../decisions.md#code-sessions)).

## Delivery and evidence

1. Share the desktop backend. Extend desktop/server_process.py, window_link.py and
   the local launcher so the first client starts a private backend and the desktop can
   attach later. Test simultaneous launches, reconnects, native callbacks and stale
   discovery data. Closing the window allows shutdown after a configurable 15 minutes
   idle with no pending work. Exercise packaged and development entry points.
2. Persist activation and prose through store/code_sessions.py and a local migration.
   Resolve a Git project by its common repository across worktrees and directories,
   otherwise use the working folder. Reuse an existing local Code session or create
   one. Test resume, pause, reactivation, transcript deletion, repeated imports,
   local-only storage and coverage through graph/code_transcripts.py.
3. Expose a local stdio MCP command through cli.py and an authenticated backend.
   Reuse teaching/chat/knowledge_tools.py and the composed Code instructions.
   Test read-only graph access, generic transcript submission, invalid input,
   authentication, desktop isolation and startup without a running window.
4. Install native integrations through terminal/integrations and a local hook command.
   Test lifecycle events using offline fixtures for all four agents, including
   activation by command and natural language, status, pause and prompt changes.
   Keep the existing embedded pane path independent.
5. Give Settings and the CLI the same enable, disable, update and repair operations.
   Test in temporary homes with existing config, modified managed files and repeated
   updates. Add a Settings flow and feature-map entry for management and conflict states.
6. Reuse extraction and Code coverage. Open a concept's source in context from the
   graph, without a conversation browser. Test retained sources and duplicate prevention.
   Add a graph source flow and feature-map entry, and verify embedded Code still works.

Run scoped checks before commits and affected flows through the verify skill. Review
each milestone with Astra 6.3 medium. Run the pre-PR checks on the updated base.
