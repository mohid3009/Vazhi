import assert from "node:assert/strict";
import { test } from "node:test";
import { NO_FILTER, pickCases } from "../src/casefilter.js";

const cases = [
  { crime_no: "101/2026", station: "Adyar", district: "Chennai", description: "UPI fraud", status: "open", incident_date: "2026-11-12" },
  { crime_no: "88/2026", station: "Anna Nagar", district: "Chennai", description: "", status: "closed", incident_date: "2026-12-01" },
  { crime_no: "12/2025", station: "மதுரை", district: "Madurai", description: "SIM swap", status: "open", incident_date: "2025-03-04" },
];
const got = (f) => pickCases(cases, { ...NO_FILTER, ...f }).map((c) => c.crime_no);

test("filters narrow the cases together, and never change the list itself", () => {
  assert.deepEqual(got({}), ["101/2026", "88/2026", "12/2025"]);
  assert.deepEqual(got({ text: "  FRAUD chennai " }), ["101/2026"]);
  assert.deepEqual(got({ text: "மதுரை" }), ["12/2025"]);
  assert.deepEqual(got({ text: "(" }), []);
  assert.deepEqual(got({ status: "open", station: "Adyar" }), ["101/2026"]);
  assert.deepEqual(got({ status: "closed", station: "Adyar" }), []);
  assert.deepEqual(got({ order: "newest" }), ["88/2026", "101/2026", "12/2025"]);
  assert.deepEqual(got({ order: "oldest" }), ["12/2025", "101/2026", "88/2026"]);
  assert.deepEqual(got({}), ["101/2026", "88/2026", "12/2025"]);
});
