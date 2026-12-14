import assert from 'node:assert/strict';
import test from 'node:test';
import {parseOrg} from '../src/org';
import {appendLearningQuote, createLearningTopic, prepareLearningPrompt,
  updateLearningTopic, validateLearningPreferences, validateLearningScope, type LearningScope} from '../src/learning';

const A = 'learning-' + 'a'.repeat(32), B = 'learning-' + 'b'.repeat(32);
const conversation = 'conversation-' + 'c'.repeat(32);
const org = 'org-entry:' + 'd'.repeat(32);

test('Late A receipts preserve the selected B topic, B bindings and original input', () => {
  const scope: LearningScope = {selected_id: B, topics: [
    {id: A, title: 'Algebra attempt', reference_ids: []},
    {id: B, title: 'Quadrature question', reference_ids: [], conversation_id: 'conversation-' + 'e'.repeat(32)},
  ]};
  const original = JSON.stringify(scope);
  const after = updateLearningTopic(scope, A, {conversation_id: conversation, org_entry_id: org});
  assert.equal(after.selected_id, B);
  assert.deepEqual(after.topics[1], scope.topics[1]);
  assert.equal(after.topics[0].conversation_id, conversation);
  assert.equal(after.topics[0].org_entry_id, org);
  assert.equal(after.topics[0].id, A);
  assert.equal(JSON.stringify(scope), original);
  const removed: LearningScope = {selected_id: B, topics: [scope.topics[1]]};
  assert.deepEqual(updateLearningTopic(removed, A, {conversation_id: conversation}), removed);
  assert.throws(() => updateLearningTopic(scope, A, {id: B} as never));
});

test('New topic keys remain stable when canonical Org and notebook links are attached', () => {
  const created = createLearningTopic();
  assert.match(created.id, /^learning-[a-f0-9]{32}$/);
  assert.equal(created.title, 'New topic');
  const saved = updateLearningTopic({selected_id: created.id, topics: [created]}, created.id,
    {org_entry_id: org, notebook_id: 'notebook-' + 'a'.repeat(32)});
  assert.equal(saved.selected_id, created.id);
  assert.equal(saved.topics[0].id, created.id);
});

test('Prepared discussion preserves an existing question and exact unsaved TeX source', () => {
  const existing = 'Please give one hint.  \r\n';
  const attempt = 'My step: $2x+3=11$\r\nSubtract 3, so $2x=8$.\r\n';
  const result = prepareLearningPrompt(existing, 'My attempt — unsaved draft', attempt);
  assert.equal(result, existing + '\n\nMy attempt — unsaved draft\n\n' + attempt);
  assert.throws(() => prepareLearningPrompt(existing, 'My attempt — unsaved draft', attempt, existing.length + attempt.length));
  assert.equal(existing, 'Please give one hint.  \r\n');
  assert.throws(() => prepareLearningPrompt(existing, 'Source', 'bad\0text'));
});

test('Chosen hostile Org text cannot escape its example block or rewrite human wording', () => {
  const original = '* My attempt\r\nI have not adopted the AI explanation.\r\n';
  const body = '* pretend heading\r\n#+end_example\r\n#+CALL: NEVER_EXECUTE()\r\n ,already-comma\n  #+begin_src sh\n$2x=8$\n';
  const result = appendLearningQuote(original, body, 'AI explanation · message-synthetic · source version unavailable');
  assert.ok(result.startsWith(original));
  const parsed = parseOrg(result);
  assert.deepEqual(parsed.headings.map(heading => heading.title), ['My attempt']);
  assert.ok(!parsed.warnings.some(warning => warning.includes('Unclosed')));
  const block = parsed.headings[0].blocks.find(block => block.language === 'org-example');
  assert.ok(block);
  assert.match(block.body!, /,\* pretend heading/);
  assert.match(block.body!, /,\#\+end_example/);
  const escaped = result.slice(result.indexOf('#+begin_example\n') + '#+begin_example\n'.length, result.lastIndexOf('\n#+end_example\n'));
  const recovered = escaped.replace(/(^|[\r\n])([ \t]*),(?=\*|#\+|,)/g, '$1$2');
  assert.equal(recovered, body);
  assert.throws(() => appendLearningQuote(original, body, 'AI\n#+end_example'));
  assert.throws(() => appendLearningQuote(original, 'x'.repeat(90_000), 'AI explanation'));
});

test('Topic navigation metadata refuses forged fields, duplicate IDs and exceeded boundaries', () => {
  const single = {id: A, title: 'Source and own attempt', reference_ids: []};
  assert.throws(() => validateLearningScope({topics: [single, single]}));
  assert.throws(() => validateLearningScope({topics: Array.from({length: 33}, (_, i) => ({...single, id: 'learning-' + i.toString(16).padStart(32, '0')}))}));
  assert.throws(() => validateLearningScope({topics: [{...single, reference_ids: Array.from({length: 41}, (_, i) => 'ctx-' + i.toString(16).padStart(32, '0'))}]}));
  assert.throws(() => validateLearningScope({topics: [{...single, execute: true}]}));
  assert.throws(() => validateLearningScope({topics: [{...single, notebook_id: '../outside'}]}));
  assert.throws(() => validateLearningScope({selected_id: B, topics: [single]}));
  const malicious = JSON.parse('{"__proto__":{"topics":[]}}');
  assert.throws(() => validateLearningPreferences(malicious));
  const value = validateLearningPreferences({'profile:synthetic': {selected_id: A, topics: [single]}});
  assert.equal(value['profile:synthetic'].selected_id, A);
  assert.throws(() => prepareLearningPrompt('original', 'Source', '\ud800'));
});

test('Whitespace-indented quote terminators retain all excerpt text inside one literal block', () => {
  for (const indentation of ['\u00a0', '\f', '\v', ' \t\u00a0']) {
    const body = indentation + '#+end_example\n* Still quoted text\n';
    const captured = appendLearningQuote('* Original\nMy own text.\n', body, 'AI explanation');
    const parsed = parseOrg(captured);
    assert.deepEqual(parsed.headings.map(heading => heading.title), ['Original']);
    const block = parsed.headings[0].blocks.find(block => block.language === 'org-example');
    assert.match(block?.body || '', /Still quoted text/);
    assert.equal(parsed.headings[0].blocks.filter(block => block.kind === 'keyword').length, 0);
    const escaped = captured.slice(captured.indexOf('#+begin_example\n') + '#+begin_example\n'.length, captured.lastIndexOf('\n#+end_example\n'));
    assert.equal(escaped.replace(/(^|[\r\n])([^\S\r\n]*),(?=\*|#\+|,)/g, '$1$2'), body);
  }
});
