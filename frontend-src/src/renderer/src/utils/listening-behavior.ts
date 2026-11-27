/** All clocks are monotonic milliseconds. This state belongs to the local voice turn. */
export class ListeningBehavior {
  private started: number | null = null;
  private ended: number | null = null;
  private lastVoice = 0;
  private lastNod = -Infinity;
  private visualAt = -Infinity;
  private activity = 0;
  private gaze = 0;
  private samples = 0;

  start(now: number): void {
    this.clear();
    this.started = now;
    this.lastVoice = now;
  }

  frame(probability: number, threshold: number, now: number): void {
    if (this.started === null || this.ended !== null) return;
    if (probability >= threshold) this.lastVoice = now;
    const elapsed = now - Math.max(this.started, this.lastNod);
    const pause = now - this.lastVoice;
    // Prefer a short phrase boundary; allow an occasional nod in uninterrupted speech.
    if (now - this.lastNod >= 9000 && ((elapsed >= 5200 && pause >= 160 && pause < 700)
      || (elapsed >= 14000 && pause < 160))) this.lastNod = now;
  }

  end(now: number): void {
    if (this.started !== null) this.ended = now;
  }

  clear(): void {
    this.started = null;
    this.ended = null;
    this.lastNod = -Infinity;
    this.clearVision();
  }

  clearVision(): void {
    this.visualAt = -Infinity;
    this.activity = 0;
    this.gaze = 0;
    this.samples = 0;
  }

  observe(activity: number, gaze: number, captured: number): void {
    if (this.started === null || captured < this.started || this.ended !== null
      || captured <= this.visualAt || !Number.isFinite(activity) || !Number.isFinite(gaze)) return;
    if (captured - this.visualAt > 1000) this.clearVision();
    // Short-window smoothing. Vision has at most 15% influence on the activity estimate.
    this.activity += 0.35 * (Math.min(1, Math.max(0, activity)) - this.activity);
    this.gaze += 0.35 * (Math.min(1, Math.max(-1, gaze)) - this.gaze);
    this.visualAt = captured;
    this.samples++;
  }

  sample(now: number) {
    const active = this.started !== null && (this.ended === null || now - this.ended < 15000);
    if (!active) return { angleY: 0, gazeWeight: 0, eyeX: 0, eyeY: 0, breathRate: 1 };
    const quiet = Math.min(1, Math.max(0, (now - this.lastVoice - 350) / 1300));
    const confidence = this.samples >= 3 ? Math.max(0, 1 - (now - this.visualAt) / 1000) : 0;
    const voice = 1 - quiet;
    const activation = voice + 0.15 * confidence * (this.activity - voice);
    const phase = (now - this.lastNod) / 1100;
    return {
      angleY: phase > 0 && phase < 1 ? -5 * Math.sin(Math.PI * phase) ** 2 : 0,
      gazeWeight: 0.45 + quiet * 0.25,
      eyeX: confidence > 0 ? confidence * this.gaze * 0.08 : 0,
      eyeY: -0.06 - quiet * 0.09,
      breathRate: 0.60 + 0.40 * activation,
    };
  }
}

export const listeningBehavior = new ListeningBehavior();
