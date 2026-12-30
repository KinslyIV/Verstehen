# Final comparison: `dev` (e35fcf90) against `combined` (94a7d2e0)

Laptop, 2026-12-30. Three rounds per block, build order alternating. All 18 launches counted
(worst slice `some avg10` 0.38). Cells are `dev / combined` medians in MB; `*` marks a row where the
three pairs do not agree on which build is higher. Raw pairs: each folder's `summary.md`.

- **PSS** is PSS + SwapPss over every process. **GPU** is DRM fdinfo resident memory, all of it in
  the window process. **RAM used** is their sum (the `exp/gpu-memory` study: 93-99% of GPU memory is
  ordinary RAM and not already in PSS).
- Each peak is that column's own highest sample, so peak PSS and GPU need not coincide.
- **Mesa-only EGL was never used.** All 9 `combined` runs logged "Keeping every EGL driver: the
  screens' drivers are ['amdgpu', 'nvidia']": two screens were connected, HDMI-A-1 on the NVIDIA GPU
  and eDP-1 on the AMD GPU. These numbers hold none of that change's saving.
- Apps run from checkouts on a headless Hyprland drawing on the AMD GPU, with the scripted model
  re-chunked by the harness (see `scripts/normal_use/README.md`).

## Findings

- **Memory:** at 4K `combined` uses 55-60 MB less RAM used when idle, about 110-140 MB less in a
  lesson, side chat, streamed reply and after GC, and 330 MB less with the PDF open (almost all GPU).
- **Where `combined` is not lower:** GPU peak while streaming in the 1080p short session (245 / 266,
  all three pairs) and in long block 2 (258 / 275). RAM used peak is lower at every 4K stage,
  but 2-30 MB higher in long block 1 (939/941, 944/947, 933/963).
- **Long growth:** both builds end about 50 MB above the first checkpoint, which runs before any
  reply, note or PDF, so most of it is features loading once. From checkpoint 3 to 5, PSS grows 3-6 MB
  in `combined` and 7-16 MB in `dev`. `combined` r2 kept 17k extra nodes (~13 MB) until the forced
  collection; the other two rounds did not.
- **First streamed text** is a little slower in `combined` in 7 of 9 pairs (one equal, one faster;
  medians +13 to +28 ms). In the long runs only the first reply of a launch differs (230 / 243 ms);
  later replies match (182 / 178 ms). A first-use cost; the part causing it was not isolated.
- **PDF open at 4K** is 29-54 ms slower in all three pairs; not at 1080p. Cause not isolated.
- **Faster in `combined`:** lesson open (all 9 pairs), startup (8 of 9), longest streaming frame gap
  in the long session (117 / 83 ms, all three).

## 4K at scale 1.5, short (the user's setup)

| stage | PSS settled | GPU settled | RAM used settled | PSS peak | GPU peak | RAM used peak |
|---|---|---|---|---|---|---|
| idle | 575 / 520 | 399 / 401\* | 974 / 919 | 578 / 523 | 401 / 401\* | 979 / 925 |
| lesson | 625 / 572 | 545 / 473 | 1169 / 1045 | 644 / 591 | 636 / 494 | 1278 / 1082 |
| side_chat | 619 / 570 | 686 / 612 | 1300 / 1180 | 620 / 571 | 705 / 625 | 1318 / 1195 |
| streamed | 628 / 582 | 554 / 491 | 1184 / 1073 | 711 / 666 | 686 / 612 | 1300 / 1183 |
| pdf_open | 697 / 649 | 831 / 549 | 1528 / 1198 | 746 / 701 | 887 / 714 | 1605 / 1417 |
| pdf_closed | 626 / 585 | 552 / 420 | 1178 / 1005 | 697 / 649 | 776 / 618 | 1470 / 1264 |
| after_forced_gc | 623 / 582 | 494 / 399 | 1117 / 980 | 626 / 585 | 552 / 420 | 1178 / 1005 |

Settled PSS by process (MB):

| stage | window | server child | renderer | helpers |
|---|---|---|---|---|
| idle | 272 / 270 | 133 / 106 | 133 / 106 | 38 / 38 |
| lesson | 274 / 272 | 133 / 106 | 178 / 155 | 38 / 38 |
| side_chat | 276 / 273 | 133 / 106 | 171 / 152 | 38 / 38\* |
| streamed | 279 / 276 | 137 / 110 | 173 / 157 | 38 / 38\* |
| pdf_open | 280 / 276\* | 137 / 110 | 245 / 223 | 37 / 38\* |
| pdf_closed | 279 / 277\* | 137 / 110 | 175 / 159 | 36 / 38\* |
| after_forced_gc | 279 / 276\* | 137 / 110 | 172 / 156 | 36 / 38\* |

Latency (ms), rounds 1 to 3:

| measure | dev | combined | medians | combined − dev per pair |
|---|---|---|---|---|
| startup | 4764, 4113, 4294 | 4624, 3572, 3636 | 4294 / 3636 | -140, -541, -658 |
| lesson_open | 685, 743, 628 | 614, 590, 607 | 685 / 607 | -71, -153, -21 |
| scroll_max_frame_gap | 100, 50, 67 | 50, 50, 67 | 67 / 50 | -50, +0, +0 |
| first_text | 379, 298, 345 | 373, 320, 409 | 345 / 373 | -6, +21, +64 |
| stream_max_frame_gap | 46, 50, 50 | 50, 50, 117 | 50 / 50 | +4, -0, +67 |
| pdf_open | 900, 956, 998 | 951, 986, 1052 | 956 / 986 | +51, +29, +54 |
| typing_median | 11, 10, 11 | 11, 11, 10 | 11 / 11 | +0, +1, -1 |
| typing_max | 57, 44, 34 | 31, 33, 28 | 44 / 31 | -26, -11, -7 |

## 1080p, long

| stage | PSS settled | GPU settled | RAM used settled | PSS peak | GPU peak | RAM used peak |
|---|---|---|---|---|---|---|
| idle | 543 / 496 | 160 / 160\* | 707 / 656 | 547 / 498 | 164 / 164 | 711 / 663 |
| checkpoint_0 | 591 / 537 | 201 / 166 | 797 / 703 | 653 / 600 | 243 / 179 | 896 / 783 |
| block_1_replies_side_chat | 617 / 571 | 201 / 154 | 817 / 725 | 706 / 665 | 275 / 281\* | 939 / 947 |
| checkpoint_1 | 611 / 558 | 234 / 171 | 845 / 732 | 639 / 598 | 258 / 187 | 893 / 779 |
| block_2_second_lesson_note | 619 / 571 | 229 / 179 | 848 / 750 | 731 / 655 | 258 / 275 | 950 / 926 |
| checkpoint_2 | 620 / 563 | 241 / 183 | 860 / 745 | 644 / 601 | 263 / 191 | 903 / 788 |
| block_3_pdf | 754 / 703 | 269 / 248 | 1022 / 951 | 758 / 711 | 309 / 254 | 1031 / 963 |
| checkpoint_3 | 633 / 576 | 307 / 232 | 943 / 809 | 733 / 684 | 330 / 259 | 1063 / 944 |
| block_4_third_lesson | 637 / 588 | 207 / 179 | 844 / 765 | 791 / 706 | 340 / 261 | 1039 / 934 |
| checkpoint_4 | 633 / 579 | 224 / 173 | 857 / 751 | 669 / 617 | 259 / 191 | 927 / 800 |
| block_5_return | 648 / 590 | 185 / 162 | 832 / 751 | 747 / 685 | 248 / 191 | 987 / 879 |
| checkpoint_5 | 640 / 579 | 204 / 172 | 846 / 752 | 670 / 614 | 228 / 184 | 897 / 796 |
| final_quiet_30s | 640 / 579 | 168 / 149 | 808 / 728 | 641 / 579 | 204 / 172 | 846 / 753 |
| after_forced_gc | 636 / 576 | 168 / 149 | 804 / 725 | 640 / 579 | 168 / 149 | 808 / 728 |

Settled PSS by process (MB):

| stage | window | server child | renderer | helpers |
|---|---|---|---|---|
| idle | 248 / 246 | 132 / 106 | 125 / 106 | 38 / 38 |
| checkpoint_0 | 251 / 248 | 133 / 106 | 170 / 145 | 38 / 38 |
| block_1_replies_side_chat | 256 / 251 | 137 / 111 | 185 / 170 | 38 / 38 |
| checkpoint_1 | 256 / 251 | 137 / 111 | 180 / 158 | 38 / 38 |
| block_2_second_lesson_note | 255 / 251 | 138 / 112 | 187 / 170 | 38 / 38 |
| checkpoint_2 | 255 / 251 | 138 / 112 | 189 / 162 | 38 / 38 |
| block_3_pdf | 257 / 253 | 138 / 112 | 322 / 301 | 38 / 38 |
| checkpoint_3 | 257 / 253 | 138 / 112 | 201 / 173 | 38 / 38 |
| block_4_third_lesson | 257 / 253 | 139 / 112 | 206 / 184 | 37 / 38 |
| checkpoint_4 | 257 / 253 | 139 / 112 | 202 / 175 | 37 / 38 |
| block_5_return | 257 / 253 | 138 / 111 | 218 / 187 | 37 / 38 |
| checkpoint_5 | 257 / 253 | 138 / 111 | 210 / 176 | 37 / 38 |
| final_quiet_30s | 257 / 253 | 138 / 111 | 210 / 176 | 37 / 38 |
| after_forced_gc | 257 / 253 | 138 / 111 | 205 / 174 | 37 / 38 |

Latency (ms), rounds 1 to 3:

| measure | dev | combined | medians | combined − dev per pair |
|---|---|---|---|---|
| startup | 4158, 3797, 3812 | 3466, 3249, 3757 | 3812 / 3466 | -692, -548, -55 |
| lesson_open | 573, 512, 565 | 523, 464, 509 | 565 / 509 | -50, -48, -56 |
| scroll_max_frame_gap | 50, 33, 33 | 50, 33, 33 | 33 / 33 | -0, +0, +0 |
| first_text | 264, 230, 229 | 278, 230, 243 | 230 / 243 | +14, -0, +13 |
| stream_max_frame_gap | 100, 117, 133 | 67, 83, 83 | 117 / 83 | -34, -33, -50 |
| pdf_open | 835, 804, 761 | 746, 799, 798 | 804 / 798 | -89, -5, +37 |
| typing_median | 12, 11, 11 | 11, 11, 11 | 11 / 11 | -0, -0, -0 |
| typing_max | 36, 38, 34 | 38, 32, 51 | 36 / 38 | +2, -6, +17 |

Growth on the untouched lesson, checkpoint 0 to 5, rounds 1 to 3:

| measure | dev | combined |
|---|---|---|
| window (MB) | +6.8, +3.5, +7.4 | +5.4, +4.4, +5.0 |
| server (MB) | +4.4, +5.4, +5.2 | +5.5, +5.1, +5.5 |
| renderer (MB) | +38.2, +36.3, +57.2 | +31.7, +40.0, +31.6 |
| helpers (MB) | +0.0, -0.9, -0.3 | +0.0, -0.0, +0.0 |
| PSS (MB) | +49.4, +44.3, +69.5 | +42.6, +49.5, +42.0 |
| gpu (MB) | +6.2, +2.5, -11.0 | +8.1, +2.1, +7.8 |
| RAM used (MB) | +55.6, +46.9, +58.5 | +50.6, +51.6, +49.8 |
| DOM nodes, checkpoint 0 | 24441, 24441, 24441 | 13331, 24744, 13331 |
| DOM nodes, checkpoint 5 | 46535, 46535, 60233 | 15221, 32301, 15221 |
| DOM nodes after forced GC | 46535, 46535, 46535 | 15221, 15221, 15221 |
| attached nodes, checkpoint 5 | 12454, 12454, 12454 | 12591, 12591, 12591 |
| JS heap growth (MB) | +8.1, +8.2, +9.5 | +8.9, +9.6, +8.9 |

## 1080p, short

| stage | PSS settled | GPU settled | RAM used settled | PSS peak | GPU peak | RAM used peak |
|---|---|---|---|---|---|---|
| idle | 546 / 493 | 163 / 158\* | 708 / 653 | 550 / 496 | 164 / 162\* | 714 / 659 |
| lesson | 600 / 546 | 210 / 164 | 810 / 710 | 620 / 564 | 240 / 183 | 853 / 742 |
| side_chat | 594 / 544 | 222 / 195 | 817 / 738 | 594 / 545 | 233 / 204 | 827 / 748 |
| streamed | 602 / 554 | 227 / 175 | 829 / 727 | 682 / 624 | 245 / 266 | 926 / 890 |
| pdf_open | 649 / 597 | 280 / 183 | 929 / 780 | 653 / 608 | 296 / 197 | 949 / 803 |
| pdf_closed | 605 / 560 | 253 / 181 | 858 / 739 | 649 / 597 | 289 / 208 | 925 / 791 |
| after_forced_gc | 602 / 556 | 208 / 173 | 810 / 726 | 605 / 559 | 208 / 173 | 813 / 732 |

Settled PSS by process (MB):

| stage | window | server child | renderer | helpers |
|---|---|---|---|---|
| idle | 250 / 244 | 132 / 106 | 125 / 107 | 38 / 38 |
| lesson | 252 / 246 | 133 / 106 | 176 / 156 | 38 / 38 |
| side_chat | 254 / 247 | 133 / 106 | 167 / 153 | 38 / 38 |
| streamed | 258 / 249 | 137 / 110 | 170 / 155 | 38 / 37\* |
| pdf_open | 259 / 249 | 137 / 110 | 215 / 196 | 38 / 37\* |
| pdf_closed | 259 / 249 | 137 / 110 | 171 / 160 | 38 / 37\* |
| after_forced_gc | 259 / 249 | 137 / 110 | 167 / 157 | 38 / 37\* |

Latency (ms), rounds 1 to 3:

| measure | dev | combined | medians | combined − dev per pair |
|---|---|---|---|---|
| startup | 4241, 4981, 3361 | 3475, 2841, 3475 | 4241 / 3475 | -766, -2140, +114 |
| lesson_open | 531, 664, 510 | 530, 477, 463 | 531 / 477 | -1, -187, -47 |
| scroll_max_frame_gap | 33, 50, 33 | 33, 33, 50 | 33 / 33 | +0, -17, +17 |
| first_text | 267, 280, 226 | 297, 286, 227 | 267 / 286 | +30, +6, +1 |
| stream_max_frame_gap | 33, 33, 53 | 67, 33, 33 | 33 / 33 | +33, +0, -20 |
| pdf_open | 831, 781, 789 | 784, 828, 776 | 789 / 784 | -47, +47, -13 |
| typing_median | 9, 9, 10 | 10, 9, 9 | 9 / 9 | +1, +1, -1 |
| typing_max | 30, 21, 23 | 23, 23, 29 | 23 / 23 | -7, +2, +6 |
