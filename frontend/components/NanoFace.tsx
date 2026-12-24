/**
 * NANO's face where it speaks or works: Nubi, or the plain N when the person
 * turned the mascot off (Definições > Geral).
 *
 * Both sit in the SAME square and are drawn to the same width, so changing
 * between them never moves or resizes anything around them. That is why every
 * place that shows a face uses this and never picks one by itself.
 */
import React from "react";

import NanoLogo, { SYMBOL_RATIO } from "./NanoLogo";
import Nubi, { nubiInkWidth, type NubiMood } from "./Nubi";
import { useMascot } from "../lib/desktop";

export default function NanoFace({ size, mood = "calm", className = "" }: {
  /** The side of the square, in pixels. */
  size: number; mood?: NubiMood; className?: string;
}) {
  const mascot = useMascot();
  return (
    <span className={`nano-face ${className}`.trim()} data-face={mascot ? "nubi" : "mark"}
          style={{ width: size, height: size }} aria-hidden="true">
      {mascot ? <Nubi size={size} mood={mood} /> : <NanoLogo size={Math.round(nubiInkWidth(size) / SYMBOL_RATIO)} />}
    </span>
  );
}
