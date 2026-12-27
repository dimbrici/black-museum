"""Reading and checking the build file."""
import json
import re
from dataclasses import dataclass, field

from .errors import ConfigError

_VAR = re.compile(r"\$\{(\w+)\}")


@dataclass(frozen=True)
class Rule:
    name: str
    command: str
    output: str
    each: str = ""
    all: tuple = ()
    args: dict = field(default_factory=dict)

    @property
    def patterns(self):
        return (self.each,) if self.each else self.all


@dataclass(frozen=True)
class Config:
    rules: tuple
    include_dirs: tuple = ()


def substitute(value, variables):
    """Replace ${name} in strings."""
    if not isinstance(value, str):
        return value

    def lookup(found):
        name = found.group(1)
        if name not in variables:
            raise ConfigError(f"unknown variable: {name}")
        return str(variables[name])

    return _VAR.sub(lookup, value)


def parse_rule(data, variables, commands):
    try:
        name, command, output = data["name"], data["command"], data["output"]
    except KeyError as missing:
        raise ConfigError(f"rule without {missing}") from None
    each, everything = data.get("each", ""), tuple(data.get("all", ()))
    if bool(each) == bool(everything):
        raise ConfigError(f"rule {name}: give exactly one of 'each' and 'all'")
    if each and "{stem}" not in output:
        raise ConfigError(f"rule {name}: output needs {{stem}}")
    if everything and "{stem}" in output:
        raise ConfigError(f"rule {name}: {{stem}} needs 'each'")
    if command not in commands:
        raise ConfigError(f"rule {name}: unknown command {command}")
    args = {k: substitute(v, variables) for k, v in data.get("args", {}).items()}
    return Rule(name, command, output, each, everything, args)


def load_config(fs, path, commands):
    """Parse `path`; variables are already substituted in the result."""
    try:
        data = json.loads(fs.read(path))
    except FileNotFoundError:
        raise ConfigError(f"no build file: {path}") from None
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path}: {error}") from None
    variables = data.get("vars", {})
    rules = tuple(parse_rule(r, variables, commands) for r in data.get("rules", []))
    names = [r.name for r in rules]
    if len(set(names)) != len(names):
        raise ConfigError("two rules share a name")
    return Config(rules, tuple(data.get("include_dirs", ())))
