# AuctionIQ: rules for Claude

AuctionIQ is a World of Warcraft addon in plain Lua 5.1, with no libraries. It runs inside the game's
frame loop, so every millisecond it spends is a millisecond the game can't draw. Follow these rules on
every change. The README and `docs/` explain what the addon does.

## Editions and interface numbers

| Edition | TOC | `## Interface` | Notes |
|---|---|---|---|
| Retail (Midnight) | `AuctionIQ.toc` | `120105` | everything, including Concentration, quality, specializations and crafting orders |
| WoW: Forever (codename Camelot) | `AuctionIQ_Camelot.toc` | `16001` | the shared `Core`/`Data` files plus `Data/Forever`, `Screens` |

- Code that runs on both editions must check before it calls an API: `if C_Foo and C_Foo.Bar then`.
  Never assume a Retail-only API (`C_TradeSkillUI.GetRecipeSchematic`, `C_CraftingOrders`, Concentration
  currencies, `TooltipDataProcessor`) exists on Forever.
- Don't make up APIs, events or enum values. Check them on warcraft.wiki.gg for the edition you're
  targeting. If you aren't sure an API exists, guard it with a `pcall` or an existence check and say so in
  the PR.
- Every new Lua file goes in the TOC for each edition that loads it (`tests/run_tests.py` checks this).

## Performance rules

Budgets (from `docs/benchmarks.md`): one frame of interactive work is at most 8 ms worst and 4 ms p95.
Background jobs take at most 6 ms a frame and can be cancelled. Login and `/reload` have no single
frame over 16 ms.

1. **Events, not polling.** Use events through `AuctionIQ.On(event, fn)`. Don't add an `OnUpdate`
   that runs all the time. The only allowed `OnUpdate` scripts run while something is happening:
   a drag, a hover that follows the cursor, a cast bar. They're set on `OnEnter`/`OnMouseDown`/start
   and cleared on `OnLeave`/`OnMouseUp`/end.
2. **Unit events for the player only.** `UNIT_AURA`, `UNIT_SPELLCAST_*` and every other `UNIT_` event
   fire for every party, raid and nameplate unit. Register them with `AuctionIQ.OnPlayer(event, fn)`
   (or `frame:RegisterUnitEvent(event, "player")` on your own frame), never with `AuctionIQ.On`.
3. **Throttle what must repeat.** When something has to run on a timer or every frame, gate it behind an
   elapsed-time check (0.1 to 0.2 s) or `C_Timer.After`. Do only the work that changed since the last
   tick. For example, set a label when its text changes, not every frame.
4. **Coalesce bursts.** Bag, currency and crafting-order events come several per click. Mark things
   dirty and redraw once on the next frame (`C_Timer.After(0, ...)` behind a pending flag), as
   `ScanUI`'s `redraw()` does.
5. **Big work runs in the background with a budget.** Anything that loops over all recipes, all orders,
   all TSM records or all scan rows is sliced: check `debugprofilestop()` against a budget (4 ms,
   see `Ledger.FRAME_MS`, `ScanUI.ROW_BUDGET_MS`, `Orders.LIST_MS`) and continue with
   `C_Timer.After(0, step)`. Always finish at least one item a frame. Keep the last result on screen
   while the new one is worked out.
6. **No table churn in hot paths.** Hot paths are the item tooltip, event handlers for frequent events,
   `OnUpdate` scripts and each row of a redraw. In them, don't build tables, closures or strings that
   you throw away. Reuse a table with `wipe(t)`, hoist constant tables to file scope, and use numeric
   `for i = 1, #t` loops. Create frames, textures and font strings once and reuse them. Never call
   `CreateFrame` per redraw or per event.
7. **Cache lookups and invalidate them cheaply.** Lookups that scan everything, such as "which scan row
   makes this item", get an index that is rebuilt only when its inputs change (see
   `AuctionIQ.CraftAccounts`). Repeated asks for the same answer within a moment, such as the tooltip
   refreshing, reuse the last answer.
8. **Localize hot globals.** In files with hot paths, put `local pairs, ipairs, type = pairs, ipairs, type`,
   `local GetTime = GetTime` and `local wipe = wipe` at the top of the file, or locals at the top of
   the hot function.
9. **Keep SavedVariables compact.** Store running totals, day or month rollups and capped lists, not raw
   per-event logs. Every saved list needs a cap or an age limit, enforced in `AuctionIQ.Tidy`,
   `Ledger.ArchiveMonths` or `Core/Cleanup.lua`. Don't save caches; rebuild them. Don't save tables
   that came from the game's API whole; copy only the fields you need.
10. **Measure what you add.** Wrap a new costly piece of work in `AuctionIQ.Measure(name, fn, ...)`
    or `AuctionIQ.MeasureAdd(name, ms)` so it shows up in `/aiq perf`.

## Measuring

In game:

- `/aiq perf`: AuctionIQ's memory, its costliest timings since login or `/aiq perf reset`, and the game's
  add-on profiler (`C_AddOnProfiler`): recent and session average ms a frame, peak, and frames over
  1/5/10/50/100 ms. The game resets the profiler on `/reload`.
- `/aiq perf reset`, do the thing, then `/aiq perf mark <name>` and `/reload`: saves that workload's
  timings, frame times and profiler readings to `AuctionIQDB.debug.baseline[<name>]`. The last
  session's top 20 timings are always saved to `AuctionIQDB.debug.perf` at logout.
- `/aiq perf idle`: memory now and 60 s later, as KB a minute. Use it to spot leaks while standing still.
- `/aiq mem`: memory before and after a full garbage collection, and what it's made of.

Offline:

- `python3 tests/run_tests.py` and `python3 tests/forever_tests.py` (need `pip install lupa`). Both
  run on every pull request and must pass.
- `python3 tests/bench.py --quick` gives relative costs in the stubbed harness. Put before and after
  numbers in `docs/benchmarks.md` when a change is about speed.

When the user pastes `/aiq perf` output, or the saved `debug.perf`/`debug.baseline` from
`WTF/Account/<account>/SavedVariables/AuctionIQ.lua`, start from the slowest entry by its max, find the
code path that name is measured on, and fix that first.

## Workflow

- Run `/code-review` after adding a feature. It catches repeated event registrations and dead code.
- Test changes in the stub (`tests/wow_stub.lua`). If the code needs a game API the stub doesn't have,
  add it to the stub so it behaves as the game does. For example, `RegisterUnitEvent` filters by unit.
