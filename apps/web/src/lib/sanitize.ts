const INVISIBLE = /[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/g;
const CONTROLS =
  /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g;
const SECRET_CI =
  /\bbearer\s+|\bbasic\s+[a-z0-9+/=]{16,}|(?:password|passwd|pwd|api[-_ ]?key|secret|token|authorization|cookie)\s*[:=]|\bsk-(?:or-|proj-|ant-)?[0-9a-z_-]{20,}|\bgsk_[0-9a-z_-]{20,}|postgres(?:ql)?:\/\/\S+:\S+@|[\w-]{40,}/i;
const SECRET_CS =
  /AIza[0-9A-Za-z_-]{35}|\beyJ[0-9A-Za-z_-]+\.[0-9A-Za-z_-]+\.[0-9A-Za-z_-]+/;

export function sanitizeMessage(raw: string): string {
  const normalized = raw.normalize("NFKC").replace(INVISIBLE, "");
  if (SECRET_CI.test(normalized) || SECRET_CS.test(normalized)) {
    return "[credential removed]";
  }
  return raw.replace(CONTROLS, "").trim();
}
