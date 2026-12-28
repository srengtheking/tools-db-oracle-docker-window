const count = (where, what) => where.split(what).length - 1;

/** The same rules as the search inside the program: "ora 1017" also finds ORA-01017. */
export function find(topics, typed) {
  const q = typed
    .toLowerCase()
    .trim()
    .replace(
      /\b(ora|lrm)[\s-]*0*(\d{1,5})\b/g,
      (_, kind, n) => `${kind}-${n.padStart(5, "0")}`,
    );
  const words = q.split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const hits = [];
  for (const t of topics) {
    const title = `${t.id} ${t.title}`.toLowerCase(),
      extra = t.keys.toLowerCase(),
      low = t.text.toLowerCase();
    const points = words.map(
      (w) =>
        (title.includes(w) ? 12 : 0) +
        (extra.includes(w) ? 5 : 0) +
        Math.min(4, count(low, w)),
    );
    if (points.includes(0)) continue; // every word must be there
    const from = Math.max(0, low.indexOf(words[0]) - 50);
    hits.push({
      ...t,
      score: points.reduce((a, b) => a + b, title.includes(q) ? 20 : 0),
      part: `${from ? "…" : ""}${t.text.slice(from, from + 130)}…`,
    });
  }
  return hits.sort((a, b) => b.score - a.score).slice(0, 12);
}
