/**
 * Prices as Pyth signs them, and the instructions that hand them to Pyth's programs on Solana.
 *
 * Pyth's servers give an update: a message that most of the Wormhole network's guardians signed (a VAA), with the
 * root of a tree of prices, and the prices with their paths to it. Wormhole's program checks the signatures and keeps the message
 * in an account. Pyth's receiver then checks a price's path to the root, and writes the price into an account of its own. That
 * account is what a program reads.
 */
import { createHash } from "node:crypto";

import { getCreateAccountInstruction } from "@solana-program/system";
import {
  AccountRole,
  type AccountSignerMeta,
  address,
  type Address,
  generateKeyPairSigner,
  getProgramDerivedAddress,
  type Instruction,
  type KeyPairSigner,
  type ReadonlyUint8Array,
} from "@solana/kit";

import type { Chain } from "../test/chain.ts";

/** Pyth's receiver, and the copy of Wormhole's program that it trusts. */
export type Programs = { receiver: Address; wormhole: Address };
export const PROGRAMS = {
  core: { receiver: address("rec5EKMGg6MxZYaMdyBfgwp4d5rB9T1VQH5pJv5LtFJ"), wormhole: address("HDwcJBJXjL9FpJ7UBsYBtaDjsBUhuLCUYoz3zr8SWWaQ") },
  compatible: { receiver: address("rec2HHDDnjLfj4kE7VyEtFA1HPGQLK33259532cRyHp"), wormhole: address("HDw2E7P8X1SkCyjvoGsfBGAVUutKcj874bXjHrpVYrVL") },
} satisfies Record<string, Programs>;

/** The ids of the feeds of SOL and USDC in dollars. */
export const FEEDS = { SOL: "ef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d", USDC: "eaa020c61cc479712813461ce153894a96a6c00b21ed0cfc2798d1f9a9e9c94a" };

/** One price of an update: its message as it was signed, its path to the root, and what the message says. */
export type Price = { message: Buffer; proof: Buffer[]; feed: string; price: bigint; spread: bigint; exponent: number; time: bigint };
export type Update = { vaa: Buffer; prices: Price[] };

/** Takes an update apart. Its numbers are big-endian, and what it holds is checked by the programs, not here. */
export function parseUpdate(bytes: Buffer): Update {
  let at = 0;
  const take = (length: number): Buffer => {
    if (at + length > bytes.length) throw new Error("the update ends too early");
    return bytes.subarray(at, (at += length));
  };
  if (take(4).toString("latin1") !== "PNAU" || take(1)[0] !== 1) throw new Error("this is no update that this reader knows");
  take(1);
  take(take(1)[0]!);
  if (take(1)[0] !== 0) throw new Error("this update is not signed by Wormhole's guardians");
  const vaa = take(take(2).readUInt16BE());
  const prices = Array.from({ length: take(1)[0]! }, (): Price => {
    const message = take(take(2).readUInt16BE());
    const proof = Array.from({ length: take(1)[0]! }, () => take(20));
    if (message[0] !== 0) throw new Error("this update holds something else than a price");
    return {
      message, proof, feed: message.toString("hex", 1, 33), price: message.readBigInt64BE(33), spread: message.readBigUInt64BE(41), exponent: message.readInt32BE(49), time: message.readBigInt64BE(53),
    };
  });
  if (at !== bytes.length) throw new Error("the update goes on after its end");
  return { vaa, prices };
}

/** What Anchor puts first: 8 bytes of the SHA-256 of an instruction's name. */
const tag = (name: string) => createHash("sha256").update(`global:${name}`).digest().subarray(0, 8);
const u32 = (n: number) => { const b = Buffer.alloc(4); b.writeUInt32LE(n); return b; };
const bytes = (b: ReadonlyUint8Array | Buffer) => Buffer.concat([u32(b.length), Uint8Array.from(b)]);
const signs = (signer: KeyPairSigner, role: AccountSignerMeta["role"] = AccountRole.READONLY_SIGNER): AccountSignerMeta => ({ address: signer.address, role, signer });
const writes = (a: Address) => ({ address: a, role: AccountRole.WRITABLE });
const reads = (a: Address) => ({ address: a, role: AccountRole.READONLY });
const SYSTEM = address("11111111111111111111111111111111");

/** The most of a message that fits in the transaction that also creates its account. */
const FIRST_PART = 640;
/** An account that holds a message has this much before it. */
const VAA_HEADER = 46;

export function initVaa(p: Programs, writer: KeyPairSigner, vaa: Address): Instruction {
  return { programAddress: p.wormhole, accounts: [signs(writer), writes(vaa)], data: tag("init_encoded_vaa") };
}
export function writeVaa(p: Programs, writer: KeyPairSigner, vaa: Address, from: number, part: Buffer): Instruction {
  return { programAddress: p.wormhole, accounts: [signs(writer), writes(vaa)], data: Buffer.concat([tag("write_encoded_vaa"), u32(from), bytes(part)]) };
}
/** Fails unless enough guardians signed: more than half of them, in Pyth's source of December 2026. */
export async function verifyVaa(p: Programs, writer: KeyPairSigner, vaa: Address, message: Buffer): Promise<Instruction> {
  const [guardians] = await getProgramDerivedAddress({ programAddress: p.wormhole, seeds: ["GuardianSet", message.subarray(1, 5)] });
  return { programAddress: p.wormhole, accounts: [signs(writer), writes(vaa), reads(guardians)], data: tag("verify_encoded_vaa_v1") };
}
export function closeVaa(p: Programs, writer: KeyPairSigner, vaa: Address): Instruction {
  return { programAddress: p.wormhole, accounts: [signs(writer, AccountRole.WRITABLE_SIGNER), writes(vaa)], data: tag("close_encoded_vaa") };
}
/** Writes a price into the new account `into`. The receiver takes a fee of a few lamports into one of its 256 treasuries. */
export async function postPrice(p: Programs, payer: KeyPairSigner, vaa: Address, price: Price, into: KeyPairSigner, treasuryId = 0): Promise<Instruction> {
  const [config] = await getProgramDerivedAddress({ programAddress: p.receiver, seeds: ["config"] });
  const [treasury] = await getProgramDerivedAddress({ programAddress: p.receiver, seeds: ["treasury", Uint8Array.of(treasuryId)] });
  return {
    programAddress: p.receiver,
    accounts: [signs(payer, AccountRole.WRITABLE_SIGNER), reads(vaa), reads(config), writes(treasury), signs(into, AccountRole.WRITABLE_SIGNER), reads(SYSTEM), signs(payer)],
    data: Buffer.concat([tag("post_update"), bytes(price.message), u32(price.proof.length), ...price.proof, Uint8Array.of(treasuryId)]),
  };
}
export function reclaimPrice(p: Programs, payer: KeyPairSigner, account: Address): Instruction {
  return { programAddress: p.receiver, accounts: [signs(payer, AccountRole.WRITABLE_SIGNER), writes(account)], data: tag("reclaim_rent") };
}

/** Prices of the chosen feeds in accounts of Pyth's receiver, and the instructions that give their rent back to the payer. */
export type Posted = { accounts: Map<string, Address>; reclaim: Instruction[] };

/** Has the update verified in full, and puts each of its prices into an account. */
export async function post(chain: Chain, p: Programs, update: Update): Promise<Posted> {
  const [payer, vaa] = [chain.payer, await generateKeyPairSigner()];
  const space = update.vaa.length + VAA_HEADER;
  await chain.send(
    getCreateAccountInstruction({ payer, newAccount: vaa, lamports: await chain.rent(space), space, programAddress: p.wormhole }),
    initVaa(p, payer, vaa.address),
    writeVaa(p, payer, vaa.address, 0, update.vaa.subarray(0, FIRST_PART)),
  );
  await chain.send(writeVaa(p, payer, vaa.address, FIRST_PART, update.vaa.subarray(FIRST_PART)), await verifyVaa(p, payer, vaa.address, update.vaa));
  const accounts = new Map<string, Address>();
  const reclaim = [closeVaa(p, payer, vaa.address)];
  for (const price of update.prices) {
    const into = await generateKeyPairSigner();
    await chain.send(await postPrice(p, payer, vaa.address, price, into));
    accounts.set(price.feed, into.address);
    reclaim.push(reclaimPrice(p, payer, into.address));
  }
  return { accounts, reclaim };
}

/** Asks Pyth for one update with the latest prices of the feeds. */
export async function latest(server: string, key: string, feeds: string[]): Promise<Update> {
  const url = new URL(`${server.replace(/\/$/, "")}/v2/updates/price/latest`);
  for (const feed of feeds) url.searchParams.append("ids[]", feed);
  url.searchParams.set("encoding", "base64");
  url.searchParams.set("parsed", "false");
  const answer = await fetch(url, { headers: { Authorization: `Bearer ${key}` }, signal: AbortSignal.timeout(15_000) });
  if (answer.status === 401 || answer.status === 403) throw new Error(`Pyth refused the API key (${answer.status})`);
  if (!answer.ok) throw new Error(`Pyth answered ${answer.status}: ${(await answer.text()).slice(0, 200)}`);
  const { binary } = await answer.json() as { binary: { data: string[] } };
  if (binary.data.length !== 1) throw new Error(`Pyth gave ${binary.data.length} updates instead of one`);
  return parseUpdate(Buffer.from(binary.data[0]!, "base64"));
}
