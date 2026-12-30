"""Ordering rules and working out which outputs they should produce."""
from dataclasses import dataclass

from .errors import ConfigError
from .fs import match, stem


@dataclass(frozen=True)
class Target:
    output: str
    rule: object
    inputs: tuple


def _overlap(a, b):
    """Can some name match both of these one-level globs?"""
    if not a or not b:
        return all(c == "*" for c in a + b)
    if a[0] == "*":
        return _overlap(a[1:], b) or _overlap(a, b[1:])
    if b[0] == "*":
        return _overlap(b, a)
    return (a[0] == b[0] or "?" in (a[0], b[0])) and _overlap(a[1:], b[1:])


def feeds(producer, consumer):
    """Can an output of `producer` be an input of `consumer`?"""
    made = producer.output.replace("{stem}", "*").split("/")
    for pattern in consumer.patterns:
        wanted = pattern.split("/")
        if len(made) != len(wanted):
            continue
        if all(_overlap(m, w) for m, w in zip(made, wanted)):
            return True
    return False


def order_rules(rules):
    """Producers before consumers, otherwise in the order written."""
    done, ordered, visiting = set(), [], set()

    def visit(rule):
        if rule.name in done:
            return
        if rule.name in visiting:
            raise ConfigError(f"rules depend on each other: {rule.name}")
        visiting.add(rule.name)
        for other in rules:
            if other.name != rule.name and feeds(other, rule):
                visit(other)
        done.add(rule.name)
        ordered.append(rule)

    for rule in rules:
        visit(rule)
    return ordered


def expand_targets(rules, files):
    """The targets that `rules` produce from `files`, in build order."""
    available = set(files)
    targets, outputs = [], set()
    for rule in order_rules(rules):
        found = sorted(
            path for path in available
            if any(match(path, p) for p in rule.patterns)
        )
        if rule.each:
            made = [
                Target(rule.output.replace("{stem}", stem(p)), rule, (p,))
                for p in found
            ]
        else:
            inputs = tuple(p for p in found if p != rule.output)
            made = [Target(rule.output, rule, inputs)] if inputs else []
        for target in made:
            if target.output in outputs:
                raise ConfigError(f"two rules or inputs make {target.output}")
            outputs.add(target.output)
            available.add(target.output)
        targets.extend(made)
    return targets
