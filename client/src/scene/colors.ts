import { Color } from "three";
import { type PaletteToken, palette } from "@/lib/tokens";

/** three.js colour from a design token. The only sanctioned colour source for scene materials. */
export const colorOf = (token: PaletteToken): Color => new Color(palette[token]);
