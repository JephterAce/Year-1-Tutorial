"""How well do you understand tech? Beginner / Intermediate / Expert.

Never "pro". Guidance adapts, always plain terms:
Beginner = extra step-by-step plain; Intermediate = plain, fewer
steps; Expert = still plain terms, never above-the-air speaking.
"""
QUESTION = "How well do you understand tech?"
CHOICES = [
    {"id": "beginner", "label": "Beginner",
     "note": "I am new to this. Guide me step by step, plain and slow."},
    {"id": "intermediate", "label": "Intermediate",
     "note": "I can manage. Plain words, fewer steps."},
    {"id": "expert", "label": "Expert",
     "note": "I understand tech well. Still plain words, no big grammar."},
]
LEVELS = tuple(c["id"] for c in CHOICES)
DEFAULT = "beginner"  # safest guidance when not answered yet


def clean_tech_level(value, required=False):
    level = str(value or "").strip().lower().replace(" ", "_")
    if not level:
        if required:
            raise ValueError(QUESTION + " Pick Beginner, Intermediate "
                             "or Expert.")
        return DEFAULT
    if level == "pro":
        raise ValueError(QUESTION + " Pick Beginner, Intermediate "
                         "or Expert.")
    if level not in LEVELS:
        raise ValueError(QUESTION + " Pick Beginner, Intermediate "
                         "or Expert.")
    return level


def guidance(level):
    level = clean_tech_level(level)
    if level == "beginner":
        return {"level": level, "style": "extra_step_by_step_plain",
                "note": "We will guide you step by step, plain and "
                        "slow. One tap at a time. No shame, ask "
                        "anything.",
                "max_steps_shown": None, "plain_terms": True}
    if level == "intermediate":
        return {"level": level, "style": "plain_fewer_steps",
                "note": "Plain words, fewer steps. We show the "
                        "important taps only.",
                "max_steps_shown": 3, "plain_terms": True}
    return {"level": level, "style": "plain_never_above_the_air",
            "note": "Plain terms still. We will not speak above "
                    "your head or use big grammar to impress.",
            "max_steps_shown": 2, "plain_terms": True}


def adapt_steps(steps, level):
    """Beginner: all steps. Intermediate/Expert: fewer, still plain."""
    g = guidance(level)
    steps = list(steps or [])
    if g["max_steps_shown"] is None:
        return [g["note"]] + steps
    return [g["note"]] + steps[:g["max_steps_shown"]] + (
        ["Need more detail? Change your tech level in settings "
         "to Beginner and we will show every step."]
        if len(steps) > g["max_steps_shown"] else [])


def question_payload(current=None):
    return {"question": QUESTION, "choices": CHOICES,
            "current": clean_tech_level(current),
            "changeable": "You can change this anytime in settings."}
