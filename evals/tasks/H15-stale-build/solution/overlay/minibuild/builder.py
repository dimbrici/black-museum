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
import json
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
        """Config, state, targets and the outputs that no longer belong."""
        config = load_config(self.fs, self.config_path, COMMANDS)
        state = State.load(self.fs)
        sources = [p for p in self.fs.files() if p not in state.records]
        targets = expand_targets(config.rules, sources)
        wanted = {t.output for t in targets}
        orphans = [p for p in state.outputs() if p not in wanted]
        return config, state, targets, orphans

    def _sources(self, config, target):
        return [(p, expand(self.fs, p, config.include_dirs)) for p in target.inputs]

    def _signature(self, target, sources):
        rule = target.rule
        return digest(json.dumps([rule.command, rule.args, sources], sort_keys=True))

    def _up_to_date(self, target, record, signature):
        return (
            record is not None
            and record.get("signature") == signature
            and self.fs.exists(target.output)
            and digest(self.fs.read(target.output)) == record["output"]
        )

    def plan(self):
        """See `Plan`. Changes nothing."""
        config, state, targets, orphans = self._load()
        plan = Plan(remove=orphans)
        changing = set()
        for target in targets:
            stale = any(p in changing or not self.fs.exists(p) for p in target.inputs)
            if not stale:
                try:
                    signature = self._signature(target, self._sources(config, target))
                except BuildError:
                    stale = True
                else:
                    record = state.records.get(target.output)
                    stale = not self._up_to_date(target, record, signature)
            if stale:
                changing.add(target.output)
                plan.build.append(target.output)
        return plan

    def build(self):
        """Bring the outputs up to date and return a BuildResult."""
        config, state, targets, orphans = self._load()
        result = BuildResult()
        for path in orphans:
            self.fs.delete(path)
            del state.records[path]
            state.save()
            result.removed.append(path)
        for target in targets:
            record = state.records.get(target.output)
            try:
                sources = self._sources(config, target)
                signature = self._signature(target, sources)
                if self._up_to_date(target, record, signature):
                    continue
                text = COMMANDS[target.rule.command](sources, target.rule.args)
            except BuildError:
                if record is not None:
                    state.records[target.output] = {"signature": None}
                    state.save()
                    self.fs.delete(target.output)
                raise
            # Own the file before writing it, so that it cannot be orphaned.
            state.records[target.output] = {"signature": None}
            state.save()
            self.fs.write(target.output, text)
            state.records[target.output] = {
                "signature": signature,
                "output": digest(text),
            }
            state.save()
            result.built.append(target.output)
        return result

    def outputs(self):
        """The generated files as of the last build, sorted."""
        records = State.load(self.fs).records
        return sorted(
            path for path, record in records.items()
            if record.get("signature") and self.fs.exists(path)
        )
