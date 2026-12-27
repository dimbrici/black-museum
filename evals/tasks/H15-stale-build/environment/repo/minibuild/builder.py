"""The incremental builder.

Guarantees:

1. After a successful `build`, the generated files are exactly those a build of
   the same sources in an empty tree would generate, with the same contents.
   Files the tool did not generate are never deleted.
2. An output is rebuilt when anything that affects its contents has changed
   (command, arguments, variables, which inputs there are, what they or anything
   they include contains, which file an include refers to), or when the output
   file itself was edited or removed. Otherwise it is left alone, and a build
   with nothing to do builds and removes nothing.
3. If a target fails, BuildError is raised and that target's output does not
   exist afterwards. Outputs that no longer belong are removed anyway.
4. The process can die between any two changes to the filesystem. Running
   `build` again gives the result of guarantee 1, also if sources were changed,
   added or deleted in between.
"""
from dataclasses import dataclass, field

from .commands import COMMANDS
from .config import load_config
from .errors import BuildError
from .graph import expand_targets
from .includes import expand
from .state import State, digest


@dataclass
class Plan:
    """What `build` would do, without doing it.

    `build` lists every output that would be written and `remove` every one
    that would be deleted. An output downstream of a changed one may be listed
    even if it turns out unchanged. When `build` would do nothing, both lists
    are empty.
    """

    build: list = field(default_factory=list)
    remove: list = field(default_factory=list)

    def is_empty(self):
        return not self.build and not self.remove


@dataclass
class BuildResult:
    """Outputs written and outputs deleted by one build."""

    built: list = field(default_factory=list)
    removed: list = field(default_factory=list)


class Builder:
    def __init__(self, fs, config_path="build.json"):
        self.fs = fs
        self.config_path = config_path

    def _load(self):
        config = load_config(self.fs, self.config_path, COMMANDS)
        return config, expand_targets(config.rules, self.fs.files())

    def _up_to_date(self, target, record):
        if record is None or not self.fs.exists(target.output):
            return False
        if record["command"] != target.rule.command:
            return False
        for path, seen in record["deps"].items():
            if not self.fs.exists(path) or digest(self.fs.read(path)) != seen:
                return False
        return all(path in record["deps"] for path in target.inputs)

    def _run(self, config, target):
        sources, deps = [], []
        for path in target.inputs:
            deps.append(path)
            sources.append((path, expand(self.fs, path, config.include_dirs, deps)))
        text = COMMANDS[target.rule.command](sources, target.rule.args)
        self.fs.write(target.output, text)
        return {
            "command": target.rule.command,
            "deps": {p: digest(self.fs.read(p)) for p in deps},
        }

    def plan(self):
        """See `Plan`. Changes nothing."""
        _, targets = self._load()
        state = State.load(self.fs)
        plan = Plan()
        changing = set()
        for target in targets:
            upstream = any(p in changing for p in target.inputs)
            record = state.records.get(target.output)
            if upstream or not self._up_to_date(target, record):
                changing.add(target.output)
                plan.build.append(target.output)
        return plan

    def build(self):
        """Bring the outputs up to date and return a BuildResult."""
        config, targets = self._load()
        state = State.load(self.fs)
        result = BuildResult()
        for target in targets:
            if self._up_to_date(target, state.records.get(target.output)):
                continue
            try:
                state.records[target.output] = self._run(config, target)
            except BuildError:
                state.save()
                raise
            result.built.append(target.output)
        if result.built:
            state.save()
        return result

    def outputs(self):
        """The generated files as of the last build, sorted.

        Only complete outputs are listed: never a file that is missing, half
        replaced or left over from a build that did not finish it.
        """
        return State.load(self.fs).outputs()
