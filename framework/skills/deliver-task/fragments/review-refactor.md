## This package is a refactor

The handoff check has already compared the checks, the golden output and the metric between the base and the head. Do not repeat that comparison. Judge what code cannot: the structure really changed rather than moved, the change stays inside the refactor's scope with no unrelated cleanup, and it adds no abstraction, indirection or configuration that the metric does not pay for. Your cases show that behaviour is the same; a behaviour change they catch is BLOCKING, whatever the handoff check said. The rest are notes.
