import assert from "node:assert/strict";
import test from "node:test";
import { CONTACTS_EACH, graphData, highlights, playOrder, trailLayout } from "../src/graphdata.js";

const node = (id, extra = {}) => ({ id, kind: id.split(":")[0], value: id.split(":")[1], label: id, name: null, service: false, held: true, ...extra });
const link = (source, target, count = 1, kind = "called") => ({ id: `${kind}|${source}|${target}`, kind, source, target, count });
const g = {
  nodes: [node("phone:1", { name: "Test One" }), node("phone:2"), node("phone:3"), node("phone:AD-X", { service: true }), node("imei:9")],
  links: [link("phone:1", "phone:2", 5), link("phone:1", "phone:3", 1), link("phone:1", "phone:AD-X", 40), link("phone:2", "phone:AD-X", 40), link("imei:9", "phone:1", 5, "handset"), link("imei:9", "phone:2", 5, "handset")],
};
const ids = (d) => d.nodes.map((n) => n.id).sort();

test("service senders are hidden unless asked for", () => {
  assert.ok(!ids(graphData(g)).includes("phone:AD-X"));
  assert.ok(ids(graphData(g, { services: true })).includes("phone:AD-X"));
});
test("the fewest-calls filter never hides a shared handset", () => {
  const d = graphData(g, { minCalls: 10 });
  assert.deepEqual(ids(d), ["imei:9", "phone:1", "phone:2"]);
  assert.equal(d.hidden, 2);
});
test("starting from one item shows only its own links", () => {
  assert.deepEqual(ids(graphData(g, { start: new Set(["phone:3"]) })), ["phone:1", "phone:3"]);
});
test("an item with many contacts shows the most frequent ones", () => {
  const many = { nodes: [node("phone:0"), ...Array.from({ length: 80 }, (_, i) => node(`phone:x${i}`))], links: Array.from({ length: 80 }, (_, i) => link("phone:0", `phone:x${i}`, i + 1)) };
  const d = graphData(many, { start: new Set(["phone:0"]) });
  assert.equal(d.links.length, CONTACTS_EACH);
  assert.equal(Math.min(...d.links.map((l) => l.count)), 31);
});
test("a shared handset is the first thing to look at, and company senders never are", () => {
  const found = highlights(g);
  assert.deepEqual([found[0].node.id, found[0].why, found[0].n], ["imei:9", "sharedBy", 2]);
  assert.ok(found.length > 1 && !found.some((x) => x.node.service));
});
test("the records themselves are not changed by drawing", () => {
  graphData(g).nodes[0].x = 1;
  assert.equal(g.nodes[0].x, undefined);
});
test("trail columns follow the hops, earliest first, and nothing overlaps", () => {
  const e = (source, target, time) => ({ id: source + target + time, source, target, date: "2026-11-12", time });
  const d = trailLayout({ nodes: [{ id: "a", column: 0 }, { id: "late", column: 1 }, { id: "early", column: 1 }], edges: [e("a", "late", "15:00"), e("a", "early", "14:00"), e("a", "early", "14:30"), e("early", "a", "16:00")] });
  const at = Object.fromEntries(d.nodes.map((n) => [n.id, n]));
  assert.ok(at.early.fy < at.late.fy && at.a.fx < at.early.fx);
  assert.notEqual(d.links[1].curve, d.links[2].curve);
  assert.ok(d.links[3].curve > 0);
});

test("the trail plays outward from the victim, even when a statement gives no times", () => {
  const nodes = [{ id: "a", x: 0 }, { id: "b", x: 1 }, { id: "c", x: 2 }];
  const links = [{ id: 3, source: "b", target: "c", date: "2026-11-12", time: null }, { id: 2, source: "a", target: "b", date: "2026-11-12", time: "14:05" }, { id: 1, source: "a", target: "b", date: "2026-11-12", time: "14:02" }];
  assert.deepEqual(playOrder({ nodes, links }).map((l) => l.id), [1, 2, 3]);
});
