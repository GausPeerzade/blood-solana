/** What the tests need of a validator on this machine: accounts with tokens, and transactions. */
import { getCreateAccountInstruction } from "@solana-program/system";
import {
  fetchToken,
  getInitializeAccount3Instruction,
  getInitializeMint2Instruction,
  getMintSize,
  getMintToInstruction,
  getTokenSize,
  TOKEN_PROGRAM_ADDRESS,
} from "@solana-program/token";
import {
  AccountRole,
  address,
  type Address,
  appendTransactionMessageInstructions,
  createSolanaRpc,
  createTransactionMessage,
  generateKeyPairSigner,
  getAddressDecoder,
  getAddressEncoder,
  getI32Encoder,
  getI64Encoder,
  getU64Encoder,
  getBase64EncodedWireTransaction,
  getSignatureFromTransaction,
  type Instruction,
  isProgramError,
  isSolanaError,
  type KeyPairSigner,
  lamports,
  pipe,
  setTransactionMessageFeePayerSigner,
  setTransactionMessageLifetimeUsingBlockhash,
  signTransactionMessageWithSigners,
  SOLANA_ERROR__JSON_RPC__SERVER_ERROR_SEND_TRANSACTION_PREFLIGHT_FAILURE,
} from "@solana/kit";
import { fetchSysvarClock } from "@solana/sysvars";

/** The program that owns the prices of Pyth Core. */
export const PYTH = address("rec5EKMGg6MxZYaMdyBfgwp4d5rB9T1VQH5pJv5LtFJ");

/** A feed's id, which Pyth writes in hexadecimal, in the form that the clients take 32 bytes. */
export const feedId = (hex: string): Address => getAddressDecoder().decode(Buffer.from(hex, "hex"));
export const SOL_USD = feedId("ef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d");
export const USDC_USD = feedId("eaa020c61cc479712813461ce153894a96a6c00b21ed0cfc2798d1f9a9e9c94a");

export class Chain {
  readonly rpc;
  readonly payer: KeyPairSigner;

  private constructor(url: string, payer: KeyPairSigner) {
    // These tests make keys and take lamports from a faucet. They have no business anywhere else.
    if (new URL(url).hostname !== "127.0.0.1") throw new Error(`${url} is not a validator on this machine`);
    this.rpc = createSolanaRpc(url);
    this.payer = payer;
  }

  /** Connects, with a new payer. */
  static async open(url: string): Promise<Chain> {
    const chain = new Chain(url, await generateKeyPairSigner());
    await chain.fund(chain.payer.address);
    return chain;
  }

  /** A new signer that can pay. */
  async signer(): Promise<KeyPairSigner> {
    const signer = await generateKeyPairSigner();
    await this.fund(signer.address);
    return signer;
  }

  async fund(address: Address): Promise<void> {
    const signature = await this.rpc.requestAirdrop(address, lamports(10_000_000_000n), { commitment: "confirmed" }).send();
    await this.confirm(signature);
  }

  /** Sends the instructions as one transaction, signed by all their signers, and waits until it is confirmed. */
  async send(...instructions: Instruction[]): Promise<void> {
    const { value: blockhash } = await this.rpc.getLatestBlockhash({ commitment: "confirmed" }).send();
    const message = pipe(
      createTransactionMessage({ version: 0 }),
      (m) => setTransactionMessageFeePayerSigner(this.payer, m),
      (m) => setTransactionMessageLifetimeUsingBlockhash(blockhash, m),
      (m) => appendTransactionMessageInstructions(instructions, m),
    );
    const transaction = await signTransactionMessageWithSigners(message);
    const wire = getBase64EncodedWireTransaction(transaction);
    await this.rpc.sendTransaction(wire, { encoding: "base64", preflightCommitment: "confirmed" }).send();
    await this.confirm(getSignatureFromTransaction(transaction));
  }

  private async confirm(signature: ReturnType<typeof getSignatureFromTransaction>): Promise<void> {
    for (let tries = 0; tries < 150; tries++) {
      const { value } = await this.rpc.getSignatureStatuses([signature]).send();
      const status = value[0];
      if (status?.err) throw new Error(`${signature} failed: ${JSON.stringify(status.err)}`);
      if (status && status.confirmationStatus !== "processed") return;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    throw new Error(`${signature} was not confirmed in 30 seconds`);
  }

  /** The error that the validator gives for the instructions: a code of the program's own, or the runtime's error. */
  async refusal(programAddress: Address, ...instructions: Instruction[]): Promise<number | string> {
    try {
      await this.send(...instructions);
    } catch (error) {
      if (!isSolanaError(error, SOLANA_ERROR__JSON_RPC__SERVER_ERROR_SEND_TRANSACTION_PREFLIGHT_FAILURE)) throw error;
      const cause = error.cause;
      if (isProgramError(cause, { instructions: { ...instructions } }, programAddress)) {
        return cause.context.code;
      }
      return cause instanceof Error ? cause.message : String(cause);
    }
    throw new Error("the transaction was accepted");
  }

  async lamports(address: Address): Promise<bigint> {
    return (await this.rpc.getBalance(address, { commitment: "confirmed" }).send()).value;
  }

  /** The validator's time, in seconds. */
  async clock(): Promise<bigint> {
    return (await fetchSysvarClock(this.rpc, { commitment: "confirmed" })).unixTimestamp;
  }

  /** A new mint whose authority is the payer. */
  async mint(): Promise<Address> {
    const mint = await generateKeyPairSigner();
    const space = getMintSize();
    await this.send(
      getCreateAccountInstruction({ payer: this.payer, newAccount: mint, lamports: await this.rent(space), space, programAddress: TOKEN_PROGRAM_ADDRESS }),
      getInitializeMint2Instruction({ mint: mint.address, decimals: 6, mintAuthority: this.payer.address }),
    );
    return mint.address;
  }

  /** A new token account of `owner`, with `amount` tokens of a mint from `mint`. */
  async tokens(mint: Address, owner: Address, amount: bigint): Promise<Address> {
    const token = await generateKeyPairSigner();
    const space = getTokenSize();
    const instructions: Instruction[] = [
      getCreateAccountInstruction({ payer: this.payer, newAccount: token, lamports: await this.rent(space), space, programAddress: TOKEN_PROGRAM_ADDRESS }),
      getInitializeAccount3Instruction({ account: token.address, mint, owner }),
    ];
    if (amount > 0n) instructions.push(getMintToInstruction({ mint, token: token.address, mintAuthority: this.payer, amount }));
    await this.send(...instructions);
    return token.address;
  }

  /**
   * An account with the price of a feed in dollars, as Pyth's receiver program writes it: `price`, with 8 decimals, and how
   * uncertain it is. On this validator another program stands at the receiver's address, and takes any price.
   */
  async price(feed: Address, price: bigint, spread: bigint, time: bigint): Promise<Address> {
    const account = await generateKeyPairSigner();
    const u64 = getU64Encoder(), i64 = getI64Encoder(), nobody = getAddressEncoder().encode(this.payer.address);
    const data = Buffer.concat([
      Buffer.from("22f123639d7ef4cd", "hex"), nobody, [1], getAddressEncoder().encode(feed), i64.encode(price), u64.encode(spread), getI32Encoder().encode(-8),
      i64.encode(time), i64.encode(time - 1n), i64.encode(price), u64.encode(spread), u64.encode(1n), [0],
    ].map((part) => Uint8Array.from(part)));
    const space = data.length;
    await this.send(
      getCreateAccountInstruction({ payer: this.payer, newAccount: account, lamports: await this.rent(space), space, programAddress: PYTH }),
      { programAddress: PYTH, accounts: [{ address: account.address, role: AccountRole.WRITABLE }], data },
    );
    return account.address;
  }

  /** How many tokens each account holds. */
  async held(...accounts: Address[]): Promise<bigint[]> {
    return Promise.all(accounts.map(async (a) => (await fetchToken(this.rpc, a, { commitment: "confirmed" })).data.amount));
  }

  async rent(space: number) {
    return this.rpc.getMinimumBalanceForRentExemption(BigInt(space)).send();
  }
}
