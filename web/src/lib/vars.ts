// Template variables use {{name}}. Values are per use and stay in this browser; they are never sent or saved.
export const VAR_RE = /\{\{\s*([A-Za-z_][\w.\-]*)\s*\}\}/g;

export function fill(text: string, values: Record<string, string>): string {
  return text.replace(VAR_RE, (m, name: string) => (values[name] ? values[name] : m));
}

export function namesIn(text: string): string[] {
  return Array.from(new Set(Array.from(text.matchAll(VAR_RE), (m) => m[1])));
}
