/** Asks Pyth for the prices that the market needs, before `scripts/devnet.sh` spends any SOL: a wrong key shows here. */
import { FEEDS, latest } from "./pyth.ts";

try {
  const { prices } = await latest(process.env["PYTH_SERVER"]!, process.env["PYTH_API_KEY"]!, Object.values(FEEDS));
  for (const [name, feed] of Object.entries(FEEDS)) {
    const price = prices.find((p) => p.feed === feed);
    if (!price) throw new Error(`Pyth gave no price of ${name}`);
    console.log(`${name} is ${(Number(price.price) * 10 ** price.exponent).toFixed(4)} dollars`);
  }
} catch (error) {
  console.error(`devnet: no prices from Pyth: ${error instanceof Error ? error.message : error}`);
  process.exit(1);
}
