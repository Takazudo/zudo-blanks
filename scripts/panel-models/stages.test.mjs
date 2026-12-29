// Every stage definition must pass the viewer's own parser, and name real files and nodes.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";
import test from "node:test";

const root = join(import.meta.dirname, "../..");
const models = join(root, "doc/public/assets/models/panels");
// The parser ships inside the circuit-doc package. MODEL_STAGE_FROM can name another package.json to resolve it from.
const resolver = createRequire(process.env.MODEL_STAGE_FROM ?? join(root, "package.json"));
const parser = process.env.MODEL_STAGE_FROM
  ? resolver.resolve("@takazudo/zudo-model-stage")
  : createRequire(resolver.resolve("@takazudo/zudo-circuit-doc")).resolve("@takazudo/zudo-model-stage");
const { parseStageDefinition, compilePattern } = await import(pathToFileURL(parser).href);
const { items } = JSON.parse(readFileSync(join(models, "manifest.json"), "utf8"));

function nodeNames(file) {
  const bytes = readFileSync(file);
  return JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)).toString()).nodes.slice(1).map((node) => node.name);
}

for (const item of items) {
  test(item.id, () => {
    const file = join(models, item.stage);
    const stage = parseStageDefinition(JSON.parse(readFileSync(file, "utf8")));
    assert.equal(stage.title, item.title);
    const names = stage.sources.flatMap((source) => {
      const path = join(dirname(file), source.url);
      assert.ok(existsSync(path), source.url);
      return nodeNames(path);
    });
    assert.equal(stage.sources.length, item.models.length);
    // Every node is on a layer, and every pattern finds something except the optional hole plating.
    if (item.kind !== "layered") {
      const patterns = stage.layers.flatMap((layer) => [layer.match].flat());
      for (const name of names) assert.ok(patterns.some((p) => compilePattern(p)(name)), `${name} is on no layer`);
      for (const p of patterns) assert.ok(p.endsWith("~plating") || names.some(compilePattern(p)), `${p} matches nothing`);
    }
    const part = new RegExp(stage.partPattern ?? "^(.*)$", "u");
    assert.deepEqual(new Set(names.map((name) => part.exec(name)[1])), new Set(Object.keys(stage.parts)));
    if (item.kind !== "printable") {
      for (const id of ["assembled", "exploded", "back"]) assert.ok(stage.scenes.some((scene) => scene.id === id), id);
      assert.ok(stage.layers.some((layer) => layer.explode?.some((v) => v !== 0)));
    }
  });
}
