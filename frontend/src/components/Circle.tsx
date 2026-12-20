import { type ReactNode } from "react";
import { placeOnRings, polar, RINGS } from "../lib/circle";
import { avatarTone, initials } from "../lib/format";
import type { Layer } from "../lib/types";

const FONT = "Instrument Sans, system-ui, sans-serif";

interface Mark {
  text: string;
  tone: number;
  ring: number;
  angle: number;
  dot?: number;
}

/** The half-circle drawing of someone's circle. Everything inside is decoration for sighted
 * people; the label says what matters and the lists below it carry the names. */
function Drawing({ width, height, centre = height, label, numbers = false, marks = [], children, className }: { width: number; height: number; centre?: number; label: string; numbers?: boolean; marks?: Mark[]; children?: (at: (ring: number, angle: number) => { x: number; y: number }) => ReactNode; className?: string }) {
  const cx = width / 2;
  const at = (ring: number, angle: number) => polar(cx, centre, RINGS[ring].radius, angle);
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      className={className ?? "mx-auto block h-auto max-w-full"}
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      {RINGS.map((ring) => (
        <circle
          key={ring.layer}
          cx={cx}
          cy={centre}
          r={ring.radius}
          fill="none"
          stroke={`rgb(var(--ring) / ${ring.opacity})`}
          strokeWidth="1.2"
          strokeDasharray={ring.dashed ? "2 5" : undefined}
        />
      ))}
      {numbers &&
        RINGS.map((ring, i) => {
          const spot = at(i, 62);
          return (
            <text key={ring.layer} x={spot.x} y={spot.y - 4} textAnchor="middle" fontFamily={FONT} fontSize="10" fontWeight="600" fill="var(--color-faint)">
              {ring.layer}
            </text>
          );
        })}
      <circle cx={cx} cy={centre} r="22" fill="var(--ring-core)" stroke="var(--ring-core)" />
      <g transform={`translate(${cx} ${centre})`} fill="none" stroke="var(--color-sage)" strokeWidth="2">
        <circle cx="-3.5" r="7" />
        <circle cx="3.5" r="7" />
      </g>
      {marks.map((mark, i) => {
        const { x, y } = at(mark.ring, mark.angle);
        const dot = mark.dot ?? RINGS[mark.ring].dot;
        const size = dot >= 14 ? 10 : dot >= 11 ? 9 : 7.5;
        return (
          <g key={i}>
            <circle cx={x} cy={y} r={dot} fill={mark.tone < 0 ? "var(--color-paper)" : `var(--av-${mark.tone})`} stroke="var(--avatar-edge)" strokeWidth="2" />
            <text x={x} y={y + size * 0.38} textAnchor="middle" fontFamily={FONT} fontSize={size} fontWeight="700" fill={mark.tone < 0 ? "var(--color-faint)" : `var(--av-${mark.tone}-ink)`}>
              {mark.text}
            </text>
          </g>
        );
      })}
      {children?.(at)}
    </svg>
  );
}

const RINGS_LABEL = "A circle drawn as four rings: 5, 15, 50 and 150 people";

/** The landing page's illustration. Invented initials, nobody's real circle. */
export function SampleCircle() {
  const marks: Mark[] = [
    { text: "ML", tone: 0, ring: 0, angle: 150 },
    { text: "NH", tone: 2, ring: 0, angle: 95 },
    { text: "AR", tone: 1, ring: 0, angle: 30 },
    { text: "LP", tone: 3, ring: 1, angle: 170 },
    { text: "SM", tone: 4, ring: 1, angle: 120 },
    { text: "KT", tone: 5, ring: 1, angle: 60 },
    { text: "PN", tone: 1, ring: 1, angle: 10 },
  ];
  return <Drawing width={318} height={176} centre={172} label={RINGS_LABEL} numbers marks={marks} />;
}

/** An empty circle with a place waiting on the innermost ring. */
export function EmptyCircle() {
  return (
    <Drawing width={318} height={200} centre={196} label={RINGS_LABEL} numbers>
      {(at) => {
        const { x, y } = at(0, 40);
        return (
          <g transform={`translate(${x} ${y})`} stroke="var(--color-sage)">
            <circle r="15" fill="var(--ring-core)" strokeWidth="1.4" strokeDasharray="3 3" />
            <path d="M0 -6v12M-6 0h12" strokeWidth="1.8" strokeLinecap="round" />
          </g>
        );
      }}
    </Drawing>
  );
}

/** Bare rings, for pages with nobody on them. */
export function BareCircle() {
  return <Drawing width={350} height={180} centre={176} label="" className="mx-auto block h-auto max-w-full opacity-55" />;
}

/** The user's own circle: everyone on the ring for how close they are. */
export function YourCircle({ people }: { people: { display_name: string; layer: Layer }[] }) {
  const marks = placeOnRings(people).map<Mark>((spot) => ({
    text: spot.item ? initials(spot.item.display_name) : `+${spot.overflow}`,
    tone: spot.item ? avatarTone(spot.item.display_name) : -1,
    ring: RINGS.findIndex((ring) => ring.layer === spot.layer),
    angle: spot.angle,
    dot: spot.dot,
  }));
  const count = people.length === 1 ? "1 person" : `${people.length} people`;
  return <Drawing width={318} height={150} label={`Your circle: ${count}, closest in the middle`} marks={marks} />;
}
