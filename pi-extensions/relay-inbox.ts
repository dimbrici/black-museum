/**
 * The relay inbox: turns event files the relays and the watchdog wrote into messages
 * this Orchestrator session actually sees.
 *
 * The older delivery was `herdr agent prompt orchestrator "RELAY_EVENT: ..."`, which
 * lands in the composer and is gone if nothing reads it: an Orchestrator that was
 * restarting, or was mid-turn and lost the prompt, never sees the event again. Here
 * the sender writes a JSON file and this extension delivers it, so the event outlives
 * the Orchestrator's own lifetime and is claimed exactly once.
 *
 * Durable on disk, at-most-once live, evidence always retained. The claim is an atomic
 * rename into `processed/` that happens BEFORE the delivery, so two orchestrator-named
 * sessions cannot deliver the same event and a restart cannot redeliver one already
 * claimed. The accepted residual is a crash in the window between the rename and the
 * send: that event is then `processed/` evidence and was never delivered live.
 *
 * Active only in the Orchestrator's session. A worker's session does nothing here --
 * workers are watched, they do not watch -- and the watchdog entry is inert for the
 * same session for the mirror-image reason.
 *
 * A busy Orchestrator's events are held here until its turn ends or it calls `orch_wait`,
 * whichever comes first, so each event has one way in. `orch_wait` replaces guessed sleeps:
 * pi gives a busy session its messages only after the turn, so a sleeping turn could not
 * see the event it was sleeping for. A long wait looks at the workers itself and goes on while
 * they work normally, so that waiting costs no model call.
 *
 * The directory convention, the claiming and the watching live in ./lib/orch-events.mjs.
 * This file only decides whether THIS session may run, and what a delivery calls.
 */

import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

// The canonical path resolver is imported DIRECTLY from ./lib/orch-home.mjs rather than
// being reached through inboxRoot() in ./lib/orch-events.mjs. pi's hot reload re-imports
// an extension's ENTRY files but REUSES cached instances of their sibling modules, so a
// sibling edited mid-session keeps serving its pre-edit code even though the file on disk
// is correct. An inbox path resolved through it silently stays on the old directory: on
// 2026-10-13 this session went on claiming gamma's relay events after the plumbing had
// been made repo-generic, because orch-events.mjs was cached from before the edit while
// this entry file reloaded. orch-home.mjs is the one resolver every consumer already
// shares, so calling it here keeps the paths consistent AND survives a reload.
import { inboxDir as resolveInboxDir } from "./lib/orch-home.mjs";

import {
  drainInbox,
  renderFlatLine,
  startInboxWatch,
} from "./lib/orch-events.mjs";
import { checkWorkers } from "./lib/live-workers.ts";
import { whenOrchestrator } from "./lib/run-identity.mjs";

/** How often a wait without an event looks at the workers. */
const CHECK_MS = 10 * 60_000;
/** How often a wait looks for a human message, and at the inbox in case fs.watch missed a file. */
const WAIT_POLL_MS = 1_000;

export default function (pi: ExtensionAPI) {
  let inbox: { stop: () => void; drainNow: () => Promise<unknown> } | null = null;
  /** Events that arrived while the session was busy and that the model has not seen yet. */
  let held: unknown[] = [];
  /** Ends the running `orch_wait`, when there is one. */
  let wake: (() => void) | null = null;
  let isIdle = () => true;
  /** What the last check found about each worker, so that no wait ends twice for the same thing. */
  let known = new Map<string, string>();

  whenOrchestrator(pi, (ctx: ExtensionContext) => {
    // Anywhere else, and while the name is unknown, this stays inert. An event that is not delivered here is still
    // durable in `pending/`, so being wrong costs a delay, never an event -- but a
    // second session claiming events is a delivery we cannot see, so we do not guess.
    registerWait();

    isIdle = () => ctx.isIdle();

    // Resolved at call time, and deliberately NOT through the sibling module: see the
    // import comment above for why a reload can otherwise leave this on a stale path.
    const inboxDir = resolveInboxDir(process.cwd(), process.env);
    const log = (text: string) => pi.events.emit("relay:inbox-log", { text, ts: new Date().toISOString() });

    // Anything written while this session was down is delivered first, oldest first.
    drainInbox({ inboxDir, deliver: (event) => deliver(event), log });
    inbox = startInboxWatch({ inboxDir, deliver: (event) => deliver(event), log });
  });

  pi.on("session_shutdown", async () => {
    // Stop watching only. The inbox and its files are persistent state: a reload is
    // not a reason to throw away events nobody has read yet.
    if (inbox) {
      inbox.stop();
      inbox = null;
    }
  });

  // The last moment inside the run: a follow-up sent here is read before the run ends, which
  // matters in print mode, where the process exits after it.
  // Only when the run really ends: after a retried error or a queued human message it goes on,
  // and a later orch_wait must still find the event here.
  pi.on("turn_end", async (event, ctx: ExtensionContext) => {
    const goesOn = event.toolResults.length > 0 || ("stopReason" in event.message && ["error", "aborted"].includes(event.message.stopReason)) || ctx.hasPendingMessages();
    if (!goesOn) sendHeld();
  });

  // What came in after that. When the human aborted, the events are shown but start nothing.
  pi.on("agent_settled", async (event) => {
    sendHeld(!event.aborted);
  });

  const registerWait = () => pi.registerTool({
    name: "orch_wait",
    label: "Wait for a worker",
    description:
      "Wait until a worker needs you. Returns the RELAY_EVENT lines as soon as a worker reports, asks a question, stops or fails; " +
      "returns early when the human writes. While it waits it checks every 10 minutes that the workers still work normally, and returns " +
      "only when one is stuck or needs you, or when none is at work. Events that already arrived are returned at once.",
    promptSnippet: "Wait for the next worker event instead of sleeping",
    promptGuidelines: [
      "After orch_consult, when nothing else can be done, call orch_wait. Never wait with `sleep` or by polling orch_status: a worker's event cannot reach you during a sleep.",
    ],
    parameters: Type.Object({}),
    async execute(_id, _params, signal, _onUpdate, ctx: ExtensionContext) {
      if (!inbox) throw new Error("refused: only the Orchestrator session receives worker events, so only it can wait for them.");
      if (wake) throw new Error("refused: another orch_wait is already waiting; one wait returns the events of all workers.");
      const why = await nextEvent(signal, ctx);
      const events = held;
      held = [];
      if (events.length > 0) return answer(events.map(renderFlatLine).join("\n"), events);
      // Ending the turn is what lets a queued human message through, whichever way it was queued.
      if (why === "human") return { ...answer("The human wrote a message; read it next. Workers keep running."), terminate: true };
      return answer(`No event, but a check of the workers found:\n${why.found.join("\n")}\nNEXT: act on this, then call orch_wait again if other workers still run. If you can only wait for the human, end your turn: an event wakes you.`);
    },
  });

  const answer = (text: string, events: unknown[] = []) => ({ content: [{ type: "text" as const, text }], details: { events } });

  /** One line for every worker with something new, or for all of them when no other worker is at work. */
  async function news(cwd: string, isOver: () => boolean): Promise<string[]> {
    const { findings, working } = await checkWorkers(pi, cwd);
    if (isOver()) return []; // nobody will read this, so it is not known
    const unheard = findings.filter((f) => known.get(f.worker) !== f.about);
    known = new Map(findings.map((f) => [f.worker, f.about]));
    if (unheard.length > 0) return unheard.map((f) => f.line);
    if (working > 0) return [];
    return [...findings.map((f) => f.line), `No ${findings.length > 0 ? "other " : ""}worker is at work, so no event will come.`];
  }

  /** Resolves when an event is held, the human wrote, or a check found something. Rejects when aborted. */
  function nextEvent(signal: AbortSignal | undefined, ctx: ExtensionContext): Promise<"event" | "human" | { found: string[] }> {
    if (held.length > 0) return Promise.resolve("event");
    return new Promise((resolve, reject) => {
      let nextCheck = Date.now() + CHECK_MS;
      let over = false;
      const check = async () => {
        nextCheck = Infinity; // one at a time
        const found = await news(ctx.cwd, () => over).catch((cause) => [`the workers could not be checked: ${cause.message}`]);
        if (found.length > 0) done(() => resolve({ found }));
        nextCheck = Date.now() + CHECK_MS;
      };
      const done = (settle: () => void) => {
        if (over) return; // a check that was still running must not end the next wait
        over = true;
        clearInterval(timer);
        signal?.removeEventListener("abort", onAbort);
        wake = null;
        settle();
      };
      const onAbort = () => done(() => reject(new Error("the wait was aborted")));
      const timer = setInterval(() => {
        if (ctx.hasPendingMessages()) return done(() => resolve("human"));
        if (Date.now() >= nextCheck) void check();
        void inbox?.drainNow();
      }, WAIT_POLL_MS);
      wake = () => done(() => resolve("event"));
      if (signal?.aborted) onAbort();
      else signal?.addEventListener("abort", onAbort);
    });
  }

  function deliver(event: unknown) {
    if (isIdle()) send(event);
    else {
      held.push(event);
      wake?.();
    }
    pi.events.emit("relay:event", event);
  }

  function sendHeld(triggerTurn = true) {
    const events = held;
    held = [];
    for (const event of events) send(event, triggerTurn);
  }

  /**
   * Wake the agent with one event. `triggerTurn` is the point of the whole extension:
   * an idle Orchestrator has to act on the event, not merely have it in its context.
   * `followUp` means a busy Orchestrator takes it after its current turn finishes
   * rather than being steered out of work in progress.
   */
  function send(event: unknown, triggerTurn = true) {
    pi.sendMessage(
      {
        customType: "relay-event",
        content: renderFlatLine(event),
        display: true,
        details: { event },
      },
      { triggerTurn, deliverAs: "followUp" },
    );
  }
}
