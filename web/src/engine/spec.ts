// The shared files that describe the loan file, the settings and the result.
// The Python engine reads the same files, so both follow the same rules.

import checksFile from "../../../src/rollcast/spec/checks.json" with { type: "json" };
import columnsFile from "../../../src/rollcast/spec/columns.json" with { type: "json" };
import engineFile from "../../../src/rollcast/spec/engine.json" with { type: "json" };
import mappingSchema from "../../../src/rollcast/spec/mapping.schema.json" with { type: "json" };
import resultSchema from "../../../src/rollcast/spec/result.schema.json" with { type: "json" };
import defaultsFile from "../../../src/rollcast/spec/settings.defaults.json" with { type: "json" };
import settingsSchema from "../../../src/rollcast/spec/settings.schema.json" with { type: "json" };
import statusesFile from "../../../src/rollcast/spec/statuses.json" with { type: "json" };

export interface Column {
  id: string;
  label: string;
  kind: string;
  need: string;
  meaning: string;
  names: string[];
  not_words: string[];
}

export interface Check {
  id: string;
  level: "stop" | "left_out" | "changed" | "note";
  title: string;
  action: string;
  meaning: string;
}

export const columns = columnsFile.columns as Column[];
export const columnById = new Map(columns.map((column) => [column.id, column]));
export const personalWords = columnsFile.personal_words;
export const shortWords = new Map(Object.entries(columnsFile.short_words));
export const personalHeaders = columnsFile.personal_headers;
export const checks = checksFile.checks as Check[];
export const checkById = new Map(checks.map((check) => [check.id, check]));
export const statuses = statusesFile.statuses;
export const lenderWords: Record<string, string[]> = statusesFile.lender_words;
export const engine = engineFile;
export const settingsDefaults = defaultsFile;

type Schema = Record<string, unknown>;
const schemas: Record<string, Schema> = {
  settings: settingsSchema,
  mapping: mappingSchema,
  result: resultSchema,
};

/** Compare a value with a shared schema. Return one plain line for each problem. */
export function schemaProblems(name: "settings" | "mapping" | "result", value: unknown): string[] {
  const root = schemas[name] ?? {};
  const problems: string[] = [];
  examine(root, value, "", root, problems);
  return problems.map((problem) => (problem.startsWith(":") ? name + problem : problem));
}

function typeOf(value: unknown): string {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

function hasType(value: unknown, type: string): boolean {
  if (type === "integer") return typeof value === "number" && Number.isInteger(value);
  if (type === "number") return typeof value === "number" && Number.isFinite(value);
  return typeOf(value) === type;
}

const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

function examine(schema: Schema, value: unknown, path: string, root: Schema, out: string[]): void {
  const say = (text: string): void => void out.push(`${path}: ${text}`);
  const at = (key: string | number): string => (path ? `${path}.${key}` : String(key));

  if (typeof schema.$ref === "string") {
    const target = schema.$ref
      .slice(2)
      .split("/")
      .reduce<unknown>((place, key) => (place as Schema)[key], root);
    examine(target as Schema, value, path, root, out);
  }
  if (Array.isArray(schema.anyOf)) {
    const tries = (schema.anyOf as Schema[]).map((option) => {
      const found: string[] = [];
      examine(option, value, path, root, found);
      return found;
    });
    if (tries.every((found) => found.length)) {
      // Show the problems of the option that came closest.
      const typed = tries.filter((found) => !found.some((text) => text.startsWith(`${path}: must be`)));
      out.push(...(typed[0] ?? tries[0] ?? []));
    }
  }
  if (schema.type !== undefined) {
    const types = Array.isArray(schema.type) ? (schema.type as string[]) : [schema.type as string];
    if (!types.some((type) => hasType(value, type))) {
      say(`must be ${types.join(" or ")}`);
      return;
    }
  }
  if (Array.isArray(schema.enum) && !schema.enum.some((option) => same(option, value))) {
    say(`must be one of ${schema.enum.map(String).join(", ")}`);
  }
  if (schema.const !== undefined && !same(schema.const, value)) say(`must be ${JSON.stringify(schema.const)}`);

  if (typeof value === "number") {
    if (typeof schema.minimum === "number" && value < schema.minimum) say(`must be ${schema.minimum} or more`);
    if (typeof schema.maximum === "number" && value > schema.maximum) say(`must be ${schema.maximum} or less`);
  } else if (typeof value === "string") {
    if (typeof schema.minLength === "number" && value.length < schema.minLength) say("is too short");
    if (typeof schema.pattern === "string" && !new RegExp(schema.pattern, "u").test(value)) {
      say("has the wrong form");
    }
  } else if (Array.isArray(value)) {
    if (typeof schema.minItems === "number" && value.length < schema.minItems) {
      say(`needs ${schema.minItems} or more items`);
    }
    if (typeof schema.maxItems === "number" && value.length > schema.maxItems) {
      say(`can hold ${schema.maxItems} items at most`);
    }
    if (schema.uniqueItems === true && new Set(value.map((x) => JSON.stringify(x))).size < value.length) {
      say("holds the same item twice");
    }
    if (schema.items) {
      value.forEach((item, i) => {
        examine(schema.items as Schema, item, at(i), root, out);
      });
    }
  } else if (typeof value === "object" && value !== null) {
    const properties = (schema.properties ?? {}) as Record<string, Schema>;
    for (const key of (schema.required ?? []) as string[]) {
      if (!(key in value)) say(`${key} is missing`);
    }
    for (const [key, inner] of Object.entries(value)) {
      if (schema.propertyNames) examine(schema.propertyNames as Schema, key, at(key), root, out);
      const known = Object.hasOwn(properties, key) ? properties[key] : undefined;
      if (known) examine(known, inner, at(key), root, out);
      else if (schema.additionalProperties === false) say(`${key} is not known`);
      else if (typeof schema.additionalProperties === "object") {
        examine(schema.additionalProperties as Schema, inner, at(key), root, out);
      }
    }
  }
}
