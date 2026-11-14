const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "..");
const css = fs.readFileSync(path.join(root, "web/src/shared/styles/tokens.css"), "utf8");
const colors = Object.fromEntries([...css.matchAll(/--([a-z-]+):\s*(#[a-f0-9]{6})/g)].map((match) => [match[1], match[2]]));
function luminance(hex) {
  const rgb = [1, 3, 5].map((offset) => parseInt(hex.slice(offset, offset + 2), 16) / 255).map((value) => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  return rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722;
}
const pairs = [
  ["ink", "surface", 4.5], ["ink", "canvas", 4.5], ["muted", "surface", 4.5], ["muted", "canvas", 4.5],
  ["surface", "primary", 4.5], ["surface", "primary-hover", 4.5], ["primary", "primary-soft", 4.5],
  ["blue-fg", "blue-bg", 4.5], ["violet-fg", "violet-bg", 4.5], ["sand-fg", "sand-bg", 4.5],
  ["success", "success-bg", 4.5], ["warning", "warning-bg", 4.5], ["danger", "danger-bg", 4.5],
  ["control-border", "surface", 3], ["focus", "surface", 3], ["focus", "canvas", 3],
].map(([foreground, background, minimum]) => {
  const values = [luminance(colors[foreground]), luminance(colors[background])].sort((a, b) => b - a);
  const ratio = (values[0] + .05) / (values[1] + .05);
  return { foreground, background, ratio: Number(ratio.toFixed(2)), minimum, passed: ratio >= minimum };
});
fs.mkdirSync(path.join(root, "artifacts"), { recursive: true });
fs.writeFileSync(path.join(root, "artifacts/palette-result.json"), JSON.stringify({ status: pairs.every((pair) => pair.passed) ? "passed" : "failed", pairs }, null, 2));
const failed = pairs.filter((pair) => !pair.passed);
if (failed.length) { console.error(failed); process.exitCode = 1; } else console.log(`Palette contrast passed: ${pairs.length} text, status, border and focus pairs.`);
