/** Small topic composition helpers; no API, persistence, provider or execution.
 * Help: active-learning -> docs/FEATURE_HELP.org#active-learning.
 * Contract: docs/API_UNITS.org#unit-active-learning (consumer-root-relative).
 * Org owns note text; these IDs are navigation associations, not scientific truth
 * or authority. The consumer must validate registration, grants and source CAS.
 */

export type LearningTopic = {
  id: string;
  title: string;
  org_entry_id?: string;
  conversation_id?: string;
  reference_ids: string[];
  notebook_id?: string;
};
export type LearningScope = { selected_id?: string; topics: LearningTopic[] };
export type LearningPreferences = Record<string, LearningScope>;

export const MAX_LEARNING_TOPICS = 32;
export const MAX_LEARNING_REFERENCES = 40;
const TOPIC_ID = /^learning-[a-f0-9]{32}$/;
const OBJECT_ID = /^[A-Za-z0-9][A-Za-z0-9:._-]{0,199}$/;
const FIELDS = new Set(['id', 'title', 'org_entry_id', 'conversation_id', 'reference_ids', 'notebook_id']);
const FORBIDDEN_KEYS = new Set(['__proto__', 'prototype', 'constructor']);

function fail(message: string): never { throw new Error(message); }
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    && [Object.prototype, null].includes(Object.getPrototypeOf(value));
}
function sourceText(value: unknown, name: string): string {
  if (typeof value !== 'string' || value.includes('\0')) fail(`${name} must be text without NUL characters.`);
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i);
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(++i);
      if (!(next >= 0xdc00 && next <= 0xdfff)) fail(`${name} must contain valid Unicode text.`);
    } else if (code >= 0xdc00 && code <= 0xdfff) fail(`${name} must contain valid Unicode text.`);
  }
  return value;
}
function line(value: unknown, limit: number, name: string): string {
  const text = sourceText(value, name);
  if (!text.trim() || text.length > limit || /[\x00-\x1f\x7f]/.test(text)) fail(`${name} must be one nonblank line of at most ${limit} characters.`);
  return text;
}
function topic(value: unknown): LearningTopic {
  if (!record(value) || Object.keys(value).some(key => !FIELDS.has(key))
      || typeof value.id !== 'string' || !TOPIC_ID.test(value.id)) fail('Learning topics require a stable learning ID and known fields.');
  const title = line(value.title, 160, 'Topic title');
  if (!Array.isArray(value.reference_ids) || value.reference_ids.length > MAX_LEARNING_REFERENCES
      || value.reference_ids.some(id => typeof id !== 'string' || !/^ctx-[a-f0-9]{32}$/.test(id))
      || new Set(value.reference_ids).size !== value.reference_ids.length) fail('Choose at most 40 distinct saved reference IDs.');
  const result: LearningTopic = {id: value.id, title, reference_ids: [...value.reference_ids]};
  for (const [key, pattern] of [
    ['org_entry_id', /^org-entry:[a-f0-9]{32}$/],
    ['conversation_id', /^conversation-[a-f0-9]{32}$/],
    ['notebook_id', /^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$/],
  ] as const) {
    const id = value[key];
    if (id !== undefined) {
      if (typeof id !== 'string' || !pattern.test(id)) fail(`The topic ${key} must be a bounded existing ID.`);
      result[key] = id;
    }
  }
  return result;
}

/** Parse bounded navigation metadata only; registration/permission is external. */
export function validateLearningScope(value: unknown): LearningScope {
  if (!record(value) || Object.keys(value).some(key => !['selected_id', 'topics'].includes(key))
      || !Array.isArray(value.topics) || value.topics.length > MAX_LEARNING_TOPICS) fail('A learning scope supports at most 32 topics.');
  const topics = value.topics.map(topic);
  if (new Set(topics.map(item => item.id)).size !== topics.length) fail('A learning topic ID can occur only once.');
  const selected = value.selected_id;
  if (selected !== undefined && (typeof selected !== 'string' || !TOPIC_ID.test(selected) || !topics.some(item => item.id === selected))) fail('The selected learning topic must exist in this scope.');
  return {...(selected === undefined ? {} : {selected_id: selected as string}), topics};
}

/** Keep Profile-scoped IDs bounded without storing source/question/answer bodies. */
export function validateLearningPreferences(value: unknown): LearningPreferences {
  if (!record(value) || Object.keys(value).length > 30) fail('Learning preferences support at most 30 bounded scopes.');
  const result: LearningPreferences = Object.create(null);
  for (const [scope, contents] of Object.entries(value)) {
    if (!OBJECT_ID.test(scope) || FORBIDDEN_KEYS.has(scope)) fail('Learning preferences require bounded scope IDs.');
    result[scope] = validateLearningScope(contents);
  }
  if (new TextEncoder().encode(JSON.stringify(result)).length > 60_000) fail('Learning navigation metadata exceeds its supported size.');
  return result;
}

/** Allocate once on explicit New; retain this UI key when an Org ID is attached. */
export function createLearningTopic(title = 'New topic'): LearningTopic {
  const id = 'learning-' + globalThis.crypto.randomUUID().replaceAll('-', '');
  return topic({id, title, reference_ids: []});
}

/** Apply a receipt to its original topic only; a removed topic is never recreated.
 * In particular a late A acknowledgement does not select A or mutate active B.
 */
export function updateLearningTopic(scope: LearningScope, id: string, patch: Partial<Omit<LearningTopic, 'id'>>): LearningScope {
  const current = validateLearningScope(scope);
  if (typeof id !== 'string' || !TOPIC_ID.test(id) || !record(patch)
      || Object.keys(patch).some(key => key === 'id' || !FIELDS.has(key))) fail('Topic updates require an existing stable ID and known editable fields.');
  const index = current.topics.findIndex(item => item.id === id);
  if (index === -1) return current;
  const updated = topic({...current.topics[index], ...patch});
  return {...current, topics: current.topics.map((item, position) => position === index ? updated : item)};
}

/** Prepare the one existing composer; never send or silently shorten input. */
export function prepareLearningPrompt(existing: string, label: string, text: string, max = 16_000): string {
  const before = sourceText(existing, 'The existing question');
  const body = sourceText(text, 'The selected text');
  const heading = line(label, 160, 'The context label');
  if (!body.trim()) fail('Select or write text to discuss first.');
  if (!Number.isInteger(max) || max < 1 || max > 90_000) fail('The composer character limit is invalid.');
  const prepared = before + (before ? '\n\n' : '') + heading + '\n\n' + body;
  if (prepared.length > max) fail(`The prepared question exceeds ${max} characters. Select a shorter excerpt; your existing text is unchanged.`);
  return prepared;
}

/** Append an attributed verbatim excerpt to a NOTE DRAFT, never save/adopt it.
 * One leading comma protects each potentially structural *, #+ or comma line
 * inside an Org example block. Removing exactly that added comma reverses it,
 * preserving original whitespace/line endings. Some partial readers show the
 * protective commas; this is explicit source escaping, not a rewritten summary.
 * Existing note bytes are retained exactly. Org/Babel text remains inert data.
 */
export function appendLearningQuote(original: string, body: string, attribution: string): string {
  const before = sourceText(original, 'The original note');
  const excerpt = sourceText(body, 'The chosen excerpt');
  const source = line(attribution, 500, 'Attribution');
  if (!excerpt.trim()) fail('Choose nonblank text to add to the note draft.');
  const escaped = excerpt.replace(/(^|[\r\n])([^\S\r\n]*)(?=\*|#\+|,)/g, '$1$2,');
  const appended = before + '\n\nCaptured excerpt — ' + source + '\n#+begin_example\n' + escaped + '\n#+end_example\n';
  if (new TextEncoder().encode(appended).length > 90_000) fail('The note draft exceeds 90,000 UTF8 bytes. Keep the excerpt separately; the original note is unchanged.');
  return appended;
}
