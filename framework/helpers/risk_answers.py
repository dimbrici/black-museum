"""The four yes/no answers that set a package's risk before anyone writes code.

    clock        the code reads the current time, or works out dates, clock changes or time zones
    same_moment  two things can run at the same moment and use the same data
    cannot_undo  it deletes or overwrites existing data, or acts on a live system or real people
    access       it changes who may do what, or how passwords and keys are handled

A package holds them as `risk_answers`, each {answer: yes|no, quote}. A yes quotes the words of the
task that make it one. The highest yes gives the risk; without any yes it is LOW. The full
questions are in the house-rules skill (Risk), and orch_open asks them.
"""

RISKS = ("LOW", "MEDIUM", "HIGH")
LEVELS = {"clock": "MEDIUM", "same_moment": "MEDIUM", "cannot_undo": "HIGH", "access": "HIGH"}


def highest(*risks):
    return max(risks, key=RISKS.index)


def problems(answers):
    if not isinstance(answers, dict):
        return [f"risk_answers must hold an answer for each of {', '.join(LEVELS)}"]
    found = [f"risk_answers: unknown question {name}" for name in sorted(set(answers) - set(LEVELS), key=str)]
    for name in LEVELS:
        given = answers.get(name)
        if not isinstance(given, dict) or given.get("answer") not in ("yes", "no"):
            found.append(f"risk_answers: {name} needs an answer, yes or no")
        elif given["answer"] == "yes" and not _quote(given):
            found.append(f"risk_answers: {name} is a yes, so it needs a quote: the words of the task that make it one")
    return found


def _quote(given):
    return " ".join(str(given.get("quote") or "").split())


def _yes(answers):
    return [name for name in LEVELS if answers[name]["answer"] == "yes"]


def risk(answers):
    return highest("LOW", *(LEVELS[name] for name in _yes(answers)))


def why(answers):
    """The yes answers with their quotes, on one line; "" when there is none."""
    return ", ".join(f'{name} "{_quote(answers[name])}"' for name in _yes(answers))
