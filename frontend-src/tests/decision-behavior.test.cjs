const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

function load(relative) {
  const source = fs.readFileSync(path.join(__dirname, '../src/renderer/src/utils', relative), 'utf8');
  const result = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } });
  const module = { exports: {} };
  new Function('module', 'exports', 'require', result.outputText)(module, module.exports, require);
  return module.exports;
}

test('confirmed speech prefers a phrase boundary, with a cooldown between nods', () => {
  const { ListeningBehavior } = load('listening-behavior.ts');
  const b = new ListeningBehavior();
  b.frame(1, 0.5, 2000);
  assert.equal(b.sample(2000).gazeWeight, 0);
  b.start(0);
  b.frame(1, 0.5, 5300);
  b.frame(0, 0.5, 5500);
  assert.equal(b.sample(6050).angleY, -5);
  b.frame(1, 0.5, 9000);
  b.frame(0, 0.5, 9200);
  assert.equal(b.sample(9750).angleY, 0);
  b.frame(1, 0.5, 15000);
  b.frame(0, 0.5, 15200);
  assert.equal(b.sample(15750).angleY, -5);
});

test('long uninterrupted speech, a pause before playback, and a fresh turn', () => {
  const { ListeningBehavior } = load('listening-behavior.ts');
  const b = new ListeningBehavior();
  b.start(100);
  b.frame(1, 0.5, 14100);
  assert.equal(b.sample(14650).angleY, -5);
  b.end(15000);
  b.frame(1, 0.5, 16000);
  assert.equal(b.sample(16000).breathRate, 0.6);
  assert.equal(b.sample(16000).eyeY, -0.15);
  assert.equal(b.sample(31000).gazeWeight, 0);
  b.start(32000);
  assert.equal(b.sample(32000).breathRate, 1);
  b.clear();
  assert.equal(b.sample(32100).gazeWeight, 0);
});

test('visual observations are bounded, expire and cannot bleed into another voice turn', () => {
  const { ListeningBehavior } = load('listening-behavior.ts');
  const b = new ListeningBehavior();
  b.start(5000);
  for (const t of [4950, 5250, 5500]) b.observe(10, -10, t);
  assert.equal(b.sample(5500).eyeX, 0);
  b.observe(10, -10, 5750);
  const tracked = b.sample(5750);
  assert.ok(tracked.eyeX < 0 && tracked.eyeX >= -0.08);
  b.clearVision();
  assert.equal(b.sample(5750).eyeX, 0);
  assert.ok(Math.abs(tracked.breathRate - b.sample(5750).breathRate) <= 0.06);
  for (const t of [6000, 6250, 6500]) b.observe(1, 1, t);
  assert.equal(b.sample(7800).eyeX, 0);
  b.observe(1, 1, 7900);
  assert.equal(b.sample(7900).eyeX, 0);
  b.start(8050);
  b.observe(1, 1, 7950);
  assert.equal(b.sample(8050).eyeX, 0);
});

test('one bounded nod has zero offsets at both ends', () => {
  const { DecisionBehavior } = load('decision-behavior.ts');
  const behavior = new DecisionBehavior();
  behavior.start('gentle_nod', 'attentive', 100);
  assert.equal(behavior.sample(100).angleY, 0);
  assert.equal(behavior.sample(700).angleY, -8);
  assert.equal(behavior.sample(1300).angleY, 0);
  assert.equal(behavior.sample(5000).angleY, 0);
});

test('gaze is bounded, unknown controls do nothing, clear restores baseline', () => {
  const { DecisionBehavior } = load('decision-behavior.ts');
  const behavior = new DecisionBehavior();
  behavior.start('gentle_nod', 'soft', 0);
  assert.equal(behavior.sample(600).eyeY, -0.15);
  behavior.clear();
  assert.deepEqual(behavior.sample(600), { angleY: 0, eyeX: null, eyeY: null });
  behavior.start('unknown', 'unknown', 0);
  assert.deepEqual(behavior.sample(600), { angleY: 0, eyeX: null, eyeY: null });
});

test('interrupt resolves pending audio and clears model controls exactly once', () => {
  const { audioManager } = load('audio-manager.ts');
  let clears = 0;
  let cancelled = 0;
  audioManager.setCurrentAudio({ pause() {}, load() {}, src: 'test' }, {
    decisionBehavior: { clear() { clears++; } },
  }, () => { cancelled++; });
  audioManager.stopCurrentAudioAndLipSync();
  audioManager.stopCurrentAudioAndLipSync();
  assert.equal(clears, 1);
  assert.equal(cancelled, 1);
  assert.equal(audioManager.hasCurrentAudio(), false);
});

test('natural finish clears gaze and stale cleanup cannot clear a newer audio', () => {
  const { audioManager } = load('audio-manager.ts');
  const oldAudio = {};
  const currentAudio = {};
  let clears = 0;
  audioManager.setCurrentAudio(oldAudio, {});
  audioManager.setCurrentAudio(currentAudio, { decisionBehavior: { clear() { clears++; } } });
  assert.equal(audioManager.isCurrentAudio(oldAudio), false);
  assert.equal(audioManager.isCurrentAudio(currentAudio), true);
  audioManager.clearCurrentAudio(oldAudio);
  assert.equal(clears, 0);
  assert.equal(audioManager.isCurrentAudio(currentAudio), true);
  audioManager.clearCurrentAudio(currentAudio);
  audioManager.clearCurrentAudio(currentAudio);
  assert.equal(clears, 1);
  assert.equal(audioManager.hasCurrentAudio(), false);
});

test('interruption detaches old audio before synchronous load events', () => {
  const { audioManager } = load('audio-manager.ts');
  let clears = 0;
  let cancelled = 0;
  const audio = {
    pause() {}, src: 'test',
    load() {
      assert.equal(audioManager.isCurrentAudio(audio), false);
      audioManager.clearCurrentAudio(audio);
    },
  };
  audioManager.setCurrentAudio(audio, { decisionBehavior: { clear() { clears++; } } }, () => { cancelled++; });
  audioManager.stopCurrentAudioAndLipSync();
  assert.equal(clears, 1);
  assert.equal(cancelled, 1);
});
