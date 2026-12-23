# Benchmark results

Written by `blood-solana benchmark`; every number was measured in that run. See `../README.md` for the method.

## baseline

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Rust, inline | adds one | 43 | 43 | 8 (8 + 0) | 3528 | 324 | v0 | 282 |
| Rust, external | adds one | 50 | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 265 |
| Blood, external | adds one | 50 | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 275 |

## noop

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | does nothing | 2 | 2 | 0 (0 + 0) | 200 | 2 | v3 | 1492 |
| Bare Rust | does nothing | 2 | 2 | 0 (0 + 0) | 200 | 2 | v3 | 188 |
| Pinocchio | does nothing | 2 | 2 | 0 (0 + 0) | 200 | 2 | v3 | 208 |
| Native Rust | does nothing | 236 | 236 | 224 (96 + 128) | 7712 | 771 | v3 | 545 |
| Anchor | does nothing | 364 | 264 | 232 (104 + 128) | 30688 | 3063 | v3 | 852 |

## counter

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | adds one | 28 | 28 | 0 (0 + 0) | 496 | 34 | v3 | 1441 |
| Blood, declared checks | adds one | 29 | 29 | 0 (0 + 0) | 496 | 34 | v3 | 2524 |
| Bare Rust | adds one | 27 | 27 | 0 (0 + 0) | 504 | 35 | v3 | 173 |
| Pinocchio | adds one | 27 | 27 | 0 (0 + 0) | 504 | 35 | v3 | 160 |
| Native Rust | adds one | 283 | 283 | 224 (96 + 128) | 8216 | 828 | v3 | 474 |
| Anchor | adds one | 1039 | 919 | 520 (344 + 176) | 89736 | 8623 | v3 | 1327 |

## arithmetic

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | ten rounds | 202 | 102 | 8 (0 + 8) | 728 | 62 | v3 | 1023 |
| Blood | a thousand rounds | 8122 | 8022 | 8 (0 + 8) | 728 | 62 | v3 | 1023 |
| Bare Rust | ten rounds | 190 | 90 | 8 (8 + 0) | 1000 | 97 | v3 | 156 |
| Bare Rust | a thousand rounds | 7120 | 7020 | 8 (8 + 0) | 1000 | 97 | v3 | 156 |
| Pinocchio | ten rounds | 190 | 90 | 8 (8 + 0) | 1000 | 97 | v3 | 174 |
| Pinocchio | a thousand rounds | 7120 | 7020 | 8 (8 + 0) | 1000 | 97 | v3 | 174 |
| Pinocchio, plain checked_mul | ten rounds | 695 | 595 | 16 (16 + 0) | 872 | 82 | v3 | 179 |
| Pinocchio, plain checked_mul | a thousand rounds | 58115 | 58015 | 16 (16 + 0) | 872 | 82 | v3 | 179 |
| Native Rust | ten rounds | 718 | 618 | 56 (56 + 0) | 8560 | 874 | v3 | 484 |
| Native Rust | a thousand rounds | 57148 | 57048 | 56 (56 + 0) | 8560 | 874 | v3 | 484 |
| Anchor | ten rounds | 860 | 660 | 64 (48 + 16) | 80304 | 7527 | v3 | 1053 |
| Anchor | a thousand rounds | 57290 | 57090 | 64 (48 + 16) | 80304 | 7527 | v3 | 1053 |

## accounts

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | five accounts | 193 | 93 | 8 (0 + 8) | 456 | 33 | v3 | 1167 |
| Blood | eleven accounts | 292 | 192 | 8 (0 + 8) | 456 | 33 | v3 | 1167 |
| Bare Rust | five accounts | 181 | 81 | 8 (8 + 0) | 424 | 30 | v3 | 142 |
| Bare Rust | eleven accounts | 259 | 159 | 8 (8 + 0) | 424 | 30 | v3 | 142 |
| Pinocchio | five accounts | 181 | 81 | 8 (8 + 0) | 424 | 30 | v3 | 171 |
| Pinocchio | eleven accounts | 259 | 159 | 8 (8 + 0) | 424 | 30 | v3 | 171 |
| Native Rust | five accounts | 1234 | 1134 | 712 (104 + 608) | 11312 | 1184 | v3 | 497 |
| Native Rust | eleven accounts | 2527 | 2427 | 1432 (104 + 1328) | 11312 | 1184 | v3 | 497 |
| Anchor | five accounts | 1370 | 1170 | 720 (104 + 616) | 31616 | 3144 | v3 | 864 |
| Anchor | eleven accounts | 2652 | 2452 | 1440 (104 + 1336) | 31616 | 3144 | v3 | 864 |

## pda

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | finds the bump | 1557 | 57 | 48 (0 + 48) | 840 | 77 | v3 | 1408 |
| Blood | checks a known bump | 1562 | 62 | 72 (0 + 72) | 840 | 77 | v3 | 1408 |
| Bare Rust | finds the bump | 1544 | 44 | 32 (32 + 0) | 896 | 82 | v3 | 155 |
| Bare Rust | checks a known bump | 1554 | 54 | 80 (80 + 0) | 896 | 82 | v3 | 155 |
| Pinocchio | finds the bump | 1545 | 45 | 32 (32 + 0) | 912 | 87 | v3 | 177 |
| Pinocchio | checks a known bump | 1547 | 47 | 48 (48 + 0) | 912 | 87 | v3 | 177 |
| Native Rust | finds the bump | 1993 | 493 | 408 (160 + 248) | 8832 | 884 | v3 | 497 |
| Native Rust | checks a known bump | 1992 | 492 | 392 (144 + 248) | 8832 | 884 | v3 | 497 |
| Anchor | finds the bump | 2151 | 551 | 488 (240 + 248) | 83624 | 7860 | v3 | 1331 |
| Anchor | checks a known bump | 2170 | 570 | 544 (296 + 248) | 83624 | 7860 | v3 | 1331 |

## cpi

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1171 | 75 | 176 (0 + 176) | 992 | 83 | v3 | 998 |
| Bare Rust | transfers | 1174 | 78 | 184 (184 + 0) | 888 | 84 | v3 | 166 |
| Pinocchio | transfers | 1171 | 75 | 168 (168 + 0) | 864 | 81 | v3 | 183 |
| Native Rust | transfers | 2178 | 1072 | 952 (432 + 520) | 48336 | 4898 | v3 | 753 |
| Anchor | transfers | 2203 | 1007 | 896 (448 + 448) | 100712 | 9642 | v3 | 1448 |

## token

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1115 | 93 | 232 (0 + 232) | 1168 | 101 | v3 | 1584 |
| Bare Rust | transfers | 1122 | 100 | 248 (248 + 0) | 1096 | 106 | v3 | 196 |
| Pinocchio | transfers | 1119 | 97 | 232 (232 + 0) | 1072 | 103 | v3 | 253 |
| Native Rust | transfers | 2454 | 1411 | 1136 (424 + 712) | 13152 | 1380 | v3 | 655 |
| Anchor | transfers | 3904 | 2712 | 2072 (1384 + 688) | 100920 | 9858 | v3 | 1483 |

## token_checked

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1161 | 109 | 288 (0 + 288) | 1296 | 117 | v3 | 1028 |
| Bare Rust | transfers | 1198 | 146 | 328 (328 + 0) | 1464 | 152 | v3 | 163 |
| Pinocchio | transfers | 1177 | 125 | 312 (312 + 0) | 1296 | 131 | v3 | 171 |
| Native Rust | transfers | 2814 | 1742 | 1376 (480 + 896) | 13712 | 1450 | v3 | 502 |
| Anchor | transfers | 4433 | 3191 | 2464 (1624 + 840) | 103368 | 10149 | v3 | 1560 |

## vault

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | deposits | 2731 | 135 | 272 (24 + 248) | 2224 | 236 | v3 | 971 |
| Blood | withdraws | 1384 | 141 | 328 (32 + 296) | 2224 | 236 | v3 | 971 |
| Bare Rust | deposits | 2711 | 115 | 200 (200 + 0) | 2024 | 216 | v3 | 175 |
| Bare Rust | withdraws | 1362 | 119 | 272 (272 + 0) | 2024 | 216 | v3 | 175 |
| Pinocchio | deposits | 2711 | 115 | 248 (248 + 0) | 1912 | 209 | v3 | 197 |
| Pinocchio | withdraws | 1360 | 117 | 264 (264 + 0) | 1912 | 209 | v3 | 197 |
| Native Rust | deposits | 3740 | 1134 | 1032 (512 + 520) | 50000 | 5083 | v3 | 771 |
| Native Rust | withdraws | 3749 | 1143 | 1056 (536 + 520) | 50000 | 5083 | v3 | 771 |
| Anchor | deposits | 3852 | 1136 | 1064 (616 + 448) | 105248 | 10147 | v3 | 1382 |
| Anchor | withdraws | 3884 | 1168 | 1168 (720 + 448) | 105248 | 10147 | v3 | 1382 |

## escrow

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | settles | 3725 | 470 | 424 (72 + 352) | 4768 | 531 | v3 | 1103 |
| Blood, declared checks | settles | 3751 | 496 | 472 (128 + 344) | 4224 | 466 | v3 | 1925 |
| Bare Rust | settles | 3692 | 437 | 440 (440 + 0) | 4088 | 453 | v3 | 218 |
| Pinocchio | settles | 3688 | 433 | 432 (432 + 0) | 4112 | 456 | v3 | 260 |
| Native Rust | settles | 8922 | 4151 | 2640 (1016 + 1624) | 26880 | 2993 | v3 | 700 |
| Anchor | settles | 13177 | 8239 | 4152 (2544 + 1608) | 120144 | 12093 | v3 | 1806 |

## amm

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | small swap | 2582 | 407 | 464 (128 + 336) | 5544 | 616 | v3 | 1135 |
| Blood | large reserves | 2757 | 582 | 480 (144 + 336) | 5544 | 616 | v3 | 1135 |
| Bare Rust | small swap | 2535 | 360 | 400 (400 + 0) | 5392 | 601 | v3 | 219 |
| Bare Rust | large reserves | 2699 | 524 | 408 (408 + 0) | 5392 | 601 | v3 | 219 |
| Pinocchio | small swap | 2530 | 355 | 392 (392 + 0) | 6096 | 677 | v3 | 272 |
| Pinocchio | large reserves | 2694 | 519 | 400 (400 + 0) | 6096 | 677 | v3 | 272 |
| Native Rust | small swap | 7003 | 3397 | 2040 (744 + 1296) | 24888 | 2797 | v3 | 634 |
| Native Rust | large reserves | 7381 | 3775 | 2048 (752 + 1296) | 24888 | 2797 | v3 | 634 |
| Anchor | small swap | 10836 | 6992 | 3448 (2104 + 1344) | 117512 | 11807 | v3 | 1856 |
| Anchor | large reserves | 11214 | 7370 | 3464 (2120 + 1344) | 117512 | 11807 | v3 | 1856 |

## lending

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | a day below the kink | 789 | 579 | 80 (40 + 40) | 6376 | 717 | v3 | 1076 |
| Blood | a week above the kink | 801 | 591 | 80 (40 + 40) | 6376 | 717 | v3 | 1076 |
| Bare Rust | a day below the kink | 745 | 535 | 56 (56 + 0) | 6488 | 734 | v3 | 197 |
| Bare Rust | a week above the kink | 751 | 541 | 56 (56 + 0) | 6488 | 734 | v3 | 197 |
| Pinocchio | a day below the kink | 748 | 538 | 56 (56 + 0) | 6576 | 738 | v3 | 225 |
| Pinocchio | a week above the kink | 752 | 542 | 56 (56 + 0) | 6576 | 738 | v3 | 225 |
| Native Rust | a day below the kink | 3051 | 2841 | 488 (360 + 128) | 19184 | 2106 | v3 | 531 |
| Native Rust | a week above the kink | 3216 | 3006 | 488 (360 + 128) | 19184 | 2106 | v3 | 531 |
| Anchor | a day below the kink | 3288 | 2938 | 520 (384 + 136) | 95296 | 9215 | v3 | 1270 |
| Anchor | a week above the kink | 3454 | 3104 | 520 (384 + 136) | 95296 | 9215 | v3 | 1270 |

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
- token_checked / Anchor, `refuses an unsigned authority`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- token_checked / Anchor, `refuses short data`: answered `Custom(102)`. Anchor reports InstructionDidNotDeserialize (102)
- token_checked / Anchor, `refuses long data`: answered `ok`. Anchor accepts it: bytes after the arguments are ignored
- token_checked / Anchor, `refuses a fake token program`: answered `Custom(3008)`. Anchor reports InvalidProgramId (3008)
- token_checked / Anchor, `refuses four accounts`: answered `Custom(3005)`. Anchor reports AccountNotEnoughKeys (3005)
- vault / Native Rust, `cannot withdraw from an address on the curve`: answered `InvalidSeeds`. Refused before the call: it derives the address with the runtime's own check
- vault / Anchor, `refuses an unsigned owner`: answered `Custom(3010)`. Anchor reports AccountNotSigner (3010)
- vault / Anchor, `refuses another owner's vault`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `refuses a wrong bump`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `refuses a wrong bump for a deposit`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `refuses to deposit where nobody can withdraw`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006)
- vault / Anchor, `cannot withdraw from an address on the curve`: answered `Custom(2006)`. Anchor reports ConstraintSeeds (2006), before the call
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
