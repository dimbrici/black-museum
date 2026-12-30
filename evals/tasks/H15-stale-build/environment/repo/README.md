# minibuild

A small incremental build tool for text files. It works on an in-memory
filesystem (`MemoryFS`), so builds are fast and repeatable.

`build.json`:

```json
{
  "vars": {"site": "Docs"},
  "include_dirs": ["inc", "vendor/inc"],
  "rules": [
    {"name": "pages", "each": "src/*.md", "output": "out/{stem}.txt",
     "command": "page", "args": {"title": "${site}"}},
    {"name": "bundle", "all": ["out/*.txt"], "output": "out/all.bundle",
     "command": "concat"}
  ]
}
```

* An `each` rule makes one output per file that matches its pattern; `{stem}` is
  the file name without directory and last extension.
* An `all` rule makes one output from every file that matches any of its
  patterns, in sorted order. While nothing matches, it has no output.
* `*` matches within one directory level only.
* Rules may be listed in any order, and the output of one rule can be the input
  of another. One build settles the whole chain.
* A line `@include NAME` in an input is replaced by the text of NAME, looked up
  first in the directory of the file that contains the line and then in each of
  `include_dirs` in order; the first file found wins.
* `${var}` in an argument is replaced by the variable's value.

The guarantees a build gives are written in `minibuild/builder.py`.

The tool keeps its own data under `.build/` and nowhere else.

    python -m pytest tests
