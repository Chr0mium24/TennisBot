export function createRandomServe() {
  return {
    edge: 'far',
    edgePosition: Math.round(18 + Math.random() * 64),
    speed: Math.round(48 + Math.random() * 22),
    direction: Math.round(-10 + Math.random() * 20),
    launchAngle: Math.round(20 + Math.random() * 8),
  };
}
