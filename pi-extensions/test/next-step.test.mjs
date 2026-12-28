// Tests for the next-step decision: given what the record says about a package, what happens now.
// The walk below plays whole deliveries, so the steps are proved to lead somewhere, not only
// to be right one at a time.

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { nextStep } from "../lib/next-step.ts";
import { forAll, gen } from "./property.mjs";

const HEAD = "a".repeat(40);

const absent = { state: "absent" };
const running = { state: "running" };
const reported = (outcome, reason) => ({ state: "reported", outcome, ...(reason ? { reason } : {}) });

/** A package nobody has started, changed by `over`. */
const facts = (over = {}) => ({
  route: "medium-risk",
  routeReason: "risk tier MEDIUM",
  ledgerState: null,
  head: null,
  handoffReady: false,
  verdict: null,
  fixCycles: 0,
  fixingHead: null,
  merged: false,
  mergeAuthorized: false,
  loopOpen: false,
  implementation: absent,
  review: absent,
  ...over,
});
const built = (over = {}) => facts({ head: HEAD, implementation: reported("ready"), ...over });
const failed = (over = {}) => built({ handoffReady: true, review: reported("fail"), verdict: "FAIL", ...over });

describe("nextStep: a package on its way", () => {
  for (const [name, given, want] of [
    ["not started", facts(), { do: "start", work: "implementation" }],
    ["worker busy", facts({ implementation: running }), { do: "wait", work: "implementation" }],
    ["worker lost without a result", facts({ implementation: { state: "lost" } }), { do: "start", work: "implementation" }],
    ["worker reported ready", built(), { do: "check_handoff" }],
    ["handoff passed, medium risk", built({ handoffReady: true }), { do: "start", work: "review" }],
    ["handoff passed, low risk", built({ handoffReady: true, route: "low-risk" }), { do: "accept" }],
    ["review reported", built({ handoffReady: true, review: reported("pass") }), { do: "record_review" }],
    ["review passed", built({ handoffReady: true, review: reported("pass"), verdict: "PASS" }), { do: "accept" }],
    ["accepted, not approved", built({ handoffReady: true, verdict: "PASS", ledgerState: "ACCEPTED" }), { do: "ask_approval" }],
    ["accepted and approved", built({ handoffReady: true, verdict: "PASS", ledgerState: "ACCEPTED", mergeAuthorized: true }), { do: "merge" }],
    ["merged, not written down", built({ merged: true, ledgerState: "ACCEPTED" }), { do: "record_merge" }],
    ["accepted before a fix cycle that is still open", built({ handoffReady: true, verdict: "PASS", ledgerState: "ACCEPTED", loopOpen: true }), { do: "accept" }],
    ["integrated", built({ merged: true, ledgerState: "INTEGRATED" }), { do: "nothing" }],
  ]) {
    test(name, () => assert.deepEqual(nextStep(given), want));
  }
});

test("nextStep: high risk starts with the code; no other model has to agree with the plan first", () => {
  assert.deepEqual(nextStep(facts({ route: "high-risk" })), { do: "start", work: "implementation" });
});

describe("nextStep: the fix loop", () => {
  test("a FAIL starts cycle 1, with no number for the caller to supply", () => {
    assert.deepEqual(nextStep(failed()), { do: "start", work: "fix", cycle: 1 });
  });
  test("a fix that was recorded but never finished is started again under the same number", () => {
    const given = failed({ route: "high-risk", fixCycles: 2, fixingHead: HEAD, implementation: { state: "lost" } });
    assert.deepEqual(nextStep(given), { do: "start", work: "fix", cycle: 2 });
  });
  test("a fix whose worker was lost after committing is still that fix, not a new implementation", () => {
    const given = facts({ head: HEAD, fixCycles: 1, fixingHead: "b".repeat(40), implementation: { state: "lost" } });
    assert.deepEqual(nextStep(given), { do: "start", work: "fix", cycle: 1 });
  });
  test("a fix reported ready without a new commit is no progress", () => {
    const step = nextStep(failed({ fixCycles: 1, fixingHead: HEAD }));
    assert.equal(step.do, "decide");
    assert.match(step.why, /no new commit/);
  });
  test("after a fix, the review of the old commit does not count: a new one checks the findings", () => {
    const given = built({ handoffReady: true, fixCycles: 1, fixingHead: "b".repeat(40), review: absent });
    assert.deepEqual(nextStep(given), { do: "start", work: "recheck" });
  });
  for (const [route, limit] of [["medium-risk", 1], ["high-risk", 3]]) {
    test(`${route} stops after ${limit} cycle(s)`, () => {
      const step = nextStep(failed({ route, fixCycles: limit, fixingHead: "b".repeat(40) }));
      assert.equal(step.do, "decide");
      assert.match(step.why, new RegExp(`${limit} fix cycle`));
    });
  }
});

describe("nextStep: what only a person or the Orchestrator can settle", () => {
  test("a question is passed on, not waited out", () => {
    assert.deepEqual(nextStep(facts({ implementation: reported("question", "Which port?") })), {
      do: "answer",
      work: "implementation",
      question: "Which port?",
    });
  });
  for (const [name, given, why] of [
    ["blocked worker", facts({ implementation: reported("blocked", "no access") }), /no access/],
    ["rejected brief", facts({ implementation: reported("brief_rejected", "row C2 is wrong") }), /row C2 is wrong/],
    ["insufficient review", built({ handoffReady: true, review: reported("insufficient", "cannot run it") }), /cannot run it/],
    ["blocked in the ledger", built({ ledgerState: "BLOCKED" }), /BLOCKED/],
    ["unknown route", facts({ route: null, routeReason: "models.yaml is missing" }), /models.yaml is missing/],
  ]) {
    test(name, () => {
      const step = nextStep(given);
      assert.equal(step.do, "decide");
      assert.match(step.why, why);
    });
  }
});

const lane = (outcomes) =>
  gen.oneOf(
    gen.pick([absent, running, { state: "lost" }]),
    (rand) => reported(gen.pick([...outcomes, "question"])(rand), "why"),
  );
const anyFacts = gen.record({
  route: gen.pick(["low-risk", "medium-risk", "high-risk", null]),
  routeReason: gen.pick(["reason"]),
  ledgerState: gen.pick([null, "IMPLEMENTING", "REVIEWING", "ACCEPTED", "AWAITING_INTEGRATION", "INTEGRATED", "BLOCKED", "ESCALATED"]),
  head: gen.pick([null, HEAD]),
  handoffReady: gen.bool(),
  verdict: gen.pick([null, "PASS", "FAIL"]),
  fixCycles: gen.int(0, 3),
  fixingHead: gen.pick([null, HEAD, "b".repeat(40)]),
  merged: gen.bool(),
  mergeAuthorized: gen.bool(),
  loopOpen: gen.bool(),
  implementation: lane(["ready", "blocked", "brief_rejected"]),
  review: lane(["pass", "fail", "insufficient"]),
});

describe("nextStep: for every record", () => {
  test("it never starts work beside a running worker", () => {
    forAll(anyFacts, (f) => {
      const busy = [f.implementation, f.review].some((l) => l.state === "running");
      if (busy) assert.notEqual(nextStep(f).do, "start");
    });
  });

  test("it never accepts or merges without the checks its route needs", () => {
    forAll(anyFacts, (f) => {
      const step = nextStep(f);
      if (!["accept", "ask_approval", "merge"].includes(step.do)) return;
      assert.ok(f.handoffReady, "no handoff check");
      assert.ok(f.route === "low-risk" || f.verdict === "PASS", "no PASS review");
      if (step.do === "merge") assert.ok(f.mergeAuthorized, "no approval");
    });
  });

  test("a fix cycle never goes past the route's limit", () => {
    forAll(anyFacts, (f) => {
      const step = nextStep(f);
      if (step.work === "fix") assert.ok(step.cycle >= 1 && step.cycle <= (f.route === "high-risk" ? 3 : 1), `cycle ${step.cycle}`);
    });
  });
});

/** What the harness and a worker do for each step, so a delivery can be played to its end. */
function play(route, verdicts) {
  let f = facts({ route });
  let commits = 0;
  const steps = [];
  const commit = () => String((commits += 1)).repeat(40);
  const does = {
    start(step) {
      if (step.work === "implementation" || step.work === "fix") {
        if (step.work === "fix") Object.assign(f, { fixCycles: step.cycle, fixingHead: f.head, loopOpen: true });
        Object.assign(f, { head: commit(), implementation: reported("ready"), handoffReady: false, verdict: null, review: absent });
      } else f.review = reported(verdicts.shift());
    },
    check_handoff: () => (f.handoffReady = true),
    record_review: () => (f.verdict = f.review.outcome.toUpperCase()),
    accept: () => Object.assign(f, { ledgerState: "ACCEPTED", loopOpen: false }),
    ask_approval: () => (f.mergeAuthorized = true),
    merge: () => (f.merged = true),
    record_merge: () => (f.ledgerState = "INTEGRATED"),
  };
  for (let i = 0; i < 50; i += 1) {
    const step = nextStep(f);
    if (step.do === "nothing" || step.do === "decide") return [...steps, step.do];
    steps.push(step.work ? `${step.do} ${step.work}` : step.do);
    does[step.do](step);
  }
  assert.fail(`never ends: ${steps.join(", ")}`);
}

describe("nextStep: whole deliveries", () => {
  const finish = ["accept", "ask_approval", "merge", "record_merge", "nothing"];
  test("low risk", () => {
    assert.deepEqual(play("low-risk", []), ["start implementation", "check_handoff", ...finish]);
  });
  test("medium risk with one fix", () => {
    assert.deepEqual(play("medium-risk", ["fail", "pass"]), [
      "start implementation", "check_handoff", "start review", "record_review",
      "start fix", "check_handoff", "start recheck", "record_review", ...finish,
    ]);
  });
  test("medium risk that fails twice stops for a decision", () => {
    assert.equal(play("medium-risk", ["fail", "fail"]).at(-1), "decide");
  });
  test("high risk starts with the code, and stops after three fixes", () => {
    const steps = play("high-risk", ["fail", "fail", "fail", "fail"]);
    assert.deepEqual(steps.slice(0, 2), ["start implementation", "check_handoff"]);
    assert.equal(steps.filter((s) => s === "start fix").length, 3);
    assert.equal(steps.at(-1), "decide");
  });
});
