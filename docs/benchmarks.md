# How the numbers on my profile were measured

Every number on the project cards was measured or counted on **2 December 2026**. Nothing is estimated.
Where a number depends on the machine, the machine is named, so you can rerun it and compare.

## LiveNiro

| Number | How |
| --- | --- |
| **16** stacks detected | Stack files in [`src/stacks/`](https://github.com/Kairo-2081/LiveNiro/tree/main/src/stacks), not counting `custom`. |
| **22** test apps in CI | Folders in [`test/fixtures/`](https://github.com/Kairo-2081/LiveNiro/tree/main/test/fixtures), each built and recorded on every change. |
| **63 s** median build to GIF | Median duration of the 24 recording jobs in the [Self-test run on `main` at `d3e8c94`](https://github.com/Kairo-2081/LiveNiro/actions/runs/46798461973), on GitHub's standard Ubuntu runners: install, build, launch, record, encode. Fastest 41 s (Godot, tkinter), slowest 208 s (Tauri, which compiles Rust). |

## ShopNiro

| Number | How |
| --- | --- |
| **91** Lighthouse, mobile | [PageSpeed Insights](https://pagespeed.web.dev/analysis/https-shopniro-onrender-com/gs15cqugs3qg299x6e3j7x?form_factor=mobile) on the live site, after one warm-up visit so Render's free-tier cold start isn't counted. Mobile: Performance 91, Accessibility 100, Best Practices 100, SEO 92; LCP 3.3 s. Desktop: Performance 100, LCP 0.8 s. |
| **276** automated tests | `it(` and `test(` cases in `*.test.*` and `*.spec.*` files (API, unit and Playwright). |
| **98** API routes | Distinct Express route paths (`router.get/post/put/patch/delete`). |

## CSB 2.0

| Number | How |
| --- | --- |
| **100 ×4** Lighthouse, mobile | [PageSpeed Insights](https://pagespeed.web.dev/analysis/https-csb2-sg-yhv2-onrender-com/jswhlah8mbis5q4yqfqegb?form_factor=mobile), after a warm-up visit: 100 in Performance, Accessibility, Best Practices and SEO, on both mobile and desktop. |
| **0.9 s** mobile LCP | Largest Contentful Paint in the same mobile run. |
| **59** PL/pgSQL functions | Distinct function names across the SQL migrations. |

## GoCart

| Number | How |
| --- | --- |
| **58** SQL functions, **8** triggers | Distinct names in `schema.sql`. |
| **131 KB** whole app, gzipped | `vite build` output: 118.7 KB JS + 11.7 KB CSS + 0.6 KB HTML, gzipped, as the browser downloads it. |

## BookVerse

The chat server shipped in the app (`ChatServer.java`, `ClientHandler.java`), unchanged, with a small load client. Loopback on a 2-vCPU Linux VM, OpenJDK 21. Three runs, each with 50 connected members.

| Number | How |
| --- | --- |
| **0.27 ms** chat p50, 49 users | One member sends 500 timestamped messages 2 ms apart; the other 49 record when each arrives. Median 0.26–0.28 ms; p99 1.7–2.7 ms. |
| **620k/s** chat deliveries | All 50 members send 400 messages each at once; every member receives all 20,000. 1,000,000 deliveries took 1.43–1.62 s (617k–700k a second); the lowest run is shown. |
| **0 / 1M** messages lost | Every one of the 1,000,000 deliveries arrived in every run. |

## Bounce Classic

A copy of the game with a frame counter added (not committed), on a 2-vCPU Linux VM with **no GPU**: Mesa's CPU renderer at 1280×720, playing a level started through `BOUNCE_LEVEL`. Median of nine 2-second samples.

| Number | How |
| --- | --- |
| **80** levels in 8 worlds | The game's level data. |
| **97 fps** CPU only, no GPU | Level 1 with the frame cap off (`IGRAPHICS_FPS=0`). Level 75: 107 fps. |
| **60 fps** steady default cap | With the default cap, it measured 62.2 fps median and 62.1 minimum. |

## Data Structures and Algorithms

| Number | How |
| --- | --- |
| **11** topics | Top-level topic folders. |
| **0.5 µs** AVL op at 1M keys | The repo's own `AVLTree.h`, `g++ -O2`, 1,000,000 shuffled keys: insert ~510 ns, find ~420 ns, erase ~510 ns per operation (median of 3 runs). |
| **7.1k** lines of C/C++ | Lines in the `.c`, `.cpp` and `.h` files, counting duplicate copies only once. |
