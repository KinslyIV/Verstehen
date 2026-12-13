# Editable extraction prompts and Chat graph proposals

The existing prompt override service will expose whole Lessons, Notes and Code sessions extraction prompts, preserving the shipped text. The auditor stays fixed. Chat will propose graph mutations using the settings proposal lifecycle; the learner chooses rows and Apply performs deterministic writes. Code agents remain read-only.

## Feature 1

Move the three extractor constants to shipped extraction Markdown segments; register Settings, Chat inspection/proposals and sync through existing mechanisms. Read one enabled prompt under the edit lock once at run start; blank extraction overrides use the shipped default. Prove byte identity against hashes of the old constants. Extend Settings verification.

## Feature 2

Add pure ledger operations for add, edit, delete and merge, and a Chat-only propose_graph_changes tool with candidate/auditor duplicate checking before preview. Share saved proposal lookup, idle/undecided checks, marker recording and the card shell with settings proposals. Add an outcome marker migration and remote API. Apply selected items in one graph transaction, compare proposal snapshots before writes, and refuse while extraction is running without settling the card. Show dependencies, readable before/after, destructive consequences and per-item outcomes. Include Chat provenance throughout graph presentation and deletion.

## Validation and documentation

Offline scoped checks only, no real providers or user data. Cover operations, validation, staleness, session deletion, retry, audit, sync convergence, and UI controls. Batch affected Settings and graph-card verify flows; inspect screenshots. Update status, graph/teaching/session/store/sync docs, feature map and differences/review decisions. Commit feature 1 then feature 2; no push or PR by implementer.

LearnHarness specification: docs/learnharness/knowledge-graph.md; Chat is Verstehen-only.
