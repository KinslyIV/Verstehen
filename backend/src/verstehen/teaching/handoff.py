from verstehen.store.syllabi import TeachingStyle

HANDOFF_TEXT = (
    "Next: plan the full teaching arc from my current understanding to the goal understanding. "
    "Apply the teaching methodology in your system prompt, and find the optimal way to teach me this. "
    "Find the unconditional truths, plan the motivated derivations/discoveries, so every reasoning step has to land as obviously true. "
    "Take your time here and really think this through. "
    "When it's genuinely reasoned out, call plan_init and present the plan; I'll accept it or ask for changes."
)

PROBLEM_FIRST_HANDOFF_TEXT = (
    "Next: plan a compact top-down exam-prep map (typically 3–6 exam-level tasks/milestones) from the probe results "
    "and this syllabus block's sources and objectives. Follow the problem-first method in your system prompt: "
    "open with a brief big-picture overview, start at exam-level problems/formulas, do not build a bottom-up prerequisite tree, "
    "and note any unseen course topics to introduce at course level. Call plan_init and present the plan; I'll accept it or ask for changes."
)


def handoff_text(teaching_style: TeachingStyle = "first_principles") -> str:
    return (
        PROBLEM_FIRST_HANDOFF_TEXT
        if teaching_style == "problem_first"
        else HANDOFF_TEXT
    )
