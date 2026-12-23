// Read a CSV, Excel or Parquet file into one plain table.

import { readCsv } from "./csv.ts";
import { ReadError, type Table } from "./table.ts";

export { ReadError, type Table } from "./table.ts";

export async function readTable(
  source: Blob,
  name: string,
  onProgress?: (share: number) => void,
): Promise<Table> {
  if (!source.size) throw new ReadError("The file is empty.");
  const start = new Uint8Array(await source.slice(0, 4).arrayBuffer());
  const mark = String.fromCharCode(...start);
  if (mark === "PAR1") return (await import("./parquet.ts")).readParquet(source);
  if (mark === "PK\x03\x04") {
    try {
      return await (await import("./excel.ts")).readExcel(source);
    } catch (error) {
      if (error instanceof ReadError) throw error;
      throw new ReadError("The Excel file cannot be read. It may need a password.", { cause: error });
    }
  }
  if (mark === "\xd0\xcf\x11\xe0") {
    throw new ReadError(
      "This is an old or locked Excel file. Open it in Excel and save it as .xlsx or CSV with no password.",
    );
  }
  if (/\.(xlsx|xls|xlsb|parquet)$/i.test(name)) {
    throw new ReadError(`${name} is damaged, or it is not the type its name says.`);
  }
  return readCsv(source, onProgress);
}
