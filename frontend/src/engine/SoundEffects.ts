export type SoundCue = "task-complete" | "chaos";

export class SoundEffects {
  private context: AudioContext | null = null;
  private enabled = false;

  public setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    if (!enabled) {
      if (this.context && this.context.state !== "closed") {
        void this.context.suspend().catch(() => undefined);
      }
      return;
    }

    try {
      const context = this.getContext();
      if (context?.state === "suspended") void context.resume().catch(() => undefined);
    } catch {
      this.enabled = false;
    }
  }

  public play(cue: SoundCue): void {
    if (!this.enabled) return;
    try {
      const context = this.getContext();
      if (!context || context.state !== "running") return;
      const now = context.currentTime;
      const notes = cue === "task-complete" ? [660, 880] : [330, 220];
      notes.forEach((frequency, index) => {
        const oscillator = context.createOscillator();
        const gain = context.createGain();
        const start = now + index * 0.09;
        oscillator.type = "sine";
        oscillator.frequency.setValueAtTime(frequency, start);
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(0.08, start + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.16);
        oscillator.connect(gain);
        gain.connect(context.destination);
        oscillator.start(start);
        oscillator.stop(start + 0.17);
      });
    } catch {
      this.enabled = false;
    }
  }

  private getContext(): AudioContext | null {
    if (this.context && this.context.state !== "closed") return this.context;
    if (typeof window === "undefined") return null;
    const AudioContextCtor = window.AudioContext;
    if (typeof AudioContextCtor !== "function") return null;
    this.context = new AudioContextCtor();
    return this.context;
  }
}
