/**
 * rasheed-tokens: the character's colours (spec 11 R13, docs/rashid/VISUAL_IDENTITY_GUIDE.md).
 *
 * They come from the reference sheet (docs/research/rashid-reference/rasheed-reference-sheet.png: green zip hoodie,
 * white T-shirt, charcoal trousers and glasses, light green and white studio) and share the page's own tokens in
 * src/index.css, so Rasheed and the app are one green: the hoodie is `--brand-green` (158 64% 32%) and the gold is
 * `--signal` (41 65% 55%, decision 0014). The old teal (178 hue) is gone from the character.
 *
 * Every value is a hex string because SVG gradients and the Rive runtime take hex. The comment on each line is the
 * HSL it was computed from; a test checks the hue of every green role and that no old teal literal is left in the
 * vector renderers.
 */
export const RASHEED_PALETTE = {
  // Hoodie (brand green)
  bodyHi: "#2E9E75", // hsl(158 55% 40%)
  body: "#1D8660", // hsl(158 64% 32%)  = --brand-green
  bodyDeep: "#135D42", // hsl(158 66% 22%)
  // Avatar disc behind the face
  bgHi: "#1E674C", // hsl(158 55% 26%)
  bgMid: "#104633", // hsl(158 62% 17%)
  bgDeep: "#092A1F", // hsl(160 66% 10%)
  // Skin (not part of the brand palette; unchanged)
  face: "#F4E9DC",
  faceShade: "#E4D3C0",
  faceHi: "#FBF3E9",
  hand: "#F4E9DC",
  // Round dark glasses and eyes
  visor: "#22292B", // hsl(190 12% 15%)
  visorEdge: "#49545A", // hsl(200 10% 32%)
  eye: "#1A2023", // hsl(200 15% 12%)
  eyeGlow: "#95E4C7", // hsl(158 60% 74%)
  // The calm gold of decision 0014 (headset light, small accents)
  accent: "#D7A842", // hsl(41 65% 55%)  = --signal
  accentDeep: "#AE8329", // hsl(41 62% 42%)
  // The employer variant: a dark blazer over the same T-shirt (spec 11 R17)
  blazer: "#1F2A33", // hsl(205 25% 16%)
  blazerEdge: "#3A4A57", // hsl(205 20% 28%)
  // Tablet and laptop
  device: "#242A2E", // hsl(200 12% 16%)
  deviceEdge: "#4E5A5F", // hsl(200 10% 34%)
  screen: "#13181B", // hsl(200 18% 9%)
  // Reserved for the rigged character (artist contract): T-shirt, trousers, hair, logo
  tshirt: "#FFFFFF",
  trousers: "#3A3F44",
  hair: "#2A2220",
  logo: "#FFFFFF",
} as const;

export type RasheedPaletteRole = keyof typeof RASHEED_PALETTE;

/** Roles that must read as the brand green (hue 150 to 165). The test holds them to it. */
export const GREEN_ROLES: readonly RasheedPaletteRole[] = ["bodyHi", "body", "bodyDeep", "bgHi", "bgMid", "bgDeep", "eyeGlow"];

/** The teal literals the first version drew with. None may come back. */
export const RETIRED_TEAL: readonly string[] = [
  "#1E7E77", "#0E5852", "#0A403C", "#0A3A37", "#1C6D66", "#0B2E2C", "#5FE0D2", "#0A2F2C", "#06201E",
  "#15605B", "#0C433F", "#082E2C",
];
