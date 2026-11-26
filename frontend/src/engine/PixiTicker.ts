export interface Vec2 {
  x: number;
  y: number;
}

export function lerpVec2(current: Vec2, target: Vec2, alpha: number): Vec2 {
  const clamped = Math.max(0, Math.min(1, alpha));
  return {
    x: current.x + (target.x - current.x) * clamped,
    y: current.y + (target.y - current.y) * clamped,
  };
}

export class SimulationTicker {
  private phase = 0;
  private readonly lerpFactor: number;

  constructor(lerpFactor = 0.35) {
    this.lerpFactor = lerpFactor;
  }

  public advance(deltaTime: number): number {
    this.phase += deltaTime * 0.18;
    return this.phase;
  }

  public stepPosition(current: Vec2, target: Vec2, deltaTime: number): Vec2 {
    const alpha = Math.min(1, this.lerpFactor * Math.max(0.5, deltaTime));
    return lerpVec2(current, target, alpha);
  }

  public reset(): void {
    this.phase = 0;
  }
}