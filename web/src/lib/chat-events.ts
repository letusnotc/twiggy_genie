/* Chat events (as streamed by /api/chat and saved with a conversation) to chat entries. */
import type { CartLine } from "./backend.ts";
import type { OrderStatus } from "./use-order.ts";

/** Cookie with the open chat's id, so the server can draw it straight away after a reload. */
export const CONV_COOKIE = "tg_conversation";

/** Remember (or with null, forget) the open chat. Browser only. */
export function rememberChat(id: string | null) {
  const secure = location.protocol === "https:" ? "; secure" : "";
  document.cookie = `${CONV_COOKIE}=${id ?? ""}; path=/; max-age=${id ? 7 * 86400 : 0}; samesite=lax${secure}`;
}

export type Preview = {
  confirmation_id: string;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  eta_minutes: number;
  deliver_to: string;
  requires_high_value_ack: boolean;
};
export type Order = { id: string; restaurant_name: string; total: number; eta_minutes_remaining: number; status: OrderStatus };
export type Stats = { tool_calls: number; cost_inr: number; latency_ms: number; input_tokens: number; output_tokens: number };

export type ToolStep = { kind: "tool"; name: string; ok?: boolean; summary?: string };
export type Entry =
  | { kind: "user"; text: string }
  | { kind: "genie"; text: string; streaming?: boolean }
  | ToolStep
  | { kind: "preview"; preview: Preview; settled: boolean }
  | { kind: "ask_confirm"; question: string; settled: boolean }
  | { kind: "order"; order: Order }
  | { kind: "error"; text: string }
  | { kind: "stats"; stats: Stats };

export const settlePreviews = (e: Entry[]) =>
  e.map((x) => (x.kind === "preview" || x.kind === "ask_confirm" ? { ...x, settled: true } : x));

// Cards that already say what Genie's next text says: that text is not shown.
export const HIDES_NEXT_TEXT = new Set(["preview", "order", "confirm_action"]);

/** Apply one chat event to the entries. Used for the live stream and to redraw a saved chat. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function reduce(e: Entry[], event: string, d: any): Entry[] {
  switch (event) {
    case "user":
      return [...settlePreviews(e), { kind: "user", text: d.text }];
    case "text_delta": {
      const last = e.at(-1);
      return last?.kind === "genie" && last.streaming
        ? [...e.slice(0, -1), { ...last, text: last.text + d.text }]
        : [...e, { kind: "genie", text: d.text, streaming: true }];
    }
    case "text":
      return [...e, { kind: "genie", text: d.text }];
    case "tool_call":
      return [...e, { kind: "tool", name: d.name }];
    case "tool_result": {
      const i = e.findLastIndex((x) => x.kind === "tool" && x.name === d.name && x.ok === undefined);
      return i < 0 ? e : e.map((x, j) => (j === i ? { ...x, ok: d.ok, summary: d.summary } : x));
    }
    case "confirm_action":
      return [...settlePreviews(e), { kind: "ask_confirm", question: d.question, settled: false }];
    case "preview":
      return [...settlePreviews(e), { kind: "preview", preview: d.preview, settled: false }];
    case "order":
      return [...settlePreviews(e), { kind: "order", order: d.order }];
    case "error":
      return [...e, { kind: "error", text: d.message }];
    case "done":
      return [...e.map((x) => (x.kind === "genie" ? { ...x, streaming: false } : x)), ...(d.stats ? [{ kind: "stats" as const, stats: d.stats }] : [])];
    default:
      return e;
  }
}

/** For drawing: tool calls in a row become one list of steps. A call that never ran (it became
    a question to the user, which the chat already shows) is left out, unless it is running now. */
export function groupSteps(entries: Entry[], busy: boolean): (Exclude<Entry, ToolStep> | { kind: "steps"; steps: ToolStep[] })[] {
  const out: ReturnType<typeof groupSteps> = [];
  entries.forEach((e, i) => {
    if (e.kind !== "tool") return void out.push(e);
    if (e.name === "ask_user" || (e.ok === undefined && !(busy && i === entries.length - 1))) return;
    const last = out.at(-1);
    if (last?.kind === "steps") last.steps.push(e);
    else out.push({ kind: "steps", steps: [e] });
  });
  return out;
}

export type Saved = { messages: { role: "user" | "genie"; text: string }[]; events: ({ type: string } & Record<string, unknown>)[]; pending: "order" | "action" | null };

/** Redraw a saved chat; only the card still waiting for an answer keeps its buttons. */
export function replay(conv: Saved): Entry[] {
  if (!conv.events?.length) return []; // saved before cards were kept: start fresh rather than show it bare
  let out: Entry[] = [];
  let skip = false;
  for (const { type, ...d } of conv.events) {
    if (type === "text" && skip) {
      skip = false;
      continue;
    }
    if (HIDES_NEXT_TEXT.has(type)) skip = true;
    out = reduce(out, type, d);
  }
  out = settlePreviews(reduce(out, "done", {}));
  const open = conv.pending === "order" ? "preview" : conv.pending === "action" ? "ask_confirm" : null;
  const i = open ? out.findLastIndex((x) => x.kind === open) : -1;
  return i < 0 ? out : out.map((x, j) => (j === i ? { ...x, settled: false } : x));
}

