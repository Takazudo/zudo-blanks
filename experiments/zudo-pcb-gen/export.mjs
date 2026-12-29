// Trial helper. The zpg CLI has no export command, so this calls the
// installed package's internal project entry point and saves what it generates.
// Usage: node export.mjs <installed package dir> <project dir> <new output dir>
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

if (process.argv.length !== 5) throw Error("Expected <package dir> <project dir> <new output dir>");
const [pkg, project, out] = process.argv.slice(2).map(p => path.resolve(p));
const { readProject, compileProject } = await import(pathToFileURL(path.join(pkg, "project/index.js")));

const read = file => new Uint8Array(fs.readFileSync(path.join(project, file)));
const manifest = JSON.parse(fs.readFileSync(path.join(project, "zpg.json"), "utf8"));
const files = [...manifest.circuits, ...manifest.boards].map(row => row.file);
if (manifest.assembly) files.push(manifest.assembly);
const resources = new Map(["zpg.json", ...files].map(file => [file, read(file)]));

const { data } = await compileProject(await readProject(resources.get("zpg.json"), resources));
fs.mkdirSync(out); // Refuses an existing directory.
for (const { id, generation } of data.boards) {
  const save = (name, content) => {
    const target = path.join(out, id, name);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, content);
  };
  for (const file of generation.compilation.files) save(file.name ?? file.path, file.bytes ?? file.text);
  save(`${id}.kicad_pcb`, generation.pcb.text);
}
