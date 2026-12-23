// Open a ZIP file with the tools that are already in the browser.

import { ReadError } from "./table.ts";

/** A small file can be made to unpack to more than a computer can hold. Stop before that. */
const MOST_UNPACKED = 2 * 1024 ** 3;

interface Entry {
  method: number;
  size: number;
  offset: number;
}

export class Zip {
  private readonly source: Blob;
  private readonly entries: Map<string, Entry>;

  private constructor(source: Blob, entries: Map<string, Entry>) {
    this.source = source;
    this.entries = entries;
  }

  get names(): string[] {
    return [...this.entries.keys()];
  }

  static async open(source: Blob): Promise<Zip> {
    const tailStart = Math.max(0, source.size - 65_557);
    const tail = new DataView(await source.slice(tailStart).arrayBuffer());
    let end = tail.byteLength - 22;
    while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) end--;
    if (end < 0) throw new ReadError("The Excel file is damaged.");
    const count = tail.getUint16(end + 10, true);
    const size = tail.getUint32(end + 12, true);
    const start = tail.getUint32(end + 16, true);
    if (start === 0xffffffff) throw new ReadError("The Excel file is too large. Save it as CSV.");
    const list = new DataView(await source.slice(start, start + size).arrayBuffer());
    const entries = new Map<string, Entry>();
    let at = 0;
    for (let i = 0; i < count && at + 46 <= list.byteLength; i++) {
      const [nameLength, extraLength, noteLength] = [28, 30, 32].map((place) =>
        list.getUint16(at + place, true),
      ) as [number, number, number];
      const name = new TextDecoder().decode(new Uint8Array(list.buffer, at + 46, nameLength));
      entries.set(name.replace(/^\//, ""), {
        method: list.getUint16(at + 10, true),
        size: list.getUint32(at + 20, true),
        offset: list.getUint32(at + 42, true),
      });
      at += 46 + nameLength + extraLength + noteLength;
    }
    return new Zip(source, entries);
  }

  /** Read one file inside the ZIP as pieces of text. */
  async *pieces(name: string, most = MOST_UNPACKED): AsyncGenerator<string> {
    const entry = this.entries.get(name);
    if (!entry) return;
    const head = new DataView(await this.source.slice(entry.offset, entry.offset + 30).arrayBuffer());
    const start = entry.offset + 30 + head.getUint16(26, true) + head.getUint16(28, true);
    const packed = this.source.slice(start, start + entry.size);
    const stream =
      entry.method === 0
        ? packed.stream()
        : packed.stream().pipeThrough(new DecompressionStream("deflate-raw"));
    const decoder = new TextDecoder();
    const reader = stream.getReader();
    let unpacked = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      unpacked += value.byteLength;
      if (unpacked > most) {
        await reader.cancel();
        throw new ReadError("The Excel file is too large. Save it as CSV.");
      }
      yield decoder.decode(value, { stream: true });
    }
    yield decoder.decode();
  }

  async text(name: string): Promise<string> {
    let text = "";
    for await (const piece of this.pieces(name)) text += piece;
    return text;
  }
}
