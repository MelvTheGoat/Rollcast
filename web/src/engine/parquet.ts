// Read a Parquet file. Columns that hold lists or groups are left out.

import { parquetMetadataAsync, parquetRead, parquetSchema } from "hyparquet";
import { compressors } from "hyparquet-compressors";
import { ColumnBuilder, ReadError, type Table } from "./table.ts";

function toText(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value.toISOString().slice(0, 10);
  }
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : null;
  if (typeof value === "string") return value;
  if (typeof value === "bigint" || typeof value === "boolean") return String(value);
  return null;
}

export async function readParquet(source: Blob): Promise<Table> {
  const file = {
    byteLength: source.size,
    slice: (start: number, end?: number) => source.slice(start, end).arrayBuffer(),
  };
  try {
    const metadata = await parquetMetadataAsync(file);
    const flat = parquetSchema(metadata).children.filter((child) => !child.children.length);
    const headers = flat
      .filter((child) => child.element.repetition_type !== "REPEATED")
      .map((child) => child.element.name);
    const count = Number(metadata.num_rows);
    const builders = new Map(headers.map((name) => [name, new ColumnBuilder()]));
    // One group of rows at a time, so the pieces of a column arrive in order.
    let start = 0;
    for (const group of metadata.row_groups) {
      const end = start + Number(group.num_rows);
      const parts = new Map<string, { from: number; data: ArrayLike<unknown> }[]>();
      await parquetRead({
        file,
        metadata,
        compressors,
        columns: headers,
        rowStart: start,
        rowEnd: end,
        onChunk: ({ columnName, columnData, rowStart }) => {
          parts.set(columnName, [...(parts.get(columnName) ?? []), { from: rowStart, data: columnData }]);
        },
      });
      for (const [name, builder] of builders) {
        for (const { from, data } of (parts.get(name) ?? []).sort((a, b) => a.from - b.from)) {
          for (let i = Math.max(0, start - from); i < data.length && from + i < end; i++) {
            builder.push(toText(data[i]));
          }
        }
        builder.fill(end);
      }
      start = end;
    }
    return {
      headers,
      columns: [...builders.values()].map((builder) => builder.build()),
      count,
      firstRow: 1,
      separator: null,
    };
  } catch (error) {
    throw new ReadError("The Parquet file cannot be read.", { cause: error });
  }
}
