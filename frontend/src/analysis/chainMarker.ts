// Broken link, in a 24 x 24 view box. Shared by the canvas and SVG maps.
export const brokenLink = [
  [[13, 6], [16, 3], [20, 3], [22, 5], [22, 9], [18, 13]],
  [[11, 18], [8, 21], [4, 21], [2, 19], [2, 15], [6, 11]],
  [[5, 5], [8, 8]], [[16, 16], [19, 19]],
];
export const markerPath = brokenLink.map(points => "M" + points.join("L")).join("");

// A diamond identifies the main building even when all members share a colour.
export const headColor = "#ffdb65";
export const linkColor = "#a0f4ff";
export const outline = "#091f23";
export const dimmed = 0.55;
