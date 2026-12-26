import assert from "node:assert/strict";
import { test } from "node:test";
import { longNumber, wav } from "../src/sound.js";

test("a recording becomes 16 kHz mono wav", () => {
  const v = new DataView(wav([0, 1, -2]));
  assert.equal(v.byteLength, 50);
  assert.deepEqual([v.getUint16(22, true), v.getUint32(24, true), v.getUint16(34, true), v.getInt16(46, true), v.getInt16(48, true)], [1, 16000, 16, 32767, -32767]);
});
test("a long number is pointed out", () => {
  assert.deepEqual(longNumber("Who called 98407 31256?"), [11, 22]);
  assert.equal(longNumber("calls on 12 November"), null);
});
