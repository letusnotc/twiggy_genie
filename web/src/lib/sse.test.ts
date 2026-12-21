import assert from "node:assert/strict";
import { test } from "node:test";

import { sseParser } from "./sse.ts";

test("parses events split across chunks", () => {
  const feed = sseParser();
  assert.deepEqual(feed('event: text_delta\ndata: {"text":"Hel'), []);
  assert.deepEqual(feed('lo"}\n\nevent: done\r\ndata: {}\r\n\r\n'), [
    { event: "text_delta", data: '{"text":"Hello"}' },
    { event: "done", data: "{}" },
  ]);
});

test("joins multi-line data and defaults the event name", () => {
  const feed = sseParser();
  assert.deepEqual(feed("data: a\ndata: b\n\n: comment\n\n"), [{ event: "message", data: "a\nb" }]);
});
