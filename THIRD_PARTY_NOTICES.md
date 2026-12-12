# Third-party notices

This repository is MIT-licensed (see `LICENSE`). Parts of it come from other MIT-licensed
projects. Their copyright and permission notices are kept here, once, as the licence requires.

## craft-mode (`framework/skills/code-factory/SKILL.md`)

Vendored from <https://github.com/unclebob/ub-mode> at commit
`3da62bf3fcfd2034de41f30d920d2739e566171f` (2026-11-02), by explicit human request.

Local changes: the front matter names the skill `code-factory` and adds `metadata.scope: portable`;
the top-level title reads `craft-mode`; a section after the marker
`<!-- Local addition below; not upstream. -->` points to `LOCAL.md` and `references/` and sets the
branch-naming rule; a `markdownlint-disable MD025` comment and one blank line were added. Between
the front matter and that marker the body is unchanged, so an upstream update is a diff of that span.

```text
MIT License

Copyright (c) 2026 Robert C. Martin

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## review-structure (`references/`, `evals/`)

Vendored from <https://github.com/tyshkovskii/reviewing-code-modularity-skill> (upstream commit not
recorded). `SKILL.md` is this repository's own; it merges four earlier skills of this repository.
Upstream modes were renamed: Mode A is diff, Mode B is discover, Mode C is the Deepen step of
discover, and Mode D moved to `refactor-code`. `evals/evals.json` names the skill `review-structure`.

```text
MIT License

Copyright (c) 2026 Artur Tyshkovskii

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## pstack (adapted text)

Adapted from the pstack skills of <https://github.com/cursor/plugins> (2026-11-30):

- `framework/skills/code-factory/references/redesign-from-first-principles.md`,
  `subtract-before-you-add.md` and `test-behavior-not-implementation.md`
- the "Never block on the human" section of `house-rules` and its `references/approval-required.md`

The copyright line below is taken from a public mirror of that project
(<https://github.com/sub4biz/potato-pstack>), because the original repository could not be read when
this file was written. Check it against the upstream `LICENSE`.

```text
MIT License

Copyright (c) 2026 Lauren Tan

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Ideas only

`code-factory/references/read-your-diff.md`, `language-checks.md` and `migrations.md` are written in
our own words from the ideas of `@firstpick/pi-skill-code-quality` 0.2.0 (MIT, Copyright (c) 2026
Firstpick, <https://github.com/Firstp1ck/pi-coding-agent-forge>). No text is copied, so no notice is
required; the credit is a courtesy.
