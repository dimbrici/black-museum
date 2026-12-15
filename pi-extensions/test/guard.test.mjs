// Tests for the worker guard: the rules in lib/guard.mjs, and the guard.ts entry loaded
// the way pi loads it through jiti (skipped with an UNVERIFIED reason when pi is absent).

import assert from "node:assert/strict";
import { dirname, join, resolve } from "node:path";
import { before, describe, test } from "node:test";
import { GIT_REFUSED, ORCHESTRATOR_GIT_REFUSED, decide, fastTrackOpen, fastTrackWhy, gitMutations, isSecretPath, secretReads } from "../lib/guard.mjs";
import { jitiStaticPath } from "./jiti-path.mjs";

describe("gitMutations", () => {
  for (const verb of GIT_REFUSED) {
    test(`refuses git ${verb}`, () => {
      assert.deepEqual(gitMutations(`git ${verb} origin main`), [verb]);
    });
  }

  test("lists all eight verbs", () => {
    assert.deepEqual([...GIT_REFUSED], ["push", "pull", "merge", "rebase", "reset", "checkout", "switch", "stash"]);
    assert.ok(Object.isFrozen(GIT_REFUSED));
  });

  const refused = {
    "semicolon": "echo hi; git push",
    "and": "git add . && git push",
    "or": "false || git reset --hard",
    "pipe": "echo x | git stash",
    "background": "sleep 1 & git checkout main",
    "newline": "echo hi\ngit merge dev",
    "dollar substitution": "echo $(git pull)",
    "backticks": "echo `git rebase main`",
    "substitution in double quotes": 'echo "$(git switch dev)"',
    "env assignment": "FOO=1 BAR=2 git push",
    "sudo": "sudo git push",
    "env": "env GIT_X=1 git push",
    "command": "command git push",
    "exec": "exec git push",
    "nohup": "nohup git push",
    "time": "time git push",
    "nice": "nice -n 5 git push",
    "stacked wrappers": "sudo env FOO=1 nohup git push",
    "git path": "/usr/bin/git push",
    "-C": "git -C /tmp/repo push",
    "-c": "git -c user.name=x push",
    "--git-dir=": "git --git-dir=/x/.git push",
    "--git-dir space": "git --git-dir /x/.git push",
    "--work-tree=": "git --work-tree=/x checkout main",
    "--no-pager": "git --no-pager stash",
    "-P": "git -P reset",
    "--bare": "git --bare push",
    "many options": "git -C /x -c a=b --no-pager push",
    "bash -c": "bash -c 'git push'",
    "sh -c": 'sh -c "git reset --hard"',
    "bash -lc": "bash -lc 'git pull'",
    "eval": "eval 'git merge x'",
    "nested shells": `bash -c "sh -c 'git push'"`,
    "subshell parens": "(git push)",
    "brace group": "{ git push; }",
    "quoted verb": "git 'push'",
  };
  for (const [name, command] of Object.entries(refused)) {
    test(`refuses: ${name}`, () => {
      assert.ok(gitMutations(command).length > 0, command);
    });
  }

  const allowed = [
    "git commit -m 'work'",
    "git add src/a.ts",
    "git status",
    "git diff HEAD~1",
    "git log --oneline",
    "git -C /x log",
    "git show HEAD",
    "git branch --list",
    'grep -rn "git push" docs',
    "echo 'git reset'",
    'git commit -m "no git push here"',
    "cat notes.txt | grep checkout",
    "bash -c 'git status'",
    "echo $(git rev-parse HEAD)",
    "npm run push",
    "",
  ];
  for (const command of allowed) {
    test(`allows: ${command || "(empty)"}`, () => {
      assert.deepEqual(gitMutations(command), []);
    });
  }
});

describe("isSecretPath", () => {
  const yes = [
    ".env", "./.env", "/app/.env", "~/.env", ".env.local", ".env.production", "a/b/.env.staging",
    ".netrc", "~/.netrc", ".pgpass", ".pypirc", ".npmrc",
    "id_rsa", "~/.ssh/id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "/srv/app/.ssh/id_ed25519",
    "cert.pem", "tls.key", "store.p12", "store.pfx", "dir/CERT.PEM",
  ];
  const no = [
    ".env.example", ".env.sample", ".env.template", ".env.dist", "sub/.env.example",
    "id_rsa.pub", "id_ed25519.pub", "README.md", "env.ts", "src/environment.ts", "keys.md", "package.json", "",
  ];
  for (const p of yes) test(`secret: ${p}`, () => assert.equal(isSecretPath(p), true));
  for (const p of no) test(`not secret: ${p || "(empty)"}`, () => assert.equal(isSecretPath(p), false));
  test("non-string is not secret", () => assert.equal(isSecretPath(undefined), false));
});

describe("secretReads", () => {
  const refused = [
    "cat .env",
    "source .env",
    ". .env",
    "grep X .env",
    "cp .env /tmp/x",
    "python3 -c 'print(1)' < .env",
    "cat < ./.env",
    "echo hi && cat ~/.netrc",
    "cat a.txt | tee .env.local",
    "cat $(echo x) .env",
    "echo $(cat .env)",
    "bash -c 'cat .env'",
    "head -n1 /srv/app/.ssh/id_rsa",
    "openssl x509 -in cert.pem",
  ];
  for (const command of refused) {
    test(`refuses: ${command}`, () => assert.ok(secretReads(command).length > 0, command));
  }

  const allowed = [
    "ls .env",
    "test -f .env",
    "[ -f .env ]",
    "stat .env",
    "rm .env",
    "touch .env",
    "mkdir .env.d",
    "cat .env.example",
    "cat README.md",
    "git status",
    "ls -la && cat package.json",
    "",
  ];
  for (const command of allowed) {
    test(`allows: ${command || "(empty)"}`, () => assert.deepEqual(secretReads(command), []));
  }

  test("exemption is per segment", () => {
    assert.deepEqual(secretReads("ls .env; cat .env"), [".env"]);
  });
});

describe("decide", () => {
  const bash = (command) => ({ toolName: "bash", input: { command } });

  test("no role allows everything", () => {
    for (const role of [undefined, "", null]) {
      assert.equal(decide({ role, ...bash("git push") }), null);
      assert.equal(decide({ role, ...bash("cat .env") }), null);
      assert.equal(decide({ role, toolName: "read", input: { path: ".env" } }), null);
    }
  });

  test("implementation: git push is blocked with a one-sentence reason", () => {
    const out = decide({ role: "implementation", ...bash("git push origin x") });
    assert.equal(out.block, true);
    assert.match(out.reason, /`git push`/);
    assert.match(out.reason, /executors do not change history or branches/);
  });

  test("implementation: commit, add, status, diff, log allowed", () => {
    for (const c of ["git commit -m x", "git add a", "git status", "git diff", "git log"]) {
      assert.equal(decide({ role: "implementation", ...bash(c) }), null, c);
    }
  });

  test("other roles may run git checkout", () => {
    assert.equal(decide({ role: "reviewer", ...bash("git checkout main") }), null);
  });

  test("any role: secret reads are blocked", () => {
    for (const role of ["reviewer", "implementation", "planner"]) {
      const out = decide({ role, ...bash("cat .env") });
      assert.equal(out.block, true);
      assert.match(out.reason, /AUTH_REQUIRED/);
      assert.match(out.reason, /`\.env`/);
    }
    for (const toolName of ["read", "grep", "edit"]) {
      const out = decide({ role: "reviewer", toolName, input: { path: "./.env" } });
      assert.equal(out.block, true, toolName);
    }
  });

  test("ordinary reads and unknown tools are allowed", () => {
    assert.equal(decide({ role: "reviewer", toolName: "read", input: { path: "src/a.ts" } }), null);
    assert.equal(decide({ role: "reviewer", toolName: "grep", input: { pattern: ".env" } }), null);
    assert.equal(decide({ role: "reviewer", toolName: "ls", input: { path: "." } }), null);
    assert.equal(decide({ role: "reviewer", toolName: "bash", input: {} }), null);
    assert.equal(decide({ role: "reviewer", toolName: "read", input: undefined }), null);
  });
});

describe("fastTrackOpen", () => {
  test("only when every open package is low-risk", () => {
    assert.equal(fastTrackOpen({ T1: "low-risk", T2: "low-risk" }), true);
    assert.equal(fastTrackOpen({ T1: "low-risk", T2: "medium-risk" }), false);
    assert.equal(fastTrackOpen({ T1: "high-risk" }), false);
    assert.equal(fastTrackOpen({ T1: "unknown" }), false);
  });
  test("no package, or no answer, is not the fast track", () => {
    assert.equal(fastTrackOpen({}), false);
    assert.equal(fastTrackOpen(undefined), false);
    assert.equal(fastTrackOpen(null), false);
  });
});

describe("fastTrackWhy and the refusal text", () => {
  test("names the packages that close the fast track", () => {
    assert.equal(fastTrackWhy({ T1: "low-risk" }), null);
    assert.match(fastTrackWhy({ T1: "low-risk", T2: "medium-risk", T3: "unknown" }), /T2 \(medium-risk\), T3 \(unknown\)/);
    assert.doesNotMatch(fastTrackWhy({ T1: "low-risk", T2: "high-risk" }), /T1/);
  });

  test("gives the reason a package is not low-risk", () => {
    const why = fastTrackWhy({ T3: "medium-risk" }, { T3: "LOW work on a small implementation model" });
    assert.match(why, /T3 \(medium-risk: LOW work on a small implementation model\)/);
  });

  test("says when there is no open package, or the routes could not be read", () => {
    assert.match(fastTrackWhy({}), /no package is open/);
    assert.match(fastTrackWhy(undefined), /could not be read/);
  });

  test("a refusal says why and what to do instead", () => {
    const out = decide({
      role: "orchestrator", toolName: "bash", input: { command: "git commit -m x" },
      fastTrack: false, fastTrackReason: fastTrackWhy({ T2: "medium-risk" }),
    });
    assert.equal(out.block, true);
    assert.match(out.reason, /T2 \(medium-risk\)/);
    assert.match(out.reason, /ledger_update/);
    assert.match(out.reason, /orch_dispatch role=implementation/);
    assert.match(out.reason, /Do not search the machine/);
  });

  test("an edit refusal carries the same advice, and a push refusal says what to tell the human", () => {
    const edit = decide({ role: "orchestrator", toolName: "edit", input: { path: "a" }, fastTrackReason: "no package is open" });
    assert.match(edit.reason, /no package is open/);
    assert.match(edit.reason, /orch_dispatch/);
    const push = decide({ role: "orchestrator", toolName: "bash", input: { command: "git push" }, fastTrack: true });
    assert.match(push.reason, /tell the human/);
  });
});

describe("decide: the orchestrator", () => {
  const orch = (toolName, input, fastTrack) => decide({ role: "orchestrator", toolName, input, fastTrack });
  const bash = (command) => ({ command });

  test("off the fast track, edit, write and git mutations are refused", () => {
    for (const toolName of ["edit", "write"]) {
      const out = orch(toolName, { path: "src/a.py" }, false);
      assert.equal(out.block, true, toolName);
      assert.match(out.reason, /every open package is low-risk/);
    }
    for (const verb of ORCHESTRATOR_GIT_REFUSED) {
      assert.equal(orch("bash", bash(`git ${verb} x`), false).block, true, verb);
    }
  });

  test("on the fast track the orchestrator edits, commits and merges", () => {
    assert.equal(orch("edit", { path: "src/a.py" }, true), null);
    assert.equal(orch("write", { path: "src/a.py" }, true), null);
    for (const c of ["git add -A", "git commit -m x", "git merge pkg/T1", "git worktree add ../w"]) {
      assert.equal(orch("bash", bash(c), true), null, c);
    }
  });

  test("git push is refused on every route", () => {
    for (const fastTrack of [true, false]) {
      const out = orch("bash", bash("git push origin main"), fastTrack);
      assert.equal(out.block, true);
      assert.match(out.reason, /only the human pushes/);
    }
  });

  test("reads and other commands are never blocked", () => {
    assert.equal(orch("read", { path: "src/a.py" }, false), null);
    assert.equal(orch("bash", bash("git status && git diff && git log -3"), false), null);
    assert.equal(orch("bash", bash("make checks"), false), null);
  });

  test("secrets stay refused on the fast track", () => {
    assert.equal(orch("read", { path: ".env" }, true).block, true);
  });

  test("workers are unaffected by fastTrack", () => {
    assert.equal(decide({ role: "implementation", toolName: "bash", input: bash("git push"), fastTrack: true }).block, true);
    assert.equal(decide({ role: "implementation", toolName: "edit", input: { path: "a" }, fastTrack: false }), null);
  });
});

describe("guard.ts entry", () => {
  let entry;
  let loadError;

  async function load(flagValue, sessionName) {
    const jitiStatic = jitiStaticPath();
    const { createJiti } = await import(jitiStatic);
    const jiti = createJiti(import.meta.url, { moduleCache: false });
    const factory = await jiti.import(join(import.meta.dirname, "..", "guard.ts"), { default: true });
    const flags = [];
    const handlers = {};
    factory({
      registerFlag: (name, opts) => flags.push({ name, opts }),
      getFlag: (name) => (name === "orch-role" ? flagValue : undefined),
      getSessionName: () => sessionName,
      exec: async () => ({ code: 1, stdout: "", stderr: "" }),
      on: (event, handler) => (handlers[event] = handler),
    });
    return { flags, handlers };
  }

  before(async () => {
    try {
      resolve(dirname(jitiStaticPath()));
      entry = await load("implementation");
    } catch (cause) {
      loadError = cause.message;
    }
  });

  function needs(t) {
    if (entry) return true;
    t.skip(`UNVERIFIED: pi loader not available (${loadError})`);
    return false;
  }

  test("registers the orch-role flag", (t) => {
    if (!needs(t)) return;
    assert.equal(entry.flags[0].name, "orch-role");
    assert.equal(entry.flags[0].opts.type, "string");
    assert.equal(entry.flags[0].opts.default, "");
  });

  test("blocks a refused call and allows others", async (t) => {
    if (!needs(t)) return;
    const hook = entry.handlers.tool_call;
    const blocked = await hook({ toolName: "bash", input: { command: "git push" } }, {});
    assert.equal(blocked.block, true);
    assert.equal(await hook({ toolName: "bash", input: { command: "git status" } }, {}), undefined);
  });

  test("without the flag nothing is blocked", async (t) => {
    if (!needs(t)) return;
    const bare = await load("");
    const hook = bare.handlers.tool_call;
    assert.equal(await hook({ toolName: "bash", input: { command: "git push" } }, {}), undefined);
    assert.equal(await hook({ toolName: "read", input: { path: ".env" } }, {}), undefined);
  });

  test("a session named orchestrator is refused edits when the route lookup fails", async (t) => {
    if (!needs(t)) return;
    const orch = await load("", "orchestrator");
    const hook = orch.handlers.tool_call;
    const out = await hook({ toolName: "edit", input: { path: "a.py" } }, { cwd: "/nonexistent" });
    assert.equal(out.block, true);
    assert.equal(await hook({ toolName: "read", input: { path: "a.py" } }, { cwd: "/nonexistent" }), undefined);
  });

  test("an unnamed session is not the orchestrator", async (t) => {
    if (!needs(t)) return;
    const bare = await load("", undefined);
    assert.equal(await bare.handlers.tool_call({ toolName: "edit", input: { path: "a.py" } }, { cwd: "/x" }), undefined);
  });
});

describe("the orchestrator may look with git", () => {
  const off = (command) => decide({ role: "orchestrator", toolName: "bash", input: { command }, fastTrack: false });

  for (const command of [
    "git branch", "git branch --show-current", "git branch -a", "git branch -vv", "git branch --list 'task/*'",
    "git worktree list", "git worktree list --porcelain", "git stash list", "git stash show -p",
    "git tag", "git tag -l 'v*'", "git status && git branch --show-current",
  ]) {
    test(`allows ${command}`, () => assert.equal(off(command), null));
  }

  for (const command of [
    "git branch task/t1", "git branch -D old", "git branch -m a b", "git branch --set-upstream-to=origin/x",
    "git worktree add ../w", "git worktree remove ../w", "git worktree prune", "git stash", "git stash drop",
    "git tag v1", "git tag -d v1", "git switch -c x", "git checkout -b x", "git commit -m x",
  ]) {
    test(`still refuses ${command}`, () => assert.equal(off(command).block, true));
  }
});
