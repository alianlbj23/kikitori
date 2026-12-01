import { describe, expect, it } from "vitest";

import mainCss from "../styles/main.css?raw";
import tokensCss from "../styles/tokens.css?raw";

/**
 * Contrast of the colour tokens in both themes (v0.5 WP0: X-08, X-09). WCAG 1.4.11
 * asks 3:1 for the parts of a control that identify it (button fill, input border,
 * switch track, focus ring); text on a fill needs 4.5:1 (1.4.3).
 */

const css = tokensCss.split("\r\n").join("\n");

/** The custom properties declared in one block (the light `:root` or the dark one). */
function tokens(block: string): Record<string, string> {
  return Object.fromEntries([...block.matchAll(/(--[\w-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1]!, m[2]!.toLowerCase()]));
}

const lightBlock = css.slice(css.indexOf(":root {"), css.indexOf("@media (prefers-color-scheme: dark)"));
const darkBlock = css.slice(css.indexOf("@media (prefers-color-scheme: dark)"));
const LIGHT = tokens(lightBlock);
/** Dark = light overridden by the dark block (tokens the dark theme leaves alone keep their value). */
const DARK = { ...LIGHT, ...tokens(darkBlock) };

function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const channel = (c: number): number => {
    const s = c / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(n >> 16) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

describe("contrast()", () => {
  it("matches the WCAG reference values", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrast("#ffffff", "#ffffff")).toBe(1);
    // The X-08 finding: the old dark primary button on the dark page.
    expect(contrast("#1b2547", "#121829")).toBeCloseTo(1.18, 2);
  });
});

describe.each([
  ["light", LIGHT],
  ["dark", DARK],
])("%s theme tokens", (_name, theme) => {
  const surfaces = ["--usuai", "--paper"] as const;

  it("declares the tokens the controls use", () => {
    for (const name of ["--primary-bg", "--primary-bg-hover", "--control-border", "--focus-on-indigo", "--usuai", "--paper", "--ai"]) {
      expect(theme[name], name).toMatch(/^#[0-9a-f]{6}$/);
    }
  });

  it("gives the primary button a fill that stands out from the page (≥ 3:1) and readable white text (≥ 4.5:1)", () => {
    for (const s of surfaces) expect(contrast(theme["--primary-bg"]!, theme[s]!), s).toBeGreaterThanOrEqual(3);
    expect(contrast("#ffffff", theme["--primary-bg"]!)).toBeGreaterThanOrEqual(4.5);
    expect(contrast("#ffffff", theme["--primary-bg-hover"]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("outlines inputs, selects, ghost buttons and switch tracks at ≥ 3:1", () => {
    for (const s of surfaces) expect(contrast(theme["--control-border"]!, theme[s]!), s).toBeGreaterThanOrEqual(3);
    // The switch's white knob on the "off" track.
    expect(contrast("#ffffff", theme["--control-border"]!)).toBeGreaterThanOrEqual(3);
  });

  it("shows the focus ring on the indigo rail at ≥ 3:1", () => {
    expect(contrast(theme["--focus-on-indigo"]!, theme["--ai"]!)).toBeGreaterThanOrEqual(3);
    expect(contrast(theme["--focus-on-indigo"]!, theme["--ai-deep"]!)).toBeGreaterThanOrEqual(3);
  });

  it("shows the page focus ring at ≥ 3:1 on the page", () => {
    for (const s of surfaces) expect(contrast(theme["--focus"]!, theme[s]!), s).toBeGreaterThanOrEqual(3);
  });

  it("keeps the grey of a subtitle still being recognised readable (≥ 4.5:1, X-15)", () => {
    for (const s of surfaces) expect(contrast(theme["--nezumi"]!, theme[s]!), s).toBeGreaterThanOrEqual(4.5);
  });

  it("shows the checklist's ✓ at ≥ 3:1", () => {
    for (const s of surfaces) expect(contrast(theme["--ok"]!, theme[s]!), s).toBeGreaterThanOrEqual(3);
  });
});

describe("main.css uses the control tokens", () => {
  const main = mainCss.split("\r\n").join("\n");
  /** Declarations of the top-level rule whose selector list starts with `selector` (not part of a longer list). */
  function rule(selector: string): string {
    let at = main.indexOf(`\n${selector}`);
    // "a,\n.ghost {" is the shared rule of a list; the rule for `selector` alone comes later.
    while (at >= 0 && main.slice(0, at).trimEnd().endsWith(",")) at = main.indexOf(`\n${selector}`, at + 1);
    if (at < 0) throw new Error(`no rule for ${selector}`);
    return main.slice(main.indexOf("{", at) + 1, main.indexOf("}", at));
  }

  it("draws control outlines with --control-border, not the faint divider --rule", () => {
    expect(rule(".ghost {")).toMatch(/border:\s*1px solid var\(--control-border\)/);
    expect(rule('input:not([type="checkbox"])')).toMatch(/var\(--control-border\)/);
    expect(rule("textarea {")).toMatch(/var\(--control-border\)/);
    expect(rule(".switch input {")).toMatch(/background:\s*var\(--control-border\)/);
  });

  it("fills the primary button with --primary-bg", () => {
    expect(rule(".primary {")).toMatch(/background:\s*var\(--primary-bg\)/);
  });

  it("keeps Mincho and the wide Start spacing for Chinese and Japanese only", () => {
    expect(rule("h1 {")).not.toMatch(/font-mincho/);
    expect(rule(".empty-title {")).not.toMatch(/font-mincho/);
    expect(main).toMatch(/:lang\(zh\) h1,\n:lang\(ja\) h1,/);
    // Mincho appears only in the brand mark (always Japanese) and the zh/ja rule.
    expect(main.match(/var\(--font-mincho\)/g)).toHaveLength(2);
    expect(rule(".start {")).not.toMatch(/letter-spacing:\s*0\.3em/);
    expect(main).toMatch(/:lang\(zh\) \.start,\n:lang\(ja\) \.start \{\n\s*letter-spacing:\s*0\.3em/);
  });

  it("draws a recognising tail in grey, not by fading the text (X-15)", () => {
    expect(rule(".utt.is-partial .utt-unstable {")).toMatch(/color:\s*var\(--nezumi\)/);
    expect(rule(".utt.is-partial .utt-unstable {")).not.toMatch(/opacity/);
    expect(rule(".utt-tr {")).not.toMatch(/opacity/);
  });

  it("gives the rail its own focus ring colour", () => {
    expect(main).toMatch(/\.rail :focus-visible,\n\.serve-panel :focus-visible \{\n\s*outline-color:\s*var\(--focus-on-indigo\)/);
  });
});
