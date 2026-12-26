/** A search through everything that can happen in a model: every state it can get into, and each rule checked there. */

export interface Move<State> {
  does: string;
  to: State;
  /** It can happen, but nobody can count on it, so it is no way out for the "always" rule. */
  maybe?: boolean;
}

export interface Model<State> {
  starts: Move<State>[];
  moves(s: State): Move<State>[];
  /** Must hold in every state. */
  rules: Record<string, (s: State) => boolean>;
  /** From every state, moves one can count on must lead to a state where it holds. */
  always: { rule: string; reaches(s: State): boolean };
}

export interface Found {
  states: number;
  /** For each broken rule the shortest way to break it. */
  broken: Record<string, string[]>;
}

export function explore<State>(model: Model<State>): Found {
  const seen = new Map<string, { state: State; from: string | null; does: string }>();
  const before = new Map<string, string[]>();
  const add = ({ to, does }: Move<State>, from: string | null) => {
    const key = JSON.stringify(to);
    if (!seen.has(key)) seen.set(key, { state: to, from, does });
    return key;
  };
  for (const start of model.starts) add(start, null);
  // A Map also visits what is added on the way, in order, so the first way found is a shortest one.
  for (const [key, { state }] of seen) {
    for (const move of model.moves(state)) {
      const next = add(move, key);
      if (!move.maybe) before.set(next, [...(before.get(next) ?? []), key]);
    }
  }

  const fine = new Set([...seen].filter(([, { state }]) => model.always.reaches(state)).map(([key]) => key));
  for (const key of fine) for (const earlier of before.get(key) ?? []) fine.add(earlier);

  const way = (key: string | null): string[] => (key === null ? [] : [...way(seen.get(key)!.from), seen.get(key)!.does]);
  const broken: Record<string, string[]> = {};
  const look = (rule: string, holds: (key: string, s: State) => boolean) => {
    for (const [key, { state }] of seen) if (!holds(key, state)) return void (broken[rule] = way(key));
  };
  for (const [rule, holds] of Object.entries(model.rules)) look(rule, (_, s) => holds(s));
  look(model.always.rule, (key) => fine.has(key));
  return { states: seen.size, broken };
}

/** The broken rules in words, for a failing test. */
export const told = ({ broken }: Found) =>
  Object.entries(broken).map(([rule, way]) => `${rule}:\n${way.map((does, i) => `  ${i + 1}. ${does}`).join("\n")}`).join("\n") || "nothing";
