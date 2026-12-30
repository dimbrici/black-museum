"""Profiles: named layers in config files, with inheritance."""
from . import migrate
from .errors import ParseError, ProfileError


class Profiles:
    def __init__(self):
        self.bodies = {}   # name -> [(path, layer)], in file order
        self.parents = {}  # name -> [name]

    def collect(self, data, path):
        """Remove ``profiles`` from a file's data and remember its content."""
        if "profiles" not in data:
            return
        table = data.pop("profiles")
        if not isinstance(table, dict):
            raise ParseError(f"{path}: 'profiles' must be an object")
        for name, body in table.items():
            if not isinstance(body, dict):
                raise ParseError(f"{path}: profile {name!r} must be an object")
            body = dict(body)
            if "extends" in body:
                parents = body.pop("extends")
                if isinstance(parents, str):
                    parents = [parents]
                if not isinstance(parents, list) or not all(
                        isinstance(p, str) for p in parents):
                    raise ParseError(
                        f"{path}: profile {name!r}: 'extends' must be a name or a list")
                self.parents[name] = parents
            try:
                layer = migrate.upgrade(body)
            except AttributeError:
                raise ParseError(f"{path}: cannot read renamed keys") from None
            self.bodies.setdefault(name, []).append((path, layer))

    def layers(self, selected):
        """``(source_name, layer)`` for ``selected`` and its ancestors."""
        order = []
        self._visit(selected, [], order)
        for name in order:
            for path, layer in self.bodies[name]:
                yield f"profile:{name}:{path}", layer

    def _visit(self, name, trail, order):
        if name in trail:
            cycle = " -> ".join(trail[trail.index(name):] + [name])
            raise ProfileError(f"profile cycle: {cycle}")
        if name in order:
            return
        if name not in self.bodies:
            via = f" (extended by {trail[-1]!r})" if trail else ""
            raise ProfileError(f"undefined profile {name!r}{via}")
        for parent in self.parents.get(name, []):
            self._visit(parent, trail + [name], order)
        order.append(name)
