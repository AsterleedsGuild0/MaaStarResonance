import fs from "node:fs";
import path from "node:path";
import process from "node:process";

export function locate(packageName, skillName) {
  const bundled = path.join("skills", skillName, "SKILL.md");

  if (process.argv.length !== 4 || process.argv[2] !== "--root" || !process.argv[3]) {
    console.error("Specify one local --root PATH");
    process.exit(2);
  }

  const root = path.resolve(process.argv[3]);
  const isFile = (file) => fs.statSync(file, { throwIfNoEntry: false })?.isFile();
  const metadata = path.join(root, "package.json");
  const pkg = isFile(metadata) ? JSON.parse(fs.readFileSync(metadata, "utf8")) : null;
  const isPackage = pkg?.name === packageName;
  const candidates = isPackage ? [path.join(root, bundled)] : [root, path.join(root, "SKILL.md"), path.join(root, bundled)];
  let skillPath = null;
  let skillVersion = null;
  for (const file of candidates) {
    if (!isFile(file)) continue;
    const head = fs.readFileSync(file, "utf8").split(/\r?\n---\s*(?:\r?\n|$)/, 1)[0];
    if (!/^---\r?\n/.test(head) || head.match(/^name:\s*["']?([^"'\s]+)["']?\s*$/m)?.[1] !== skillName) continue;
    skillPath = file;
    skillVersion = head.match(/^version:\s*["']?([^"'\r\n#]+?)["']?\s*$/m)?.[1] ?? null;
    break;
  }
  console.log(JSON.stringify({
    status: skillPath ? "found" : isPackage ? "package-without-skill" : "not-found",
    skillPath, skillVersion,
    packageRoot: isPackage ? root : null,
    packageVersion: isPackage ? pkg.version ?? null : null,
  }));
}
