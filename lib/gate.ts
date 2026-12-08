import { createHmac, timingSafeEqual } from "crypto";

export const GATE_COOKIE = "corridor_gate";

export function gateToken(password: string) {
  return createHmac("sha256", password).update("att-texas-corridor").digest("hex");
}

export function passwordMatches(given: string, expected: string) {
  const a = createHmac("sha256", "corridor").update(given).digest();
  const b = createHmac("sha256", "corridor").update(expected).digest();
  return timingSafeEqual(a, b);
}

export function tokenMatches(given: string | undefined, expected: string) {
  if (!given) return false;
  const actual = Buffer.from(given);
  const wanted = Buffer.from(gateToken(expected));
  if (actual.length !== wanted.length) return false;
  return timingSafeEqual(actual, wanted);
}

export function safeNext(value: string) {
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\") || value.includes("\n")) {
    return "/";
  }
  return value;
}
