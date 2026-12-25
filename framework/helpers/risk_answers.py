"""The yes/no answers that set a package's risk before anyone writes code.

Two kinds of question. Those about risk are the repository's own: `questions` in
.planning/orch/roles/checks.yaml, or QUESTIONS when that file lists none. The highest yes gives the
risk. SIMPLE are the same everywhere and ask whether the task is simple: without a yes to a risk
question the risk is LOW when both are a yes, and MEDIUM otherwise. So a task that no question
foresaw gets a reviewer, unless it is shown to be simple.

A package holds the answers as `risk_answers`, each {answer: yes|no, quote}, by the question's name.
A yes quotes the words of the task that make it one.
"""

from collections import namedtuple

RISKS = ("LOW", "MEDIUM", "HIGH")

Question = namedtuple("Question", "name ask risk")
QUESTIONS = (
    Question("clock", "Does the code to be changed read the current time, or work out dates, clock changes or time zones?", "MEDIUM"),
    Question("same_moment", "Can two things run at the same moment and use the same data?", "MEDIUM"),
    Question(
        "cannot_undo",
        "Does it delete or overwrite data that already exists, or act on a live system or real people, "
        "so that undoing the code change does not bring it back?",
        "HIGH",
    ),
    Question("access", "Does it change who may do what, or how passwords and keys are handled?", "HIGH"),
)
SIMPLE = {
    "exact_result": "Does the task state the exact result it wants, such as an example input with its output, "
    "or an exact rule for every case it mentions?",
    "one_place": "Does the task change what the program does in only one function or one command?",
}


def highest(*risks):
    return max(risks, key=RISKS.index)


def problems(answers):
    """What is wrong with the answers themselves. A package keeps the questions of the day it was
    opened, so this does not look at the list."""
    if not isinstance(answers, dict):
        return ["risk_answers must hold one answer for each question"]
    found = []
    for name, given in answers.items():
        if not isinstance(given, dict) or given.get("answer") not in ("yes", "no"):
            found.append(f"risk_answers: {name} must be answered with yes or no")
        elif given["answer"] == "yes" and not _quote(given):
            found.append(f"risk_answers: {name} is a yes, so it needs a quote: the words of the task that make it one")
    return found


def unasked(answers, questions):
    """The questions without an answer, each with its full text, and the answers to no question."""
    asked = {q.name: q.ask for q in questions} | SIMPLE
    return [f"risk_answers: {name} needs an answer, yes or no: {ask}" for name, ask in asked.items() if name not in answers] + [
        f"risk_answers: unknown question {name}" for name in answers if name not in asked
    ]


def _quote(given):
    return " ".join(str(given.get("quote") or "").split())


def _yes(answers, name):
    return answers[name]["answer"] == "yes"


def _not_simple(answers):
    return [name for name in SIMPLE if name in answers and not _yes(answers, name)]


def risk(answers, questions):
    raised = [q.risk for q in questions if _yes(answers, q.name)]
    return highest(*raised) if raised else "MEDIUM" if _not_simple(answers) else "LOW"


def why(answers):
    """What gave the risk, on one line: the yes answers with their quotes, or what kept the task from being simple."""
    yes = [f'{name} "{_quote(given)}"' for name, given in answers.items() if name not in SIMPLE and _yes(answers, name)]
    if yes:
        return ", ".join(yes)
    missing = _not_simple(answers)
    return f"no question is a yes, but not shown to be simple ({', '.join(missing)})" if missing else ""
