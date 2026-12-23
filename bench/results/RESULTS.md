# Benchmark results

Written by `blood-solana benchmark`; every number was measured in that run. See `../README.md` for the method.

## baseline

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Rust, inline | adds one | 43 | 8 (8 + 0) | 3528 | 324 | v0 | 164 |
| Rust, external | adds one | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 165 |
| Blood, external | adds one | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 166 |

## noop

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | does nothing | 2 | 0 (0 + 0) | 624 | 2 | v3 | 632 |
| Pinocchio | does nothing | 2 | 0 (0 + 0) | 544 | 2 | v3 | 128 |
| Native Rust | does nothing | 236 | 224 (96 + 128) | 8064 | 771 | v3 | 348 |
| Anchor | does nothing | 364 | 232 (104 + 128) | 31040 | 3063 | v3 | 680 |

## counter

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | adds one | 29 | 0 (0 + 0) | 1504 | 90 | v3 | 610 |
| Pinocchio | adds one | 27 | 0 (0 + 0) | 848 | 35 | v3 | 140 |
| Native Rust | adds one | 283 | 224 (96 + 128) | 8568 | 828 | v3 | 390 |
| Anchor | adds one | 1039 | 520 (344 + 176) | 90104 | 8623 | v3 | 1002 |

## arithmetic

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | ten rounds | 205 | 8 (0 + 8) | 1944 | 144 | v3 | 648 |
| Blood | a thousand rounds | 8125 | 8 (0 + 8) | 1944 | 144 | v3 | 648 |
| Pinocchio | ten rounds | 190 | 8 (8 + 0) | 1344 | 97 | v3 | 151 |
| Pinocchio | a thousand rounds | 7120 | 8 (8 + 0) | 1344 | 97 | v3 | 151 |
| Pinocchio, plain checked_mul | ten rounds | 695 | 16 (16 + 0) | 1216 | 82 | v3 | 135 |
| Pinocchio, plain checked_mul | a thousand rounds | 58115 | 16 (16 + 0) | 1216 | 82 | v3 | 135 |
| Native Rust | ten rounds | 718 | 56 (56 + 0) | 8912 | 874 | v3 | 349 |
| Native Rust | a thousand rounds | 57148 | 56 (56 + 0) | 8912 | 874 | v3 | 349 |
| Anchor | ten rounds | 860 | 64 (48 + 16) | 80656 | 7527 | v3 | 795 |
| Anchor | a thousand rounds | 57290 | 64 (48 + 16) | 80656 | 7527 | v3 | 795 |

## accounts

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | five accounts | 192 | 8 (0 + 8) | 872 | 32 | v3 | 663 |
| Blood | eleven accounts | 291 | 8 (0 + 8) | 872 | 32 | v3 | 663 |
| Pinocchio | five accounts | 181 | 8 (8 + 0) | 768 | 30 | v3 | 153 |
| Pinocchio | eleven accounts | 259 | 8 (8 + 0) | 768 | 30 | v3 | 153 |
| Native Rust | five accounts | 1234 | 712 (104 + 608) | 11672 | 1184 | v3 | 416 |
| Native Rust | eleven accounts | 2527 | 1432 (104 + 1328) | 11672 | 1184 | v3 | 416 |
| Anchor | five accounts | 1370 | 720 (104 + 616) | 31976 | 3144 | v3 | 650 |
| Anchor | eleven accounts | 2652 | 1440 (104 + 1336) | 31976 | 3144 | v3 | 650 |

## pda

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | finds the bump | 1586 | 56 (8 + 48) | 2424 | 173 | v3 | 674 |
| Blood | checks a known bump | 1596 | 80 (8 + 72) | 2424 | 173 | v3 | 674 |
| Pinocchio | finds the bump | 1545 | 32 (32 + 0) | 1256 | 87 | v3 | 145 |
| Pinocchio | checks a known bump | 1547 | 48 (48 + 0) | 1256 | 87 | v3 | 145 |
| Native Rust | finds the bump | 1993 | 408 (160 + 248) | 9192 | 884 | v3 | 370 |
| Native Rust | checks a known bump | 1992 | 392 (144 + 248) | 9192 | 884 | v3 | 370 |
| Anchor | finds the bump | 2151 | 488 (240 + 248) | 84000 | 7860 | v3 | 840 |
| Anchor | checks a known bump | 2170 | 544 (296 + 248) | 84000 | 7860 | v3 | 840 |

## cpi

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1192 | 208 (0 + 208) | 2136 | 159 | v3 | 688 |
| Pinocchio | transfers | 1171 | 168 (168 + 0) | 1208 | 81 | v3 | 175 |
| Native Rust | transfers | 2178 | 952 (432 + 520) | 48696 | 4898 | v3 | 705 |
| Anchor | transfers | 2203 | 896 (448 + 448) | 101072 | 9642 | v3 | 1069 |

## token

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1144 | 280 (0 + 280) | 2368 | 184 | v3 | 799 |
| Pinocchio | transfers | 1119 | 232 (232 + 0) | 1416 | 103 | v3 | 165 |
| Native Rust | transfers | 2454 | 1136 (424 + 712) | 13504 | 1380 | v3 | 448 |
| Anchor | transfers | 3904 | 2072 (1384 + 688) | 101280 | 9858 | v3 | 1283 |

## vault

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | deposits | 2796 | 360 (80 + 280) | 3584 | 313 | v3 | 740 |
| Blood | withdraws | 2801 | 376 (80 + 296) | 3584 | 313 | v3 | 740 |
| Pinocchio | deposits | 2709 | 224 (224 + 0) | 2048 | 187 | v3 | 179 |
| Pinocchio | withdraws | 2712 | 240 (240 + 0) | 2048 | 187 | v3 | 179 |
| Native Rust | deposits | 3740 | 1032 (512 + 520) | 50368 | 5083 | v3 | 634 |
| Native Rust | withdraws | 3749 | 1056 (536 + 520) | 50368 | 5083 | v3 | 634 |
| Anchor | deposits | 3852 | 1064 (616 + 448) | 105616 | 10147 | v3 | 1004 |
| Anchor | withdraws | 3884 | 1168 (720 + 448) | 105616 | 10147 | v3 | 1004 |

## escrow

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | settles | 5290 | 504 (136 + 368) | 6872 | 690 | v3 | 844 |
| Pinocchio | settles | 5037 | 400 (400 + 0) | 4392 | 452 | v3 | 201 |
| Native Rust | settles | 8922 | 2640 (1016 + 1624) | 27248 | 2993 | v3 | 600 |
| Anchor | settles | 13177 | 4152 (2544 + 1608) | 120528 | 12093 | v3 | 1638 |

## amm

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | small swap | 4038 | 504 (152 + 352) | 7168 | 728 | v3 | 808 |
| Blood | large reserves | 4229 | 504 (152 + 352) | 7168 | 728 | v3 | 808 |
| Pinocchio | small swap | 3895 | 360 (360 + 0) | 6400 | 673 | v3 | 235 |
| Pinocchio | large reserves | 4059 | 368 (368 + 0) | 6400 | 673 | v3 | 235 |
| Native Rust | small swap | 7003 | 2040 (744 + 1296) | 25248 | 2797 | v3 | 533 |
| Native Rust | large reserves | 7381 | 2048 (752 + 1296) | 25248 | 2797 | v3 | 533 |
| Anchor | small swap | 10836 | 3448 (2104 + 1344) | 117880 | 11807 | v3 | 1512 |
| Anchor | large reserves | 11214 | 3464 (2120 + 1344) | 117880 | 11807 | v3 | 1512 |

## lending

| Implementation | Case | CU | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|
| Blood | a day below the kink | 910 | 104 (64 + 40) | 7432 | 752 | v3 | 840 |
| Blood | a week above the kink | 920 | 104 (64 + 40) | 7432 | 752 | v3 | 840 |
| Pinocchio | a day below the kink | 748 | 56 (56 + 0) | 6944 | 738 | v3 | 208 |
| Pinocchio | a week above the kink | 752 | 56 (56 + 0) | 6944 | 738 | v3 | 208 |
| Native Rust | a day below the kink | 3051 | 488 (360 + 128) | 19536 | 2106 | v3 | 455 |
| Native Rust | a week above the kink | 3216 | 488 (360 + 128) | 19536 | 2106 | v3 | 455 |
| Anchor | a day below the kink | 3288 | 520 (384 + 136) | 95672 | 9215 | v3 | 1015 |
| Anchor | a week above the kink | 3454 | 520 (384 + 136) | 95672 | 9215 | v3 | 1015 |

## Cases an implementation answers differently

- counter / Anchor, `refuses an account of another program`: answered `Custom(3007)`. Anchor reports AccountOwnedByWrongProgram (3007)
- counter / Anchor, `refuses a read-only account`: answered `Custom(2000)`. Anchor reports ConstraintMut (2000)
- counter / Anchor, `refuses a short account`: answered `Custom(3003)`. Anchor reports AccountDidNotDeserialize (3003)
- counter / Anchor, `refuses an empty account`: answered `Custom(3003)`. Anchor reports AccountDidNotDeserialize (3003)
- counter / Anchor, `refuses no accounts`: answered `Custom(3005)`. Anchor reports AccountNotEnoughKeys (3005)
- arithmetic / Anchor, `short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- arithmetic / Anchor, `long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- pda / Anchor, `refuses another address`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- pda / Anchor, `refuses a wrong bump`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- pda / Anchor, `refuses an unknown mode`: answered `Custom(101)`. Anchor reports InstructionFallbackNotFound (101)
- pda / Anchor, `refuses no data`: answered `Custom(101)`. Anchor reports InstructionFallbackNotFound (101)
- pda / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- pda / Anchor, `refuses one account`: answered `Custom(3005)`. Anchor reports AccountNotEnoughKeys (3005)
- cpi / Anchor, `refuses an unsigned payer`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- cpi / Anchor, `refuses a fake system program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- cpi / Anchor, `refuses short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- token / Anchor, `refuses an unsigned authority`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- token / Anchor, `refuses short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- token / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- token / Anchor, `refuses a fake token program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- vault / Anchor, `refuses an unsigned owner`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- vault / Anchor, `refuses another owner's vault`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `refuses a wrong bump`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `refuses an unknown action`: answered `Custom(101)`. Anchor reports InstructionFallbackNotFound (101)
- vault / Anchor, `refuses a fake system program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- vault / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- escrow / Anchor, `refuses an unsigned taker`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- escrow / Anchor, `refuses a forged escrow`: answered `Custom(3007)`. Anchor reports AccountOwnedByWrongProgram (3007)
- escrow / Anchor, `refuses a payment to someone else`: answered `Custom(2015)`. Anchor reports ConstraintTokenOwner (2015)
- escrow / Anchor, `refuses a payment in another mint`: answered `Custom(2014)`. Anchor reports ConstraintTokenMint (2014)
- escrow / Anchor, `refuses a vault of another escrow`: answered `Custom(2015)`. Anchor reports ConstraintTokenOwner (2015)
- escrow / Anchor, `refuses a vault of another mint`: answered `Custom(2014)`. Anchor reports ConstraintTokenMint (2014)
- escrow / Anchor, `refuses the wrong maker`: answered `Custom(2001)`. Anchor reports ConstraintHasOne (2001)
- escrow / Anchor, `refuses a wrong bump`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- escrow / Anchor, `refuses a fake token program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- escrow / Anchor, `refuses no data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- escrow / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- escrow / Anchor, `refuses to pay the maker from the maker's account`: answered `Custom(2040)`. Anchor reports ConstraintDuplicateMutableAccount (2040)
- amm / Anchor, `refuses an unsigned user`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- amm / Anchor, `refuses a forged pool`: answered `Custom(3007)`. Anchor reports AccountOwnedByWrongProgram (3007)
- amm / Anchor, `refuses a pool at another address`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- amm / Anchor, `refuses a fake token program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- amm / Anchor, `refuses short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- amm / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- amm / Anchor, `refuses a vault the token program does not own`: answered `Custom(3007)`. Anchor reports AccountOwnedByWrongProgram (3007)
- lending / Anchor, `refuses a forged reserve`: answered `Custom(3007)`. Anchor reports AccountOwnedByWrongProgram (3007)
- lending / Anchor, `refuses a read-only reserve`: answered `Custom(2000)`. Anchor reports ConstraintMut (2000)
- lending / Anchor, `refuses short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
