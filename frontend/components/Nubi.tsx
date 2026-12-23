/**
 * Nubi, NANO's mascot, in the app window.
 *
 * The drawing is NOT here. There is one, in electron/overlay/nubi.js, shared
 * with the island: this file only turns it into React elements. Every caller
 * should use NanoFace, which also knows about the switch that turns her off.
 *
 * She shows how NANO is doing, never something it is not doing: the mood comes
 * from a real state (the voice phase, a pending answer, a failed one).
 */
import React, { useEffect, useId, useState } from "react";

import NanoNubi from "../../electron/overlay/nubi.js";

export type NubiMood = "calm" | "listening" | "thinking" | "speaking" | "done" | "error";

/** [tag, attributes, children], as electron/overlay/nubi.js returns it. */
type Shape = [string, Record<string, string | number>, Shape[]?];
type Drawing = { mood: NubiMood; large: boolean; viewBox: string; nodes: Shape[] };

const { drawing, INK_WIDTH, LARGE_FROM } = NanoNubi as unknown as {
  drawing: (options: { mood: NubiMood; size: number; dpr: number; id: string }) => Drawing;
  INK_WIDTH: { large: number; small: number };
  LARGE_FROM: number;
};

/** At rest and large, she blinks this often. Small, she never moves. */
const BLINK_MS = 9000;

/** The width of the cloud itself inside her square, in pixels. */
export const nubiInkWidth = (size: number) => size * (size >= LARGE_FROM ? INK_WIDTH.large : INK_WIDTH.small);

const camel = (name: string) => (name === "class" ? "className" : name.replace(/-([a-z])/g, (_, c) => c.toUpperCase()));

function toReact([tag, attributes, children]: Shape, key: number): React.ReactElement {
  const props = Object.fromEntries(Object.entries(attributes).map(([name, value]) => [camel(name), value]));
  return React.createElement(tag, { key, ...props }, children?.map(toReact));
}

/** The screen's scale (1 at 100%, 1.25 at 125%...), followed when it changes. */
function usePixelRatio(): number {
  const [ratio, setRatio] = useState(1);
  useEffect(() => {
    const now = window.devicePixelRatio || 1;
    if (now !== ratio) { setRatio(now); return; }
    const media = window.matchMedia(`(resolution: ${ratio}dppx)`);
    const update = () => setRatio(window.devicePixelRatio || 1);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [ratio]);
  return ratio;
}

/**
 * Counts the blinks. A timer and one short animation each time, instead of an
 * endless CSS animation: that one would make the home screen, where NANO
 * spends most of its life, repaint sixty times a second to show nothing.
 */
function useBlink(active: boolean): number {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setCount((value) => value + 1), BLINK_MS);
    return () => { window.clearInterval(timer); setCount(0); };
  }, [active]);
  return count;
}

export default function Nubi({ size = 24, mood = "calm", className = "" }: {
  size?: number; mood?: NubiMood; className?: string;
}) {
  const id = `nubi-${useId().replace(/[^A-Za-z0-9_-]/g, "")}`;
  const picture = drawing({ mood, size, dpr: usePixelRatio(), id });
  const blinks = useBlink(picture.large && mood === "calm");
  return (
    <svg
      // The two names restart the same blink, one after the other.
      className={[
        "nubi", `nubi--${picture.mood}`, picture.large ? "nubi--large" : "nubi--small",
        blinks ? `nubi--blink-${blinks % 2 ? "a" : "b"}` : "", className,
      ].filter(Boolean).join(" ")}
      viewBox={picture.viewBox} width={size} height={size} aria-hidden={true} focusable="false"
    >
      {picture.nodes.map(toReact)}
    </svg>
  );
}
