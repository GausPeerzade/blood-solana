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
import { Chain, PYTH, SOL_USD, USDC_USD } from "./chain.ts";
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

/** Terms of a market in which whole tokens of the collateral, with 6 decimals, have a price: 75% to borrow, 80% to be liquidated at. */
const one = 1_000_000_000n;
const terms = {
  pyth: PYTH, collateralFeed: SOL_USD, loanFeed: USDC_USD, priceUnit: 1_000_000n, priceLasts: 600n, priceSpread: one / 50n, baseRate: one, slopeBelow: one, slopeAbove: 8n * one, kink: (one * 8n) / 10n,
  loanToValue: (one * 75n) / 100n, liquidationThreshold: (one * 80n) / 100n, liquidationBonus: (one * 5n) / 100n,
};

test("lending_app: lend, borrow, earn interest, repay, leave, and a liquidation with a loss", async () => {
  const app = at("lending_app");
  const token = 1_000_000n;
  const [creator, lender, borrower, liquidator] = await Promise.all([1, 2, 3, 4].map(() => chain.signer())) as [KeyPairSigner, KeyPairSigner, KeyPairSigner, KeyPairSigner];
  const [loanMint, collateralMint] = [await chain.mint(), await chain.mint()];
  const id = 7;
  await chain.send(await lending.getCreateMarketInstructionAsync({ creator, id, loanMint, collateralMint, ...terms }, app));

  const [market, bump] = await lending.findMarketPda({ creator: creator.address, id }, app);
  const [[loanVault], [collateralVault], [loans]] = await Promise.all([lending.findLoanVaultPda({ market }, app), lending.findCollateralVaultPda({ market }, app), lending.findLoansPda({ market }, app)]);
  const books = async () => (await lending.fetchMarket(chain.rpc, market, fresh)).data;
  const start = await books();
  assert.deepEqual({ ...start, discriminator: [...start.discriminator] }, {
    discriminator: [1], bump, cash: 0n, supplyShares: 0n, debtShares: 0n, index: 1_000_000_000_000n, updated: start.updated, price: 0n, priced: 0n, scale: 0,
    creator: creator.address, id: 7n, loanMint, collateralMint, loanVault, collateralVault, loans, collateralDecimals: 6, loanDecimals: 6, ...terms,
  });

  const lenderLoan = await chain.tokens(loanMint, lender.address, 1_000_000n * token);
  const borrowerLoan = await chain.tokens(loanMint, borrower.address, 100n * token);
  const borrowerCollateral = await chain.tokens(collateralMint, borrower.address, 50_000n * token);
  const liquidatorLoan = await chain.tokens(loanMint, liquidator.address, 1_000_000n * token);
  const liquidatorCollateral = await chain.tokens(collateralMint, liquidator.address, 0n);

  const place = async (owner: KeyPairSigner) => (await lending.findPositionPda({ market, owner: owner.address }, app))[0];
  const [lent, owes] = [await place(lender), await place(borrower)];
  const lamports = await chain.lamports(borrower.address);
  await chain.send(await lending.getOpenPositionInstructionAsync({ owner: lender, market }, app), await lending.getOpenPositionInstructionAsync({ owner: borrower, market }, app));

  const lends = { owner: lender, market, position: lent, loanVault, loans, ownerLoan: lenderLoan };
  await chain.send(lending.getDepositInstruction({ ...lends, most: 900_000n * token, leastShares: 900_000n * token }, app));
  const locking = { owner: borrower, market, position: owes, collateralVault, loans, ownerCollateral: borrowerCollateral };
  await chain.send(lending.getAddCollateralInstruction({ ...locking, amount: 40_000n * token }, app));

  // Nothing can be borrowed before there is a price, and only an account of Pyth's gives one.
  const borrow = (amount: bigint) => lending.getBorrowInstruction({ owner: borrower, market, position: owes, loanVault, loans, ownerLoan: borrowerLoan, amount }, app);
  assert.equal(await chain.refusal(app.programAddress, borrow(1n)), lending.LENDING_APP_ERROR__PRICE_IS_OLD);
  const dollar = 100_000_000n;
  const refresh = (collateralPrice: Address, loanPrice: Address) => lending.getRefreshPriceInstruction({ market, collateralPrice, loanPrice }, app);
  const opened = await chain.clock();
  const [sol, usdc, wild] = [await chain.price(SOL_USD, 25n * dollar, dollar / 100n, opened), await chain.price(USDC_USD, dollar, 1n, opened), await chain.price(SOL_USD, 25n * dollar, dollar, opened)];
  const past = [await chain.price(SOL_USD, 25n * dollar, 1n, opened - 601n), await chain.price(USDC_USD, dollar, 1n, opened - 601n)] as const;
  // Two real prices, a second apart.
  assert.equal(await chain.refusal(app.programAddress, refresh(sol, await chain.price(USDC_USD, dollar, 1n, opened - 1n))), lending.LENDING_APP_ERROR__PRICES_APART);
  assert.match(String(await chain.refusal(app.programAddress, refresh(lenderLoan, usdc))), /InvalidAccountOwner|invalid account owner/i);
  assert.equal(await chain.refusal(app.programAddress, refresh(usdc, sol)), lending.LENDING_APP_ERROR__OTHER_FEED);
  assert.equal(await chain.refusal(app.programAddress, refresh(wild, usdc)), lending.LENDING_APP_ERROR__PRICE_IS_UNCERTAIN);
  assert.equal(await chain.refusal(app.programAddress, refresh(...past), borrow(1n)), lending.LENDING_APP_ERROR__PRICE_IS_OLD);

  // 40,000 at 25 are worth a million, of which 75% can be borrowed.
  assert.equal(await chain.refusal(app.programAddress, refresh(sol, usdc), borrow(750_001n * token)), lending.LENDING_APP_ERROR__LOAN_TOO_LARGE);
  // The price and the loan in one transaction.
  await chain.send(refresh(sol, usdc), borrow(700_000n * token));
  assert.equal((await books()).price, 25n * token);
  assert.deepEqual(await chain.held(loanVault, borrowerLoan, collateralVault), [200_000n * token, 700_100n * token, 40_000n * token]);
  const leaving = { ...lends, shares: 900_000n * token, least: 0 };
  assert.equal(await chain.refusal(app.programAddress, lending.getWithdrawInstruction(leaving, app)), lending.LENDING_APP_ERROR__ALL_LENT_OUT);
  const liquidate = (most: bigint, leastCollateral = 0n) => lending.getLiquidateInstruction({
    liquidator, market, position: owes, loanVault, collateralVault, loans, liquidatorLoan, liquidatorCollateral, most, leastCollateral,
  }, app);
  assert.equal(await chain.refusal(app.programAddress, liquidate(token)), lending.LENDING_APP_ERROR__LOAN_IS_COVERED);

  // Interest, by the program's own numbers.
  const before = await books();
  while ((await chain.clock()) <= before.updated + 1n) await new Promise((resolve) => setTimeout(resolve, 400));
  await chain.send(lending.getRepayInstruction({ payer: borrower, market, position: owes, loanVault, loans, payerLoan: borrowerLoan, most: 100_000n * token }, app));
  const after = await books();
  assert.ok(after.updated > before.updated && after.index > before.index);
  const debt = (b: typeof after) => (b.debtShares * b.index + 999_999_999_999n) / 1_000_000_000_000n;
  assert.ok(debt(after) > 600_000n * token && debt(after) < 600_001n * token);
  assert.equal((await chain.held(loanVault))[0], after.cash);

  // The price falls to 15, so 600,000 are worth less than what is owed: all of the collateral goes, and the lender loses the rest.
  const later = await chain.clock();
  await chain.send(refresh(await chain.price(SOL_USD, 15n * dollar, 1n, later), await chain.price(USDC_USD, dollar, 1n, later)));
  // The higher price of before is still Pyth's, but nobody can bring it back.
  await chain.send(refresh(sol, usdc));
  assert.equal((await books()).price, 15n * token);
  assert.equal(await chain.refusal(app.programAddress, liquidate(100_000n * token)), lending.LENDING_APP_ERROR__BUY_ALL_COLLATERAL);
  const paid = (600_000n * token * 100n + 104n) / 105n;

  // The loss counts before anyone liquidates: whoever withdraws bears a part of it, and nobody can buy one.
  assert.equal(await chain.refusal(app.programAddress, lending.getDepositInstruction({ ...lends, most: token, leastShares: 0 }, app)), lending.LENDING_APP_ERROR__LOSSES_FIRST);
  const [purse] = await chain.held(lenderLoan) as [bigint];
  await chain.send(lending.getWithdrawInstruction({ ...lends, shares: 90_000n * token, least: 0 }, app));
  const early = (await chain.held(lenderLoan))[0]! - purse;
  const expected = (after.cash + paid) / 10n;
  assert.ok(early <= expected && early >= expected - 2n && early < 87_143_000_000n, `${early} instead of ${expected}`);
  await chain.send(liquidate(1_000_000n * token, 40_000n * token));
  const lost = await books();
  assert.deepEqual([lost.debtShares, lost.cash], [0n, after.cash - early + paid]);
  assert.deepEqual(await chain.held(collateralVault, liquidatorCollateral, liquidatorLoan), [0n, 40_000n * token, 1_000_000n * token - paid]);

  // The lender leaves with all there is, and the empty positions end.
  await chain.send(lending.getWithdrawInstruction({ ...leaving, shares: 810_000n * token }, app), lending.getClosePositionInstruction({ owner: lender, position: lent }, app));
  const [left, back] = await chain.held(loanVault, lenderLoan) as [bigint, bigint];
  assert.ok(left <= 1n && back === 100_000n * token + early + lost.cash - left && back < 1_000_000n * token);
  await chain.send(lending.getClosePositionInstruction({ owner: borrower, position: owes }, app));
  assert.equal((await lending.fetchMaybePosition(chain.rpc, owes, fresh)).exists, false);
  assert.equal(await chain.lamports(borrower.address), lamports);
});

test("Anchor's library uses a program by the same IDL", async () => {
  const { BN, web3 } = anchor;
  const wallet = new anchor.Wallet(web3.Keypair.generate());
  const owner = address(wallet.publicKey.toBase58());
  await chain.fund(owner);
  const provider = new anchor.AnchorProvider(new web3.Connection(url, "confirmed"), wallet, { commitment: "confirmed" });
  const { methods, account, programId } = new anchor.Program(idl("lending_app", at("lending_app").programAddress), provider);
  const key = (a: Address) => new web3.PublicKey(a);

  // Anchor finds the market, its vaults, the owner and the programs by itself, and later what the market says.
  const [loanMint, collateralMint] = [await chain.mint(), await chain.mint()];
  const numbers = Object.values(terms).map((n) => (typeof n === "bigint" ? new BN(n.toString()) : key(n)));
  await methods.createMarket!(new BN(8), ...numbers).accounts({ loanMint: key(loanMint), collateralMint: key(collateralMint) }).rpc();
  const seeds = [Buffer.from("market"), wallet.publicKey.toBuffer(), new BN(8).toArrayLike(Buffer, "le", 8)];
  const [market] = web3.PublicKey.findProgramAddressSync(seeds, programId);
  const [position] = web3.PublicKey.findProgramAddressSync([Buffer.from("position"), market.toBuffer(), wallet.publicKey.toBuffer()], programId);
  const read = async (what: string, at: typeof market) => (account as Record<string, { fetch(at: typeof market): Promise<Record<string, any>> }>)[what]!.fetch(at);
  assert.equal((await read("market", market)).loanMint.toBase58(), loanMint);

  await methods.openPosition!().accounts({ market }).rpc();
  const ownerLoan = key(await chain.tokens(loanMint, owner, 1000n));
  await methods.deposit!(new BN(1000), new BN(1000)).accounts({ position, ownerLoan }).rpc();
  assert.equal((await read("position", position)).supplyShares.toNumber(), 1000);
  await assert.rejects(methods.withdraw!(new BN(1001), new BN(0)).accounts({ position, ownerLoan }).rpc(), /custom program error: 0x1776/);
  await methods.withdraw!(new BN(1000), new BN(1000)).accounts({ position, ownerLoan }).rpc();
  await methods.closePosition!().accounts({ position }).rpc();
  assert.equal(await provider.connection.getAccountInfo(position), null);
});
