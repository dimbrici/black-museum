// Worker guard rules: pure, no I/O. The entry is ../guard.ts.
//
// Rules that used to be prose advice, and one that keeps the checks out of the hands they judge:
//   1. an executor (role `implementation`) does not move history or the working tree;
//   2. no worker reads secret files;
//   3. no role edits the list of checks (.planning/orch/roles/checks.yaml) or its scripts (.planning/checks/);
//   4. the Orchestrator edits only the plan of a package that is not open yet and the folder of a package
//      it does itself, and never changes Git;
//   5. the Orchestrator does not run bm's own scripts, which its tools call with the right order and checks;
//   6. nobody starts pi from a shell: pi takes an unknown word as a prompt, so `pi providers` is a paid session.
// Shell text is split into commands by a small quote-aware scanner, not one regex.

import { posix } from "node:path";

// Case-insensitive, because macOS opens the same file under either spelling.
const CHECK_LIST_RE = /(^|\/)\.planning\/(orch\/roles\/checks\.yaml$|checks(\/|$))/i;

const OWN_SCRIPT_RE = /(^|\/)\.planning\/orch\/roles\/[^/]+\.py$/i;

export const GIT_REFUSED = Object.freeze(["push", "pull", "merge", "rebase", "reset", "checkout", "switch", "stash"]);

// What the Orchestrator may not run: every command that changes history, branches, worktrees or files.
export const ORCHESTRATOR_GIT_REFUSED = Object.freeze([
  ...GIT_REFUSED, "add", "commit", "rm", "mv", "worktree", "branch", "tag", "cherry-pick", "revert", "restore", "clean", "apply", "am",
]);

const WRAPPERS = new Set(["sudo", "env", "command", "exec", "nohup", "time", "nice"]);
const WRAPPER_VALUE_OPTS = new Set(["-u", "-g", "-h", "-p", "-C", "-n", "-S"]);
const KEYWORDS = new Set(["{", "}", "!", "if", "then", "else", "elif", "do", "while", "until", "fi", "done"]);
const SHELLS = new Set(["bash", "sh", "zsh", "dash", "ksh"]);
const GIT_VALUE_OPTS = new Set(["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix"]);
const NO_REVEAL = new Set(["ls", "test", "[", "stat", "rm", "touch", "mkdir"]);
// What pi answers without starting a session. Anything else, even a mistyped subcommand, is a prompt.
const PI_COMMANDS = new Set(["install", "remove", "uninstall", "update", "list", "config", "auth", "mcp"]);
const PI_INFO_OPTS = new Set(["--help", "-h", "--version", "-v", "--list-models", "--export"]);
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
    } else if (w === "command" && /^-[vV]$/.test(words[k + 1] ?? "")) {
      return []; // asks where a program is, and runs nothing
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

/** The commands in a bash command string that start a pi session. */
export function piSessions(command) {
  const found = [];
  walk(command, (words) => {
    if (base(words[0]) !== "pi" || PI_COMMANDS.has(words[1])) return;
    if (!words.some((word) => PI_INFO_OPTS.has(word))) found.push(words.join(" "));
  });
  return found;
}

/** bm's own scripts that a bash command string runs. Reading one is fine. */
export function ownScripts(command) {
  const found = [];
  walk(command, (words) => {
    const runs = /^(python[\d.]*|bash|sh|zsh|uv)$/.test(base(words[0])) ? words.slice(1) : words.slice(0, 1);
    found.push(...runs.filter((word) => OWN_SCRIPT_RE.test(posix.normalize(word))));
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

function refuseOrchestrator(what, why) {
  return { block: true, reason: `The guard refused ${what}: ${why}` };
}

const DO_INSTEAD =
  "Do this instead: open a plan with orch_open, fill in the file it names, then call orch_run with its id. For low-risk work you do " +
  "yourself, pass self: true and edit in the folder it names; otherwise a worker does it. Do not search the machine for another way.";

/**
 * The Orchestrator's rule. It edits only a plan that waits to be opened and the folder of a package it
 * does itself, and never changes Git itself: orch_run commits and merges, and only the human pushes.
 */
function decideOrchestrator({ toolName, args, mayEdit }) {
  if (toolName === "edit" || toolName === "write") {
    if (mayEdit) return null;
    const path = String(args.path ?? args.file_path ?? "");
    return refuseOrchestrator(`\`${toolName}\` on \`${path}\``, `the orchestrator edits only the plan of a package that is not open yet, and the folder of a package it does itself. ${DO_INSTEAD}`);
  }
  if (toolName === "bash" && typeof args.command === "string") {
    const verbs = gitMutations(args.command, ORCHESTRATOR_GIT_REFUSED, true);
    if (verbs.includes("push")) {
      return refuseOrchestrator("`git push`", "only the human pushes. Tell the human which branch needs pushing; do not retry.");
    }
    if (verbs.length) return refuseOrchestrator(`\`git ${verbs[0]}\``, `orch_run commits and merges. ${DO_INSTEAD}`);
    const [script] = ownScripts(args.command);
    if (script) {
      return refuseOrchestrator(`\`${script}\``, "this script is a part of orch_open and orch_run, and running it by hand skips their checks. " +
        "Call the tool; when it refuses, correct what it names, or tell the human.");
    }
  }
  return null;
}

/**
 * Allow (null) or refuse ({ block, reason }) one tool call. `mayEdit` says whether an edit or
 * write lands where the Orchestrator may edit: a waiting plan, or the folder of a package it does itself.
 */
export function decide({ role, toolName, input, mayEdit = false } = {}) {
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
    const sessions = piSessions(args.command);
    if (sessions.length) return refusePi(sessions[0]);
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
  if (role === "orchestrator") return decideOrchestrator({ toolName, args, mayEdit });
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

function refusePi(command) {
  return {
    block: true,
    reason:
      `The guard refused \`${command}\`: it starts a new paid session, because pi reads any word it does not know as a prompt. ` +
      "To see the models, run `pi --list-models`; for the subcommands, `pi --help`. Workers are started by orch_run.",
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
