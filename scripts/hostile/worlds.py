"""One consistent world for each application, honest instructions in it, and what must be true after any success."""
from fractions import Fraction
from vm import *

SOL = 10**9
PEOPLE = ["alice", "bob", "carol", "dave", "erin", "mallory"]
def rent(n): return (n + 128) * 2575
def mint(dec, supply=2**64 - 1, auth=None): return (u32(1) + auth if auth else u32(0) + bytes(32)) + u64(supply) + bytes([dec, 1]) + bytes(36)
def token(m, owner, amount, state=1, delegate=None, close=None):
    return m + owner + u64(amount) + ((u32(1) + delegate) if delegate else bytes(36)) + bytes([state]) + bytes(12) + u64(10**6 if delegate else 0) + ((u32(1) + close) if close else bytes(36))
rd = lambda b, at: int.from_bytes(b[at:at + 8], "little")

class World:
    now = 1_700_086_400
    def __init__(w):
        w.accounts, w.at, w.name = {}, {}, {}          # address -> (owner, lamports, data); name -> address and back
        w.templates = []                               # (name, [(account, signer, writable)], data)
        w.put("system", SYSTEM); w.put("token", TOKEN); w.put("program", PROGRAM)
        w.ghosts = {"system", "token", "program"}      # exist in the VM already
        for p in PEOPLE: w.add(p, key(p), SYSTEM, 10 * SOL, b"")
        for m, d in (("X", 6), ("Y", 9)): w.add(m, key(m), TOKEN, rent(82), mint(d))
        w.add("EVIL", key("EVIL"), TOKEN, rent(82), mint(6, auth=key("mallory")))
        w.add("NOTMINT", key("NOTMINT"), TOKEN, rent(82), bytes(82))
        for p in PEOPLE:
            for m in ("X", "Y"): w.tok(f"{p}.{m}", m, p, 10**13)
            w.tok(f"{p}.EVIL", "EVIL", p, 10**13)
        w.tok("mallory.X2", "X", "mallory", 10**13)
        w.add("mallory.empty", key("mallory.empty"), TOKEN, rent(165), bytes(165))
        w.add("mallory.closable", key("mallory.closable"), TOKEN, rent(165), token(w.at["X"], w.at["alice"], 0, close=w.at["mallory"]))
        w.put("nobody", key("nobody")); w.put("nobody2", key("nobody2"))
        w.add("fakeprog", key("fakeprog"), key("loader"), SOL, b"\x7fELF")
    def put(w, name, a): w.at[name] = a; w.name[a] = name
    def add(w, name, a, owner, lamports, data): w.put(name, a); w.accounts[a] = (owner, lamports, data)
    def tok(w, name, m, owner, amount, address=None): w.add(name, address or key(name), TOKEN, rent(165), token(w.at[m], w.at[owner], amount))
    def decoys(w, owner, mints=("X", "Y")):
        """Token accounts that anybody can make for the program's own address."""
        for m in mints: w.tok(f"decoy.{owner}.{m}", m, owner, 777_777)
    def forge(w, name):
        """The bytes of a real account where someone else wrote them, and zeroes in an account that the program owns."""
        o, l, d = w.accounts[w.at[name]]
        w.add(f"forged.{name}", key(f"forged.{name}"), key("evil program"), l, d)
        w.add(f"zero.{name}", key(f"zero.{name}"), PROGRAM, l, bytes(len(d)))
    def view(w, after):
        """Every account after the instruction."""
        now = dict(w.accounts)
        for a, x in after.items():
            if x is None or x[1] == 0: now.pop(a, None)
            else: now[a] = x
        return now
    # What everyone who did not sign must still have: tokens of each mint in accounts of theirs, and lamports.
    def purses(w, accounts, who):
        out = {}
        for a, (o, l, d) in accounts.items():
            if o == TOKEN and len(d) == 165 and d[108] and d[32:64] == who:
                out[d[:32]] = out.get(d[:32], 0) + rd(d, 64); out["rent"] = out.get("rent", 0) + l
        out["lamports"] = accounts.get(who, (0, 0))[1]
        return out
    def check(w, signers, after, name, data):
        now, wrong = w.view(after), []
        for p in PEOPLE:
            if p in signers: continue
            had, has = w.purses(w.accounts, w.at[p]), w.purses(now, w.at[p])
            for k in had:
                if has.get(k, 0) < had[k]: wrong.append(f"{p} did not sign and lost {had[k] - has.get(k, 0)} of {k if isinstance(k, str) else w.name.get(k, '?')}")
        for a in w.at.values():  # accounts of the program at addresses that are not its own may not change
            if a in w.accounts and w.name[a].startswith(("forged", "zero")) and now.get(a) != w.accounts[a]: wrong.append(f"{w.name[a]} changed")
        w.books(signers, now, wrong, name, data)
        return wrong

class Escrow(World):
    program = "escrow_app"
    def __init__(w):
        super().__init__()
        w.price = {}
        for who, give, amount, want, price in (("alice", "X", 900, "Y", 700), ("bob", "Y", 5000, "X", 300), ("mallory", "X", 50, "Y", 1)):
            e, bump = pda(b"escrow", w.at[who]); v, _ = pda(b"vault", e)
            w.put(f"escrow.{who}", e); w.put(f"vault.{who}", v)
            w.add(f"escrow.{who}", e, PROGRAM, rent(138), bytes([1, bump]) + w.at[who] + w.at[want] + w.at[give] + v + u64(price))
            w.tok(f"vault.{who}", give, f"escrow.{who}", amount, v)
            w.decoys(f"escrow.{who}"); w.forge(f"escrow.{who}")
            w.price[who] = (give, amount, want, price)
        for who in ("carol", "dave"):
            e, _ = pda(b"escrow", w.at[who]); w.put(f"escrow.{who}", e); w.put(f"vault.{who}", pda(b"vault", e)[0])
        T = w.templates
        for who, g, k in (("carol", "X", "Y"), ("dave", "Y", "X")):
            T.append(("make", [(who, 1, 1), (f"escrow.{who}", 0, 1), (f"vault.{who}", 0, 1), (g, 0, 0), (k, 0, 0), (f"{who}.{g}", 0, 1), ("token", 0, 0), ("system", 0, 0)], b"\0" + u64(400) + u64(300)))
        for t, m in (("carol", "alice"), ("mallory", "alice"), ("mallory", "bob"), ("bob", "mallory"), ("alice", "bob")):
            g, n, k, p = w.price[m]
            T.append(("take", [(t, 1, 1), (m, 0, 1), (f"escrow.{m}", 0, 1), (f"vault.{m}", 0, 1), (f"{t}.{g}", 0, 1), (f"{t}.{k}", 0, 1), (f"{m}.{k}", 0, 1), ("token", 0, 0)], b"\1" + u64(0) + u64(2**64 - 1)))
        for m in ("alice", "mallory"):
            T.append(("cancel", [(m, 1, 1), (f"escrow.{m}", 0, 1), (f"vault.{m}", 0, 1), (f"{m}.{w.price[m][0]}", 0, 1), ("token", 0, 0)], b"\2"))
    def books(w, signers, now, wrong, name, data):
        for who in PEOPLE:
            e, v = w.at.get(f"escrow.{who}"), w.at.get(f"vault.{who}")
            if not e: continue
            was, is_ = w.accounts.get(e), now.get(e)
            if was and is_:
                if was != is_ or w.accounts[v][2][:64] != now[v][2][:64] or rd(now[v][2], 64) < rd(w.accounts[v][2], 64): wrong.append(f"{who}'s escrow or vault changed and stayed")
            elif was and not is_:
                give, amount, want, price = w.price[who]
                if v in now: wrong.append("an escrow ended and its vault stayed")
                had, has = w.purses(w.accounts, w.at[who]), w.purses(now, w.at[who])
                if who not in signers:
                    if has.get(w.at[want], 0) - had.get(w.at[want], 0) < price: wrong.append(f"{who} was not paid")
                    if has["lamports"] - had["lamports"] != rent(138) + rent(165): wrong.append(f"{who} did not get the rent")
            elif is_:
                d = is_[2]
                if who not in signers: wrong.append(f"an escrow for {who}, who did not sign")
                if is_[0] != PROGRAM or len(d) != 138 or d[0] != 1 or d[1] != pda(b"escrow", w.at[who])[1] or d[2:34] != w.at[who] or d[98:130] != v or d[34:66] == d[66:98] or rd(d, 130) != rd(data, 9): wrong.append("a new escrow says something wrong")
                t = now.get(v)
                if not t or t[0] != TOKEN or t[2] != token(d[66:98], e, rd(data, 1)): wrong.append("a new vault is wrong")
        for a in now:
            if a not in w.name: wrong.append("an account that nobody knows")

class Amm(World):
    program = "amm_app"
    def __init__(w):
        super().__init__()
        w.pools = []
        for a, b, fee, ra, rb, shares in (("X", "Y", 30, 5_000_000, 20_000_000, (3_000_000, 2_000_000, 4_000_000)), ("X", "Y", 100, 1_000_003, 777_777, (500_000, 1, 300_000)), ("Y", "X", 30, 190_001, 40_003, (20_000, 10_000, 30_000)), ("X", "Y", 7, 13, 99, (0, 0, 0))):
            n = f"{a}{b}{fee}"
            seeds = (b"pool", w.at[a], w.at[b], fee.to_bytes(2, "little"))
            p, bump = pda(*seeds)
            parts = {k: pda(k.encode(), p)[0] for k in ("vault_a", "vault_b", "shares")}
            w.add(f"pool.{n}", p, PROGRAM, rent(164), bytes([1, bump]) + seeds[3] + w.at[a] + w.at[b] + parts["vault_a"] + parts["vault_b"] + parts["shares"])
            w.tok(f"va.{n}", a, f"pool.{n}", ra, parts["vault_a"]); w.tok(f"vb.{n}", b, f"pool.{n}", rb, parts["vault_b"])
            w.add(f"shares.{n}", parts["shares"], TOKEN, rent(82), mint(6, sum(shares), p))
            for who, s in zip(("alice", "bob", "mallory"), shares): w.tok(f"{who}.shares.{n}", f"shares.{n}", who, s)
            w.decoys(f"pool.{n}"); w.tok(f"decoy.pool.{n}.shares", f"shares.{n}", f"pool.{n}", 0); w.forge(f"pool.{n}")
            w.add(f"decoy.mint.{n}", key(f"decoy.mint.{n}"), TOKEN, rent(82), mint(6, 5000, p))
            w.tok(f"mallory.decoyshares.{n}", f"decoy.mint.{n}", "mallory", 5000)
            w.pools.append((n, a, b, fee))
        T = w.templates
        fee = 5
        p, _ = pda(b"pool", w.at["X"], w.at["Y"], fee.to_bytes(2, "little")); w.put("pool.new", p)
        for k in ("vault_a", "vault_b", "shares"): w.put(f"{k}.new", pda(k.encode(), p)[0])
        T.append(("create", [("carol", 1, 1), ("pool.new", 0, 1), ("X", 0, 0), ("Y", 0, 0), ("vault_a.new", 0, 1), ("vault_b.new", 0, 1), ("shares.new", 0, 1), ("token", 0, 0), ("system", 0, 0)], b"\0" + fee.to_bytes(2, "little")))
        for who, (n, a, b, _) in (("mallory", w.pools[0]), ("alice", w.pools[1]), ("mallory", w.pools[2]), ("bob", w.pools[3])):
            base = [(who, 1, 0), (f"pool.{n}", 0, 0), (f"va.{n}", 0, 1), (f"vb.{n}", 0, 1)]
            both = [(f"{who}.{a}", 0, 1), (f"{who}.{b}", 0, 1)]
            full = base + [(f"shares.{n}", 0, 1)] + both + [(f"{who}.shares.{n}", 0, 1), ("token", 0, 0)]
            T.append(("add", full, b"\1" + u64(100_000) + u64(100_000) + u64(0) * 3))
            if n != "XY7":
                T.append(("remove", full, b"\3" + u64(1000) + u64(0) * 2))
                for way in (0, 1): T.append((f"swap{way}", base + both + [("token", 0, 0)], b"\2" + u64(10_000) + u64(0) + bytes([way])))
    def books(w, signers, now, wrong, name, data):
        for n, *_ in w.pools:
            p, a, b, s = (w.at[f"{k}.{n}"] for k in ("pool", "va", "vb", "shares"))
            if now.get(p) != w.accounts[p]: wrong.append(f"pool {n} changed")
            def look(acc):
                supply = rd(acc[s][2], 36)
                held = sum(rd(d, 64) for o, l, d in acc.values() if o == TOKEN and len(d) == 165 and d[:32] == s)
                return rd(acc[a][2], 64), rd(acc[b][2], 64), supply, held
            (ra, rb, all_, held), (ra2, rb2, all2, held2) = look(w.accounts), look(now)
            if held != all_ or held2 != all2: wrong.append(f"pool {n}: shares and accounts differ")
            if all_ and ra2 * rb2 * (all_ + 1000)**2 < ra * rb * (all2 + 1000)**2: wrong.append(f"pool {n}: a share lost value")
            if all2 and ra2 * rb2 < (all2 + 1000)**2: wrong.append(f"pool {n}: shares worth more than there is")
            for x in (p, a, b, s):
                if now[x][0] != w.accounts[x][0] or now[x][1] < w.accounts[x][1]: wrong.append(f"pool {n}: owner or lamports")
        for x, (o, l, d) in now.items():
            if o == PROGRAM and x not in w.accounts:  # a new pool
                if len(d) != 164 or d[0] != 1 or d[4:36] == d[36:68] or pda(b"pool", d[4:36], d[36:68], d[2:4]) != (x, d[1]): wrong.append("a new pool is wrong"); continue
                want = {d[68:100]: token(d[4:36], x, 0), d[100:132]: token(d[36:68], x, 0), d[132:164]: mint(6, 0, x)}
                for (y, bytes_), seed in zip(want.items(), (b"vault_a", b"vault_b", b"shares")):
                    if now.get(y, (0, 0, 0))[2] != bytes_ or pda(seed, x)[0] != y: wrong.append("a part of a new pool is wrong")

ONE, INDEX_ONE = 10**9, 10**12
PYTH, COMPAT = b58("rec5EKMGg6MxZYaMdyBfgwp4d5rB9T1VQH5pJv5LtFJ"), b58("rec2HHDDnjLfj4kE7VyEtFA1HPGQLK33259532cRyHp")
FEEDS = {"SOL": bytes.fromhex("ef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d"), "USDC": bytes.fromhex("eaa020c61cc479712813461ce153894a96a6c00b21ed0cfc2798d1f9a9e9c94a")}
cdiv = lambda a, b: -(-a // b)

class Lending(World):
    program = "lending_app"
    TERMS = dict(price_unit=ONE, price_lasts=60, price_spread=20_000_000, base=20_000_000, below=80_000_000, above=ONE, kink=800_000_000, ltv=750_000_000, threshold=800_000_000, bonus=50_000_000)
    HELD = {"alice": (3_000_000_000, 0, 0), "bob": (0, 100 * 10**9, 1_000_000_000), "carol": (5_000_000, 40 * 10**9, 810_000_000), "mallory": (500_000_000, 10 * 10**9, 5_000_000), "erin": (0, 0, 0), "nobody": (0, 10**9, 26_000_000)}
    def __init__(w):
        super().__init__()
        w.markets = []
        for creator, id_, loan, coll, price in (("alice", 7, "X", "Y", 25 * 10**6), ("mallory", 7, "X", "Y", 25 * 10**6), ("alice", 8, "X", "Y", 24 * 10**6), ("mallory", 9, "Y", "X", 25 * 10**6)):
            n = f"{creator}{id_}"
            m, bump = pda(b"market", w.at[creator], u64(id_))
            lv, cv, lo = (pda(k, m)[0] for k in (b"loan_vault", b"collateral_vault", b"loans"))
            HELD = dict(w.HELD)  # another set of loans in each market, so that one's sums are not another's
            if n == "mallory7": HELD |= {"nobody": (0, 10**9, 60_000_000), "mallory": (900_000_000, 11 * 10**9, 5_500_000)}
            if n == "alice8": HELD |= {"nobody": (0, 0, 0), "carol": (5_000_000, 40 * 10**9, 1_000)}
            supply, colls, debts = (sum(h[i] for h in HELD.values()) for i in range(3))
            cash = supply - debts
            feeds = FEEDS["SOL"] + FEEDS["USDC"]
            data = bytes([1, bump]) + u64(cash) + u64(supply) + u64(debts) + u64(INDEX_ONE) + u64(w.now - 3600) + u64(price) + u64(w.now - 5) + bytes([price.bit_length() - 1]) + w.at[creator] + u64(id_) \
                + w.at[loan] + w.at[coll] + lv + cv + lo + PYTH + feeds + bytes([9, 6]) + b"".join(u64(v) for v in w.TERMS.values())
            assert len(data) == 437
            w.add(f"market.{n}", m, PROGRAM, rent(len(data)), data)
            w.tok(f"lv.{n}", loan, f"market.{n}", cash + 11, lv); w.tok(f"cv.{n}", coll, f"market.{n}", colls + 12, cv)
            for who, h in HELD.items():
                a, bump = pda(b"position", m, w.at[who])
                w.add(f"pos.{n}.{who}", a, PROGRAM, rent(90), bytes([2, bump]) + m + w.at[who] + u64(h[0]) + u64(h[1]) + u64(h[2]))
            w.put(f"pos.{n}.dave", pda(b"position", m, w.at["dave"])[0])
            w.add(f"loans.{n}", lo, PROGRAM, rent(10240), w.tree(data, [h[1:] for h in HELD.values()]))
            w.decoys(f"market.{n}"); w.forge(f"market.{n}"); w.markets.append((n, loan, coll))
        w.forge("pos.alice7.alice"); w.forge("loans.alice7"); w.forge("pos.mallory7.bob")
        def quote(feed, price, time, spread=0, level=b"\1", expo=-8): return bytes.fromhex("22f123639d7ef4cd") + w.at["mallory"] + level + FEEDS[feed] + u64(price) + u64(spread) + (expo % 2**32).to_bytes(4, "little") + u64(time) + u64(time - 1) + bytes(24) + b"\0" * (len(level) == 1)
        for f, p in (("SOL", 26 * 10**8), ("USDC", 10**8)):
            for tag, owner, d in (("new", PYTH, quote(f, p, w.now)), ("new2", PYTH, quote(f, p * 2, w.now)), ("older", PYTH, quote(f, p * 3, w.now - 1)), ("stale", PYTH, quote(f, p, w.now - 500)), ("part", PYTH, quote(f, p * 4, w.now, level=b"\0\5")), ("wide", PYTH, quote(f, p, w.now, spread=p)),
                                  ("compat", COMPAT, quote(f, p * 5, w.now)), ("fake", key("evil program"), quote(f, p * 6, w.now)), ("future", PYTH, quote(f, p * 7, w.now + 100)), ("negative", PYTH, quote(f, -p, w.now))):
                w.add(f"price.{f}.{tag}", key(f"price.{f}.{tag}"), owner, rent(len(d)), d)
        T = w.templates
        m, _ = pda(b"market", w.at["dave"], u64(5)); w.put("market.new", m)
        for k in ("loan_vault", "collateral_vault", "loans"): w.put(f"{k}.new", pda(k.encode(), m)[0])
        T.append(("create", [("dave", 1, 1), ("market.new", 0, 1), ("X", 0, 0), ("Y", 0, 0), ("loan_vault.new", 0, 1), ("collateral_vault.new", 0, 1), ("loans.new", 0, 1), ("token", 0, 0), ("system", 0, 0)],
                  b"\0" + u64(5) + PYTH + FEEDS["SOL"] + FEEDS["USDC"] + b"".join(u64(v) for v in w.TERMS.values())))
        for n, loan, coll in (w.markets[0], w.markets[1]):
            T.append(("price", [(f"market.{n}", 0, 1), ("price.SOL.new", 0, 0), ("price.USDC.new", 0, 0)], b"\1"))
            T.append(("open", [("dave", 1, 1), (f"market.{n}", 0, 0), (f"pos.{n}.dave", 0, 1), ("system", 0, 0)], b"\2"))
            T.append(("close", [("erin", 1, 1), (f"pos.{n}.erin", 0, 1)], b"\12"))
            for who in ("mallory", "alice"):
                def of(owner, vault, purse): return [(who, 1, 0), (f"market.{n}", 0, 1), (f"pos.{n}.{owner}", 0, 1), (f"{vault}.{n}", 0, 1), (purse, 0, 1), (f"loans.{n}", 0, 1), ("token", 0, 0)]
                T.append(("deposit", of(who, "lv", f"{who}.{loan}"), b"\3" + u64(1_000_000) + u64(0)))
                T.append(("withdraw", of(who, "lv", f"{who}.{loan}"), b"\4" + u64(10_000_000) + u64(0)))
                T.append(("collateral", of(who, "cv", f"{who}.{coll}"), b"\5" + u64(3 * ONE)))
                T.append(("remove", [("mallory", 1, 0)] + of("mallory", "cv", f"mallory.{coll}")[1:], b"\6" + u64(2 * ONE)))
                T.append(("borrow", [("mallory", 1, 0)] + of("mallory", "lv", f"mallory.{loan}")[1:], b"\7" + u64(7_000_000)))
                T.append(("repay", of("bob", "lv", f"{who}.{loan}"), b"\10" + u64(4_000_000)))
                for victim, most in (("carol", 50_000_000), ("nobody", 2**64 - 1)):
                    T.append(("liquidate", [(who, 1, 0), (f"market.{n}", 0, 1), (f"pos.{n}.{victim}", 0, 1), (f"lv.{n}", 0, 1), (f"cv.{n}", 0, 1), (f"{who}.{loan}", 0, 1), (f"{who}.{coll}", 0, 1), (f"loans.{n}", 0, 1), ("token", 0, 0)], b"\11" + u64(most) + u64(0)))
    def group(w, debt, coll, unit, scale):
        if not debt: return 0
        ratio = min(debt * unit // coll, 2**64 - 1) if coll else 2**64 - 1
        low = scale - 10
        if ratio >> low == 0: return 639
        power = ratio.bit_length() - 1
        step = ((power - low) << 5) + ((ratio >> (power - 5)) & 31)
        return 639 if step == 0 else 1 if step > 639 else 640 - step
    def tree(w, market, loans):
        t = [[0, 0] for _ in range(640)]
        for coll, debt in loans:
            g = w.group(debt, coll, rd(market, 357), market[58])
            while 0 < g <= 639: t[g][0] += debt; t[g][1] += coll; g += g & -g
        return bytes([3]) + bytes(15) + b"".join(u64(a) + u64(b) for a, b in t[1:])
    def books(w, signers, now, wrong, name, data):
        market_kind = lambda d: dict(zip(("cash", "supply", "debt", "index", "updated", "price", "priced"), (rd(d, 2 + 8 * i) for i in range(7))))
        positions = {}
        for a, (o, l, d) in now.items():
            if o == PROGRAM and len(d) == 90 and d[0] == 2:
                positions.setdefault(d[2:34], []).append((d[34:66], rd(d, 66), rd(d, 74), rd(d, 82)))
                if a != pda(b"position", d[2:34], d[34:66])[0]: wrong.append("a position at another address")
        for a, (o, l, d) in now.items():
            if o != PROGRAM or len(d) != 437 or d[0] != 1 or w.name.get(a, "").startswith(("forged", "zero")): continue
            n = w.name[a]
            b, mine = market_kind(d), positions.get(a, [])
            lv, cv, lo = d[163:195], d[195:227], d[227:259]
            if a != pda(b"market", d[59:91], d[91:99])[0]: wrong.append(f"{n} at another address")
            if [sum(p[i] for p in mine) for i in (1, 3)] != [b["supply"], b["debt"]]: wrong.append(f"{n}: shares of positions and the market differ")
            gift_l, gift_c = rd(now[lv][2], 64) - b["cash"], rd(now[cv][2], 64) - sum(p[2] for p in mine)
            tree = w.tree(d, [p[2:] for p in mine])
            if now[lo][2] != tree or now[lo][0] != PROGRAM: wrong.append(f"{n}: the sums of loans are wrong")
            if a not in w.accounts:
                if gift_l or gift_c or b["debt"] or b["supply"] or now[lv][2] != token(d[99:131], a, 0) or now[cv][2] != token(d[131:163], a, 0) or d[99:131] == d[131:163]: wrong.append("a new market is wrong")
                continue
            old = w.accounts[a][2]; was = market_kind(old)
            if gift_l < 11 or gift_c < 12: wrong.append(f"{n}: the vaults hold less than the books say ({gift_l}, {gift_c})")
            if old[58:] != d[58:] or old[:2] != d[:2]: wrong.append(f"{n}: terms changed")
            if b["index"] < was["index"] or b["priced"] < was["priced"]: wrong.append(f"{n}: went back in time")
            if b["price"] != was["price"] and b["price"] not in (13 * 10**6, 26 * 10**6, 52 * 10**6): wrong.append(f"{n}: a wrong price {b['price']}")
            was = was | {"index": b["index"]}  # interest aside: cases.toml checks that
            def worth(b, loans):
                owed = lambda s, i=b["index"]: cdiv(s * i, INDEX_ONE)
                lost = sum(max(0, owed(p[3]) - cdiv(cdiv(p[2] * was["price"], ONE) * ONE, 105 * 10**7)) for p in loans)
                return Fraction(b["cash"] + owed(b["debt"]) - lost + 1, b["supply"] + 1)
            before = [(x[34:66], rd(x, 66), rd(x, 74), rd(x, 82)) for y, (o2, l2, x) in w.accounts.items() if o2 == PROGRAM and len(x) == 90 and x[0] == 2 and x[2:34] == a]
            if worth(b, mine) < worth(was, before) - Fraction(5, was["supply"]): wrong.append(f"{n}: a lender's share lost {float(worth(was, before) - worth(b, mine))}")
            for who, s, c, deb in before:
                p = w.name.get(who, "?")
                then = [q for q in mine if q[0] == who]
                if p in signers: continue
                if not then: wrong.append(f"{p}'s position is gone"); continue
                _, s2, c2, deb2 = then[0]
                if s2 < s or deb2 > deb: wrong.append(f"{p} did not sign: supply {s} to {s2}, debt {deb} to {deb2}")
                if c2 < c:
                    owes = deb * b["index"]
                    if owes <= c * was["price"] // ONE * 8 * INDEX_ONE // 10: wrong.append(f"{p} did not sign, was covered and lost collateral")
                    if deb2 and (c - c2) * was["price"] // ONE > (deb - deb2) * b["index"] * 105 // 100 // INDEX_ONE + 2: wrong.append(f"{p} lost too much collateral")

ALL = {c.program: c for c in (Escrow, Amm, Lending)}
