// Turn the pydantic JSON Schema (scripts/export_schema.py) into src/net/protocol.gen.ts.
import { compileFromFile } from "json-schema-to-typescript";
import { writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const schema = resolve(here, "../src/net/protocol.schema.json");
const out = resolve(here, "../src/net/protocol.gen.ts");
const ts = await compileFromFile(schema, {
  bannerComment:
    "/* Generated from castless/core/types.py by scripts/export_schema.py + npm run gen:types. Do not edit. */",
  additionalProperties: false,
  unreachableDefinitions: true,
  style: { singleQuote: false },
});
writeFileSync(out, ts);
console.log(out);
