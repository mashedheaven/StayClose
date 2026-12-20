import type { Layer } from "./types";

/** Geometry for the drawing of someone's circle: four rings (5, 15, 50, 150 people) around the
 * user, with each person sitting on their own ring. Pure maths, so it can be tested. */

export interface Ring {
  layer: Layer;
  radius: number;
  opacity: number;
  dashed: boolean;
  /** Avatar radius when there's plenty of room. */
  dot: number;
  /** Where one person sits, and the arc a few people share. Degrees, counter-clockwise from the right. */
  alone: number;
  arc: [number, number];
}

export const RINGS: Ring[] = [
  { layer: 5, radius: 38, opacity: 0.55, dashed: false, dot: 15, alone: 122, arc: [150, 30] },
  { layer: 15, radius: 72, opacity: 0.42, dashed: false, dot: 15, alone: 48, arc: [170, 10] },
  { layer: 50, radius: 108, opacity: 0.32, dashed: true, dot: 12, alone: 135, arc: [140, 45] },
  { layer: 150, radius: 146, opacity: 0.24, dashed: true, dot: 12, alone: 58, arc: [125, 55] },
];

const WIDEST = 168; // degrees: stay just above the card's bottom edge
const SMALLEST_DOT = 9; // below this, initials can't be read

export interface Placed<T> {
  item: T | null; // null: the "+N" that stands in for people who don't fit
  overflow: number;
  layer: Layer;
  angle: number;
  dot: number;
}

function spacing(ring: Ring, dot: number): number {
  return (2 * Math.asin(Math.min(1, (dot + 1) / ring.radius)) * 180) / Math.PI;
}

/** Put people on their rings: never overlapping, shrinking the avatars a little when a ring gets
 * busy, and ending in "+N" when it's full. */
export function placeOnRings<T extends { layer: Layer }>(people: T[]): Placed<T>[] {
  return RINGS.flatMap((ring) => {
    const members = people.filter((p) => p.layer === ring.layer);
    if (members.length === 0) return [];

    const room = Math.floor(WIDEST / spacing(ring, SMALLEST_DOT)) + 1;
    const overflow = members.length > room ? members.length - (room - 1) : 0;
    const slots: (T | null)[] = overflow ? [...members.slice(0, room - 1), null] : members;
    const gaps = slots.length - 1;

    let dot = ring.dot;
    while (gaps > 0 && dot > SMALLEST_DOT && spacing(ring, dot) * gaps > WIDEST) dot -= 0.5;

    const [from, to] = ring.arc;
    const span = Math.min(WIDEST, Math.max(from - to, spacing(ring, dot) * gaps));
    // Keep the arc's own lean until it has to widen to the full half-circle.
    const middle = Math.min(174 - span / 2, Math.max(6 + span / 2, (from + to) / 2));
    return slots.map((item, i) => ({
      item,
      overflow: item === null ? overflow : 0,
      layer: ring.layer,
      angle: gaps === 0 ? ring.alone : middle + span / 2 - (span * i) / gaps,
      dot,
    }));
  });
}

export function polar(cx: number, cy: number, radius: number, degrees: number): { x: number; y: number } {
  const radians = (degrees * Math.PI) / 180;
  return { x: cx + radius * Math.cos(radians), y: cy - radius * Math.sin(radians) };
}
