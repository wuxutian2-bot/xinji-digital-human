import { useEffect, useRef, useState } from "react";

const CHIBI_LINES = [
  "今天只想说说，不想听建议也没关系。",
  "累了的话，先不用整理好情绪再开口。",
  "我会记得你慢慢发生的变化。",
  "每一小步，都算数。",
  "点我一下，或者把我拖到你喜欢的位置吧 ✨",
];

/** Draggable, clickable mascot: bubble follows the chibi and auto-dismisses after speaking. */
export function InteractiveChibi() {
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{
    id: number;
    sx: number;
    sy: number;
    ox: number;
    oy: number;
    moved: boolean;
  } | null>(null);
  const happyTimer = useRef<number | null>(null);
  const bubbleTimer = useRef<number | null>(null);
  const [pos, setPos] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [happy, setHappy] = useState(false);
  const [lineIndex, setLineIndex] = useState<number | null>(null);

  const clearTimers = () => {
    if (happyTimer.current) window.clearTimeout(happyTimer.current);
    if (bubbleTimer.current) window.clearTimeout(bubbleTimer.current);
  };

  useEffect(() => clearTimers, []);

  const speak = () => {
    setLineIndex((i) => (i === null ? 0 : (i + 1) % CHIBI_LINES.length));
    setHappy(true);
    clearTimers();
    happyTimer.current = window.setTimeout(() => setHappy(false), 1100);
    bubbleTimer.current = window.setTimeout(() => setLineIndex(null), 3600);
  };

  const clamp = (x: number, y: number) => {
    const el = box.current;
    if (!el) return { x, y };
    const rect = el.getBoundingClientRect();
    const baseLeft = rect.left - pos.x;
    const baseTop = rect.top - pos.y;
    const minX = 12 - baseLeft;
    const maxX = window.innerWidth - rect.width - 12 - baseLeft;
    const minY = 56 - baseTop;
    const maxY = window.innerHeight - rect.height - 12 - baseTop;
    return {
      x: Math.min(Math.max(x, minX), maxX),
      y: Math.min(Math.max(y, minY), maxY),
    };
  };

  return (
    <div
      ref={box}
      role="button"
      tabIndex={0}
      aria-label="心迹小魔女，可点击互动或拖动位置"
      className={`xp-chibi${dragging ? " is-dragging" : ""}${happy ? " is-happy" : ""}`}
      style={{ transform: `translate3d(${pos.x}px, ${pos.y}px, 0)` }}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          speak();
        }
      }}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = {
          id: e.pointerId,
          sx: e.clientX,
          sy: e.clientY,
          ox: pos.x,
          oy: pos.y,
          moved: false,
        };
        setDragging(true);
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d || d.id !== e.pointerId) return;
        const dx = e.clientX - d.sx;
        const dy = e.clientY - d.sy;
        if (Math.hypot(dx, dy) > 5) {
          d.moved = true;
          // Hide lingering bubble once user starts dragging the chibi around.
          if (lineIndex !== null) {
            setLineIndex(null);
            if (bubbleTimer.current) window.clearTimeout(bubbleTimer.current);
          }
        }
        setPos(clamp(d.ox + dx, d.oy + dy));
      }}
      onPointerUp={(e) => {
        const d = drag.current;
        if (!d || d.id !== e.pointerId) return;
        drag.current = null;
        setDragging(false);
        if (!d.moved) speak();
      }}
      onPointerCancel={() => {
        drag.current = null;
        setDragging(false);
      }}
    >
      {lineIndex !== null && (
        <div className="xp-chibi-bubble" role="status">
          {CHIBI_LINES[lineIndex]}
        </div>
      )}
      <span className="xp-chibi-halo" aria-hidden="true" />
      <img
        src={happy ? "/ppt-assets/chibi-wink.png" : "/ppt-assets/chibi-wand.png"}
        alt=""
        draggable={false}
      />
    </div>
  );
}
