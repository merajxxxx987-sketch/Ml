/** Bound private knowledge notes before they enter a local model prompt. */
export const MAX_LOCAL_KNOWLEDGE_NOTES = 12;
export const MAX_LOCAL_KNOWLEDGE_NOTE_CHARS = 1000;
export const MAX_LOCAL_KNOWLEDGE_CONTEXT_CHARS = 5000;

export function formatLocalKnowledgeContext(notes: unknown): string {
  if (!Array.isArray(notes)) return "";
  const bounded: string[] = [];
  let remaining = MAX_LOCAL_KNOWLEDGE_CONTEXT_CHARS;
  for (const value of notes.slice(-MAX_LOCAL_KNOWLEDGE_NOTES)) {
    if (typeof value !== "string") continue;
    const clean = value.replace(/[\\u0000-\\u0008\\u000B\\u000C\\u000E-\\u001F\\u007F]/g, " ").trim();
    if (!clean || remaining <= 0) continue;
    const note = clean.slice(0, Math.min(MAX_LOCAL_KNOWLEDGE_NOTE_CHARS, remaining));
    if (!note) continue;
    bounded.push(note);
    remaining -= note.length + 5;
  }
  return bounded.join("\\n---\\n").slice(0, MAX_LOCAL_KNOWLEDGE_CONTEXT_CHARS);
}
