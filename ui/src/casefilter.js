// Which cases the officer's filters leave, and in what order. The list arrives with the latest activity first.
const words = (s) => s.toLowerCase().split(/\s+/).filter(Boolean);

export const NO_FILTER = { text: "", status: "", station: "", order: "activity" };

export function pickCases(cases, { text, status, station, order }) {
  const wanted = words(text);
  const left = cases.filter((c) => (!status || c.status === status) && (!station || c.station === station)
    && wanted.every((w) => `${c.crime_no} ${c.station} ${c.district} ${c.description}`.toLowerCase().includes(w)));
  if (order === "activity") return left;
  const way = order === "newest" ? -1 : 1;
  return left.sort((a, b) => way * a.incident_date.localeCompare(b.incident_date));
}
