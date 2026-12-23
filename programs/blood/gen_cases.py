#!/usr/bin/env python3
"""Writes cases.toml for the programs whose answers need arithmetic. The answers come from Python's
unbounded integers and the specification in each program's header, never from a program's output."""
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP = 2**64 - 1
ONE, INDEX_ONE, YEAR = 10**9, 10**12, 31_536_000


def ceil_div(a, b):
    return -(-a // b)


def value(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(value(x) for x in v) + "]"
    return json.dumps(v)


def case(name, **fields):
    after = fields.pop("after", {})
    lines = ["[[case]]", f"name = {value(name)}"]
    for key, v in fields.items():
        if key == "accounts":
            lines += ["accounts = ["] + [f"  {value(a)}," for a in v] + ["]"]
        else:
            lines.append(f"{key} = {value(v)}")
    lines += [f"after.{k} = {value(v)}" for k, v in after.items()]
    return "\n".join(lines) + "\n"


def write(program, cases):
    text = "# Written by programs/blood/gen_cases.py. Do not edit.\n\n" + "\n".join(cases)
    (HERE / program / "cases.toml").write_text(text)


def u64s(*values):
    return [f"u64:{v}" for v in values]


def arithmetic():
    def run(x, factor, rounds):
        for i in range(rounds):
            x = (x % 1_000_003) * factor + i
            if x > TOP:
                return None
        return x

    out = []
    for name, x, f, n, bench in [("ten rounds", 12345, 678, 10, True), ("a thousand rounds", 7, 9999991, 1000, True),
                                 ("no rounds", 99, 1, 0, False), ("zero factor", 5, 0, 3, False), ("overflows", 999_999, TOP, 1, False)]:
        want = run(x, f, n)
        result = {"return_data": u64s(want)} if want is not None else {"expect": "ArithmeticOverflow"}
        out.append(case(name, data=u64s(x, f, n), bench=bench, **result))
    out.append(case("too many rounds", data=u64s(1, 1, 1001), expect="InvalidArgument"))
    out.append(case("short data", data=u64s(1, 1), expect="InvalidInstructionData"))
    out.append(case("long data", data=u64s(1, 1, 1) + ["u8:0"], expect="InvalidInstructionData"))
    write("arithmetic", out)


def accounts():
    def digest(accs):
        named, total = {}, 0
        for a in accs:
            if a.get("again"):
                a = {**named[a["name"]]}
            else:
                named[a["name"]] = a
            size = sum(int(d.split(":")[1]) for d in a.get("data", []))
            flags = [x for x in accs if x["name"] == a["name"]]
            total += a["lamports"] + size + any(x.get("signer") for x in flags) + 2 * any(x.get("writable") for x in flags)
        return total

    def acc(name, size, **more):
        return {"name": name, "lamports": 10_000_000 + size, "data": [f"zero:{size}"], **more}

    sets = {
        "one account": [acc("a", 8)],
        "five accounts": [acc("a", 0, signer=True, writable=True), acc("b", 1), acc("c", 7, writable=True), acc("d", 8), acc("e", 165)],
        "duplicates": [acc("a", 3), acc("b", 200, writable=True), {"name": "a", "again": True}, {"name": "b", "again": True, "writable": True}, acc("c", 9)],
        "eleven accounts": [acc(chr(97 + i), i * 13, writable=i % 2 == 0) for i in range(11)],
        "no accounts": [],
    }
    # A signer with data cannot pay fees but can sign, which is all this needs.
    write("accounts", [case(n, accounts=s, return_data=u64s(digest(s)), bench=n in ("five accounts", "eleven accounts")) for n, s in sets.items()])


TOKEN = {"name": "token"}
RENT = 5_000_000
REST = (96 + 128) * 6_960  # what 96 bytes of data need to stay rent-exempt


def tokens(name, mint, owner, amount, **more):
    return {"name": name, "owner": "token", "lamports": RENT, "data": [f"tokens:{mint},{owner},{amount}"], "writable": True, **more}


def amm():
    def output(rin, rout, paid_in, fee):
        paid = paid_in * (10_000 - fee) // 10_000
        return rout * paid // (rin + paid)

    def accs(rin, rout, have, fee, flip=False, **change):
        a, b = ("mint_b", "mint_a") if flip else ("mint_a", "mint_b")
        vin, vout = ("vault_b", "vault_a") if flip else ("vault_a", "vault_b")
        hidden = [{"name": m, "owner": "token", "data": ["mint:6"], "hidden": True} for m in ("mint_a", "mint_b")]
        state = {"name": "pool", "pda": ["str:pool"], "owner": "program", "data": ["key:vault_a", "key:vault_b", f"u16:{fee}", "bump:pool"]}
        rows = {
            "user": {"name": "user", "signer": True, "lamports": RENT},
            "pool": state,
            "vin": tokens(vin, a, "pool", rin),
            "vout": tokens(vout, b, "pool", rout),
            "uin": tokens("user_in", a, "user", have),
            "uout": tokens("user_out", b, "user", 0),
            "token": TOKEN,
        }
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        return hidden + list(rows.values())

    out = []
    grid = [("small swap", 1_000_000, 2_000_000, 10_000, 30, False, True), ("large reserves", 9 * 10**18, 8 * 10**18, 10**18, 30, False, True),
            ("other direction", 5_000_000, 777_777, 12_345, 100, True, False), ("no fee", 10**12, 10**12, 10**9, 0, False, False)]
    rng = random.Random(7)
    for i in range(12):
        grid.append((f"random {i}", rng.getrandbits(rng.randint(20, 63)) + 1, rng.getrandbits(rng.randint(20, 63)) + 10**6, rng.getrandbits(rng.randint(12, 50)) + 5000, rng.randint(0, 1000), bool(i % 2), False))
    for name, rin, rout, paid, fee, flip, bench in grid:
        want = output(rin, rout, paid, fee)
        vin, vout = ("vault_b", "vault_a") if flip else ("vault_a", "vault_b")
        common = dict(data=u64s(paid, want), accounts=accs(rin, rout, paid + 1, fee, flip))
        if want == 0:
            out.append(case(name, **common, expect="Custom(1)"))
            continue
        out.append(case(name, bench=bench, **common, after={vin: {"tokens": rin + paid}, vout: {"tokens": rout - want}, "user_in": {"tokens": 1}, "user_out": {"tokens": want}}))
    base = (10**6, 10**6, 1000, 30)
    good = output(10**6, 10**6, 500, 30)

    def bad(name, expect, data=None, **change):
        out.append(case(name, data=data or u64s(500, 0), expect=expect, accounts=accs(*base, **change)))

    bad("refuses a worse price than asked", "Custom(1)", data=u64s(500, good + 1))
    bad("refuses an output of zero", "Custom(1)", data=u64s(1, 0))
    bad("refuses a zero input", "InvalidArgument", data=u64s(0, 0))
    bad("refuses more than the user holds", "Custom(1)", data=u64s(1001, 0))
    bad("refuses an unsigned user", "MissingRequiredSignature", user={"signer": False})
    bad("refuses a forged pool", "InvalidAccountOwner", pool={"owner": "system"})
    bad("refuses a pool at another address", "InvalidSeeds", pool={"pda": ["str:poof"]})
    bad("refuses a fee of 100%", "InvalidAccountData", pool={"data": ["key:vault_a", "key:vault_b", "u16:10000", "bump:pool"]})
    bad("refuses a vault of another pool", "InvalidAccountData", vin={"name": "vault_x"}, pool={"data": ["key:pool", "key:vault_b", "u16:30", "bump:pool"]})
    bad("refuses a fake token program", "IncorrectProgramId", token={"name": "fake", "lamports": RENT})
    bad("refuses to trade against an empty vault", "InsufficientFunds", vin=tokens("vault_a", "mint_a", "pool", 0))
    bad("refuses short data", "InvalidInstructionData", data=u64s(500))
    bad("refuses long data", "InvalidInstructionData", data=u64s(500, 0, 0))
    bad("refuses a vault the token program does not own", "InvalidAccountOwner", vin={"owner": "program"})
    write("amm", [c for c in out])


def lending():
    def run(s, now, collateral, shares):
        available, borrowed, index, last, base, below, above, kink, ltv, price = s
        if now > last and borrowed:
            use = borrowed * ONE // (available + borrowed)
            rate = base + (below * use // kink if use <= kink else below + above * (use - kink) // (ONE - kink))
            growth = ceil_div(rate * 1000 * (now - last), YEAR)
            borrowed += ceil_div(borrowed * growth, INDEX_ONE)
            index += ceil_div(index * growth, INDEX_ONE)
        debt = ceil_div(shares * index, INDEX_ONE)
        limit = collateral * price // ONE * ltv // ONE
        return [available, borrowed, index, now, base, below, above, kink, ltv, price], debt, debt <= limit

    def reserve(s, **more):
        return [{"name": "reserve", "owner": "program", "writable": True, "data": u64s(*s), **more}]

    rates = (20_000_000, 80_000_000, 1_000_000_000, 800_000_000, 750_000_000, 25 * ONE)
    start = 1_700_000_000
    out = []
    table = [
        ("a day below the kink", (6 * 10**11, 4 * 10**11, INDEX_ONE, start) + rates, start + 86_400, 10**10, 10**10, True),
        ("a week above the kink", (10**17, 9 * 10**17, 1_234_567_890_123, start) + rates, start + 604_800, 10**17, 10**15, True),
        ("no time passed", (10**12, 10**12, INDEX_ONE, start) + rates, start, 10**10, 10**10, False),
        ("nothing borrowed", (10**12, 0, INDEX_ONE, start) + rates, start + 99, 0, 0, False),
        ("exactly at the kink", (2 * 10**11, 8 * 10**11, INDEX_ONE, start) + rates, start + 1, 10**10, 10**10, False),
        ("too much debt", (10**12, 10**12, INDEX_ONE, start) + rates, start + 86_400, 10, 10**10, False),
    ]
    rng = random.Random(11)
    for i in range(14):
        s = (rng.getrandbits(rng.randint(1, 60)), rng.getrandbits(rng.randint(1, 60)) + 1, INDEX_ONE + rng.getrandbits(41), start - rng.randint(0, 10**7)) + rates
        table.append((f"random {i}", s, start, rng.getrandbits(50), rng.getrandbits(50), False))
    for name, s, now, collateral, shares, bench in table:
        state, debt, healthy = run(s, now, collateral, shares)
        common = dict(now=now, data=u64s(collateral, shares), accounts=reserve(s))
        if healthy:
            out.append(case(name, bench=bench, **common, return_data=u64s(debt), after={"reserve": {"data": u64s(*state)}}))
        else:
            out.append(case(name, **common, expect="Custom(2)", after={"reserve": {"data": u64s(*s)}}))
    fine = table[0][1]

    def bad(name, expect, s=fine, now=start + 1, data=None, **more):
        out.append(case(name, now=now, expect=expect, data=data or u64s(10**10, 1), accounts=reserve(s, **more)))

    bad("refuses a clock that went back", "InvalidAccountData", now=start - 1)
    bad("refuses a forged reserve", "InvalidAccountOwner", owner="system")
    bad("refuses a read-only reserve", "InvalidArgument", writable=False)
    bad("refuses a reserve that was never set up", "InvalidAccountData", s=(0,) * 10, now=0, data=u64s(0, 10**15))
    bad("refuses an index below 1", "InvalidAccountData", s=fine[:2] + (INDEX_ONE - 1,) + fine[3:], now=start)
    bad("refuses a kink of 100%", "InvalidAccountData", s=fine[:7] + (ONE,) + fine[8:])
    bad("refuses a short reserve", "InvalidAccountData", s=fine[:9])
    bad("refuses totals that overflow", "ArithmeticOverflow", s=(TOP, TOP) + fine[2:])
    bad("refuses short data", "InvalidInstructionData", data=u64s(1))
    write("lending", out)


def vault():
    def accs(held, **change):
        rows = {"owner": {"name": "owner", "signer": True, "writable": True, "lamports": 10**10},
                "vault": {"name": "vault", "pda": ["str:vault", "key:owner"], "writable": True, "lamports": held},
                "system": {"name": "system"}}
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        return list(rows.values())

    def data(action, amount):
        return [f"u8:{action}", "bump:vault", f"u64:{amount}"]

    held = 2 * 10**9
    out = [
        case("deposits", bench=True, data=data(0, 10**9), accounts=accs(held), after={"owner": {"lamports": 9 * 10**9}, "vault": {"lamports": 3 * 10**9}}),
        case("withdraws", bench=True, data=data(1, 10**9), accounts=accs(held), after={"owner": {"lamports": 11 * 10**9}, "vault": {"lamports": 10**9}}),
        case("withdraws everything", data=data(1, held), accounts=accs(held), after={"owner": {"lamports": 12 * 10**9}}),
        case("refuses more than it holds", expect="Custom(1)", data=data(1, held + 1), accounts=accs(held)),
        case("refuses an unsigned owner", expect="MissingRequiredSignature", data=data(1, 1), accounts=accs(held, owner={"signer": False})),
        case("refuses another owner's vault", expect="InvalidSeeds", data=data(1, 1), accounts=[{"name": "victim", "hidden": True}] + accs(held, vault={"pda": ["str:vault", "key:victim"]})),
        case("refuses a wrong bump", expect="InvalidSeeds", data=["u8:1", "u8:0", "u64:1"], accounts=accs(held)),
        case("refuses a wrong bump for a deposit", expect="InvalidSeeds", data=["u8:0", "u8:0", "u64:1"], accounts=accs(held)),
        # These seeds and this bump do give this address, but no program can sign for it. A deposit there
        # would be lost. A withdrawal has to be signed, so the runtime refuses it.
        case("refuses to deposit where nobody can withdraw", expect="InvalidSeeds", data=data(0, 1), accounts=accs(held, vault={"on_curve": True})),
        case("cannot withdraw from an address on the curve", expect="ProgramFailedToComplete", log="Provided seeds do not result in a valid address", data=data(1, 1), accounts=accs(held, vault={"on_curve": True})),
        case("refuses zero", expect="InvalidArgument", data=data(0, 0), accounts=accs(held)),
        case("refuses an unknown action", expect="InvalidInstructionData", data=data(2, 1), accounts=accs(held)),
        case("refuses a fake system program", expect="IncorrectProgramId", data=data(0, 1), accounts=accs(held, system={"name": "fake", "lamports": RENT})),
        case("refuses long data", expect="InvalidInstructionData", data=data(0, 1) + ["u8:0"], accounts=accs(held)),
    ]
    write("vault", out)


def escrow():
    def accs(**change):
        rows = {
            "taker": {"name": "taker", "signer": True, "lamports": RENT},
            "maker": {"name": "maker", "writable": True, "lamports": RENT},
            "escrow": {"name": "escrow", "pda": ["str:escrow", "key:maker"], "owner": "program", "writable": True, "lamports": 3 * 10**6,
                       "data": ["key:maker", "key:wanted", "key:offered", "u64:700", "bump:escrow", "zero:8"]},
            "vault": tokens("vault", "offered", "escrow", 900),
            "to": tokens("taker_offered", "offered", "taker", 5),
            "from": tokens("taker_wanted", "wanted", "taker", 1000),
            "paid": tokens("maker_wanted", "wanted", "maker", 0),
            "token": TOKEN,
        }
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        hidden = [{"name": m, "owner": "token", "data": ["mint:6"], "hidden": True} for m in ("wanted", "offered", "mallory")]
        return hidden + list(rows.values())

    out = [case("settles", bench=True, data=["u64:900"], accounts=accs(), after={
        "taker_offered": {"tokens": 905}, "taker_wanted": {"tokens": 300}, "maker_wanted": {"tokens": 700},
        "maker": {"lamports": RENT + 3 * 10**6 + RENT}, "escrow": {"exists": False}, "vault": {"exists": False}})]

    def bad(name, expect, data=("u64:900",), **change):
        out.append(case(name, expect=expect, data=list(data), accounts=accs(**change)))

    bad("refuses an unsigned taker", "MissingRequiredSignature", taker={"signer": False})
    bad("refuses a taker without the funds", "Custom(1)", **{"from": tokens("taker_wanted", "wanted", "taker", 699)})
    bad("refuses a forged escrow", "InvalidAccountOwner", escrow={"owner": "system"})
    bad("refuses a payment to someone else", "InvalidAccountOwner", paid=tokens("maker_wanted", "wanted", "mallory", 0))
    bad("refuses a payment in another mint", "InvalidAccountData", paid=tokens("maker_wanted", "mallory", "maker", 0))
    bad("refuses a vault of another escrow", "InvalidAccountOwner", vault=tokens("vault", "offered", "mallory", 900))
    bad("refuses a vault of another mint", "InvalidAccountData", vault=tokens("vault", "mallory", "escrow", 900))
    bad("refuses the wrong maker", "InvalidAccountData", escrow={"data": ["key:mallory", "key:wanted", "key:offered", "u64:700", "bump:escrow", "zero:8"]})
    bad("refuses a wrong bump", "InvalidSeeds", escrow={"data": ["key:maker", "key:wanted", "key:offered", "u64:700", "u8:0", "zero:8"]})
    bad("refuses a fake token program", "IncorrectProgramId", token={"name": "fake", "lamports": RENT})
    bad("refuses no data", "InvalidInstructionData", data=[])
    bad("refuses long data", "InvalidInstructionData", data=["u64:900", "u8:0"])
    bad("refuses a vault that holds less than asked for", "InsufficientFunds", data=["u64:901"])
    bad("refuses an empty vault", "InsufficientFunds", data=["u64:0"], vault=tokens("vault", "offered", "escrow", 0))
    bad("refuses to pay the maker from the maker's account", "InvalidArgument", 
        **{"from": tokens("maker_wanted", "wanted", "maker", 1000)}, paid={"name": "maker_wanted", "again": True, "writable": True})
    write("escrow", out)


def small():
    pda = [{"name": "authority", "lamports": RENT}, {"name": "vault", "pda": ["str:vault", "key:authority"], "lamports": RENT}]
    other = [pda[0], {"name": "vault", "lamports": RENT}]
    write("pda", [
        case("finds the bump", bench=True, data=["u8:0"], accounts=pda),
        case("checks a known bump", bench=True, data=["u8:1", "bump:vault"], accounts=pda),
        case("refuses another address", expect="InvalidSeeds", data=["u8:0"], accounts=other),
        case("refuses a wrong bump", expect="InvalidSeeds", data=["u8:1", "u8:0"], accounts=pda),
        case("refuses an unknown mode", expect="InvalidInstructionData", data=["u8:2"], accounts=pda),
        case("refuses no data", expect="InvalidInstructionData", accounts=pda),
        case("refuses long data", expect="InvalidInstructionData", data=["u8:0", "u8:0"], accounts=pda),
        case("refuses one account", expect="NotEnoughAccountKeys", data=["u8:0"], accounts=pda[:1]),
    ])
    pay = [{"name": "from", "signer": True, "writable": True, "lamports": 10**10}, {"name": "to", "writable": True, "lamports": 10**9}, {"name": "system"}]
    write("cpi", [
        case("transfers", bench=True, data=u64s(5), accounts=pay, after={"from": {"lamports": 10**10 - 5}, "to": {"lamports": 10**9 + 5}}),
        case("refuses an unsigned payer", expect="MissingRequiredSignature", data=u64s(5), accounts=[{**pay[0], "signer": False}] + pay[1:]),
        case("fails when the callee fails", expect="Custom(1)", data=u64s(10**11), accounts=pay),
        case("refuses a fake system program", expect="IncorrectProgramId", data=u64s(5), accounts=pay[:2] + [{"name": "fake", "lamports": RENT}]),
        case("refuses short data", expect="InvalidInstructionData", data=["u8:1"], accounts=pay),
        case("transfers to itself", data=u64s(5), accounts=[pay[0], {"name": "from", "again": True, "writable": True, "signer": True}, pay[2]], after={"from": {"lamports": 10**10}}),
    ])
    hidden = [{"name": "mint", "owner": "token", "data": ["mint:6"], "hidden": True}]
    move = [tokens("source", "mint", "alice", 1000), tokens("target", "mint", "bob", 1), {"name": "alice", "signer": True, "lamports": RENT}, TOKEN]
    names = hidden + [{"name": "bob", "hidden": True, "lamports": RENT}]
    write("token", [
        case("transfers", bench=True, data=u64s(400), accounts=names + move, after={"source": {"tokens": 600}, "target": {"tokens": 401}}),
        case("refuses more than the balance", expect="Custom(1)", data=u64s(1001), accounts=names + move),
        case("refuses an unsigned authority", expect="MissingRequiredSignature", data=u64s(1), accounts=names + move[:2] + [{**move[2], "signer": False}, TOKEN]),
        case("refuses short data", expect="InvalidInstructionData", data=["u8:1"], accounts=names + move),
        case("refuses long data", expect="InvalidInstructionData", data=u64s(1) + ["u8:0"], accounts=names + move),
        case("refuses a fake token program", expect="IncorrectProgramId", data=u64s(1), accounts=names + move[:3] + [{"name": "fake", "lamports": RENT}]),
    ])


def guards():
    payer = {"name": "payer", "signer": True, "writable": True, "lamports": 10**10}
    system = {"name": "system"}
    record = {"name": "record", "pda": ["str:record"], "writable": True}
    make = ["u8:0", "bump:record"]
    # An account header as the loader writes it, for a signer whose address is all 0xad. The first 8
    # bytes are where a walk that adds up lengths lands once the record has grown by 96 bytes.
    forged = "0x" + "00" * 8 + "ff010100" + "00000000" + "ad" * 32 + "00" * 32 + (5).to_bytes(8, "little").hex() + "00" * 8
    note = {"name": "note", "data": [forged]}
    new = {**record, "missing": True}
    trap = "ProgramFailedToComplete"
    out = [
        case("a resized account cannot forge the next one", expect="IncorrectAuthority", data=make, accounts=[payer, system, new, note, {"name": "stranger", "signer": True, "lamports": RENT}]),
        case("a forged header is not a signature", expect="MissingRequiredSignature", data=make, accounts=[payer, system, new, note, {"name": "note", "again": True}]),
        case("creates an account that was sent lamports first", expect="IncorrectAuthority", data=make, accounts=[payer, system, {**record, "lamports": 1_000_000}, note, {"name": "stranger", "signer": True, "lamports": RENT}]),
        case("refuses to create an account that exists", expect="Custom(0)", data=make, accounts=[payer, system, {**record, "lamports": RENT, "data": ["zero:96"], "owner": "program"}, note]),
    ]
    for held in (1, 1_559_039, 1_559_040, 3_000_000):
        out.append(case(f"needs the payer's signature when the account holds {held}", expect="MissingRequiredSignature", data=make, accounts=[
            {**payer, "signer": False}, system, {**record, "lamports": held}, note, {"name": "stranger", "signer": True, "lamports": RENT}]))
    for size in (42, 4096):
        out.append(case(f"finds a repeated account after closing {size} bytes", data=["u8:1"], return_data=u64s(1), accounts=[
            {"name": "own", "owner": "program", "writable": True, "data": [f"zero:{size}"]}, {"name": "to", "writable": True, "lamports": 10**9}, {"name": "to", "again": True, "writable": True}]))
    pay = [payer, system, {"name": "to", "writable": True, "lamports": 10**9}]
    out += [
        case("refuses to run an overwritten call", expect=trap, log="blood trap: assert", data=["u8:2"], accounts=pay),
        case("refuses to add to an overwritten call", expect=trap, log="blood trap: assert", data=["u8:3"], accounts=pay),
        case("refuses overwritten seeds", expect=trap, log="blood trap: assert", data=["u8:4", "bump:user", "bump:boss"], accounts=[
            {"name": "user", "pda": ["str:user"], "hidden": True}, {"name": "boss", "pda": ["str:boss"]}]),
        case("return data does not touch a call being built", data=["u8:13"], accounts=pay, after={"to": {"lamports": 10**9 + 5}}),
        case("refuses to add to a call its clone has written", expect=trap, log="blood trap: assert", data=["u8:14"], accounts=pay),
        case("refuses to add to seeds their clone has written", expect=trap, log="blood trap: assert", data=["u8:15", "bump:user", "u8:0"], accounts=[{"name": "user", "pda": ["str:user"]}]),
        case("hashes 16 seeds as the runtime does", data=["u8:16", "u8:15", "bump:many"], accounts=[{"name": "many", "pda": [f"u8:{i}" for i in range(15)]}]),
        case("hashes no seed but the bump as the runtime does", data=["u8:16", "u8:0", "bump:many"], accounts=[{"name": "many", "pda": []}]),
        case("the hash refuses another bump", expect="InvalidSeeds", data=["u8:16", "u8:15", "u8:0"], accounts=[{"name": "many", "pda": [f"u8:{i}" for i in range(15)]}]),
        case("the hash refuses overwritten seeds", expect=trap, log="blood trap: assert", data=["u8:17", "bump:user", "bump:boss"], accounts=[
            {"name": "user", "pda": ["str:user"], "hidden": True}, {"name": "boss", "pda": ["str:boss"]}]),
        case("refuses a 33rd account in a call", expect=trap, log="blood trap: assert", data=["u8:5", "u8:33"], accounts=[payer, system]),
        case("passes 32 accounts to a call", data=["u8:5", "u8:32"], accounts=[payer, system]),
        case("finds a bump for 15 seeds", data=["u8:6", "u8:15"], accounts=[]),
        case("refuses to find a bump for 16 seeds", expect=trap, log="blood trap: assert", data=["u8:6", "u8:16"], accounts=[]),
        case("refuses a 17th seed", expect=trap, log="blood trap: assert", data=["u8:6", "u8:17"], accounts=[]),
        case("refuses a seed of 33 bytes", expect=trap, log="blood trap: assert", data=["u8:7"], accounts=[]),
    ]
    a, b = [{"name": n, "owner": "program", "writable": True, "data": ["u64:42"]} for n in "ab"]
    out += [
        case("moves between two accounts", data=["u8:8"], accounts=[a, b], after={"a": {"data": ["u64:32"]}, "b": {"data": ["u64:52"]}}),
        case("refuses to move from an account to itself", expect="InvalidArgument", data=["u8:8"], accounts=[a, {"name": "a", "again": True, "writable": True}]),
        case("reads the last of 255 accounts", data=["u8:9"], return_data=u64s(123_456_789), accounts=[{"name": "own", "lamports": 123_456_789}, {"name": "to", "lamports": 10**9}]
             + [{"name": "to", "again": True}] * 252 + [{"name": "own", "again": True}]),
        case("refuses an offset that wraps around", expect=trap, log="blood trap: assert", data=["u8:10"], accounts=[]),
    ]
    good = tokens("t", "mint", "bob", 77)
    raw = "00" * 64 + (77).to_bytes(8, "little").hex()
    names = [{"name": n, "hidden": True, "lamports": RENT} for n in ("mint", "bob")]
    out += [
        case("reads a token account", data=["u8:11"], return_data=u64s(77), accounts=names + [good]),
        case("refuses a token account that is too short", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": ["zero:164"]}]),
        case("refuses a token account that is too long", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": [*good["data"], "zero:1"]}]),
        case("refuses a mint as a token account", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": ["mint:6"]}]),
        case("refuses an uninitialized token account", expect="UninitializedAccount", data=["u8:11"], accounts=names + [{**good, "data": ["0x" + raw, "zero:93"]}]),
    ]
    for n, at in [(0, 0), (3, 2), (3, 3), (32, 31), (48, 47), (63, 70), (64, 63), (65, 64), (65, 65), (80, 0), (80, 79)]:
        out.append(case(f"compares {n} bytes that differ at {at}", data=["u8:12", f"u8:{n}", f"u8:{at}"], return_data=u64s(int(at >= n)), accounts=[]))
    out.append(case("refuses an unknown op", expect="InvalidInstructionData", data=["u8:99"]))
    write("guards", out)


if __name__ == "__main__":
    for make in (arithmetic, accounts, amm, lending, vault, escrow, small, guards):
        make()
