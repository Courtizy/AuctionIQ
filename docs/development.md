# Development

[Back to the README](../README.md)

Plain Lua, no libraries. The folders follow the tabs: `Dashboard` (the Overview tab); `Crafting` with `Craft` (advisor,
scans, specializations) and `Queue` (queue, work orders, shopping, cooldowns); and `Accounting` (statements,
ledger, craft results, performance) with `Markets` (trends, risk, posting, groups and stock targets). `Core` (startup,
settings, theme, windows, cleanup, where each view is filed) and `Data` (prices, TSM ledger, forecasts,
statistics) sit underneath them. `Crafting/Specs` holds each profession's specialization data (and
Enchanting's scrolls), which the craft advisor reads for your stats. Each file is a function that builds
its tables, run the first time `AuctionIQ.Spec.Data` asks for that profession, so a character only builds
the trees of the professions it opens.

**Specialization data:** `Crafting/Specs/<Profession>.lua` (specialization nodes, perks and the recipes
each one applies to, for all eight Midnight crafting professions) are built by `tools/build_specs.py`
from Blizzard's own game tables (DB2), as [wago.tools](https://wago.tools) publishes them. It downloads
the tables it reads into `tools/db2/` (not kept in git). `Data/ConcentrationCurves.lua` and
`Crafting/Specs/EnchantScrolls.lua` are built by `tools/build_crafting_data.py` from the same tables
(`CraftingData`, `CraftingDifficulty` and `CurvePoint` for the curves, `CraftingDataEnchantQuality`
for the scrolls). Refresh both after a patch (add `--offline` to rebuild from the saved tables). The
game's API can't stand in for these: it reports your stats at your current ranks, but not which perks
add Multicraft items or Resourcefulness savings to which recipe, or an enchant's scroll item.

**Tests:** `python3 tests/run_tests.py` (needs `pip install lupa`) runs the addon in a stubbed WoW
environment, on every pull request.

**Benchmarks:** `python3 tests/bench.py --quick` times scans, the advisor, the ledger and the Overview
in the same harness (relative costs, not in-game frame times). TSM's records are read through a
time-ordered view kept until they change (`Ledger.ByTime`, `Ledger.From`), so a range reads only the
records in it. Login's warm-up (`Ledger.WarmAll`) parses them, orders them, builds the day archive,
each item's sell-through stats (`Ledger.StatsJob`), when each item sells over 30 days
(`Ledger.SaleTimesJob`) and the indexes a few milliseconds a frame, so the Overview's first open finds
them ready. Each is kept until TSM's records change or a record it counted ages out of its window. Stock
targets read only the last two weeks of the time-ordered sales, and the Overview's Next moves list looks up
each item's best scan row from one index per refresh. Background work aims for 4 ms a frame
(`Ledger.FRAME_MS`), so that with the check between steps and the collector catching up it stays near
the 6 ms a frame it may take; the parse reuses one table for each line's fields to leave less garbage.

**Releases:** tagging `v*` builds a release with the BigWigs packager.

**Look:** the colours, fonts, icons and layout rules every page follows are in [theme.md](theme.md).
