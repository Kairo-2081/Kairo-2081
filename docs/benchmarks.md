# Benchmarks behind the numbers on my profile

Every number on the project cards comes from a **Benchmarks** section in that project's README,
with the machine it ran on and the command that reproduces it. Measured on 2 December 2026 unless
the section says otherwise.

| Project | On the card | Full results and how to rerun them |
| --- | --- | --- |
| LiveNiro | 16 stacks · 22 test apps in CI · 63 s median build to GIF | [LiveNiro → Benchmarks](https://github.com/Kairo-2081/LiveNiro#benchmarks) · `./scripts/ci-timings.sh` |
| ShopNiro | 91 Lighthouse, mobile · 303 Node tests · 0 oversold in 20 race rounds | [ShopNiro → Benchmarks](https://github.com/Kairo-2081/ShopNiro#benchmarks) · `npm run bench:checkout` |
| CSB 2.0 | 100 ×4 Lighthouse, mobile · 0.9 s mobile LCP · 59 PL/pgSQL functions | [CSB 2.0 → Benchmarks](https://github.com/Kairo-2081/CSB2.0#benchmarks) · `./scripts/benchmark.sh` |
| GoCart | 2,981 checkouts/s on Postgres · 0 units oversold · 58 SQL functions | [GoCart → Benchmarks](https://github.com/Kairo-2081/GoCart#benchmarks) · `./bench/checkout-bench.sh` |
| BookVerse | 0.3 ms chat p50 to 49 users · 548k chat deliveries/s · 0 of 1M lost | [BookVerse → Benchmarks](https://github.com/Kairo-2081/LibraryManager#benchmarks) · `./bench/chat-bench.sh` |
| Bounce Classic | 80 levels in 8 worlds · 99.9 fps with no GPU · steady 60 fps cap | [Bounce Classic → Benchmarks](https://github.com/Kairo-2081/Bounce-Classic#benchmarks) · `./scripts/bench.sh` |
| Data Structures and Algorithms | 11 topics · AVL finds 15%+ faster than std::set · 7.1k lines | [DSA → Benchmarks](https://github.com/Kairo-2081/DataStructuresAndAlgorithms#benchmarks) · `./bench/run.sh` |

## How to read them

- **Where a range was measured, the card shows the lower end.**
  - ShopNiro shows mobile Lighthouse (91), not desktop (100).
  - BookVerse shows its slowest throughput run.
  - DSA shows the smaller of two speed-ups (15%, not 33%).
- **Lab numbers are not real users.** Lighthouse simulates a slow phone on Google's servers; the
  rest ran on a 2-thread Intel Xeon at 2.3 GHz with no GPU. A typical laptop is faster.
- **Counts are counts**, from the code: stacks, test apps, SQL functions, lines (duplicate files
  counted once).
