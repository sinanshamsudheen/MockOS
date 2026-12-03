import type { TextSpan } from "@/lib/api";

export type TextPiece = { text: string; filler: boolean };

/**
 * Splits `text` into plain and highlighted pieces. `filler_spans` are character offsets
 * (end exclusive) into the turn text; they are clamped, sorted and de-overlapped first.
 */
export function highlightSpans(text: string, spans: readonly TextSpan[]): TextPiece[] {
  const clamp = (n: number) => Math.min(text.length, Math.max(0, n));
  const ordered = spans
    .map((s) => ({ start: clamp(s.start), end: clamp(s.end) }))
    .filter((s) => s.end > s.start)
    .sort((a, b) => a.start - b.start);

  const pieces: TextPiece[] = [];
  let cursor = 0;
  for (const span of ordered) {
    const start = Math.max(span.start, cursor);
    if (span.end <= start) continue;
    if (start > cursor) pieces.push({ text: text.slice(cursor, start), filler: false });
    pieces.push({ text: text.slice(start, span.end), filler: true });
    cursor = span.end;
  }
  if (cursor < text.length) pieces.push({ text: text.slice(cursor), filler: false });
  return pieces;
}
