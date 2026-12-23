// Show numbers in a way that is easy to read.

export type Money = (value: number, short?: boolean) => string;

/** Money in the currency of the file. Without a currency, only the number is shown. */
export function moneyFormat(currency: string | null): Money {
  const make = (options: Intl.NumberFormatOptions): Intl.NumberFormat => {
    if (currency && /^[A-Z]{3}$/.test(currency)) {
      try {
        const shown = { style: "currency", currency, currencyDisplay: "narrowSymbol" } as const;
        return new Intl.NumberFormat("en", { ...shown, ...options });
      } catch {
        // Not a currency code that the browser knows.
      }
    }
    return new Intl.NumberFormat("en", options);
  };
  const long = make({ maximumFractionDigits: 0 });
  const short = make({ notation: "compact", maximumFractionDigits: 1, minimumFractionDigits: 0 });
  // Without this, a tiny loss below zero would show as "-0".
  return (value, isShort = false) => (isShort ? short : long).format(Math.abs(value) < 0.5 ? 0 : value);
}

const whole = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
export const count = (value: number): string => whole.format(value);
export const plural = (value: number, one: string, many = `${one}s`): string => `${count(value)} ${value === 1 ? one : many}`;

const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const month = new Intl.DateTimeFormat("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
const short = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
export const fullDate = (iso: string): string => day.format(new Date(iso));
export const stepDate = (iso: string, step: string): string => (step === "month" ? month : short).format(new Date(iso));
