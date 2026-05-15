export function createRandomServe() {
  return {
    edge: 'far',
    edgePosition: Math.round(12 + Math.random() * 76),
    speed: Math.round(24 + Math.random() * 16),
    direction: Math.round(-14 + Math.random() * 28),
    launchAngle: Math.round(10 + Math.random() * 10),
  };
}
