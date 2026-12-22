export function formatINR(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") {
    return "Unavailable";
  }
  const num = typeof value === "number" ? value : Number(value);
  if (Number.isNaN(num)) {
    return "Unavailable";
  }
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

/**
 * Parse a decimal currency string into exact integer paise without floating-point arithmetic.
 * Returns null if invalid or negative (unless allowNegative is true).
 */
export function parsePaise(raw: string, allowNegative = false): number | null {
  const s = raw.trim();
  if (!s) return 0;
  const match = s.match(/^(-)?(\d+)(?:\.(\d{0,2}))?$/);
  if (!match) return null;
  const isNeg = Boolean(match[1]);
  if (isNeg && !allowNegative) return null;
  const rupees = parseInt(match[2], 10);
  const paiseStr = (match[3] || "").padEnd(2, "0");
  const paise = parseInt(paiseStr, 10);
  const total = rupees * 100 + paise;
  return isNeg ? -total : total;
}

export function formatPaise(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const r = Math.floor(abs / 100);
  const p = String(abs % 100).padStart(2, "0");
  return `${sign}${r}.${p}`;
}
