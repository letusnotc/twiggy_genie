import assert from "node:assert/strict";
import { test } from "node:test";

import { type Entry, type Saved, groupSteps, replay } from "./chat-events.ts";

const preview = { confirmation_id: "c1", restaurant_name: "Tadka Co", items: [], total: 270, eta_minutes: 36, deliver_to: "", requires_high_value_ack: false };
const order = { id: "o1", restaurant_name: "Tadka Co", total: 270, eta_minutes_remaining: 36, status: "PLACED" };

test("a saved chat comes back with its preview and order cards", () => {
  const saved: Saved = {
    messages: [],
    pending: null,
    events: [
      { type: "user", text: "Place my order" },
      { type: "tool_call", name: "preview_order", args: {} },
      { type: "tool_result", name: "preview_order", ok: true },
      { type: "preview", preview },
      { type: "text", text: "Here's your order… Reply yes" }, // the card already says this
      { type: "user", text: "yes" },
      { type: "order", order },
      { type: "text", text: "Order placed…" },
    ],
  };
  assert.deepEqual(
    replay(saved).map((e) => e.kind),
    ["user", "tool", "preview", "user", "order"],
  );
  assert.equal(replay(saved).find((e) => e.kind === "preview")?.settled, true); // answered: no buttons
});

test("the preview still waiting for a yes keeps its buttons", () => {
  const saved: Saved = { messages: [], pending: "order", events: [{ type: "user", text: "hi" }, { type: "preview", preview }] };
  assert.equal(replay(saved).find((e) => e.kind === "preview")?.settled, false);
});

test("streamed text is joined; chats saved before cards were kept start fresh", () => {
  const streamed: Saved = { messages: [], pending: null, events: [{ type: "text_delta", text: "Namaste!" }] };
  assert.deepEqual(replay(streamed), [{ kind: "genie", text: "Namaste!", streaming: false }]);
  const old: Saved = { messages: [{ role: "user", text: "hello" }], events: [], pending: null };
  assert.deepEqual(replay(old), []);
});

test("tool calls in a row become one list; calls that became a question are left out", () => {
  const search = { kind: "tool", name: "search_restaurants", ok: true, summary: "Searched" } as const;
  const add = { kind: "tool", name: "add_to_cart", ok: false, summary: "Refused" } as const;
  const waiting = { kind: "tool", name: "clear_cart" } as const;
  const text = { kind: "genie", text: "Sure" } as const;
  const entries: Entry[] = [search, add, text, { kind: "tool", name: "ask_user" }, waiting];
  assert.deepEqual(groupSteps(entries, false), [{ kind: "steps", steps: [search, add] }, text]);
  assert.deepEqual(groupSteps(entries, true).at(-1), { kind: "steps", steps: [waiting] }); // running now
});
