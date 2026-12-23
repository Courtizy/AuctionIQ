# Development

[Back to the README](../README.md)

Plain Lua, no libraries. The folders follow the tabs: `Dashboard` (the Overview tab); `Crafting` with `Craft` (advisor,
scans, specializations) and `Queue` (queue, work orders, shopping, cooldowns); and `Accounting` (statements,
ledger, craft results, performance) with `Markets` (trends, risk, posting, groups and stock targets). `Core` (startup,
settings, theme, windows, cleanup, where each view is filed) and `Data` (prices, TSM ledger, forecasts,
statistics) sit underneath them. `Crafting/Specs` holds the little specialization data the game can't
give at run time (and Enchanting's scrolls). Each file is a function that builds its tables, run the
first time `AuctionIQ.Spec.Data` asks for that profession.

**Specialization data:** the game reports the tree itself (`C_ProfSpecs`: paths, ranks, perks and the
rank each perk unlocks at) and a recipe's skill, stat ratings and Concentration cost at your ranks
(`GetCraftingOperationInfo`), so AuctionIQ reads those live. The Concentration cut your perks give is
worked out from the game's cost against the plain curve (`Spec.ConcReduce`). What the game doesn't
say is which perks add Multicraft items, Resourcefulness savings or Ingenuity refund to which recipe:
`Crafting/Specs/<Profession>.lua` ships just that (about 12 KB for all professions; Blacksmithing has
none). `tools/build_specs.py` builds them from Blizzard's own game tables (DB2), as
[wago.tools](https://wago.tools) publishes them, downloading the tables it reads into `tools/db2/` (not
kept in git). `Data/ConcentrationCurves.lua` and `Crafting/Specs/EnchantScrolls.lua` (an enchant's
scroll item per quality, which the game gives no other way) are built by `tools/build_crafting_data.py`
from the same tables. Refresh both after a patch (add `--offline` to rebuild from the saved tables).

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
