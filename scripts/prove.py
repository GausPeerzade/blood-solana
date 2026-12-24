#!/usr/bin/env python3
"""Asks Z3 for a counterexample to each claim below about the money formulas. `unsat` means that there is none.

These are proofs about formulas in whole numbers, not about the compiled programs. What ties the two together is
tested, not proven: `mul_div` and its relatives against exact products in sdk/sdk_tests.blood, whole programs against
Python's integers in cases.toml, and implementations against each other by `blood-solana compare`. Nothing here says
anything about accounts, signatures, the token program, or a price that is wrong.

A claim that Z3 cannot decide counts as failed, not as proven. For every group Z3 must also find numbers that meet the
assumptions, because contradictory ones would prove anything, and refute claims that are false on purpose.

Needs `z3` on the path (4.15), or Z3 set to it. The numbers are integers without a largest one, so every claim
about what fits into 64 bits is written out.
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

Z3 = os.environ.get("Z3", "z3")
SECONDS = 60
U64 = 2**64 - 1
ONE, INDEX_ONE = 10**9, 10**12


def floor(q, n, d, rest):
    """`q = floor(n / d)`, by the quotient and the rest that define it."""
    return [f"(= {n} (+ (* {q} {d}) {rest}))", f"(<= 0 {rest})", f"(< {rest} {d})", f"(<= 0 {q})"]


def ceil(q, n, d, rest):
    """`q = ceil(n / d)`, where `rest` is what was added to `n`."""
    return [f"(= (+ {n} {rest}) (* {q} {d}))", f"(<= 0 {rest})", f"(< {rest} {d})", f"(<= 0 {q})"]


def between(low, name, high):
    return [f"(<= {low} {name})", f"(<= {name} {high})"]


CLAIMS = []


def group(title, names, given, holds=(), false=()):
    """`holds` follow from `given`, and each of `false` does not. A claim may bring steps that help Z3 with products.
    Each step is a claim too, proven from `given` and the steps before it, or a false one would prove anything."""
    names = names.split()
    CLAIMS.append((title, "the assumptions contradict each other", names, given, "false", "sat"))
    for name, claim, *steps in holds:
        for n, step in enumerate(steps):
            CLAIMS.append((title, f"{name} (step {n + 1})", names, [*given, *steps[:n]], step, "unsat"))
        CLAIMS.append((title, name, names, [*given, *steps], claim, "unsat"))
    for name, claim in false:
        CLAIMS.append((title, name, names, given, claim, "sat"))


# sdk/math.blood: `wide_digit`, one digit of Knuth's algorithm D in base 2^32. `v` has its top bit set.
# (high, next) is divided by v = v1 * 2^32 + v0, and high < v. The estimate is q = high / v1.
B = 2**32
group(
    "wide_digit", "high next v v1 v0 q r true rest",
    [f"(= v (+ (* v1 {B}) v0))", *between(2**31, "v1", B - 1), *between(0, "v0", B - 1), *between(0, "next", B - 1), "(<= 0 high)", "(< high v)",
     *floor("q", "high", "v1", "r"), *floor("true", f"(+ (* high {B}) next)", "v", "rest")],
    holds=[
        ("the digit fits in 32 bits", f"(< true {B})"),
        ("the estimate is never too small", "(>= q true)"),
        ("the estimate is at most 2 too large", "(<= q (+ true 2))"),
        ("the loop's test is exact: it holds when the estimate is too large", f"(=> (and (< q {B}) (> (* q v0) (+ (* r {B}) next))) (> q true))"),
        ("and does not hold when the estimate is right", f"(=> (= q true) (<= (* q v0) (+ (* r {B}) next)))"),
    ],
    false=[("the estimate is always right", "(= q true)")],
)
group(
    "wide_digit, after one step", "high next v v1 v0 q r true rest",
    [f"(= v (+ (* v1 {B}) v0))", *between(2**31, "v1", B - 1), *between(0, "v0", B - 1), *between(0, "next", B - 1), "(<= 0 high)", "(< high v)",
     "(= high (+ (* q v1) r))", "(<= 0 q)", "(<= 0 r)", *floor("true", f"(+ (* high {B}) next)", "v", "rest")],
    holds=[
        ("once r reaches 2^32 the estimate is not too large, so the loop may stop", f"(=> (and (>= r {B}) (<= q {B})) (<= q true))"),
        ("while the test holds the estimate is too large, so a step never passes the answer", f"(=> (> (* q v0) (+ (* r {B}) next)) (> q true))"),
        ("when the test fails the estimate is not too large", f"(=> (<= (* q v0) (+ (* r {B}) next)) (<= q true))"),
    ],
    false=[("the loop could stop at r = 2^31", f"(=> (>= r {2**31}) (<= q true))")],
)

# `wide_div` for d < 2^32: long division by one digit. The dividend is n = hi * 2^64 + lo1 * 2^32 + lo0.
group(
    "wide_div by one digit", "hi lo1 lo0 d q1 r1 q0 r0",
    [*between(1, "d", B - 1), "(<= 0 hi)", "(< hi d)", *between(0, "lo1", B - 1), *between(0, "lo0", B - 1),
     *floor("q1", f"(+ (* hi {B}) lo1)", "d", "r1"), *floor("q0", f"(+ (* r1 {B}) lo0)", "d", "r0")],
    holds=[
        ("both dividends fit in 64 bits", f"(and (<= (+ (* hi {B}) lo1) {U64}) (<= (+ (* r1 {B}) lo0) {U64}))"),
        ("each digit fits in 32 bits", f"(and (< q1 {B}) (< q0 {B}))"),
        ("the digits make the exact quotient, and r0 is the rest",
         f"(= (+ (* hi {2**64}) (* lo1 {B}) lo0) (+ (* (+ (* q1 {B}) q0) d) r0))"),
    ],
    false=[("the first rest is always 0", "(= r1 0)")],
)

# `wide_div` for larger divisors: d = top * 2^32 + low is multiplied by scale = 2^32 / (top + 1), and so is the dividend.
group(
    "wide_div's scale", "d top low scale rest v hi lo",
    [f"(= d (+ (* top {B}) low))", *between(1, "top", B - 1), *between(0, "low", B - 1), *floor("scale", B, "(+ top 1)", "rest"), "(= v (* d scale))",
     *between(0, "hi", "(- d 1)"), *between(0, "lo", U64)],
    holds=[
        ("the divisor still fits in 64 bits", f"(<= v {U64})", f"(<= (* scale (+ top 1)) {B})", f"(<= v (* (- (* (+ top 1) {B}) 1) scale))"),
        ("its first digit is at least 2^31", f"(>= v {2**63})", f"(> (* scale (+ top 1)) (- {B} (+ top 1)))", f"(>= (* top scale) {2**31})", f"(>= v (* top scale {B}))"),
        ("the dividend stays below the divisor times 2^64", f"(< (* (+ (* hi {2**64}) lo) scale) (* v {2**64}))", f"(< (+ (* hi {2**64}) lo) (* d {2**64}))", "(>= scale 1)"),
    ],
    false=[("the first digit is always more than 2^31", f"(> v {2**63 + 2**32})")],
)

# `narrow_quotient`: a * b with a = q * d + r. The high part of `b` is divided first, then its last 20 bits with what was left.
group(
    "narrow_quotient", "a b d raise q r b1 b0 high1 high0 low1 low0",
    [*between(0, "a", U64), *between(0, "b", 2**44 - 1), *between(1, "d", 2**40 - 1), *between(0, "raise", "(- d 1)"), *floor("q", "a", "d", "r"),
     *floor("b1", "b", 2**20, "b0"), *floor("high1", "(* r b1)", "d", "high0"), *floor("low1", f"(+ (* high0 {2**20}) (* r b0) raise)", "d", "low0")],
    holds=[
        ("the first product fits in 64 bits", f"(<= (* r b1) {U64})", f"(<= b1 {2**24 - 1})", f"(<= (* r b1) (* {2**40} {2**24 - 1}))"),
        ("so does what is divided last", f"(<= (+ (* high0 {2**20}) (* r b0) raise) {U64})", f"(<= (* r b0) (* {2**40} {2**20}))"),
        ("the parts make the exact quotient, and low0 is the rest", f"(= (+ (* a b) raise) (+ (* (+ (* q b) (* high1 {2**20}) low1) d) low0))",
         f"(= (* a b) (+ (* q d b) (* r b)))", f"(= (* r b) (+ (* r b1 {2**20}) (* r b0)))"),
    ],
    false=[("the last rest is always 0", "(= low0 0)")],
)

# `fits`: one division tells whether a product fits.
group(
    "fits", "a b most r",
    ["(<= 0 a)", "(<= 1 b)", *floor("most", U64, "b", "r")],
    holds=[("a is at most the quotient where a * b fits, and only there", f"(= (<= a most) (<= (* a b) {U64}))", "(=> (<= a most) (<= (* a b) (* most b)))", "(=> (> a most) (>= (* a b) (* (+ most 1) b)))")],
    false=[("a factor below 2^33 always fits", f"(=> (< a {2**33}) (<= a most))")],
)

# `known_quotient`: dividing by the power of two first, then by the odd part, loses nothing. `mul_div_up_by` raises the product before.
for d in (10_000, 31_536_000, ONE, INDEX_ONE):
    power = d & -d
    group(
        f"mul_div_by {d}", "n half r1 q r2 want r3",
        ["(<= 0 n)", *floor("half", "n", power, "r1"), *floor("q", "half", d // power, "r2"), *floor("want", "n", d, "r3")],
        holds=[("dividing in two steps gives the same floor", "(= q want)")],
    )
    group(
        f"mul_div_up_by {d}", "n q r want added",
        ["(<= 0 n)", *floor("q", f"(+ n {d - 1})", d, "r"), *ceil("want", "n", d, "added")],
        holds=[("adding d - 1 before a floor is the ceiling", "(= q want)")],
        false=[("adding d would do as well", f"(<= (+ n {d}) (+ (* want {d}) {d - 1}))")],
    )

# `mul_div_by` and `mul_div_up_by` where b is at most d: the whole times of d in `a` are taken out first.
group(
    "a part of d", "a b d q r part rest up more",
    [*between(0, "a", U64), *between(1, "d", B - 1), *between(0, "b", "d"), *floor("q", "a", "d", "r"), *floor("part", "(* r b)", "d", "rest"), *floor("up", "(+ (* r b) (- d 1))", "d", "more")],
    holds=[
        ("what is divided last fits in 64 bits", f"(<= (+ (* r b) (- d 1)) {U64})", "(<= (* r b) (* (- d 1) d))"),
        ("the floor is exact", "(= (* a b) (+ (* (+ (* q b) part) d) rest))"),
        ("so is the ceiling", "(= (+ (* a b) (- d 1)) (+ (* (+ (* q b) up) d) more))"),
        ("the answer is at most a", "(<= (+ (* q b) up) a)", "(<= (* q b) (* q d))", "(<= (* r b) (* r d))", "(<= up r)"),
    ],
    false=[("the floor and the ceiling are the same", "(= part up)")],
)

# `mul_sqrt`: Newton's method for floor(sqrt(n)), from x with x^2 >= n.
group(
    "mul_sqrt", "n x q r s root",
    ["(<= 1 n)", "(<= 1 x)", *floor("q", "n", "x", "r"), "(<= 1 root)", "(<= (* root root) n)", "(< n (* (+ root 1) (+ root 1)))"],
    holds=[
        ("it stops only at or below the root", "(=> (>= q x) (<= x root))"),
        ("from above the root it does not stop", "(=> (> x root) (< q x))"),
        ("a step does not pass the root", "(=> (and (< q x) (<= 0 s) (<= (* 2 s) (- x q)) (< (- x q) (* 2 (+ s 1)))) (>= (+ q s) root))"),
        ("a step gets closer", "(=> (and (< q x) (<= 0 s) (<= (* 2 s) (- x q)) (< (- x q) (* 2 (+ s 1)))) (< (+ q s) x))"),
    ],
    false=[("one step is enough", "(=> (and (< q x) (<= 0 s) (<= (* 2 s) (- x q)) (< (- x q) (* 2 (+ s 1)))) (= (+ q s) root))")],
)

# programs/blood/amm: `swap_output`.
swap = ["(<= 1 x)", "(<= 0 y)", "(<= 0 a)", *between(0, "fee", 9_999), *floor("paid", "(* a (- 10000 fee))", 10_000, "r1"), *floor("out", "(* y paid)", "(+ x paid)", "r2")]
group(
    "swap", "x y a fee paid r1 out r2", swap,
    holds=[
        ("the fee is never negative", "(<= paid a)"),
        ("the output is less than the reserve", "(=> (>= y 1) (< out y))", "(<= paid a)"),
        ("the product of what is paid and left does not fall", "(>= (* (+ x paid) (- y out)) (* x y))"),
        ("nor does the pool's, with the fee", "(>= (* (+ x a) (- y out)) (* x y))", "(<= paid a)", "(>= (* (+ x paid) (- y out)) (* x y))", "(<= out y)"),
        ("nothing in, nothing out", "(=> (= a 0) (= out 0))"),
        ("the output fits in 64 bits", f"(=> (<= y {U64}) (<= out {U64}))", "(or (= y 0) (< out y))"),
    ],
    false=[("an output is never 0 for an input", "(=> (and (>= a 1) (>= y 1)) (>= out 1))"), ("the product stays the same", "(= (* (+ x a) (- y out)) (* x y))")],
)

# programs/blood/amm_app: `deposit` and `withdrawal`. `all` counts the 1,000 shares that nobody has.
group(
    "pool deposit", "x all most by r shares pay added",
    ["(<= 0 x)", "(<= 1 all)", "(<= 0 most)", "(<= 1 x)", *floor("by", "(* most all)", "x", "r"), "(<= 1 shares)", "(<= shares by)", *ceil("pay", "(* shares x)", "all", "added")],
    holds=[
        ("a deposit costs at most the most given", "(<= pay most)", "(<= (* shares x) (* most all))"),
        ("a deposit is not free", "(>= pay 1)"),
        ("no share is worth less after it", "(>= (* (+ x pay) all) (* x (+ all shares)))"),
        ("it costs less than one unit more than the shares are worth", "(< (- (* pay all) (* shares x)) all)"),
    ],
    false=[("a deposit uses all that was given", "(= pay most)")],
)
group(
    "pool withdrawal", "x all shares got r back",
    ["(<= 0 x)", "(<= 1001 all)", *between(1, "shares", "(- all 1000)"), *floor("got", "(* x shares)", "all", "r")],
    holds=[
        ("a withdrawal is at most the reserve", "(<= got x)"),
        ("it never empties one", "(=> (>= x 1) (< got x))"),
        ("no share left is worth less after it", "(>= (* (- x got) all) (* x (- all shares)))"),
    ],
    false=[("the shares left are worth the same", "(= (* (- x got) all) (* x (- all shares)))")],
)
group(
    "pool deposit, then withdrawal", "x all shares pay added got r",
    ["(<= 1 x)", "(<= 1 all)", "(<= 1 shares)", *ceil("pay", "(* shares x)", "all", "added"), *floor("got", "(* (+ x pay) shares)", "(+ all shares)", "r")],
    holds=[("whoever leaves at once gets no more than they paid", "(<= got pay)")],
    false=[("they get back what they paid", "(= got pay)")],
)

# programs/blood/lending_app. `index` is at least 1e12. A deposit counts one token and one share that are not there.
group(
    "debt", "s t index later owed a1 more a2 both a3",
    ["(<= 0 s)", "(<= 0 t)", f"(<= {INDEX_ONE} index)", "(<= index later)", *ceil("owed", "(* s index)", INDEX_ONE, "a1"), *ceil("more", "(* s later)", INDEX_ONE, "a2"),
     *ceil("both", "(* (+ s t) index)", INDEX_ONE, "a3")],
    holds=[
        ("a share is worth at least one token", "(<= s owed)"),
        ("debt never falls as the index grows", "(<= owed more)", "(<= (* s index) (* s later))"),
        ("more shares owe no less", "(<= owed both)", "(<= 0 (* t index))"),
    ],
    false=[("debt grows with every step of the index", "(=> (< index later) (< owed more))")],
)
group(
    "loan, then repayment", "amount index shares a1 owed a2",
    ["(<= 1 amount)", f"(<= {INDEX_ONE} index)", *ceil("shares", f"(* amount {INDEX_ONE})", "index", "a1"), *ceil("owed", "(* shares index)", INDEX_ONE, "a2")],
    holds=[
        ("a loan owes at least what was lent", "(>= owed amount)"),
        ("there are never more shares than tokens", "(<= shares amount)"),
    ],
    false=[("a loan owes exactly what was lent", "(= owed amount)")],
)
group(
    "repayment", "most index can r shares paid a1",
    ["(<= 0 most)", f"(<= {INDEX_ONE} index)", *floor("can", f"(* most {INDEX_ONE})", "index", "r"), *between(0, "shares", "can"), *ceil("paid", "(* shares index)", INDEX_ONE, "a1")],
    holds=[
        ("it costs at most the most given", "(<= paid most)", f"(<= (* shares index) (* most {INDEX_ONE}))"),
        ("and pays for the shares in full", f"(>= (* paid {INDEX_ONE}) (* shares index))"),
    ],
    false=[("it costs all that was given", "(= paid most)")],
)
group(
    "lender's deposit", "tokens all most by r shares paid a1",
    ["(<= 1 tokens)", "(<= 1 all)", "(<= 0 most)", *floor("by", "(* most all)", "tokens", "r"), "(= shares by)", "(<= 1 shares)", *ceil("paid", "(* shares tokens)", "all", "a1")],
    holds=[
        ("it costs at most the most given", "(<= paid most)", "(<= (* shares tokens) (* most all))"),
        ("no share is worth less after it", "(>= (* (+ tokens paid) all) (* tokens (+ all shares)))"),
    ],
    false=[("a deposit uses all that was given", "(= paid most)")],
)
group(
    "lender's withdrawal", "tokens all shares got r",
    ["(<= 1 tokens)", "(<= 1 all)", *between(0, "shares", "(- all 1)"), *floor("got", "(* shares tokens)", "all", "r")],
    holds=[
        ("it gets less than there is, so the token that is not there is never paid out", "(< got tokens)"),
        ("no share left is worth less after it", "(>= (* (- tokens got) all) (* tokens (- all shares)))"),
    ],
    false=[("a withdrawal is never of nothing", "(=> (>= shares 1) (>= got 1))")],
)
group(
    "lender's withdrawal, with losses that are not booked", "tokens lost all shares got r full r2",
    ["(<= 1 tokens)", *between(0, "lost", "(- tokens 1)"), "(<= 1 all)", *between(0, "shares", "(- all 1)"), *floor("got", "(* shares (- tokens lost))", "all", "r"),
     *floor("full", "(* shares tokens)", "all", "r2")],
    holds=[
        ("it gets less than what is left", "(< got (- tokens lost))"),
        ("with the losses counted, no share left is worth less after it", "(>= (* (- tokens lost got) all) (* (- tokens lost) (- all shares)))"),
        ("it never gets more than by the books", "(<= got full)", "(<= (* shares (- tokens lost)) (* shares tokens))"),
    ],
    false=[("losses always cost whoever leaves something", "(=> (and (>= lost 1) (>= shares 1)) (< got full))")],
)
group(
    "losses of loans that are counted together", "debt pays debts pay lost losses both",
    ["(<= 0 debt)", "(<= 0 pays)", "(<= 0 debts)", "(<= 0 pay)", "(= lost (ite (> debt pays) (- debt pays) 0))", "(= losses (ite (> debts pay) (- debts pay) 0))",
     "(= both (ite (> (+ debt debts) (+ pays pay)) (- (+ debt debts) (+ pays pay)) 0))"],
    holds=[
        ("the sum is never more than the losses", "(<= both (+ lost losses))"),
        ("and is exact when all of them lose, or none", "(=> (= (>= debt pays) (>= debts pay)) (= both (+ lost losses)))"),
    ],
    false=[("the sum is always exact", "(= both (+ lost losses))")],
)
group(
    "a new loan and the group where losses start", "low high even new",
    # A group is from `low` to `high`, at most a 32nd wider. `even` is what the collateral pays for, and a new loan is at most 32 of 33 parts of it.
    ["(<= 1 low)", "(<= (* 32 (- high low)) low)", "(<= low even)", "(< even high)", "(<= (* 33 new) (* 32 even))"],
    holds=[("no new loan is in that group", "(< new low)")],
    false=[("a new loan is always far below it", "(< (* 2 new) low)")],
)
group(
    "covered", "c price unit part value r1 limit r2 debt",
    ["(<= 0 c)", "(<= 1 price)", "(<= 1 unit)", *between(0, "part", ONE), *floor("value", "(* c price)", "unit", "r1"), *floor("limit", "(* value part)", ONE, "r2"), "(<= 0 debt)", "(<= debt limit)"],
    holds=[
        ("a covered loan is at most that part of the value", f"(<= (* debt {ONE}) (* value part))"),
        ("and the value is not rounded up", "(<= (* value unit) (* c price))"),
        ("so it is at most the value", "(<= debt value)", f"(<= (* value part) (* value {ONE}))"),
    ],
    false=[("a loan at the limit is always the exact part", f"(=> (= debt limit) (= (* debt {ONE}) (* value part)))")],
)
# `seizure`: a part, when the debt is worth less than all the collateral with the bonus.
group(
    "liquidation of a part", "c price unit factor value a1 all a2 paid withbonus r1 seized r2",
    ["(<= 1 c)", "(<= 1 price)", "(<= 1 unit)", f"(<= {ONE} factor)", *ceil("value", "(* c price)", "unit", "a1"), *ceil("all", f"(* value {ONE})", "factor", "a2"),
     "(<= 1 paid)", "(< paid all)", *floor("withbonus", "(* paid factor)", ONE, "r1"), *floor("seized", "(* withbonus unit)", "price", "r2")],
    holds=[
        ("the price paid with its bonus is less than all the collateral's value", "(< withbonus value)", f"(< (* paid factor) (* value {ONE}))"),
        ("so some collateral is left", "(<= seized c)", "(<= (+ withbonus 1) value)", "(<= (* (- value 1) unit) (* c price))", "(<= (* withbonus unit) (* (- value 1) unit))"),
        ("what is seized is worth at most the payment with its bonus", f"(<= (* seized price {ONE}) (* paid factor unit))",
         "(<= (* seized price) (* withbonus unit))", f"(<= (* withbonus {ONE}) (* paid factor))", f"(<= (* withbonus {ONE} unit) (* paid factor unit))"),
    ],
    false=[("a payment always gets something", "(>= seized 1)")],
)


def ask(names, given, claim):
    text = "".join(f"(declare-const {n} Int)" for n in names) + "".join(f"(assert {g})" for g in given) + f"(assert (not {claim}))(check-sat)"
    done = subprocess.run([Z3, "-in", f"-T:{SECONDS}"], input=text, capture_output=True, text=True)
    return done.stdout.strip() or done.stderr.strip()


def main():
    try:
        version = subprocess.run([Z3, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sys.exit(f"cannot run {Z3}: install Z3, or set Z3 to its path")
    print(version)
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as pool:
        answers = list(pool.map(lambda c: ask(c[2], c[3], c[4]), CLAIMS))
    wrong = 0
    for (title, name, _, _, _, expected), got in zip(CLAIMS, answers):
        good = got == expected
        wrong += not good
        word = {"unsat": "proven ", "sat": "refuted"}[expected] if good else "FAIL   "
        print(f"{word} {title}: {name}" + ("" if good else f" (z3 says {got}, expected {expected})"))
    proven = sum(c[5] == "unsat" for c in CLAIMS)
    print(f"{proven} claims to prove and {len(CLAIMS) - proven} to refute, {wrong} failed")
    return wrong != 0


if __name__ == "__main__":
    sys.exit(main())
