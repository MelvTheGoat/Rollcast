// Read and use a trained model. It is a list of small decision trees.
// The Python engine reads the same file and gives the same scores.

export const STATUSES = 7;
const OPEN = 5;
const AT_ONCE = 256;

/** The trees as they are in the file. Each list of numbers is stored as text. */
export interface PackedTrees {
  facts: string[];
  depth: number;
  counts: number[];
  starts: string;
  fact: string;
  limit: string;
  if_empty: string;
  next: string;
  value: string;
}

function bytes(text: string): ArrayBuffer {
  const raw = atob(text);
  const result = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) result[i] = raw.charCodeAt(i);
  return result.buffer;
}

/**
 * All trees in one list of nodes. A node compares one fact with a limit. A value up to the limit
 * goes to node "next", and a larger one goes to the node after that. A node that ends a tree has a
 * next node below zero and holds a value.
 */
export class Trees {
  readonly facts: string[];
  private readonly statusFact: number;
  /** Four places for each node: fact (with 256 added if "empty" goes on), next, limit and value. */
  private readonly nodes: Int32Array;
  private readonly decimals: Float32Array;
  private readonly starts: Int32Array;
  private readonly counts: number[];

  constructor(packed: PackedTrees, statusName: string) {
    this.facts = packed.facts;
    this.statusFact = packed.facts.indexOf(statusName);
    const fact = new Uint8Array(bytes(packed.fact));
    const ifEmpty = new Uint8Array(bytes(packed.if_empty));
    const next = new Int32Array(bytes(packed.next));
    const limit = new Float32Array(bytes(packed.limit));
    const value = new Float32Array(bytes(packed.value));
    this.nodes = new Int32Array(4 * next.length);
    this.decimals = new Float32Array(this.nodes.buffer);
    next.forEach((following, node) => {
      this.nodes[4 * node] = (fact[node] as number) + (ifEmpty[node] ? 0 : 256);
      this.nodes[4 * node + 1] = 4 * following;
      this.decimals[4 * node + 2] = limit[node] as number;
      this.decimals[4 * node + 3] = value[node] as number;
    });
    this.starts = new Int32Array(bytes(packed.starts)).map((node) => 4 * node);
    this.counts = packed.counts;
  }

  /**
   * Give 5 times 7 scores for each loan. "facts" has the facts of all loans in a row. "wanted" has
   * one bit for each status that must be scored, for each loan.
   */
  scores(facts: Float32Array, wanted: Int32Array): Float64Array {
    const width = this.facts.length;
    const count = wanted.length;
    const out = new Float64Array(count * OPEN * STATUSES);
    // One tree after the other for a group of loans is faster than one loan after the other.
    for (let first = 0; first < count; first += AT_ONCE) {
      const last = Math.min(count, first + AT_ONCE);
      let tree = 0;
      for (let status = 0; status < STATUSES; status++) {
        for (let k = this.counts[status] ?? 0; k > 0; k--) {
          const start = this.starts[tree++] as number;
          for (let loan = first; loan < last; loan++) {
            this.walk(start, wanted[loan] as number, facts, loan * width, out, loan * OPEN * STATUSES + status);
          }
        }
      }
    }
    return out;
  }

  /** Go down one tree with the facts of one loan, for all wanted statuses at once. */
  private walk(
    first: number,
    wanted: number,
    facts: Float32Array,
    mine: number,
    out: Float64Array,
    place: number,
  ): void {
    const { nodes, decimals, statusFact } = this;
    let node = first;
    let mask = wanted;
    let following = nodes[node + 1] as number;
    while (following >= 0) {
      const which = nodes[node] as number;
      const limit = decimals[node + 2] as number;
      if ((which & 255) === statusFact) {
        // Statuses up to the limit go one way and the others go the other way.
        const low = limit < 0 ? 0 : mask & ((1 << Math.min(OPEN, Math.floor(limit) + 1)) - 1);
        const high = mask & ~low;
        if (low && high) this.walk(following, low, facts, mine, out, place);
        node = high ? following + 4 : following;
        if (high) mask = high;
      } else {
        const value = facts[mine + (which & 255)] as number;
        // NaN is the only value that is not equal to itself. It means "empty".
        node = value > limit || (which > 255 && value !== value) ? following + 4 : following;
      }
      following = nodes[node + 1] as number;
    }
    const value = decimals[node + 3] as number;
    for (let at = place; mask; mask >>= 1, at += STATUSES) {
      if (mask & 1) out[at] = (out[at] as number) + value;
    }
  }
}
