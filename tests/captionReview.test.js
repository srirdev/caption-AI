import { test } from 'node:test';
import assert from 'node:assert/strict';
import { needsAudioReview, reviewWords, spellingEdit, withSpelling } from '../src/utils/captionReview.js';

const original = {
  text: 'Hi sema!',
  words: [
    { text: 'Hi', original_text: 'Hi', probability: .9 },
    { text: 'sema!', original_text: 'செம!', probability: .2 },
  ],
};
const caption = { source: 'ai', text: original.text, words: original.words, original };

test('line flags work without word timings and clear after editing', () => {
  const line = { ...caption, words: [], inspectionFlag: true };
  assert.equal(needsAudioReview(line), true);
  assert.equal(needsAudioReview({ ...line, text: 'Fixed' }), false);
  assert.equal(needsAudioReview({ ...line, source: 'reviewed' }), false);
  assert.equal(needsAudioReview(caption), true);
});

test('only unedited AI captions have confidence flags', () => {
  assert.deepEqual(reviewWords(caption), [original.words[1]]);
  assert.deepEqual(reviewWords({ ...caption, source: 'reviewed' }), []);
  assert.deepEqual(reviewWords({ ...caption, text: 'corrected' }), []);
});

test('an explicit edit can teach one source spelling', () => {
  const edit = spellingEdit({ ...caption, text: 'Hi semma!' });
  assert.deepEqual(edit, { source: 'செம', replacement: 'semma' });
  assert.equal(withSpelling('நான்=Na', edit), 'நான்=Na,செம=semma');
  assert.throws(() => withSpelling('செம=Sema', edit));
  assert.throws(() => withSpelling('நான்=' + 'a'.repeat(490), edit));
});

test('do not infer mappings from ambiguous changes, English, or punctuation alone', () => {
  for (const text of ['Hello semma!', 'Hello sema!', 'Hi sema.', 'Hi', 'Hi 123']) {
    assert.equal(spellingEdit({ ...caption, text }), null);
  }
});
