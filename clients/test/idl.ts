import { readFileSync } from "node:fs";
import type { Idl } from "@coral-xyz/anchor";

/** The IDL in clients/idl/, for a program that is deployed at `address`. */
export function idl(name: string, address: string): Idl {
  return { ...JSON.parse(readFileSync(new URL(`../idl/${name}.json`, import.meta.url), "utf8")), address };
}
