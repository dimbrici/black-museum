// Tests for the worker guard: the rules in lib/guard.mjs, and the guard.ts entry loaded
// the way pi loads it through jiti (skipped with an UNVERIFIED reason when pi is absent).

import assert from "node:assert/strict";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, posix, resolve } from "node:path";
import { afterEach, before, beforeEach, describe, test } from "node:test";
import { inOwnFolder } from "../lib/own-folder.ts";
import { GIT_REFUSED, ORCHESTRATOR_GIT_REFUSED, decide, gitMutations, isSecretPath, piSessions, secretReads } from "../lib/guard.mjs";
import { jitiStaticPath } from "./jiti-path.mjs";
import { forAll, gen } from "./property.mjs";

// guard.ts, loaded as pi loads it.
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

describe("guard.ts entry", () => {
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

  test("a session named orchestrator is refused edits outside a folder of its own", async (t) => {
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

describe("guard.ts entry: an unnamed session in a herdr pane", () => {
  const edit = { toolName: "edit", input: { path: "a.py" } };
  const saved = {};
  let dir;

  /** A herdr that says which agent runs in pane p1, and counts how often it is asked. */
  function herdrNames(name) {
    writeFileSync(join(dir, "agents.json"), JSON.stringify({ result: { agents: [{ pane_id: "p1", name }] } }));
  }
  const timesAsked = () => readFileSync(join(dir, "calls"), "utf8").length;

  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "guard-herdr-"));
    const bin = join(dir, "herdr");
    writeFileSync(bin, `#!/bin/sh\nprintf x >> "${dir}/calls"\ncat "${dir}/agents.json"\n`);
    chmodSync(bin, 0o755);
    for (const [key, value] of Object.entries({ HERDR_PANE_ID: "p1", RUN_RELAY_HERDR_BIN: bin })) {
      saved[key] = process.env[key];
      process.env[key] = value;
    }
  });
  afterEach(() => {
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
    rmSync(dir, { recursive: true, force: true });
  });

  test("is the orchestrator when herdr calls it so", async (t) => {
    if (!needs(t)) return;
    herdrNames("orchestrator");
    const { handlers } = await load("", undefined);
    assert.equal((await handlers.tool_call(edit, { cwd: "/nonexistent" })).block, true);
  });

  test("is asked about once per prompt, and a new name counts from the next prompt on", async (t) => {
    if (!needs(t)) return;
    herdrNames("helper");
    const { handlers } = await load("", undefined);
    for (let i = 0; i < 3; i++) assert.equal(await handlers.tool_call(edit, { cwd: "/nonexistent" }), undefined);
    assert.equal(timesAsked(), 1);
    herdrNames("orchestrator");
    await handlers.before_agent_start({}, {});
    assert.equal((await handlers.tool_call(edit, { cwd: "/nonexistent" })).block, true);
    assert.equal(timesAsked(), 2);
  });

  test("a worker's flag wins over the name", async (t) => {
    if (!needs(t)) return;
    herdrNames("orchestrator");
    const { handlers } = await load("implementation", undefined);
    assert.equal(await handlers.tool_call(edit, { cwd: "/nonexistent" }), undefined);
  });
});

describe("pi started from a shell", () => {
  const starts = ["pi providers", "pi", "command pi providers", 'pi -p "hello"', "pi --model x/y", "cd /x && pi models", "echo hi | pi -p", "bash -c 'pi providers'"];
  const harmless = [
    "pi list", "pi --help", "pi -h", "pi --version", "pi -v", "pi --list-models glm", "pi auth check", "pi update pi",
    "pi mcp list", "pi install npm:x", "ls pi", "which pi", "command -v pi", "command -V pi", "if ! command -v pi; then echo no; fi", "pip install x", "npm view pi", "echo pi providers",
  ];

  for (const command of starts) {
    test(`refuses ${command}`, () => {
      assert.equal(piSessions(command).length, 1);
      for (const role of ["implementation", "reviewer", "orchestrator"]) {
        const out = decide({ role, toolName: "bash", input: { command } });
        assert.equal(out?.block, true, role);
        assert.match(out.reason, /starts a new paid session/);
      }
      assert.equal(decide({ role: "", toolName: "bash", input: { command } }), null);
    });
  }
  for (const command of harmless) {
    test(`allows ${command}`, () => assert.deepEqual(piSessions(command), []));
  }
});

describe("decide: the orchestrator", () => {
  const orch = (toolName, input, mayEdit) => decide({ role: "orchestrator", toolName, input, mayEdit });
  const bash = (command) => ({ command });

  test("may try something out in a temporary folder, as the plan guide says", () => {
    const command = `cd "$(mktemp -d)" && cp -r /repo/src . && python3 - <<'E'\nfrom src.count import count\nprint(count("a"))\nE`;
    assert.equal(orch("bash", bash(command)), null);
  });

  test("edits and writes only in the folder of its own package", () => {
    for (const toolName of ["edit", "write"]) {
      assert.equal(orch(toolName, { path: "src/a.py" }, true), null);
      const out = orch(toolName, { path: "src/a.py" }, false);
      assert.equal(out.block, true, toolName);
      for (const words of [/src\/a\.py/, /bm_open/, /self: true/, /Do not search the machine/]) assert.match(out.reason, words);
    }
  });

  test("never changes Git, whoever does the work", () => {
    for (const verb of ORCHESTRATOR_GIT_REFUSED) {
      for (const own of [true, false]) assert.equal(orch("bash", bash(`git ${verb} x`), own).block, true, verb);
    }
    assert.match(orch("bash", bash("git add -A && git commit -m x")).reason, /bm_next commits and merges/);
    assert.match(orch("bash", bash("git commit -m x; git push")).reason, /only the human pushes/);
  });

  test("does not run the scripts behind its tools, but may read them", () => {
    const script = ".planning/orch/roles/open_package.py";
    for (const command of [`python3 ${script} . '{}'`, `./${script} .`, `cd x && python3 /repo/${script} .`, `bash -c "python3 ${script} ."`]) {
      const out = orch("bash", bash(command));
      assert.equal(out?.block, true, command);
      assert.match(out.reason, /bm_open and bm_next/);
    }
    for (const command of [`cat ${script}`, `grep -n risk ${script}`, "python3 tools/open_package.py"]) assert.equal(orch("bash", bash(command)), null, command);
    assert.equal(decide({ role: "implementation", toolName: "bash", input: bash(`python3 ${script}`) }), null);
  });

  test("reads and other commands are never blocked", () => {
    assert.equal(orch("read", { path: "src/a.py" }), null);
    assert.equal(orch("bash", bash("git status && git diff && git log -3")), null);
    assert.equal(orch("bash", bash("make checks")), null);
  });

  test("secrets stay refused in its own folder", () => {
    assert.equal(orch("read", { path: ".env" }, true).block, true);
    assert.equal(orch("edit", { path: ".env" }, true).block, true);
  });

  test("R14 refuses edit and write exactly when not in its own folder or R15 refuses the path", () => {
    const refCheckList = (path) => {
      const norm = posix.normalize(path).replace(/^\/+/, "").toLowerCase();
      const list = ".planning/orch/roles/checks.yaml";
      const scripts = ".planning/checks";
      return (
        norm === list || norm.endsWith("/" + list) ||
        norm === scripts || norm.endsWith("/" + scripts) ||
        norm.startsWith(scripts + "/") || norm.includes("/" + scripts + "/")
      );
    };
    const paths = [
      "src/a.py", "README.md", "docs/x.md", "tests/t.py", "own/T1/src/a.py",
      "own/T2/a.py", "./own/T1/a.py", "own/T1/sub/../a.py", "own/T10/a.py",
      ".planning/orch/roles/checks.yaml", ".planning/checks/own.py", "/repo/.planning/checks/x.sh",
    ];
    const pathGen = gen.pick(paths);
    const caseGen = gen.record({
      toolName: gen.pick(["edit", "write"]),
      path: pathGen,
      mayEdit: gen.bool(),
    });
    forAll(caseGen, ({ toolName, path, mayEdit }) => {
      const blocked = Boolean(decide({ role: "orchestrator", toolName, input: { path }, mayEdit }));
      const expected = !mayEdit || refCheckList(path);
      assert.equal(
        blocked,
        expected,
        `orchestrator ${toolName} path=${path} mayEdit=${mayEdit}: blocked=${blocked}, rule says ${expected}`,
      );
    }, { runs: 300, seed: 5150 });
  });

  test("an unnamed session is not the orchestrator", async (t) => {
    if (!needs(t)) return;
    const bare = await load("", undefined);
    assert.equal(await bare.handlers.tool_call({ toolName: "edit", input: { path: "a.py" } }, { cwd: "/x" }), undefined);
  });
});

describe("inOwnFolder", () => {
  let root;
  let repo;
  let own;
  const lanes = (id, implementation) => writeFileSync(join(repo, ".planning", "ledger", `${id}.lanes.json`), JSON.stringify({ implementation }));

  beforeEach(() => {
    root = mkdtempSync(join(tmpdir(), "own-folder-"));
    repo = join(root, "app");
    own = join(root, "app.worktrees", "T1");
    for (const dir of [join(repo, ".planning", "ledger"), join(repo, "src"), join(own, "src"), join(root, "app.worktrees", "T2"), `${own}0`]) mkdirSync(dir, { recursive: true });
    writeFileSync(join(own, "src", "a.py"), "");
    lanes("T1", { own });
    lanes("T2", { agent: "t2_executor" });
  });
  afterEach(() => rmSync(root, { recursive: true, force: true }));

  test("files in the folder, existing or new, absolute or relative", () => {
    for (const path of [join(own, "src", "a.py"), join(own, "new", "dir", "b.py"), "../app.worktrees/T1/c.py"]) {
      assert.equal(inOwnFolder(repo, path), true, path);
    }
  });

  test("nothing else, however it is spelled", () => {
    for (const path of ["", "src/a.py", own, join(own, "..", "T2", "a.py"), `${own}0/a.py`, `${own}/../../app/src/a.py`, join(own, ".git"), join(own, "sub", ".git", "config"), join(repo, ".planning", "ledger", "T1.checks.json")]) {
      assert.equal(inOwnFolder(repo, path), false, path);
    }
  });

  test("a link inside the folder does not lead out of it", () => {
    symlinkSync(join(repo, "src"), join(own, "out"));
    symlinkSync(join(repo, "src", "missing.py"), join(own, "dangling.py"));
    assert.equal(inOwnFolder(repo, join(own, "out", "a.py")), false);
    assert.equal(inOwnFolder(repo, join(own, "dangling.py")), false);
  });

  test("the folder closes when the work is merged, replaced or handed to a worker", () => {
    lanes("T1", { own, void: true });
    assert.equal(inOwnFolder(repo, join(own, "src", "a.py")), false);
  });

  test("a plan is open to edits until its package is opened", async (t) => {
    if (!needs(t)) return;
    const { handlers } = await load("", "orchestrator");
    const ledger = join(repo, ".planning", "ledger");
    const edit = (path) => handlers.tool_call({ toolName: "edit", input: { path } }, { cwd: repo });
    writeFileSync(join(ledger, "T7.plan.md"), "");
    assert.equal(await edit(".planning/ledger/T7.plan.md"), undefined);
    for (const path of ["T8.plan.md", "T7.md", "T7.package.yaml", "sub/T7.plan.md"]) assert.equal((await edit(join(ledger, path))).block, true, path);
    symlinkSync(join(repo, "src", "a.py"), join(ledger, "T9.plan.md"));
    assert.equal((await edit(join(ledger, "T9.plan.md"))).block, true);
    writeFileSync(join(ledger, "T7.package.yaml"), "");
    assert.equal((await edit(join(ledger, "T7.plan.md"))).block, true);
  });

  test("the extension asks it on every edit of the orchestrator", async (t) => {
    if (!needs(t)) return;
    const { handlers } = await load("", "orchestrator");
    const edit = (path) => handlers.tool_call({ toolName: "edit", input: { path } }, { cwd: repo });
    assert.equal(await edit(join(own, "src", "a.py")), undefined);
    assert.equal((await edit(join(repo, "src", "a.py"))).block, true);
  });
});

describe("the orchestrator may look with git", () => {
  const off = (command) => decide({ role: "orchestrator", toolName: "bash", input: { command } });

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

describe("the list of checks", () => {
  const LIST = ".planning/orch/roles/checks.yaml";

  test("no role edits or writes it, however the path is spelled", () => {
    for (const role of ["orchestrator", "implementation", "reviewer"]) {
      for (const toolName of ["edit", "write"]) {
        for (const path of [LIST, `/repo/${LIST}`, "./.planning//orch/x/../roles/checks.yaml", ".planning/orch/roles/Checks.yaml", ".planning/checks/own.py", "/repo/.planning/checks/lib/x.sh"]) {
          const res = decide({ role, toolName, input: { path }, mayEdit: true });
          assert.equal(res?.block, true, `${role} ${toolName} ${path}`);
          assert.match(res.reason, /only the human changes/);
        }
      }
    }
  });

  test("R15 every role, edit and write, on every generated spelling of the checks list and checks folder", () => {
    const bases = [
      ".planning/orch/roles/checks.yaml",
      ".planning/checks/own.py",
      ".planning/checks",
      ".planning/checks/sub/x.sh",
    ];
    const spellings = bases.flatMap((base) => [
      base,
      "./" + base,
      "../repo/" + base,
      "/repo/" + base,
      base.toUpperCase(),
      base.replace(".planning", ".Planning"),
      base.replace("/", "//"),
      base.replace("/checks", "/./checks"),
      base.replace(".planning/", ".planning/x/../"),
      ...(base.endsWith("checks") ? [base + "/"] : []),
    ]);
    const roles = [
      "orchestrator", "implementation", "reviewer", "reviewer_backup", "executor",
      "planner", "planning", "architect", "interlocutor", "deliberation", "research",
    ];
    const cases = [];
    for (const role of roles) {
      for (const toolName of ["edit", "write"]) {
        for (const path of spellings) cases.push({ role, toolName, path });
      }
    }
    let index = 0;
    forAll(() => cases[index++], ({ role, toolName, path }) => {
      const res = decide({ role, toolName, input: { path }, mayEdit: true });
      assert.equal(res?.block, true, `${role} ${toolName} ${path}: not refused`);
      assert.match(res.reason, /only the human changes/);
    }, { runs: cases.length, seed: 31 });
  });

  test("reading it, its source in the framework and other files of that folder stay open", () => {
    assert.equal(decide({ role: "implementation", toolName: "read", input: { path: LIST } }), null);
    assert.equal(decide({ role: "implementation", toolName: "edit", input: { path: "framework/roles/checks.yaml" } }), null);
    assert.equal(decide({ role: "implementation", toolName: "write", input: { path: ".planning/orch/roles/models.yaml" } }), null);
    assert.equal(decide({ role: "implementation", toolName: "edit", input: { path: "src/.planning-checks/a.py" } }), null);
  });

  test("an interactive session, which has no role, may edit it for the human", () => {
    assert.equal(decide({ role: "", toolName: "edit", input: { path: LIST } }), null);
  });
});
