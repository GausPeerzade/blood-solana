/**
 * The three applications used through their generated clients, on a validator on this machine.
 * `scripts/clients.sh` starts it, deploys the programs, and says where they are.
 */
import assert from "node:assert/strict";
import { before, describe, test } from "node:test";
import anchor from "@coral-xyz/anchor";
import { fetchEncodedAccount, address, type Address, type KeyPairSigner } from "@solana/kit";
import * as amm from "../src/amm_app/index.ts";
import * as escrow from "../src/escrow_app/index.ts";
import * as lending from "../src/lending_app/index.ts";
import { Chain } from "./chain.ts";
import { idl } from "./idl.ts";

const url = process.env.VALIDATOR ?? "";
const deployed = new Map((process.env.PROGRAMS ?? "").split(" ").map((p) => p.split("=") as [string, string]));

/** Where a program is, in the form that every generated function takes. */
function at(name: string): { programAddress: Address } {
  return { programAddress: address(deployed.get(name) ?? "") };
}

const fresh = { commitment: "confirmed" } as const;
let chain: Chain;

before(async () => {
  chain = await Chain.open(url);
});

describe("escrow_app", () => {
  const app = at("escrow_app");
  let offeredMint: Address, wantedMint: Address;

  before(async () => {
    [offeredMint, wantedMint] = [await chain.mint(), await chain.mint()];
  });

  /** A maker who locked 500 tokens for 70 others. */
  async function made() {
    const maker = await chain.signer();
    const makerOffered = await chain.tokens(offeredMint, maker.address, 500n);
    const lamports = await chain.lamports(maker.address);
    // The client derives the escrow and its vault, and knows the programs.
    const make = await escrow.getMakeInstructionAsync({ maker, offeredMint, wantedMint, makerOffered, offered: 500, wanted: 70 }, app);
    await chain.send(make);
    const [place] = await escrow.findEscrowPda({ maker: maker.address }, app);
    const [vault] = await escrow.findVaultPda({ escrow: place }, app);
    return { maker, makerOffered, lamports, place, vault };
  }

  test("make, then take", async () => {
    const { maker, makerOffered, lamports, place, vault } = await made();
    const { data, ...account } = await escrow.fetchEscrow(chain.rpc, place, fresh);
    assert.equal(account.programAddress, app.programAddress);
    assert.deepEqual({ ...data, discriminator: [...data.discriminator] }, {
      discriminator: [1],
      bump: (await escrow.findEscrowPda({ maker: maker.address }, app))[1],
      maker: maker.address, wantedMint, offeredMint, vault, wanted: 70n,
    });
    assert.deepEqual(await chain.held(vault, makerOffered), [500n, 0n]);

    const taker = await chain.signer();
    const takerOffered = await chain.tokens(offeredMint, taker.address, 0n);
    const takerWanted = await chain.tokens(wantedMint, taker.address, 100n);
    const makerWanted = await chain.tokens(wantedMint, maker.address, 0n);
    const terms = { taker, maker: maker.address, vault, takerOffered, takerWanted, makerWanted, leastOffered: 500 };
    const low = await escrow.getTakeInstructionAsync({ ...terms, mostWanted: 69 }, app);
    assert.equal(await chain.refusal(app.programAddress, low), escrow.ESCROW_APP_ERROR__PRICE_TOO_HIGH);

    await chain.send(await escrow.getTakeInstructionAsync({ ...terms, mostWanted: 70 }, app));
    assert.deepEqual(await chain.held(takerOffered, takerWanted, makerWanted), [500n, 30n, 70n]);
    // Both accounts are gone, and what the maker paid for them is back.
    assert.equal((await escrow.fetchMaybeEscrow(chain.rpc, place, fresh)).exists, false);
    assert.equal((await fetchEncodedAccount(chain.rpc, vault, fresh)).exists, false);
    assert.equal(await chain.lamports(maker.address), lamports);
  });

  test("make, then cancel", async () => {
    const { maker, makerOffered, place, vault } = await made();
    const stranger = await chain.signer();
    const theft = await escrow.getCancelInstructionAsync({ maker: stranger, escrow: place, vault, makerOffered }, app);
    assert.match(String(await chain.refusal(app.programAddress, theft)), /InvalidAccountData|invalid account data/i);

    await chain.send(await escrow.getCancelInstructionAsync({ maker, vault, makerOffered }, app));
    assert.deepEqual(await chain.held(makerOffered), [500n]);
    assert.equal((await escrow.fetchMaybeEscrow(chain.rpc, place, fresh)).exists, false);
  });
});

test("amm_app: create, add, swap, remove", async () => {
  const app = at("amm_app");
  const user = await chain.signer();
  const [mintA, mintB] = [await chain.mint(), await chain.mint()];
  const fee = 30;
  await chain.send(await amm.getCreateInstructionAsync({ payer: user, mintA, mintB, fee }, app));

  const [pool, bump] = await amm.findPoolPda({ mintA, mintB, fee }, app);
  const [[vaultA], [vaultB], [shares]] = await Promise.all([
    amm.findVaultAPda({ pool }, app), amm.findVaultBPda({ pool }, app), amm.findSharesPda({ pool }, app),
  ]);
  const { data } = await amm.fetchPool(chain.rpc, pool, fresh);
  assert.deepEqual({ ...data, discriminator: [...data.discriminator] }, { discriminator: [1], bump, fee, mintA, mintB, vaultA, vaultB, shares });

  const userA = await chain.tokens(mintA, user.address, 1_000_000n);
  const userB = await chain.tokens(mintB, user.address, 5_000_000n);
  const userShares = await chain.tokens(shares, user.address, 0n);
  const accounts = { user, pool, vaultA, vaultB, userA, userB };

  // The first deposit gets sqrt(a * b) shares, less the 1,000 that nobody has.
  await chain.send(amm.getAddLiquidityInstruction({
    ...accounts, shares, userShares, mostA: 900_000, mostB: 3_600_000, leastA: 900_000, leastB: 3_600_000, leastShares: 1_799_000,
  }, app));
  assert.deepEqual(await chain.held(vaultA, vaultB, userA, userB, userShares), [900_000n, 3_600_000n, 100_000n, 1_400_000n, 1_799_000n]);

  // 0.3% of what is paid in stays with the pool.
  const paid = (100_000n * 9_970n) / 10_000n;
  const out = (3_600_000n * paid) / (900_000n + paid);
  const swap = { ...accounts, amountIn: 100_000, direction: 0 };
  assert.equal(await chain.refusal(app.programAddress, amm.getSwapInstruction({ ...swap, leastOut: out + 1n }, app)), amm.AMM_APP_ERROR__LIMIT_PASSED);
  await chain.send(amm.getSwapInstruction({ ...swap, leastOut: out }, app));
  assert.deepEqual(await chain.held(vaultA, vaultB, userA, userB), [1_000_000n, 3_600_000n - out, 0n, 1_400_000n + out]);

  // Half of all shares, the locked ones included, gives half of each reserve.
  const [outA, outB] = [500_000n, (3_600_000n - out) / 2n];
  await chain.send(amm.getRemoveLiquidityInstruction({ ...accounts, shares, userShares, amount: 900_000, leastA: outA, leastB: outB }, app));
  assert.deepEqual(await chain.held(vaultA, vaultB, userA, userB, userShares), [1_000_000n - outA, 3_600_000n - out - outB, outA, 1_400_000n + out + outB, 899_000n]);
});

test("lending_app: init, assess, update, close", async () => {
  const app = at("lending_app");
  const authority = await chain.signer();
  const one = 1_000_000_000n;
  const id = 7;
  const terms = { baseRate: one / 50n, slopeBelow: one / 10n, slopeAbove: one, kink: (one * 8n) / 10n, loanToValue: (one * 75n) / 100n };
  await chain.send(await lending.getInitReserveInstructionAsync({
    authority, id, available: 400n * one, borrowed: 600n * one, price: 25n * one, ...terms,
  }, app));

  const [reserve, bump] = await lending.findReservePda({ authority: authority.address, id }, app);
  const start = (await lending.fetchReserve(chain.rpc, reserve, fresh)).data;
  const index = 1_000_000_000_000n;
  assert.deepEqual({ ...start, discriminator: [...start.discriminator] }, {
    discriminator: [1], bump, authority: authority.address, id: 7n, reported: 600n * one, reportedIndex: index,
    available: 400n * one, borrowed: 600n * one, index, updated: start.updated, ...terms, price: 25n * one,
  });

  // 1 of collateral at 25, of which 75% can be borrowed, does not cover 20.
  const large = lending.getAssessInstruction({ reserve, collateral: one, debtShares: 20n * one }, app);
  assert.equal(await chain.refusal(app.programAddress, large), lending.LENDING_APP_ERROR__LOAN_TOO_LARGE);

  while ((await chain.clock()) <= start.updated) await new Promise((resolve) => setTimeout(resolve, 400));
  const assess = lending.getAssessInstruction({ reserve, collateral: one, debtShares: 15n * one }, app);
  await chain.send(assess);
  const later = (await lending.fetchReserve(chain.rpc, reserve, fresh)).data;
  assert.ok(later.updated > start.updated && later.index > start.index && later.borrowed > start.borrowed);

  const report = { reserve, available: 500n * one, borrowed: 500n * one, price: 26n * one };
  const stranger: KeyPairSigner = await chain.signer();
  assert.match(String(await chain.refusal(app.programAddress, assess, lending.getUpdateInstruction({ authority: stranger, ...report }, app))), /InvalidAccountData|invalid account data/i);
  // Interest comes up to date in the same transaction.
  await chain.send(assess, lending.getUpdateInstruction({ authority, ...report }, app));
  const now = (await lending.fetchReserve(chain.rpc, reserve, fresh)).data;
  assert.deepEqual([now.available, now.borrowed, now.price, now.loanToValue], [500n * one, 500n * one, 26n * one, terms.loanToValue]);

  await chain.send(lending.getCloseInstruction({ authority, reserve }, app));
  assert.equal((await lending.fetchMaybeReserve(chain.rpc, reserve, fresh)).exists, false);
});

test("Anchor's library uses a program by the same IDL", async () => {
  const { BN, web3 } = anchor;
  const wallet = new anchor.Wallet(web3.Keypair.generate());
  await chain.fund(address(wallet.publicKey.toBase58()));
  const provider = new anchor.AnchorProvider(new web3.Connection(url, "confirmed"), wallet, { commitment: "confirmed" });
  const { methods, account, programId } = new anchor.Program(idl("lending_app", at("lending_app").programAddress), provider);

  // Anchor finds the reserve's address, the authority and the system program by itself.
  const one = new BN(1_000_000_000);
  await methods.initReserve!(new BN(8), one, one, new BN(0), new BN(0), new BN(0), one.divn(2), one.divn(2), one).rpc();
  const seeds = [Buffer.from("reserve"), wallet.publicKey.toBuffer(), new BN(8).toArrayLike(Buffer, "le", 8)];
  const [reserve] = web3.PublicKey.findProgramAddressSync(seeds, programId);
  const read = await (account as Record<string, { fetch(at: typeof reserve): Promise<Record<string, any>> }>).reserve!.fetch(reserve);
  assert.deepEqual([read.authority.toBase58(), read.id.toNumber(), read.price.eq(one)], [wallet.publicKey.toBase58(), 8, true]);

  await assert.rejects(methods.assess!(one, one).accounts({ reserve }).rpc(), /custom program error: 0x2/);
  await methods.close!().accounts({ reserve }).rpc();
  assert.equal(await provider.connection.getAccountInfo(reserve), null);
});
