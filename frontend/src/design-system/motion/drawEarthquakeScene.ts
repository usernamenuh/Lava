import { noise } from "./sceneDrawing";

const drawingWidth = 620;
const drawingHeight = 230;

function fracture(
  points: [number, number][],
  depth: number,
  junctionDistance = 0,
) {
  let distance = junctionDistance;
  return points.map(([x, y], index) => {
    const previous = points[Math.max(0, index - 1)];
    const next = points[Math.min(points.length - 1, index + 1)];
    const dx = next[0] - previous[0];
    const dy = next[1] - previous[1];
    const length = Math.hypot(dx, dy);
    const taper = 1 - index / (points.length - 1);
    distance += Math.hypot(x - previous[0], y - previous[1]);
    return {
      x,
      y,
      distance,
      normalX: -dy / length,
      normalY: dx / length,
      depth: depth * taper * (0.48 + noise(x + y) * 0.7),
    };
  });
}

const mainFracture = fracture(
  [
    [-18, 191],
    [28, 174],
    [55, 183],
    [96, 153],
    [121, 158],
    [150, 134],
    [167, 135],
    [189, 108],
    [216, 115],
    [244, 92],
    [278, 98],
    [303, 76],
    [325, 82],
    [356, 60],
    [387, 67],
    [415, 44],
    [460, 44],
    [483, 27],
    [541, 33],
    [577, 21],
  ],
  7,
);

const fractures = [
  mainFracture,
  fracture(
    [
      [96, 153],
      [87, 129],
      [64, 121],
      [55, 97],
      [32, 88],
      [27, 66],
    ],
    3.6,
    mainFracture[3].distance,
  ),
  fracture(
    [
      [121, 158],
      [130, 177],
      [160, 181],
      [167, 203],
      [185, 210],
      [186, 226],
    ],
    3.8,
    mainFracture[4].distance,
  ),
  fracture(
    [
      [189, 108],
      [174, 95],
      [181, 73],
      [159, 59],
      [165, 43],
      [154, 28],
      [157, 12],
    ],
    4.3,
    mainFracture[7].distance,
  ),
  fracture(
    [
      [216, 115],
      [229, 145],
      [262, 149],
      [271, 173],
      [297, 183],
      [339, 180],
      [362, 196],
      [405, 207],
    ],
    3.8,
    mainFracture[8].distance,
  ),
  fracture(
    [
      [278, 98],
      [274, 79],
      [294, 59],
      [275, 43],
      [292, 27],
      [288, 8],
    ],
    2.4,
    mainFracture[10].distance,
  ),
  fracture(
    [
      [325, 82],
      [336, 105],
      [371, 115],
      [386, 136],
      [438, 140],
      [454, 158],
    ],
    2.8,
    mainFracture[12].distance,
  ),
  fracture(
    [
      [415, 44],
      [413, 27],
      [440, 18],
      [447, 1],
    ],
    2,
    mainFracture[15].distance,
  ),
];

const fragments = mainFracture.slice(2, 16).flatMap((vertex, index) =>
  [0, 1].map((side) => ({
    ...vertex,
    drift: (noise(index * 3 + side) - 0.5) * 38,
    lift: 11 + noise(index * 7 + side + 20) * 24,
    radius: 1.2 + noise(index * 5 + side + 50) * 2.2,
  })),
);

function waveStrength(distance: number, front: number) {
  const offset = Math.abs(front - distance) / 108;
  return Math.max(0, 1 - offset) ** 2;
}

function fractureCut(
  branch: (typeof fractures)[number],
  front: number,
  spread: number,
) {
  const edge = new Path2D();
  for (const side of [-1, 1]) {
    for (let index = 0; index < branch.length; index++) {
      const vertex = branch[side < 0 ? index : branch.length - 1 - index];
      const pulse = waveStrength(vertex.distance, front);
      const opening = vertex.depth * (0.54 + pulse * 2.8);
      const displacedEdge = side < 0 ? 1.2 : 0.8;
      const halfWidth = opening * displacedEdge * spread * side;
      const x = vertex.x + vertex.normalX * halfWidth;
      const y = vertex.y + vertex.normalY * halfWidth;
      if (side < 0 && index === 0) edge.moveTo(x, y);
      else edge.lineTo(x, y);
    }
  }
  edge.closePath();
  return edge;
}

export function drawEarthquakeScene(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  progress: number,
) {
  context.resetTransform();
  context.clearRect(0, 0, width, height);
  const scale = Math.min(width / drawingWidth, height / drawingHeight);
  context.setTransform(scale, 0, 0, scale, 0, height - drawingHeight * scale);

  // The disturbance travels through the main fracture and out through each junction.
  const cycle = (progress * 3 + 0.11) % 1;
  const front = cycle * 1150 - 112;
  const shadow = context.createLinearGradient(0, 0, drawingWidth, 0);
  shadow.addColorStop(0, "#be8f7d00");
  shadow.addColorStop(0.14, "#be8f7d45");
  shadow.addColorStop(0.5, "#be8f7d28");
  shadow.addColorStop(1, "#be8f7d00");

  const depth = context.createLinearGradient(0, 0, drawingWidth, 0);
  depth.addColorStop(0, "#51342e00");
  depth.addColorStop(0.12, "#51342ea1");
  depth.addColorStop(0.46, "#7a48408f");
  depth.addColorStop(0.82, "#b27d6f36");
  depth.addColorStop(1, "#b27d6f00");

  for (const branch of fractures) {
    const cut = fractureCut(branch, front, 0.82);
    context.fillStyle = shadow;
    context.fill(fractureCut(branch, front, 1.32));

    // A pale bevel catches the light on the lower edge of each opening.
    context.save();
    context.translate(0, 1.8);
    context.fillStyle = "#ffffffb5";
    context.fill(cut);
    context.restore();

    context.fillStyle = depth;
    context.fill(cut);

    const first = branch[0];
    const last = branch[branch.length - 1];
    const glint = context.createLinearGradient(
      first.x,
      first.y,
      last.x,
      last.y,
    );
    const span = last.distance - first.distance;
    for (const vertex of branch) {
      const pulse = waveStrength(vertex.distance, front);
      glint.addColorStop(
        (vertex.distance - first.distance) / span,
        `rgba(204, 104, 66, ${pulse * 0.65})`,
      );
    }
    context.fillStyle = glint;
    context.fill(cut);
  }

  for (const fragment of fragments) {
    const age = (front - fragment.distance) / 188;
    if (age <= 0 || age >= 1) continue;
    const x = fragment.x + fragment.drift * age;
    const y = fragment.y - fragment.lift * 4 * age * (1 - age);
    const radius = fragment.radius * (1 - age * 0.45);
    context.globalAlpha = Math.sin(age * Math.PI) * 0.7;
    context.fillStyle = "#a27662";
    context.beginPath();
    context.moveTo(x - radius, y + radius * 0.36);
    context.lineTo(x + radius * 0.28, y - radius);
    context.lineTo(x + radius, y + radius * 0.68);
    context.closePath();
    context.fill();
  }
  context.globalAlpha = 1;
}
