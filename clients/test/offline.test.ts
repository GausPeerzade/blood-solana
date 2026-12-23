/** The bytes that the clients write and read, and the same IDLs in Anchor's own library. No validator. */
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import anchor from "@coral-xyz/anchor";
import { type Address, generateKeyPairSigner, getAddressEncoder, type Instruction, isSignerRole, isWritableRole, type ReadonlyUint8Array } from "@solana/kit";
import * as amm from "../src/amm_app/index.ts";
import * as escrow from "../src/escrow_app/index.ts";
import * as lending from "../src/lending_app/index.ts";
import { clientOf } from "../generate.ts";
import { idl } from "./idl.ts";

const { BN, web3 } = anchor;
const key = (address: string) => new web3.PublicKey(address);
const someone = async (): Promise<Address> => (await generateKeyPairSigner()).address;
const hex = (bytes: ReadonlyUint8Array | Uint8Array | undefined) => Buffer.from(bytes ?? []).toString("hex");

/** The program in Anchor's library. Nothing here makes a request: no one listens at port 1. */
function program(name: string, address: string) {
  return new anchor.Program(idl(name, address), { connection: new web3.Connection("http://127.0.0.1:1") });
}

test("instruction data is the tag and then the arguments, little-endian and without padding", () => {
  const data = amm.getSwapInstructionDataEncoder().encode({ amountIn: 0x0102n, leastOut: 3, direction: 1 });
  assert.equal(hex(data), "02" + "0201000000000000" + "0300000000000000" + "01");
  assert.equal(hex(escrow.getCancelInstructionDataEncoder().encode({})), "02");
});

test("accounts are the layout's bytes, and are told apart by their kind and length", async () => {
  const [mintA, mintB, vaultA, vaultB, shares] = [await someone(), await someone(), await someone(), await someone(), await someone()];
  const bytes = (address: Address) => hex(getAddressEncoder().encode(address));

  const pool = amm.getPoolEncoder().encode({ bump: 254, fee: 30, mintA, mintB, vaultA, vaultB, shares });
  assert.equal(hex(pool), "01" + "fe" + "1e00" + [mintA, mintB, vaultA, vaultB, shares].map(bytes).join(""));
  assert.equal(pool.length, amm.getPoolSize());
  assert.equal(amm.identifyAmmAppAccount(pool), amm.AmmAppAccount.Pool);
  assert.throws(() => amm.identifyAmmAppAccount(pool.slice(1)));
  assert.throws(() => amm.identifyAmmAppAccount(Uint8Array.from([2, ...pool.slice(1)])));

});

test("a program without kinds or tags gets a client without discriminators", () => {
  const codama = clientOf({
    address: "", metadata: { name: "plain", version: "0.0.0", spec: "0.1.0" },
    instructions: [{ name: "add", discriminator: [], accounts: [], args: [{ name: "by", type: "u32" }] }],
    accounts: [{ name: "Count", discriminator: [] }],
    types: [{ name: "Count", type: { kind: "struct", fields: [{ name: "value", type: "u64" }, { name: "since", type: "i64" }] } }],
  } as unknown as Parameters<typeof clientOf>[0]);
  const { accounts, instructions } = codama.getRoot().program;
  assert.deepEqual(accounts?.[0]?.discriminators, [{ kind: "sizeDiscriminatorNode", size: 16 }]);
  assert.deepEqual(instructions?.[0]?.arguments?.map((a) => String(a.name)), ["by"]);
});

describe("Anchor's library reads the same IDL", () => {
  /** Whether Anchor builds the instruction that the client builds: data, accounts and their flags. */
  function same(theirs: InstanceType<typeof web3.TransactionInstruction>, ours: Instruction) {
    assert.equal(theirs.programId.toBase58(), ours.programAddress);
    assert.equal(hex(theirs.data), hex(ours.data));
    assert.deepEqual(
      theirs.keys.map((k) => [k.pubkey.toBase58(), k.isSigner, k.isWritable]),
      ours.accounts?.map((a) => [a.address, isSignerRole(a.role), isWritableRole(a.role)]),
    );
  }

  test("escrow_app: an instruction whose PDAs each side derives, and an account", async () => {
    const programAddress = await someone();
    const { methods, coder } = program("escrow_app", programAddress);
    const maker = await generateKeyPairSigner();
    const [offeredMint, wantedMint, makerOffered, vault] = [await someone(), await someone(), await someone(), await someone()];
    const theirs = await methods.make!(new BN(500), new BN(70))
      .accounts({ maker: key(maker.address), offeredMint: key(offeredMint), wantedMint: key(wantedMint), makerOffered: key(makerOffered) })
      .instruction();
    same(theirs, await escrow.getMakeInstructionAsync({ maker, offeredMint, wantedMint, makerOffered, offered: 500, wanted: 70 }, { programAddress }));

    const data = Buffer.from(escrow.getEscrowEncoder().encode({ bump: 9, maker: maker.address, wantedMint, offeredMint, vault, wanted: 70 }));
    const read = coder.accounts.decode("escrow", data);
    assert.deepEqual([read.bump, read.maker.toBase58(), read.vault.toBase58(), read.wanted.toNumber()], [9, maker.address, vault, 70]);
    data[0] = 2;
    assert.throws(() => coder.accounts.decode("escrow", data), /Invalid account discriminator/);
  });

  test("amm_app: a PDA with an argument among its seeds", async () => {
    const programAddress = await someone();
    const { methods } = program("amm_app", programAddress);
    const payer = await generateKeyPairSigner();
    const [mintA, mintB] = [await someone(), await someone()];
    const theirs = await methods.create!(300).accounts({ payer: key(payer.address), mintA: key(mintA), mintB: key(mintB) }).instruction();
    same(theirs, await amm.getCreateInstructionAsync({ payer, mintA, mintB, fee: 300 }, { programAddress }));
  });

  test("lending_app: an instruction, and an account with a negative number", async () => {
    const programAddress = await someone();
    const { methods, coder } = program("lending_app", programAddress);
    const [market, collateralPrice, loanPrice] = [await someone(), await someone(), await someone()];
    same(
      await methods.refreshPrice!().accounts({ market: key(market), collateralPrice: key(collateralPrice), loanPrice: key(loanPrice) }).instruction(),
      lending.getRefreshPriceInstruction({ market, collateralPrice, loanPrice }, { programAddress }),
    );
    const [pyth, collateralFeed, loanFeed] = [await someone(), await someone(), await someone()];
    const [creator, loanMint, collateralMint, loanVault, collateralVault, loans] = [await someone(), await someone(), await someone(), await someone(), await someone(), await someone()];
    const bytes = lending.getMarketEncoder().encode({
      bump: 11, cash: 1, supplyShares: 2, debtShares: 3, index: 4, updated: -5, price: 6, priced: 7, scale: 23,
      creator, id: 12, loanMint, collateralMint, loanVault, collateralVault, loans, pyth, collateralFeed, loanFeed, collateralDecimals: 9, loanDecimals: 6, priceUnit: 13, priceLasts: 14, priceSpread: 22,
      baseRate: 15, slopeBelow: 16, slopeAbove: 17, kink: 18, loanToValue: 19, liquidationThreshold: 20, liquidationBonus: 21,
    });
    const read = coder.accounts.decode("market", Buffer.from(bytes));
    assert.deepEqual([read.cash.toNumber(), read.updated.toNumber(), read.loanFeed.toBase58(), read.liquidationBonus.toNumber()], [1, -5, loanFeed, 21]);
  });
});
