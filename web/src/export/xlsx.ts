// Write a plain Excel file with several sheets, numbers, dates and formulas.

export interface Formula {
  formula: string;
  /** The answer, so programs that do not work out formulas still show it. */
  value: number;
}
export interface Day {
  /** A date as YYYY-MM-DD. */
  day: string;
}
export type Cell = string | number | null | Formula | Day;
export type Style = "money" | "percent" | "number" | "text";

export interface Sheet {
  name: string;
  /** Width of each column in letters, and how to show its numbers. */
  columns: { width: number; style?: Style }[];
  rows: Cell[][];
  /** Rows at the top that are names. They are bold and stay in view. */
  headerRows?: number;
}

const STYLES: Record<Style, number> = { text: 0, money: 1, percent: 2, number: 3 };
const DATE = 4;
const BOLD = 5;
const TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml";
const MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';

const MARKS: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
/** Make a text safe for XML. Signs that XML does not allow are left out. */
const safe = (text: string): string =>
  text
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, "")
    .replace(/[&<>"]/g, (mark) => MARKS[mark] ?? mark);

export function columnName(place: number): string {
  let name = "";
  for (let left = place + 1; left > 0; left = Math.floor((left - 1) / 26)) {
    name = String.fromCharCode(65 + ((left - 1) % 26)) + name;
  }
  return name;
}

function cellText(cell: Cell, at: string, style: number, isHeader: boolean): string {
  if (cell === null || cell === "") return "";
  if (typeof cell === "string") {
    const bold = isHeader ? ` s="${BOLD}"` : "";
    return `<c r="${at}" t="inlineStr"${bold}><is><t xml:space="preserve">${safe(cell)}</t></is></c>`;
  }
  if (typeof cell === "number") return Number.isFinite(cell) ? `<c r="${at}" s="${style}"><v>${cell}</v></c>` : "";
  if ("day" in cell) {
    const serial = Date.parse(`${cell.day}T00:00:00Z`) / 864e5 + 25569;
    return `<c r="${at}" s="${DATE}"><v>${serial}</v></c>`;
  }
  return `<c r="${at}" s="${style}"><f>${safe(cell.formula)}</f><v>${cell.value}</v></c>`;
}

function sheetParts(sheet: Sheet): string[] {
  const headers = sheet.headerRows ?? 1;
  const widths = sheet.columns
    .map(({ width }, i) => `<col min="${i + 1}" max="${i + 1}" width="${width}" customWidth="1"/>`)
    .join("");
  const styles = sheet.columns.map(({ style }) => STYLES[style ?? "text"]);
  const names = sheet.columns.map((_, i) => columnName(i));
  const parts = [
    `${HEAD}<worksheet xmlns="${MAIN}"><sheetViews><sheetView workbookViewId="0">` +
      (headers ? `<pane ySplit="${headers}" topLeftCell="A${headers + 1}" activePane="bottomLeft" state="frozen"/>` : "") +
      `</sheetView></sheetViews><cols>${widths}</cols><sheetData>`,
  ];
  let text = "";
  sheet.rows.forEach((row, r) => {
    const cells = row.map((cell, c) => cellText(cell, `${names[c] ?? columnName(c)}${r + 1}`, styles[c] ?? 0, r < headers));
    text += `<row r="${r + 1}">${cells.join("")}</row>`;
    if (text.length > 1_000_000) {
      parts.push(text);
      text = "";
    }
  });
  parts.push(`${text}</sheetData></worksheet>`);
  return parts;
}

const STYLE_FILE =
  `${HEAD}<styleSheet xmlns="${MAIN}"><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/></numFmts>` +
  '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
  '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>' +
  '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
  '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="6">' +
  [0, 4, 10, 0, 164].map((format) => `<xf numFmtId="${format}" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>`).join("") +
  '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs></styleSheet>';

/** Write the sheets as one Excel file. */
export async function writeXlsx(sheets: Sheet[]): Promise<Blob> {
  const list = sheets.map((sheet, i) => `<sheet name="${safe(sheet.name)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`);
  const links = sheets.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${RELS}/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`);
  const types = sheets.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="${TYPE}.worksheet+xml"/>`);
  const packages = "http://schemas.openxmlformats.org/package/2006";
  const files: [string, string[]][] = [
    [
      "[Content_Types].xml",
      [
        `${HEAD}<Types xmlns="${packages}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
          `<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${TYPE}.sheet.main+xml"/>` +
          `<Override PartName="/xl/styles.xml" ContentType="${TYPE}.styles+xml"/>${types.join("")}</Types>`,
      ],
    ],
    [
      "_rels/.rels",
      [`${HEAD}<Relationships xmlns="${packages}/relationships"><Relationship Id="rId1" Type="${RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ],
    [
      "xl/workbook.xml",
      [`${HEAD}<workbook xmlns="${MAIN}" xmlns:r="${RELS}"><sheets>${list.join("")}</sheets><calcPr fullCalcOnLoad="1"/></workbook>`],
    ],
    [
      "xl/_rels/workbook.xml.rels",
      [`${HEAD}<Relationships xmlns="${packages}/relationships">${links.join("")}<Relationship Id="styles" Type="${RELS}/styles" Target="styles.xml"/></Relationships>`],
    ],
    ["xl/styles.xml", [STYLE_FILE]],
    ...sheets.map((sheet, i): [string, string[]] => [`xl/worksheets/sheet${i + 1}.xml`, sheetParts(sheet)]),
  ];
  return zip(files, `${TYPE}.sheet`);
}

const CRC = Uint32Array.from({ length: 256 }, (_, n) => {
  let value = n;
  for (let k = 0; k < 8; k++) value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1;
  return value;
});

function checksum(data: Uint8Array): number {
  let value = 0xffffffff;
  for (const byte of data) value = (value >>> 8) ^ (CRC[(value ^ byte) & 0xff] ?? 0);
  return (value ^ 0xffffffff) >>> 0;
}

/** Pack files into a ZIP with the browser's own tools. */
async function zip(files: [string, string[]][], type: string): Promise<Blob> {
  const parts: BlobPart[] = [];
  const list: BlobPart[] = [];
  let offset = 0;
  let listSize = 0;
  for (const [name, texts] of files) {
    const plain = new Uint8Array(await new Blob(texts).arrayBuffer());
    const stream = new Blob([plain]).stream().pipeThrough(new CompressionStream("deflate-raw"));
    const packed = await new Response(stream).arrayBuffer();
    const title = new TextEncoder().encode(name);
    const shared = new DataView(new ArrayBuffer(26));
    shared.setUint16(0, 20, true); // version
    shared.setUint16(4, 8, true); // packed with "deflate"
    shared.setUint16(8, 0x21, true); // 1 January 1980, so the same result gives the same file
    shared.setUint32(10, checksum(plain), true);
    shared.setUint32(14, packed.byteLength, true);
    shared.setUint32(18, plain.byteLength, true);
    shared.setUint16(22, title.length, true);
    const start = new Uint8Array([0x50, 0x4b, 3, 4]);
    parts.push(start, shared, title, packed);
    const entry = new DataView(new ArrayBuffer(16));
    entry.setUint32(12, offset, true);
    // The list at the end repeats the same facts, with a few empty fields more.
    list.push(new Uint8Array([0x50, 0x4b, 1, 2, 20, 0]), shared, entry.buffer.slice(2), title);
    listSize += 6 + 26 + 14 + title.length;
    offset += 4 + 26 + title.length + packed.byteLength;
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, listSize, true);
  end.setUint32(16, offset, true);
  return new Blob([...parts, ...list, end], { type });
}
