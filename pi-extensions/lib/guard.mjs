// Worker guard rules: pure, no I/O. The entry is ../guard.ts.
//
// Rules that used to be prose advice, and one that keeps the checks out of the hands they judge:
//   1. an executor (role `implementation`) does not move history or the working tree;
//   2. no worker reads secret files;
//   3. no role edits the list of checks (.planning/orch/roles/checks.yaml) or its scripts (.planning/checks/).
// Shell text is split into commands by a small quote-aware scanner, not one regex.

import { posix } from "node:path";

// Case-insensitive, because macOS opens the same file under either spelling.
const CHECK_LIST_RE = /(^|\/)\.planning\/(orch\/roles\/checks\.yaml$|checks(\/|$))/i;

export const GIT_REFUSED = Object.freeze(["push", "pull", "merge", "rebase", "reset", "checkout", "switch", "stash"]);

// What the Orchestrator may not run unless it is on the low-risk fast track: every
// command that changes history, branches, worktrees or files. `push` is in the list for
// the fast track too: only the human pushes.
export const ORCHESTRATOR_GIT_REFUSED = Object.freeze([
  ...GIT_REFUSED, "add", "commit", "rm", "mv", "worktree", "branch", "tag", "cherry-pick", "revert", "restore", "clean", "apply", "am",
]);
export const ORCHESTRATOR_GIT_ALWAYS_REFUSED = Object.freeze(["push"]);

const WRAPPERS = new Set(["sudo", "env", "command", "exec", "nohup", "time", "nice"]);
const WRAPPER_VALUE_OPTS = new Set(["-u", "-g", "-h", "-p", "-C", "-n", "-S"]);
const KEYWORDS = new Set(["{", "}", "!", "if", "then", "else", "elif", "do", "while", "until", "fi", "done"]);
const SHELLS = new Set(["bash", "sh", "zsh", "dash", "ksh"]);
const GIT_VALUE_OPTS = new Set(["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix"]);
const NO_REVEAL = new Set(["ls", "test", "[", "stat", "rm", "touch", "mkdir"]);
const SAFE_ENV_SUFFIX = new Set(["example", "sample", "template", "dist"]);
const SECRET_NAMES = new Set([".netrc", ".pgpass", ".pypirc", ".npmrc", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"]);
const SECRET_EXTS = [".pem", ".key", ".p12", ".pfx"];

const base = (word) => word.slice(word.lastIndexOf("/") + 1);

/**
 * Split a command string into simple commands (arrays of unquoted words) and the
 * inner text of every `$(...)` or backtick substitution, which run as commands too.
 * Text inside single quotes is never a substitution.
 */
function scan(command) {
  const segments = [];
  const subs = [];
  let words = [];
  let word = "";
  let inWord = false;
  const endWord = () => {
    if (inWord) words.push(word);
    word = "";
    inWord = false;
  };
  const endSegment = () => {
    endWord();
    if (words.length) segments.push(words);
    words = [];
  };
  const s = String(command ?? "");
  // Index just past the `)` that closes a `$(` whose body starts at `from`.
  const closeParen = (from) => {
    let depth = 1;
    let j = from;
    while (j < s.length && depth > 0) {
      if (s[j] === "(") depth++;
      else if (s[j] === ")") depth--;
      j++;
    }
    return j;
  };
  const substitution = (i) => {
    // Returns the next index when a substitution starts at i, else -1.
    if (s[i] === "$" && s[i + 1] === "(") {
      const end = closeParen(i + 2);
      subs.push(s.slice(i + 2, end - 1));
      return end;
    }
    if (s[i] === "`") {
      const end = s.indexOf("`", i + 1);
      const stop = end === -1 ? s.length : end;
      subs.push(s.slice(i + 1, stop));
      return stop + 1;
    }
    return -1;
  };

  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (c === "'") {
      const end = s.indexOf("'", i + 1);
      const stop = end === -1 ? s.length : end;
      word += s.slice(i + 1, stop);
      inWord = true;
      i = stop + 1;
    } else if (c === '"') {
      inWord = true;
      i++;
      while (i < s.length && s[i] !== '"') {
        if (s[i] === "\\" && i + 1 < s.length) {
          word += s[i] + s[i + 1];
          i += 2;
          continue;
        }
        const next = substitution(i);
        if (next !== -1) {
          i = next;
          continue;
        }
        word += s[i++];
      }
      i++;
    } else if (c === "\\" && i + 1 < s.length) {
      word += s[i + 1];
      inWord = true;
      i += 2;
    } else {
      const next = substitution(i);
      if (next !== -1) {
        i = next;
      } else if (c === ";" || c === "&" || c === "|" || c === "\n" || c === "(" || c === ")") {
        endSegment();
        i++;
      } else if (c === "<") {
        endWord();
        i++;
      } else if (c === " " || c === "\t" || c === "\r") {
        endWord();
        i++;
      } else {
        word += c;
        inWord = true;
        i++;
      }
    }
  }
  endSegment();
  return { segments, subs };
}

/** Drop leading keywords, env assignments and wrappers; return the words from the real command. */
function stripPrefix(words) {
  let k = 0;
  while (k < words.length) {
    const w = words[k];
    if (KEYWORDS.has(w) || /^[A-Za-z_][A-Za-z0-9_]*=/.test(w)) {
      k++;
    } else if (WRAPPERS.has(base(w))) {
      k++;
      while (k < words.length && words[k].startsWith("-")) {
        k += WRAPPER_VALUE_OPTS.has(words[k]) ? 2 : 1;
      }
    } else {
      break;
    }
  }
  return words.slice(k);
}

/** Inner command strings of `bash -c '...'` and `eval '...'`. */
function nested(words) {
  const name = base(words[0] ?? "");
  if (name === "eval") return [words.slice(1).join(" ")];
  if (!SHELLS.has(name)) return [];
  const out = [];
  for (let k = 1; k < words.length; k++) {
    if (/^-[A-Za-z]*c[A-Za-z]*$/.test(words[k]) && words[k + 1] !== undefined) out.push(words[k + 1]);
  }
  return out;
}

/** The refused git subcommand a single command runs, or "". */
function gitVerb(words, refused = GIT_REFUSED, allowReads = false) {
  if (base(words[0] ?? "") !== "git") return "";
  let k = 1;
  while (k < words.length && words[k].startsWith("-")) {
    k += GIT_VALUE_OPTS.has(words[k]) ? 2 : 1;
  }
  if (!refused.includes(words[k])) return "";
  return allowReads && isGitRead(words[k], words.slice(k + 1)) ? "" : words[k];
}

const BRANCH_READ_OPTS = new Set(["--show-current", "--list", "-l", "-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--sort", "--format"]);
const TAG_READ_OPTS = new Set(["-l", "--list", "-n", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--sort", "--format"]);

/** `git branch` or `git tag` that only lists: options all read-only, and a bare name only as a pattern after --list. */
function listsOnly(args, readOpts) {
  const hasList = args.some((a) => a === "--list" || a === "-l");
  const names = args.filter((a) => !a.startsWith("-"));
  const options = args.filter((a) => a.startsWith("-"));
  return options.every((a) => readOpts.has(a.split("=")[0])) && (names.length === 0 || hasList);
}

/** True when a verb that can change things is used only to look: `git branch --show-current`, `git worktree list`. */
function isGitRead(verb, args) {
  if (verb === "worktree") return args[0] === "list";
  if (verb === "stash") return args[0] === "list" || args[0] === "show";
  if (verb === "branch") return listsOnly(args, BRANCH_READ_OPTS);
  if (verb === "tag") return listsOnly(args, TAG_READ_OPTS);
  return false;
}

// `git commit` options that take a value (the next word, unless written --opt=value or -mvalue), and
// the ones that stage or select files themselves, so the committed tree would not be the gated one.
const COMMIT_VALUE_LONG = new Set(["--message", "--file", "--reuse-message", "--reedit-message", "--author", "--date", "--cleanup", "--template", "--trailer", "--fixup", "--squash"]);
const COMMIT_VALUE_SHORT = new Set(["m", "F", "C", "c", "t"]);
const COMMIT_SELECTING_LONG = new Set(["--all", "--include", "--only", "--amend", "--patch", "--interactive", "--pathspec-from-file", "--pathspec-file-nul"]);
const COMMIT_SELECTING_SHORT = new Set(["a", "i", "o", "p"]);

/** The option or word of a `git commit` (arguments after the verb) that selects files, or "". */
function commitSelects(args) {
  for (let k = 0; k < args.length; k++) {
    const a = args[k];
    if (a === "--") return "--";
    if (a.startsWith("--")) {
      const name = a.split("=")[0];
      if (COMMIT_SELECTING_LONG.has(name)) return name;
      if (COMMIT_VALUE_LONG.has(name) && !a.includes("=")) k++;
    } else if (a.startsWith("-") && a.length > 1) {
      for (let j = 1; j < a.length; j++) {
        if (COMMIT_SELECTING_SHORT.has(a[j])) return `-${a[j]}`;
        if (COMMIT_VALUE_SHORT.has(a[j])) {
          if (j === a.length - 1) k++;
          break;
        }
      }
    } else {
      return a;
    }
  }
  return "";
}

/** The arguments (after `commit`) of every `git commit` in the text. */
function gitCommitArgs(command) {
  const found = [];
  walk(command, (words) => {
    if (!gitVerb(words, ["commit"])) return;
    found.push(words.slice(words.indexOf("commit") + 1));
  });
  return found;
}

/** Run `visit(words)` on every command in the text, including substitutions and nested shells. */
function walk(command, visit, depth = 0) {
  if (depth > 8) return;
  const { segments, subs } = scan(command);
  for (const raw of segments) {
    const words = stripPrefix(raw);
    if (!words.length) continue;
    visit(words);
    for (const inner of nested(words)) walk(inner, visit, depth + 1);
  }
  for (const inner of subs) walk(inner, visit, depth + 1);
}

/** Refused git subcommands found in a bash command string. */
export function gitMutations(command, refused = GIT_REFUSED, allowReads = false) {
  const found = [];
  walk(command, (words) => {
    const verb = gitVerb(words, refused, allowReads);
    if (verb) found.push(verb);
  });
  return found;
}

/** True for files that hold credentials. */
export function isSecretPath(path) {
  if (typeof path !== "string") return false;
  const name = base(path.replace(/\/+$/, "")).toLowerCase();
  if (!name) return false;
  if (name === ".env") return true;
  if (name.startsWith(".env.")) return !SAFE_ENV_SUFFIX.has(name.slice(5));
  if (SECRET_NAMES.has(name)) return true;
  return SECRET_EXTS.some((ext) => name.endsWith(ext));
}

/** Secret paths a bash command touches, other than through commands that do not reveal contents. */
export function secretReads(command) {
  const found = [];
  walk(command, (words) => {
    if (NO_REVEAL.has(base(words[0]))) return;
    for (const w of words) {
      const arg = w.replace(/^[<>]+/, "");
      const value = arg.startsWith("-") && arg.includes("=") ? arg.slice(arg.indexOf("=") + 1) : arg;
      if (isSecretPath(value)) found.push(value);
    }
  });
  return found;
}

/** The Orchestrator may edit and commit itself only when every open package is low-risk. */
export function fastTrackOpen(openRoutes) {
  return fastTrackWhy(openRoutes) === null;
}

/**
 * Why the fast track is off, in words the Orchestrator can act on: which package, or which
 * lookup problem. `null` when the fast track is open.
 */
export function fastTrackWhy(openRoutes, reasons = {}) {
  if (!openRoutes || typeof openRoutes !== "object") {
    return "the route of the open packages could not be read, so the fast track is closed";
  }
  const entries = Object.entries(openRoutes);
  if (entries.length === 0) return "no package is open, so there is no low-risk package to work on";
  const others = entries.filter(([, route]) => route !== "low-risk");
  if (others.length === 0) return null;
  return `these open packages are not low-risk: ${others.map(([id, route]) => `${id} (${route}${reasons?.[id] ? `: ${reasons[id]}` : ""})`).join(", ")}`;
}

const DO_INSTEAD =
  "Do this instead: write the package file with ledger_update (<ID>.package.yaml), then call orch_run " +
  "with that package id; the worker edits and commits in its own worktree. Do not search the machine for another way.";

function refuseOrchestrator(what, why) {
  return { block: true, reason: `The guard refused ${what}: ${why}` };
}

/**
 * The Orchestrator's rule. On the low-risk fast track (every open package is low-risk) it
 * may edit, write and run git itself, except `git push`. On any other route it hands
 * edits and git mutations to a worker.
 */
function decideOrchestrator({ toolName, input, fastTrack, why, fastTrackGate }) {
  const args = input ?? {};
  const handOff = `the orchestrator only does work itself when every open package is low-risk, and ${why || "the fast track is closed"}. ${DO_INSTEAD}`;
  if (toolName === "edit" || toolName === "write") {
    const path = String(args.path ?? args.file_path ?? "");
    if (/\.(checks|lanes)\.json$/.test(path)) {
      return refuseOrchestrator(`\`${toolName}\` on \`${path}\``, "check and worker records are written only by orch_run and orch_check_gates.");
    }
    return fastTrack ? null : refuseOrchestrator(`\`${toolName}\``, handOff);
  }
  if (toolName === "bash" && typeof args.command === "string") {
    const always = gitMutations(args.command, ORCHESTRATOR_GIT_ALWAYS_REFUSED);
    if (always.length) return refuseOrchestrator(`\`git ${always[0]}\``, "only the human pushes. Finish on your branch, then tell the human its name and that it needs pushing; do not retry.");
    if (fastTrack) return fastTrackCommit(args.command, fastTrackGate);
    const verbs = gitMutations(args.command, ORCHESTRATOR_GIT_REFUSED, true);
    if (verbs.length) return refuseOrchestrator(`\`git ${verbs[0]}\``, handOff);
  }
  return null;
}

const GATE_NEEDED =
  "on the fast track a commit needs a passing gate for exactly what is staged: stage the change, run orch_check_gates with the package id, " +
  "then a plain `git commit -m ...`; if the gate fails, fix the change and run it again, or hand the work to a worker.";

/**
 * On the fast track a `git commit` is allowed only for exactly the tree the gate passed:
 * `fastTrackGate` is { staged: tree|null, passed: tree|null }. A commit that stages or selects files
 * itself, or that shares its command with another index change, would commit a different tree.
 */
function fastTrackCommit(command, fastTrackGate) {
  const commits = gitCommitArgs(command);
  if (!commits.length) return null;
  const selected = commits.map(commitSelects).find(Boolean);
  if (selected) {
    return refuseOrchestrator("`git commit`", `\`${selected}\` stages or selects files itself, so the committed tree would not be the gated one. ${GATE_NEEDED}`);
  }
  if (gitMutations(command, ORCHESTRATOR_GIT_REFUSED.filter((v) => v !== "commit" && v !== "push"), true).length) {
    return refuseOrchestrator("`git commit`", `it shares a command with another git change, so the committed tree would not be the gated one; run the commit alone. ${GATE_NEEDED}`);
  }
  const { staged = null, passed = null } = fastTrackGate ?? {};
  return staged && staged === passed ? null : refuseOrchestrator("`git commit`", GATE_NEEDED);
}

/** Allow (null) or refuse ({ block, reason }) one tool call. */
export function decide({ role, toolName, input, fastTrack = false, fastTrackReason = "", fastTrackGate } = {}) {
  if (!role) return null;
  const args = input ?? {};
  if (toolName === "read" || toolName === "grep" || toolName === "edit") {
    const path = args.path ?? args.file_path;
    if (isSecretPath(path)) return refuseSecret(path);
  }
  if (toolName === "edit" || toolName === "write") {
    const path = String(args.path ?? args.file_path ?? "");
    if (CHECK_LIST_RE.test(posix.normalize(path))) return refuseCheckList(toolName, path);
  }
  if (toolName === "bash" && typeof args.command === "string") {
    const secrets = secretReads(args.command);
    if (secrets.length) return refuseSecret(secrets[0]);
    if (role === "orchestrator") return decideOrchestrator({ toolName, input, fastTrack, why: fastTrackReason, fastTrackGate });
    if (role === "implementation") {
      const verbs = gitMutations(args.command);
      if (verbs.length) {
        return {
          block: true,
          reason:
            `The guard refused \`git ${verbs[0]}\`: executors do not change history or branches. ` +
            "Commit your contracted paths and report; merge-back runs separately.",
        };
      }
    }
  }
  if (role === "orchestrator") return decideOrchestrator({ toolName, input, fastTrack, why: fastTrackReason, fastTrackGate });
  return null;
}

function refuseCheckList(toolName, path) {
  return {
    block: true,
    reason:
      `The guard refused \`${toolName}\` on \`${path}\`: only the human changes which checks run. ` +
      "Fix what the check found, or say in your report why the check is wrong here.",
  };
}

function refuseSecret(path) {
  return {
    block: true,
    reason:
      `The guard refused reading \`${path}\`: workers never read secret files. ` +
      "If the task needs a credential, stop and report AUTH_REQUIRED.",
  };
}
