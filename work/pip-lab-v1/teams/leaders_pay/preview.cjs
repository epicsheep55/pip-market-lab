// Optional local preview of the verified SVG, using the installed renderer.
const fs = require("node:fs");
const path = require("node:path");
const sharp = require(process.argv[2] || "sharp");
const file = x => path.join(__dirname, "Bills." + x);
async function preview() {
  const png = await sharp(file("svg")).png().toBuffer();
  if (!fs.existsSync(file("png"))) fs.writeFileSync(file("png"), png, {flag:"wx"});
  if (!fs.readFileSync(file("png")).equals(png)) throw Error("Changed preview");
}
preview().catch(e => { console.error(e); process.exitCode = 1; });
