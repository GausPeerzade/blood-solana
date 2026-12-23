/**
 * Uses the lending market on devnet from its first instruction to its last, with prices that Pyth signed a moment ago.
 * `scripts/devnet.sh` deploys the program and starts this. All tokens are made here and are worth nothing.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { getTransferSolInstruction } from "@solana-program/system";
import { address, type Address, createKeyPairSignerFromBytes, generateKeyPairSigner } from "@solana/kit";

import * as lending from "../src/lending_app/index.ts";
import { Chain, feedId } from "../test/chain.ts";
import { FEEDS, latest, post, PROGRAMS, type Update } from "./pyth.ts";

const need = (name: string): string => process.env[name] || assert.fail(`${name} is not set`);
const url = need("CLUSTER");
const app = { programAddress: address(need("PROGRAM")) };
const which = (process.env["PYTH_PROGRAMS"] ?? "core") as keyof typeof PROGRAMS;
const pyth = PROGRAMS[which] ?? assert.fail("PYTH_PROGRAMS is core or compatible");
const { SOL, USDC } = FEEDS;

// A refusal says why in the program's log, which the error keeps to itself.
process.on("uncaughtException", (error: Error & { context?: { logs?: string[] } }) => {
  console.error(`\ndevnet: it stopped here: ${error.stack ?? error}`);
  if (error.cause) console.error(`because: ${error.cause instanceof Error ? error.cause.message : error.cause}`);
  for (const line of error.context?.logs ?? []) console.error(`  ${line}`);
  process.exit(1);
});

const payer = await createKeyPairSignerFromBytes(Uint8Array.from(JSON.parse(readFileSync(need("PAYER"), "utf8")) as number[]));
const chain = await Chain.withPayer(url, payer);
const say = (text: string) => console.log(text);
const show = (signature: string) => (url.includes("devnet") ? `\n    https://explorer.solana.com/tx/${signature}?cluster=devnet` : "");
const dollars = (price: bigint, exponent: number) => (Number(price) * 10 ** exponent).toFixed(4);
const fresh = { commitment: "confirmed" } as const;

const before = await chain.lamports(payer.address);
say(`payer ${payer.address} has ${Number(before) / 1e9} SOL`);

// A market of its own each time. The collateral has 9 decimals like SOL, and the loan's token 6 like USDC.
const [loanMint, collateralMint] = [await chain.mint(6), await chain.mint(9)];
const [one, dollar, whole] = [1_000_000_000n, 1_000_000n, 1_000_000_000n];
const id = BigInt(Math.floor(Date.now() / 1000));
const terms = {
  pyth: pyth.receiver, collateralFeed: feedId(SOL), loanFeed: feedId(USDC), priceUnit: whole, priceLasts: 600n, priceSpread: one / 50n, baseRate: one / 50n, slopeBelow: (one * 8n) / 100n, slopeAbove: one,
  kink: (one * 8n) / 10n, loanToValue: (one * 75n) / 100n, liquidationThreshold: (one * 80n) / 100n, liquidationBonus: (one * 5n) / 100n,
};
await chain.send(await lending.getCreateMarketInstructionAsync({ creator: payer, id, loanMint, collateralMint, ...terms }, app));
const [market] = await lending.findMarketPda({ creator: payer.address, id }, app);
const [[loanVault], [collateralVault], [loans]] = await Promise.all([lending.findLoanVaultPda({ market }, app), lending.findCollateralVaultPda({ market }, app), lending.findLoansPda({ market }, app)]);
const books = async () => (await lending.fetchMarket(chain.rpc, market, fresh)).data;
say(`1. created the market ${market}`);

// The payer lends, and someone else borrows.
const borrower = await generateKeyPairSigner();
await chain.give(borrower.address, 20_000_000n);
const [lenderLoan, borrowerLoan, borrowerCollateral] = [await chain.tokens(loanMint, payer.address, 10_000n * dollar), await chain.tokens(loanMint, borrower.address, 100n * dollar), await chain.tokens(collateralMint, borrower.address, 10n * whole)];
const place = async (owner: Address) => (await lending.findPositionPda({ market, owner }, app))[0];
const [lent, owes] = [await place(payer.address), await place(borrower.address)];
await chain.send(await lending.getOpenPositionInstructionAsync({ owner: payer, market }, app), await lending.getOpenPositionInstructionAsync({ owner: borrower, market }, app));
await chain.send(
  lending.getDepositInstruction({ owner: payer, market, position: lent, loanVault, loans, ownerLoan: lenderLoan, most: 10_000n * dollar, leastShares: 10_000n * dollar }, app),
  lending.getAddCollateralInstruction({ owner: borrower, market, position: owes, collateralVault, loans, ownerCollateral: borrowerCollateral, amount: 10n * whole }, app),
);
say("2. lent 10,000 test dollars, and locked 10 test SOL as collateral");

/** The latest prices of both feeds, of one second. Pyth nearly always has both. */
async function prices(after = 0n): Promise<Update> {
  for (let tries = 0; tries < 20; tries++) {
    const update = await latest(need("PYTH_SERVER"), need("PYTH_API_KEY"), [SOL, USDC]);
    const times = [SOL, USDC].map((feed) => update.prices.find((p) => p.feed === feed)?.time ?? assert.fail(`Pyth gave no price of ${feed}`));
    if (times[0] === times[1] && times[0]! > after) return update;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error("Pyth gave no newer prices of one second for both feeds in 20 tries");
}
/** What the market must make of them: so many units of the loan's token for `priceUnit` of the collateral. */
function expected(update: Update): { price: bigint; priced: bigint } {
  const [sol, usdc] = [SOL, USDC].map((feed) => update.prices.find((p) => p.feed === feed)!) as [Update["prices"][number], Update["prices"][number]];
  // price * 10^exponent dollars for 10^9 units, over the same for 10^6 units.
  const power = sol.exponent - 9 - (usdc.exponent - 6);
  const [up, down] = power >= 0 ? [10n ** BigInt(power), 1n] : [1n, 10n ** BigInt(-power)];
  return { price: (terms.priceUnit * sol.price * up) / (usdc.price * down), priced: sol.time };
}

const update = await prices();
const posted = await post(chain, pyth, update);
const [solPrice, usdcPrice] = [posted.accounts.get(SOL)!, posted.accounts.get(USDC)!];
for (const p of update.prices) say(`   ${p.feed === SOL ? "SOL " : "USDC"} ${dollars(p.price, p.exponent)} dollars, give or take ${dollars(p.spread, p.exponent)}, signed at ${new Date(Number(p.time) * 1000).toISOString()}`);
say(`3. Pyth's own programs checked the signatures and wrote both prices: ${solPrice} and ${usdcPrice}`);

// What the market reads: an account of the receiver, whose verification byte is 1 for "in full".
for (const account of [solPrice, usdcPrice]) {
  const { value } = await chain.rpc.getAccountInfo(account, { ...fresh, encoding: "base64" }).send();
  const data = Buffer.from(value!.data[0], "base64");
  assert.deepEqual([value!.owner, data.toString("hex", 0, 8), data[40]], [pyth.receiver, "22f123639d7ef4cd", 1]);
}

const refresh = (collateralPrice: Address, loanPrice: Address) => lending.getRefreshPriceInstruction({ market, collateralPrice, loanPrice }, app);
const borrow = (amount: bigint) => lending.getBorrowInstruction({ owner: borrower, market, position: owes, loanVault, loans, ownerLoan: borrowerLoan, amount }, app);
const want = expected(update);
const most = (10n * want.price * 75n) / 100n;
const refused = async (code: number, ...instructions: Parameters<Chain["refusal"]>[1][]) => assert.equal(await chain.refusal(app.programAddress, ...instructions), code);
await refused(lending.LENDING_APP_ERROR__PRICE_IS_OLD, borrow(1n));
await refused(lending.LENDING_APP_ERROR__OTHER_FEED, refresh(usdcPrice, solPrice));
await refused(lending.LENDING_APP_ERROR__LOAN_TOO_LARGE, refresh(solPrice, usdcPrice), borrow(most + 1n));
say("4. refused a loan without a price, the two prices swapped, and one unit more than 75% of the collateral");

const units = await chain.units(await chain.send(refresh(solPrice, usdcPrice)));
const priced = await books();
assert.deepEqual([priced.price, priced.priced], [want.price, want.priced]);
say(`5. the market took the price: 1 SOL is ${Number(priced.price) / 1e6} USDC, exactly what Pyth's two prices give (${units} CU for the transaction)`);

const half = (10n * want.price) / 2n;
const loan = await chain.send(borrow(half));
assert.deepEqual(await chain.held(borrowerLoan), [100n * dollar + half]);
say(`6. borrowed ${Number(half) / 1e6} test dollars, half of what the collateral is worth${show(loan)}`);

// Later prices take the place of the first, and the first cannot come back.
const second = await prices(want.priced);
const later = await post(chain, pyth, second);
await chain.send(refresh(later.accounts.get(SOL)!, later.accounts.get(USDC)!));
await chain.send(refresh(solPrice, usdcPrice));
const now = await books();
assert.deepEqual([now.price, now.priced], [expected(second).price, expected(second).priced]);
say(`7. took prices of ${second.prices[0]!.time - want.priced} seconds later, and ignored the older ones after that`);

// With a loan out, a withdrawal needs a price, and has one.
const withdraw = (shares: bigint) => lending.getWithdrawInstruction({ owner: payer, market, position: lent, loanVault, loans, ownerLoan: lenderLoan, shares, least: 0 }, app);
await chain.send(withdraw(1_000n * dollar));
await chain.send(
  lending.getRepayInstruction({ payer: borrower, market, position: owes, loanVault, loans, payerLoan: borrowerLoan, most: half + 50n * dollar }, app),
  lending.getRemoveCollateralInstruction({ owner: borrower, market, position: owes, collateralVault, loans, ownerCollateral: borrowerCollateral, amount: 10n * whole }, app),
  lending.getClosePositionInstruction({ owner: borrower, position: owes }, app),
);
const end = await chain.send(withdraw(9_000n * dollar), lending.getClosePositionInstruction({ owner: payer, position: lent }, app));
const [cash, back, paid, collateral] = await chain.held(loanVault, lenderLoan, borrowerLoan, borrowerCollateral) as [bigint, bigint, bigint, bigint];
assert.deepEqual([cash + back + paid, collateral, (await books()).debtShares], [10_100n * dollar, 10n * whole, 0n]);
assert.ok(back >= 10_000n * dollar - 2n && cash <= 2n);
say(`8. repaid the loan with interest, took all collateral back, and the lender left with ${Number(back) / 1e6} test dollars${show(end)}`);

await chain.send(...posted.reclaim, ...later.reclaim, getTransferSolInstruction({ source: borrower, destination: payer.address, amount: await chain.lamports(borrower.address) }));
say(`9. gave Pyth's temporary accounts back. This run cost ${Number(before - (await chain.lamports(payer.address))) / 1e9} SOL, most of it rent of the market`);
say(`\nEverything worked${url.includes("devnet") ? ", on devnet with prices that Pyth signed" : ", in a rehearsal on this machine"}.`);
