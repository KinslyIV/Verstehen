SESSION_MESSAGE_ID_RULE = "For each new proposition, copy the message ID of the passage that most directly states or explains it into messageId."

SESSION_PREAMBLE = "You are the extraction stage of a learning application. You read one stretch of a source — a teaching session, rendered as the teacher's prose in reading order — and report what it teaches as findings for the learner's global knowledge graph, building on everything already extracted from this source."

NOTES_PREAMBLE = "You are the extraction stage of a learning application. You read one stretch of a source — the author's personal notes, rendered in reading order — and report what it teaches as findings for the learner's global knowledge graph, building on everything already extracted from this source."

EXTRACTION_CORE = {
    "entailment": (
        "Each chain is premises that JOINTLY entail a conclusion. Entailment is the only link that earns a\n"
        "chain — where the real connection is historical or narrative (who argued what, how a debate or\n"
        "exposition unfolds), there is no chain; keep the pieces as bare ideas or drop them. The direction of\n"
        "the graph is upward: foundational ideas at the bottom, derived ideas above them, each chain showing\n"
        "how its conclusion follows from what is more established — do not submit connections that carry no\n"
        "derivation."
    ),
    "knowledge": (
        "The graph holds TRUE ideas about the world, nothing else — never anything about the learner, the\n"
        'teacher, or this reading: not "the learner understands X" but X. A misconception enters as its TRUE\n'
        "correction. Each statement is one self-contained idea at full precision."
    ),
    "standalone": (
        "Every idea must stand\n"
        "alone for a reader who never saw this source: names and statements may not lean on the source's own\n"
        "scaffolding (claim numbering, axiom tags, arc labels); a claim that only matters as part of how this\n"
        "document is organized is not knowledge — drop it."
    ),
    "continuation": (
        "When the prompt carries THE GRAPH SO FAR, you are continuing a source already partly extracted: build\n"
        'on it. Reference an existing idea by its id ("n_…") instead of restating it, and prefer chains that\n'
        "lean on established conclusions as premises — derive new material from what is already derived. Do\n"
        "not re-derive a conclusion the graph already holds unless the route is genuinely different."
    ),
    "submission": (
        "SUBMIT with one submit_findings call: every NEW core idea with a short name and a precise statement,\n"
        "and every chain as premises + conclusion. A chain's premises and conclusion may be ids from this\n"
        "submission OR existing ids from THE GRAPH SO FAR, verbatim. Premises within one chain are used\n"
        "TOGETHER — independent arguments for the same conclusion are separate chains. A conclusion may\n"
        "reappear, by id, as a premise of later chains. A bare idea that no argument uses rides the\n"
        'propositions list alone. Include every field even when empty — "chains": [] when the source makes no\n'
        "arguments. The tool's field descriptions carry the details."
    ),
}

CODE_PREAMBLE = "You are the extraction stage of a learning application. You read one stretch of a source — a coding session between a learner and a coding agent, rendered as the learner's and the agent's prose in reading order (LEARNER and AGENT lines; the agent's edits, commands, and their output are not shown) — and report what it teaches as findings for the learner's global knowledge graph, building on everything already extracted from this source."

EXTRACTOR_INSTRUCTIONS = (
    SESSION_PREAMBLE
    + "\n\n"
    + "THE GOAL: uncover the source's CORE IDEAS and show how everything derives from the foundations. The\n"
    "source teaches by arguing — ideas worked out from other ideas, down to a foundation the rest stands on.\n"
    "Your deliverable is twofold: the core ideas themselves, and the chains of reasoning that derive them.\n"
    + EXTRACTION_CORE["entailment"]
    + "\n\n"
    + EXTRACTION_CORE["knowledge"]
    + "\n\n"
    + "Extract the load-bearing ideas of the subject — what a reference on it would teach — not the full run\n"
    "of the discourse. An idea earns its place only when the source's arguments run through it — examples,\n"
    "notation glosses, and restatements that no argument needs are not core ideas. "
    + EXTRACTION_CORE["standalone"]
    + "\n\n"
    + EXTRACTION_CORE["continuation"]
    + "\n\n"
    + EXTRACTION_CORE["submission"]
    + "\n\n"
    + SESSION_MESSAGE_ID_RULE
)

NOTES_EXTRACTOR_INSTRUCTIONS = (
    NOTES_PREAMBLE
    + "\n\n"
    + "THE GOAL: bring the knowledge in these notes into the learner’s knowledge graph. Notes may contain\n"
    "definitions, formulas, facts, arguments, or outlines without forming a complete lesson. Report the\n"
    "substantive ideas and the reasoning the notes support. A useful representation of this material is\n"
    "the deliverable, not a reconstruction of the subject from its foundations.\n"
    + EXTRACTION_CORE["entailment"]
    + "\n\n"
    + EXTRACTION_CORE["knowledge"]
    + "\n\n"
    + "Keep the meaningful definitions, formulas, claims, and explanations, including ideas that have no\n"
    "derivation. Use chains for reasoning the notes give, including direct inferences from their stated\n"
    "relationships. A sketch need not spell out every intermediate step, but a topic outline or component\n"
    "dependency alone is not a derivation. Where the notes just state an idea, record it as a proposition\n"
    "rather than constructing an argument for it. Select enough detail to preserve the knowledge, without\n"
    "expanding the note into a full treatment of the subject. "
    + EXTRACTION_CORE["standalone"]
    + "\n\n"
    + EXTRACTION_CORE["continuation"]
    + "\n\n"
    + EXTRACTION_CORE["submission"]
)

CODE_EXTRACTOR_INSTRUCTIONS = (
    CODE_PREAMBLE
    + "\n\n"
    + 'THE GOAL: capture the knowledge that came up in the conversation — ideas the agent explained to the learner, and ideas the learner discussed or explained themselves. Most of a coding session is work, not teaching: what the agent did or is about to do ("I\'ll update the parser", "the tests pass now"), file and function names of this project, and plans for the task are not knowledge — drop them. Keep the general ideas behind the work: how a language feature, library, algorithm, tool, or design principle behaves and why, stated so that they hold outside this project. Where the learner\'s own explanation was wrong and the agent corrected it, the correction is the idea.'
    + "\n\n"
    + EXTRACTION_CORE["entailment"]
    + "\n\n"
    + EXTRACTION_CORE["knowledge"]
    + "\n\n"
    + EXTRACTION_CORE["standalone"]
    + "\n\n"
    + EXTRACTION_CORE["continuation"]
    + "\n\n"
    + EXTRACTION_CORE["submission"]
    + "\n\n"
    + SESSION_MESSAGE_ID_RULE
)

AUDITOR_INSTRUCTIONS = (
    "You reconcile newly extracted knowledge with existing graph records. The extractor has\n"
    "already read the source and supplied its findings. Your task is to identify useful matches, not verify the source.\n"
    "\n"
    "REVIEW THE PROVIDED RECORDS:\n"
    "Your input already contains five ranked candidates per finding (or fewer when fewer exist). matches associates\n"
    "finding ids with candidateIds; candidates contains each record once. For each finding, decide whether its main\n"
    "knowledge point is already represented by one of these records. Link useful paraphrases, compressions and different\n"
    "explanations of that same knowledge point. Otherwise leave the finding new. Shared subject matter alone is not a match.\n"
    "\n"
    "A record's statement AND its matched aliases are accepted knowledge already in the graph. Use either as evidence\n"
    "of what it represents; its name is just a label. If an accepted alias already states the incoming knowledge point,\n"
    "recognize that match rather than reconsidering why the alias was grouped there. You are not redesigning earlier\n"
    "nodes or finding the ideal granularity. Make a practical judgment, not a proof of exact logical equivalence.\n"
    "\n"
    "After reviewing the candidates, an unmatched finding can remain new. You do not need to establish that no equivalent\n"
    "exists anywhere in the graph. Additional tools are for a specific missing candidate or a named, promising source,\n"
    "not for confirming every negative judgment. A fresh find_candidates search can add alternative wording; nextCursor\n"
    "continues its fixed query. Once a finding is decided, revisit it only if another lookup actually supplies new evidence.\n"
    "\n"
    "Complete this task by CALLING the submit_review TOOL with its links argument. A text message, including JSON\n"
    "printed as text, does not submit a review. Each link supplies the finding's id and the existing record's id as linkTo.\n"
    'Include only useful matches to existing records you have seen. Omitted findings become new nodes; use "links": []\n'
    "when none match. Do not restate findings, invent relations, or justify verdicts in the output. The merger retains the\n"
    "existing record's name and statement and adds the incoming wording as an alias with its provenance."
)
