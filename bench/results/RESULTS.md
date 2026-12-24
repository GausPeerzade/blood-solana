# Benchmark results

Written by `blood-solana benchmark`; every number was measured in that run. See `../README.md` for the method.

## baseline

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Rust, inline | adds one | 43 | 43 | 8 (8 + 0) | 3528 | 324 | v0 | 178 |
| Rust, external | adds one | 50 | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 181 |
| Blood, external | adds one | 50 | 50 | 8 (8 + 0) | 3584 | 331 | v0 | 177 |

## noop

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | does nothing | 2 | 2 | 0 (0 + 0) | 136 | 2 | v3 | 183 |
| Bare Rust | does nothing | 2 | 2 | 0 (0 + 0) | 136 | 2 | v3 | 134 |
| Pinocchio | does nothing | 2 | 2 | 0 (0 + 0) | 136 | 2 | v3 | 136 |
| Native Rust | does nothing | 236 | 236 | 224 (96 + 128) | 7712 | 771 | v3 | 370 |
| Anchor | does nothing | 364 | 264 | 232 (104 + 128) | 30688 | 3063 | v3 | 698 |

## counter

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | adds one | 26 | 26 | 0 (0 + 0) | 416 | 37 | v3 | 194 |
| Blood, declared checks | adds one | 26 | 26 | 0 (0 + 0) | 416 | 37 | v3 | 673 |
| Bare Rust | adds one | 27 | 27 | 0 (0 + 0) | 440 | 35 | v3 | 121 |
| Pinocchio | adds one | 27 | 27 | 0 (0 + 0) | 440 | 35 | v3 | 147 |
| Native Rust | adds one | 283 | 283 | 224 (96 + 128) | 8216 | 828 | v3 | 393 |
| Anchor | adds one | 1039 | 919 | 520 (344 + 176) | 89736 | 8623 | v3 | 1014 |

## arithmetic

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | ten rounds | 194 | 94 | 8 (0 + 8) | 576 | 54 | v3 | 196 |
| Blood | a thousand rounds | 7124 | 7024 | 8 (0 + 8) | 576 | 54 | v3 | 196 |
| Bare Rust | ten rounds | 190 | 90 | 8 (8 + 0) | 936 | 97 | v3 | 141 |
| Bare Rust | a thousand rounds | 7120 | 7020 | 8 (8 + 0) | 936 | 97 | v3 | 141 |
| Pinocchio | ten rounds | 190 | 90 | 8 (8 + 0) | 936 | 97 | v3 | 158 |
| Pinocchio | a thousand rounds | 7120 | 7020 | 8 (8 + 0) | 936 | 97 | v3 | 158 |
| Pinocchio, plain checked_mul | ten rounds | 695 | 595 | 16 (16 + 0) | 808 | 82 | v3 | 151 |
| Pinocchio, plain checked_mul | a thousand rounds | 58115 | 58015 | 16 (16 + 0) | 808 | 82 | v3 | 151 |
| Native Rust | ten rounds | 718 | 618 | 56 (56 + 0) | 8560 | 874 | v3 | 393 |
| Native Rust | a thousand rounds | 57148 | 57048 | 56 (56 + 0) | 8560 | 874 | v3 | 393 |
| Anchor | ten rounds | 860 | 660 | 64 (48 + 16) | 80304 | 7527 | v3 | 836 |
| Anchor | a thousand rounds | 57290 | 57090 | 64 (48 + 16) | 80304 | 7527 | v3 | 836 |

## accounts

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | five accounts | 179 | 79 | 8 (0 + 8) | 376 | 30 | v3 | 178 |
| Blood | eleven accounts | 259 | 159 | 8 (0 + 8) | 376 | 30 | v3 | 178 |
| Bare Rust | five accounts | 181 | 81 | 8 (8 + 0) | 360 | 30 | v3 | 130 |
| Bare Rust | eleven accounts | 259 | 159 | 8 (8 + 0) | 360 | 30 | v3 | 130 |
| Pinocchio | five accounts | 181 | 81 | 8 (8 + 0) | 360 | 30 | v3 | 151 |
| Pinocchio | eleven accounts | 259 | 159 | 8 (8 + 0) | 360 | 30 | v3 | 151 |
| Native Rust | five accounts | 1234 | 1134 | 712 (104 + 608) | 11312 | 1184 | v3 | 387 |
| Native Rust | eleven accounts | 2527 | 2427 | 1432 (104 + 1328) | 11312 | 1184 | v3 | 387 |
| Anchor | five accounts | 1370 | 1170 | 720 (104 + 616) | 31616 | 3144 | v3 | 647 |
| Anchor | eleven accounts | 2652 | 2452 | 1440 (104 + 1336) | 31616 | 3144 | v3 | 647 |

## pda

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | finds the bump | 1550 | 50 | 48 (0 + 48) | 768 | 73 | v3 | 224 |
| Blood | checks a known bump | 1556 | 56 | 72 (0 + 72) | 768 | 73 | v3 | 224 |
| Bare Rust | finds the bump | 1544 | 44 | 32 (32 + 0) | 896 | 82 | v3 | 142 |
| Bare Rust | checks a known bump | 1554 | 54 | 80 (80 + 0) | 896 | 82 | v3 | 142 |
| Pinocchio | finds the bump | 1545 | 45 | 32 (32 + 0) | 912 | 87 | v3 | 165 |
| Pinocchio | checks a known bump | 1547 | 47 | 48 (48 + 0) | 912 | 87 | v3 | 165 |
| Native Rust | finds the bump | 1993 | 493 | 408 (160 + 248) | 8832 | 884 | v3 | 406 |
| Native Rust | checks a known bump | 1992 | 492 | 392 (144 + 248) | 8832 | 884 | v3 | 406 |
| Anchor | finds the bump | 2151 | 551 | 488 (240 + 248) | 83624 | 7860 | v3 | 942 |
| Anchor | checks a known bump | 2170 | 570 | 544 (296 + 248) | 83624 | 7860 | v3 | 942 |

## cpi

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1150 | 54 | 128 (0 + 128) | 776 | 63 | v3 | 186 |
| Bare Rust | transfers | 1174 | 78 | 184 (184 + 0) | 824 | 84 | v3 | 144 |
| Pinocchio | transfers | 1171 | 75 | 168 (168 + 0) | 800 | 81 | v3 | 160 |
| Native Rust | transfers | 2178 | 1072 | 952 (432 + 520) | 48336 | 4898 | v3 | 604 |
| Anchor | transfers | 2203 | 1007 | 896 (448 + 448) | 100712 | 9642 | v3 | 991 |

## token

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1093 | 71 | 184 (0 + 184) | 944 | 80 | v3 | 189 |
| Bare Rust | transfers | 1122 | 100 | 248 (248 + 0) | 1032 | 106 | v3 | 152 |
| Pinocchio | transfers | 1119 | 97 | 232 (232 + 0) | 1008 | 103 | v3 | 167 |
| Native Rust | transfers | 2454 | 1411 | 1136 (424 + 712) | 13152 | 1380 | v3 | 417 |
| Anchor | transfers | 3904 | 2712 | 2072 (1384 + 688) | 100920 | 9858 | v3 | 1213 |

## token_checked

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | transfers | 1138 | 86 | 240 (0 + 240) | 1064 | 95 | v3 | 207 |
| Bare Rust | transfers | 1198 | 146 | 328 (328 + 0) | 1400 | 152 | v3 | 167 |
| Pinocchio | transfers | 1177 | 125 | 312 (312 + 0) | 1232 | 131 | v3 | 176 |
| Native Rust | transfers | 2814 | 1742 | 1376 (480 + 896) | 13712 | 1450 | v3 | 438 |
| Anchor | transfers | 4433 | 3191 | 2464 (1624 + 840) | 103368 | 10149 | v3 | 1237 |

## vault

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | deposits | 2700 | 104 | 216 (16 + 200) | 1928 | 191 | v3 | 209 |
| Blood | withdraws | 1351 | 108 | 256 (24 + 232) | 1928 | 191 | v3 | 209 |
| Bare Rust | deposits | 2711 | 115 | 200 (200 + 0) | 2024 | 216 | v3 | 161 |
| Bare Rust | withdraws | 1362 | 119 | 272 (272 + 0) | 2024 | 216 | v3 | 161 |
| Pinocchio | deposits | 2711 | 115 | 248 (248 + 0) | 1912 | 209 | v3 | 182 |
| Pinocchio | withdraws | 1360 | 117 | 264 (264 + 0) | 1912 | 209 | v3 | 182 |
| Native Rust | deposits | 3740 | 1134 | 1032 (512 + 520) | 50000 | 5083 | v3 | 611 |
| Native Rust | withdraws | 3749 | 1143 | 1056 (536 + 520) | 50000 | 5083 | v3 | 611 |
| Anchor | deposits | 3852 | 1136 | 1064 (616 + 448) | 105248 | 10147 | v3 | 1038 |
| Anchor | withdraws | 3884 | 1168 | 1168 (720 + 448) | 105248 | 10147 | v3 | 1038 |

## escrow

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | settles | 3614 | 359 | 368 (80 + 288) | 3624 | 387 | v3 | 231 |
| Blood, declared checks | settles | 3621 | 366 | 360 (80 + 280) | 3656 | 392 | v3 | 739 |
| Bare Rust | settles | 3692 | 437 | 440 (440 + 0) | 4088 | 453 | v3 | 187 |
| Pinocchio | settles | 3688 | 433 | 432 (432 + 0) | 4112 | 456 | v3 | 217 |
| Native Rust | settles | 8922 | 4151 | 2640 (1016 + 1624) | 26880 | 2993 | v3 | 550 |
| Anchor | settles | 13177 | 8239 | 4152 (2544 + 1608) | 120144 | 12093 | v3 | 1418 |

## amm

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | small swap | 2462 | 287 | 336 (64 + 272) | 4720 | 521 | v3 | 256 |
| Blood | large reserves | 2595 | 420 | 368 (96 + 272) | 4720 | 521 | v3 | 256 |
| Bare Rust | small swap | 2535 | 360 | 400 (400 + 0) | 5392 | 601 | v3 | 188 |
| Bare Rust | large reserves | 2699 | 524 | 408 (408 + 0) | 5392 | 601 | v3 | 188 |
| Pinocchio | small swap | 2530 | 355 | 392 (392 + 0) | 6096 | 677 | v3 | 221 |
| Pinocchio | large reserves | 2694 | 519 | 400 (400 + 0) | 6096 | 677 | v3 | 221 |
| Native Rust | small swap | 7003 | 3397 | 2040 (744 + 1296) | 24888 | 2797 | v3 | 514 |
| Native Rust | large reserves | 7381 | 3775 | 2048 (752 + 1296) | 24888 | 2797 | v3 | 514 |
| Anchor | small swap | 10836 | 6992 | 3448 (2104 + 1344) | 117512 | 11807 | v3 | 1386 |
| Anchor | large reserves | 11214 | 7370 | 3464 (2120 + 1344) | 117512 | 11807 | v3 | 1386 |

## lending

| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Blood | a day below the kink | 592 | 382 | 40 (32 + 8) | 4944 | 569 | v3 | 237 |
| Blood | a week above the kink | 657 | 447 | 40 (32 + 8) | 4944 | 569 | v3 | 237 |
| Bare Rust | a day below the kink | 745 | 535 | 56 (56 + 0) | 6488 | 734 | v3 | 176 |
| Bare Rust | a week above the kink | 751 | 541 | 56 (56 + 0) | 6488 | 734 | v3 | 176 |
| Pinocchio | a day below the kink | 748 | 538 | 56 (56 + 0) | 6576 | 738 | v3 | 194 |
| Pinocchio | a week above the kink | 752 | 542 | 56 (56 + 0) | 6576 | 738 | v3 | 194 |
| Native Rust | a day below the kink | 3051 | 2841 | 488 (360 + 128) | 19184 | 2106 | v3 | 434 |
| Native Rust | a week above the kink | 3216 | 3006 | 488 (360 + 128) | 19184 | 2106 | v3 | 434 |
| Anchor | a day below the kink | 3288 | 2938 | 520 (384 + 136) | 95296 | 9215 | v3 | 979 |
| Anchor | a week above the kink | 3454 | 3104 | 520 (384 + 136) | 95296 | 9215 | v3 | 979 |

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
