// A painted-looking scene in the page's earth tones, drawn here so there is no image to load or license.
import { useId } from "react";

const pine = (x, y, h) => `M${x} ${y - h}l${h * 0.12} ${h * 0.3}h${-h * 0.05}l${h * 0.15} ${h * 0.32}h${-h * 0.07}l${h * 0.17} ${h * 0.38}h${-h * 0.64}l${h * 0.17} ${-h * 0.38}h${-h * 0.07}l${h * 0.15} ${-h * 0.32}h${-h * 0.05}z`;

// Fixed positions: the server and the browser must draw the same trees.
const TREES = [[20, 300, 150], [62, 312, 110], [105, 306, 170], [150, 322, 90], [190, 326, 120], [236, 340, 70],
  [960, 338, 72], [1010, 324, 118], [1055, 322, 96], [1096, 306, 165], [1140, 312, 112], [1180, 298, 155]];

export default function Landscape() {
  const id = useId(); // the page draws this twice, and each needs its own filter
  return (
    <svg className="land" viewBox="0 0 1200 360" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <filter id={id} x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="4" />
        <feDisplacementMap in="SourceGraphic" scale="14" />
      </filter>
      <g filter={`url(#${id})`}>
        <g className="cloud">
          <ellipse cx="210" cy="86" rx="130" ry="28" /><ellipse cx="290" cy="70" rx="80" ry="30" />
          <ellipse cx="900" cy="60" rx="150" ry="26" /><ellipse cx="840" cy="46" rx="70" ry="28" />
        </g>
        <path className="far" d="M-20 250L120 150 210 205 340 105 470 215 560 170 660 225 790 120 900 205 1010 140 1220 240V380H-20Z" />
        <path className="mid" d="M-20 280C150 210 300 245 430 262S700 215 850 250 1100 225 1220 255V380H-20Z" />
        <path className="near" d="M-20 310C180 270 330 330 560 305S900 290 1220 320V380H-20Z" />
        <path className="pines" d={TREES.map(([x, y, h]) => pine(x, y, h)).join("")} />
        <path className="meadow" d="M-20 345C200 318 420 356 640 338S1000 330 1220 348V380H-20Z" />
      </g>
    </svg>
  );
}
