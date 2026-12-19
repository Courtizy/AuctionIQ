import math
"""Loads the addon in a stubbed WoW environment (lupa) and checks its behaviour.
Run: python3 tests/run_tests.py   (needs `pip install lupa`)"""
import re
import sys
from pathlib import Path

try:
    from lupa.lua51 import LuaRuntime  # WoW runs Lua 5.1: test on the same language
except ImportError:
    from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
files = [l.strip().replace("\\", "/") for l in (ROOT / "AuctionIQ.toc").read_text().splitlines() if l.strip().endswith(".lua")]
L = LuaRuntime(unpack_returned_tuples=True)
L.execute((ROOT / "tests" / "wow_stub.lua").read_text())
# the profession data addons (Professions/AuctionIQ_*), loaded on demand through C_AddOns.LoadAddOn
_af = {}
for _d in sorted((ROOT / "Professions").glob("AuctionIQ_*")):
    _fs = [l.strip() for l in (_d / (_d.name + ".toc")).read_text().splitlines() if l.strip().endswith(".lua")]
    _af[_d.name] = L.table_from([L.table_from([_f, (_d / _f).read_text()]) for _f in _fs])
L.globals().STUB.addonFiles = L.table_from(_af)
ns = L.table()
for f in files:
    chunk = L.eval("function(src, name) return assert(loadstring and loadstring(src, name) or load(src, name)) end")((ROOT / f).read_text(), f)
    chunk("AuctionIQ", ns)

fails = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)

run = L.execute
run('STUB.Fire("ADDON_LOADED", "AuctionIQ"); STUB.Fire("PLAYER_LOGIN")')
AuctionIQ = L.globals().AuctionIQ
AuctionIQ.ScanUI.ROW_AGE = -1
AuctionIQ.ScanUI.background = False # every row worked out in the redraw itself (its own tests turn this on)
AuctionIQ.AdvisorUI.KNOWN_AGE = -1 # tests change the stubs between clicks: work each recipe out again
AuctionIQ.Prices.background = False # sales added up at once, not over the next frames
AuctionIQ.AdvisorUI.GEAR_AGE = -1
AuctionIQ.db.settings.presetsAuto = False # presets are worked out on purpose in their tests, not in the background
AuctionIQ.Orders.MAX_AGE = -1 # tests change the stubs without the game's events: work every order out each time
AuctionIQ.Market.background = False # the market views work their list out at once, not over the next frames
me = AuctionIQ.db.characters["Seyko-Emerald Dream"]
check("gold recorded at login", me.gold == 1234567)

fm = lambda c: AuctionIQ.FormatMoney(c, True)
COINS = {"Gold": "g", "Silver": "s", "Copper": "c"}
def letters(t): return re.sub(r"\|TInterface\\MoneyFrame\\UI-(Gold|Silver|Copper)Icon[^|]*\|t", lambda m: COINS[m.group(1)], t)
check("money format", (fm(123456789), fm(125000), fm(5000), fm(50), fm(-20000)) == ("12,345g", "12g 50s", "50s", "50c", "-2g"))

check("aiqvalue falls back to the formula when the custom source is missing", AuctionIQ.Prices.Get("aiqvalue", "i:100") == 5000000)
check("craft profit = value after cut - crafting cost", AuctionIQ.Prices.CraftProfit("i:100") == 5000000 * 0.95 - 1000000)
check("no price for unknown item", AuctionIQ.Prices.Get("aiqvalue", "i:7") is None)

run('STUB.tooltipLink = "|cff|Hitem:100::|h[Potion]|h|r"; GameTooltip.lines = {}; STUB.tooltipFn(GameTooltip)')
short0 = [letters(l) for l in L.globals().GameTooltip.lines.values()]
check("tooltip, short by default: sells for after the cut, TSM's crafting cost and the profit between them, the rest on Shift",
      [re.sub(r"\|c\w{8}|\|r", "", x) for x in short0] == ["AuctionIQ=Shift: breakdown", "Sells for, after cut=475g", "TSM crafting cost=100g", "Profit each=+375g"])
run('STUB.shift = true; GameTooltip.lines = {}; STUB.tooltipFn(GameTooltip); STUB.shift = false')
lines = [letters(l) for l in L.globals().GameTooltip.lines.values()]
check("money shows coin icons by default", "UI-GoldIcon" in AuctionIQ.FormatMoney(125000) and "UI-SilverIcon" in AuctionIQ.FormatMoney(125000))
run('AuctionIQ.db.settings.coins = false')
check("/ch coins setting gives g/s/c text", AuctionIQ.FormatMoney(125000) == "12g 50s")
run('AuctionIQ.db.settings.coins = true')
check("tooltip, Shift on an item the scan hasn't made: the same lines, no breakdown",
      [re.sub(r"\|c\w{8}|\|r", "", x) for x in lines] == ["AuctionIQ=", "Sells for, after cut=475g", "TSM crafting cost=100g", "Profit each=+375g"])
run('AuctionIQ.db.settings.tooltip = false; GameTooltip.lines = {}; STUB.tooltipFn(GameTooltip)')
check("tooltip can be turned off", len(list(L.globals().GameTooltip.lines.values())) == 0)

run('STUB.Fire("TRADE_SKILL_SHOW"); STUB.Fire("TRADE_SKILL_LIST_UPDATE"); STUB.RunTimers(); STUB.RunTimers()')
p = me.professions[2906]
check("profession and Concentration recorded", p is not None and p.conc == 400 and p.concMax == 1000)
crafts = list(p.crafts.values())
check("best crafts: learned, priced, top quality only", len(crafts) == 1 and crafts[0].name == "Phoenix Oil" and crafts[0].itemID == 100)

run('STUB.now = STUB.now + 24 * 3600')  # a day later
check("Concentration refills about 250 a day", AuctionIQ.ConcentrationNow(p)[0] == 650)
run('STUB.now = STUB.now + 48 * 3600')  # two more days
check("Concentration stops at its cap", AuctionIQ.ConcentrationNow(p)[0] == 1000)

run('SlashCmdList.AUCTIONIQ("")')
check("/ch opens the window", AuctionIQ.UI.IsShown())
run('SlashCmdList.AUCTIONIQ("")')
check("/ch again closes it", not AuctionIQ.UI.IsShown())

btn = AuctionIQ.CreateMinimapButton()
check("minimap button made at login", btn is not None and btn.shown)
run('AuctionIQ.CreateMinimapButton().scripts.OnClick()')
check("minimap button opens the window", AuctionIQ.UI.IsShown())
run('local b = AuctionIQ.CreateMinimapButton(); b.scripts.OnDragStart(b); b.scripts.OnUpdate(b)')
check("dragging moves it round the minimap", abs(AuctionIQ.db.settings.minimap.angle) < 0.001 and btn.point[4] == 75)
run('SlashCmdList.AUCTIONIQ("minimap")')
run("STUB.shown = AuctionIQ.UI.IsShown and AuctionIQ.UI.IsShown(); STUB.printed = {}; STUB.oldPrint = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end; SlashCmdList.AUCTIONIQ('shatter'); AuctionIQ.Print = STUB.oldPrint")
check("/aiq shatter lists what Shatter can take, without opening the main window", any("Shatter can take" in str(t) for t in L.globals().STUB.printed.values()))
check("/aiq minimap hides it", not btn.shown)

# icons: white line icons tinted in the label, theme colour when active and grey otherwise
run('if not AuctionIQ.UI.IsShown() then AuctionIQ.UI.Toggle() end; AuctionIQ.UI.Go("today")')
tabs = AuctionIQ.UI.Buttons()
check("tab icons: Overview uses the trend panel icon, tinted blue when active", "Media\\Tab-Dashboard:14:14:0:0:64:64:0:64:0:64:63:199:235|t Overview" in tabs.today.label)
check("tab icons: inactive tabs are grey", ":163:163:171|t Crafting" in tabs.operations.label and ":163:163:171|t Accounting" in tabs.ledger.label)
check("tab icons: Settings is the gear alone", "Tab-Settings" in tabs.settings.label and "Settings" not in tabs.settings.label.split("|t")[-1])
run('AuctionIQ.UI.Go("operations")')
check("tab icons: the active tab follows the page", "Media\\Tab-Operations:14:14:0:0:64:64:0:64:0:64:63:199:235|t Crafting" in tabs.operations.label and ":163:163:171|t Overview" in tabs.today.label)
glyph = btn.glyph
check("minimap: AIQ monogram, A in white and IQ in the theme colour, no bar on top",
      glyph.t.endswith("A|r|cff3fc7ebIQ|r") and L.eval("rawget(AuctionIQMinimapButton, 'rule')") is None)

res = AuctionIQ.Advisor.Analyze(10)
rows = list(AuctionIQ.AdvisorUI.Render(res).values())
check("advisor: cheapest reagents for each quality", rows[0].startswith("Q1 plain cost=670000 profit=280000") and rows[2].startswith("Q2 plain cost=2120000 profit=730000"))
check("advisor: best profit without Concentration is Q2", "BEST" in rows[2] and "BEST" not in rows[0].replace("BESTCONC", ""))
check("advisor: Concentration value = profit / Concentration cost", "Q2 conc80" in rows[1] and "pp=27250" in rows[1] and rows[1].endswith("BESTCONC"))
check("advisor: no Concentration row when the quality is already top", len(rows) == 3)
check("advisor: picks the cheaper skill first", AuctionIQ.Advisor.PicksText(res, res.best.picks).count("Q2") == 2)
def plain(t): return re.sub(r"\|c\w{8}|\|r", "", letters(str(t)))
best = res.best
rl = [(plain(l[1]).strip(), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, best, 3).values()]
check("reagent hover reads like a statement: each reagent at its price, as gold out, then the total",
      ("4x item 202 Q2 @ 15g", "-60g") in rl and ("2x item 205 @ 1g", "-2g") in rl and ("Total", "-212g") in rl
      and any("estimate" in l[1] for l in rl))
sl = [(plain(l[1]), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, best, 4).values()]
check("sell hover shows realm and region prices", ("   MV  Market Value, realm", "300g") in sl and ("   Lowest listing, realm", "none") in sl and ("After 5% auction cut", "285g") in sl)
pl = [(plain(l[1]).strip(), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, best, 5).values()]
check("profit hover reads like a statement: revenue, costs, profit, return", ("Revenue", "average per craft") in pl and ("Reagents", "-212g") in pl and ("Profit", "73g") in pl and ("Return on cost  profit / reagents", "34%") in pl)
# Expected proceeds: the source in the notes, and rows posting would skip
check("advisor: the proceeds column is called Expected proceeds", "TSM price (aiqvalue) after the 5% cut" in plain(AuctionIQ.AdvisorUI.SourceLine(res)))
run("""STUB.oldGP = AuctionIQ.Groups.Prices
AuctionIQ.Groups.Prices = function(id) return { min = 4000000, post = true, op = "Crafted", priceReset = "none" } end""")
AuctionIQ.AdvisorUI.Render(res)
pls = [plain(x) for x in AuctionIQ.AdvisorUI.PostLines(res).values()]
check("advisor: a row below its operation's min says posting would skip it",
      any("Below posting minimum (Crafted min 400g): posting would skip it" in x for x in pls) and len(pls) == len(set(r.quality for r in res.rows.values())))
run("AuctionIQ.Groups.Prices = function() return { min = 1, post = true, op = 'Crafted', priceReset = 'none' } end")
AuctionIQ.AdvisorUI.Render(res)
check("advisor: nothing flagged when every row clears the min", len(list(AuctionIQ.AdvisorUI.PostLines(res).values())) == 0)
run("AuctionIQ.Groups.Prices = STUB.oldGP")
mx = AuctionIQ.Advisor.MaxCraftable(res, best)
check("max craftable is limited by the scarcest reagent", mx[0] == 1)  # 3 of item 205 at 2 each
mq = AuctionIQ.Advisor.MaxCraftable(res, res.rows[2], 50)
check("with Concentration it is limited by points too", res.rows[2].concentration == 80 and mq[0] == 0)
ml = [(plain(l[1]), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, best, 7).values()]
check("max hover lists have and need", ("item 204 Q2", "12 have, 5 each") in ml)
run('AuctionIQ.db.settings.advisor.hide = false; STUB.Fire("TRADE_SKILL_SHOW")')
check("two windows: the profession window brings up the Craft window, not a separate advisor", AuctionIQ.ScanUI.IsShown() and not AuctionIQ.AdvisorUI.IsShown())
col = L.eval('function(x) local f = { GetLeft = function() return 0 end, GetEffectiveScale = function() return 1 end }; local g = GetCursorPosition; GetCursorPosition = function() return x, 0 end; local c = AuctionIQ.AdvisorUI.ColumnAt(f); GetCursorPosition = g; return c end')
check("row hover picks the column under the cursor", col(200) == 3 and col(250) == 4 and col(350) == 5 and col(500) == 7 and col(20) is None)
run('STUB.Fire("TRADE_SKILL_CLOSE")')
check("advisor panel hides with it", not AuctionIQ.AdvisorUI.IsShown())

# Craft queue and shopping list
run('AuctionIQ.db.settings.advisor.hide = false; AuctionIQ.AdvisorUI.Show(10)')
check("advisor: a new recipe selects the pick that earns the most a craft, as the Craft list's Best",
      AuctionIQ.AdvisorUI.SelectedRow() is not None and AuctionIQ.AdvisorUI.SelectedRow().profit == max(r.profit for r in AuctionIQ.AdvisorUI.Current().rows.values() if r.profit is not None))
run('for i, r in ipairs(AuctionIQ.AdvisorUI.Current().rows) do if r.recommended then AuctionIQ.AdvisorUI.RowClick(i) end end')
run('AuctionIQ.AdvisorUI.RowClick(1)')            # Q1 without Concentration: selects, queues nothing
check("advisor: a row click selects it and queues nothing", AuctionIQ.Queue.Count() == 0 and AuctionIQ.AdvisorUI.SelectedRow().quality == 1
      and AuctionIQ.AdvisorUI.SelectedRow().concentration is None)
run('STUB.shift = true; AuctionIQ.AdvisorUI.RowClick(3); STUB.shift = false')
check("advisor: shift-click selects too, it doesn't queue", AuctionIQ.Queue.Count() == 0 and AuctionIQ.AdvisorUI.SelectedRow().quality == 2)
check("advisor: the queue button names how many crafts", AuctionIQ.AdvisorUI.QueueAction()[0] == "Queue 1 craft")
nm = AuctionIQ.AdvisorUI.RenderNext()
check("advisor: Next Move names the craft and count, then profit, break-even and recovery",
      nm is not None and nm.head.startswith("Craft 1 ") and nm.row.quality == 2 and nm.profit == AuctionIQ.AdvisorUI.SelectedRow().profit
      and (nm.recover is None or 0 <= nm.recover <= 1))
run("AuctionIQ.AdvisorUI.SetQty(20)")
nm20 = AuctionIQ.AdvisorUI.RenderNext()
check("advisor: Next Move and the queue button follow the quantity", nm20.head.startswith("Craft 20 ") and AuctionIQ.AdvisorUI.QueueAction()[0] == "Queue 20 crafts"
      and abs(nm20["items"] - 20 * nm["items"]) < 1e-6)
check("advisor: Multicraft output is shown apart from the crafts", (not nm20.mc) or ("Multicraft" in nm20.sub))
for w, head in (("profit", "Profit"), ("breakEven", "Break-even"), ("recover", "Recover")):
    tp = list(L.eval("AuctionIQ.AdvisorUI.NextTip('%s')" % w).values())
    check("advisor: the %s hover explains it and shows the breakdown" % head, tp[0][1] == head and len(tp) >= 3)
bc = L.eval('function() local inp = { reagents = { { n = 1, unit = 100, finishing = true } }, have = function(id) return C_Item.GetItemCount(id, true) end }; return AuctionIQ.Decide.BatchCost(inp, 3) end')()
check("decide: a reagent with no item id (an older scan's account) doesn't ask the game for its count", bc is not None)
run('AuctionIQ.Scan.ScanAll(nil, function(r) STUB.allDone = r end)')
waits = 0
for _ in range(400):
    if AuctionIQ.Scan.all is None: break
    if AuctionIQ.Scan.all.waiting is not None:
        # the game only lets a click open a profession: the button reads Open (the status line names it) and waits for one
        if L.eval('AuctionIQ.LedgerUI.ViewDef("scenarios").action.label()') == "Open" and "to scan" in (L.eval("AuctionIQ.Scan.AllStatus()") or ""): waits += 1
        run('AuctionIQ.LedgerUI.ViewDef("scenarios").action.click()')
    run('STUB.RunTimers()')
check("scan all: each profession after the first waits for a click to open it (the game blocks it otherwise)", waits >= 1)
ad = L.eval('STUB.allDone')
check("scan all: rolls through each profession and reports each", ad is not None and len(list(ad.values())) == 3 and ad[3].name == "Cooking")
check("scan all: opens the ones that aren't showing", "333," in (L.eval('STUB.opened') or "") and "185," in (L.eval('STUB.opened') or ""))
check("scan all: Compare crafts has a Scan button for it", L.eval('AuctionIQ.Research and 1 or 1') and L.eval('AuctionIQ.LedgerUI.ViewDef("scenarios").action.label()') == "Scan")
run('STUB.base = 171')
af = AuctionIQ.AdvisorUI.Frame()
check("advisor redesign: Next Move sits on a shaded card with the accent line", af.nextCard is not None and af.accentBar is not None and af.tableCard is not None and af.paneCard is not None)
check("advisor redesign: the title bar keeps only Queue; the pane has its own tabs", af.notesBtn is not None and af.chartBtn is not None and af.batchBtn is not None
      and L.eval("function(b) return select(2, b:GetPoint()) end")(af.chartBtn) != L.eval("function(f) return f end")(af.queue))
check("advisor redesign: the Queue button is the filled main action", af.act.queue.aiqFill is not None)
check("advisor redesign: the Break-even tab opens the chart, Notes goes back", AuctionIQ.AdvisorUI.SetPane("chart") == "chart" and AuctionIQ.AdvisorUI.SetPane("notes") == "notes" and af.notesBtn.on)
check("advisor redesign: the sub line has the card's full width", af.next.sub.w is None or af.next.sub.w >= 400)
run("AuctionIQ.AdvisorUI.SetQty(1)")
g = L.eval("{ AuctionIQ.Theme.GradientColors('MAGE') }")
check("theme: ToxiUI's class gradient for bars", abs(g[1][1] - 0) < 1e-6 and abs(g[1][3] - 0xd7 / 255) < 1e-6 and abs(g[2][3] - 1) < 1e-6)
run('AuctionIQ.AdvisorUI.QueueSelected()')        # Q2 without Concentration, one
run('AuctionIQ.AdvisorUI.SetQty(1); AuctionIQ.AdvisorUI.QueueSelected()')
run('AuctionIQ.AdvisorUI.RowClick(2)')            # Q1 reagents + Concentration
check("advisor: selecting another row puts the quantity back to 1", AuctionIQ.AdvisorUI.SetQty(0) == 1)
run('AuctionIQ.AdvisorUI.QueueSelected()')
q = list(AuctionIQ.db.queue.values())
check("queue: the button adds the selected craft, the same craft stacks", len(q) == 2 and q[0].qty == 2 and q[0].quality == 2 and q[1].concentration == 80)
check("queue: Count adds up", AuctionIQ.Queue.Count() == 3)
check("queueing from the card keeps you on the Craft tab", AuctionIQ.ScanUI.IsShown() and not AuctionIQ.QueueUI.IsShown())
lines = AuctionIQ.QueueUI.Show()
check("the Queue tab replaces Craft in the same spot", AuctionIQ.QueueUI.IsShown() and not AuctionIQ.ScanUI.IsShown() and AuctionIQ.Window.Active() == "queue")
shop = list(lines.shopAll.values())
# 2x Q2 craft (4x202, 5x204, 2x205) + 1x conc craft (4x201, 5x203, 2x205)
check("shopping list: need across the queue, less what you have",
      "item 202 need=8 have=8 buy=0" in shop and "item 204 need=10 have=12 buy=0" in shop and "item 205 need=6 have=3 buy=3" in shop)
srows_ = [r for r in AuctionIQ.QueueUI.ShopRows()[0].values()]
check("shopping list card: what to buy first, covered reagents folded into one row",
      srows_[0].itemID == 205 and srows_[-1].toggle and srows_[-1].n == len(shop) - 1)
check("shopping list card: the covered row opens them", len(list(AuctionIQ.QueueUI.SetShowCovered(True).shop.values())) >= 1
      and len(list(AuctionIQ.QueueUI.ShopRows()[0].values())) == len(shop) + 1)
run("AuctionIQ.QueueUI.SetShowCovered(false)")
check("queue popup: More holds plan comparison and Clear, nothing that adds", [m[1] for m in AuctionIQ.QueueUI.MenuItems().values()] == ["Compare restock plans", "Clear queue"])
# Order book: buying a quantity walks up the listings (Data/Depth.lua)
D = AuctionIQ.Depth
d = D.Cost(205, 3)
check("order book: with no listings seen, cost is aiqbuy x quantity", d.cost == 30000 and d.source == "aiqbuy")
run("AuctionIQ.Depth.Remember(205, { { price = 15000, qty = 5 }, { price = 10000, qty = 2 }, { price = 5000, qty = 9, mine = true } })")
d = D.Cost(205, 3)
check("order book: walks the AH search, cheapest first, skipping your own", d.cost == 2 * 10000 + 15000 and d.source == "ah" and d.short == 0 and d.first == 10000)
d = D.Cost(205, 10)
check("order book: past the listings it's short and priced at the top one", d.short == 3 and d.cost == 20000 + 5 * 15000 + 3 * 15000)
row = [r for r in AuctionIQ.Queue.ShoppingList()[0].values() if r.itemID == 205][0]
check("shopping list prices the buy from the order book", row.buy == 3 and row.cost == 35000 and row.source == "ah")
check("one reagent price: the Craft card costs the same 3 from the same listings as the shopping list",
      L.eval("AuctionIQ.Advisor.UnitsCost({ recipeID = 1 }, 205, 3)") == row.cost)
check("one reagent price: with no listings seen it's your price source, as before",
      L.eval("AuctionIQ.Advisor.UnitsCost({ recipeID = 1 }, 201, 2)") == L.eval("2 * AuctionIQ.Scan.ReagentPrice(201)") and L.eval("AuctionIQ.Scan.ReagentPrice(201)") is not None)
tip = [plain(l) for l in AuctionIQ.QueueUI.CostLines(row).values()]
check("shopping cost hover says how far above the cheapest", tip[0] == "Buying 3 costs 3g 50s" and "17% above the cheapest listing" in tip and tip[-1] == "From your AH search")
run("STUB.now = STUB.now + 16 * 60")
check("order book: an old AH search is dropped", D.Cost(205, 3).source == "aiqbuy")
# a saved scan keeps a ladder after the live search expires
run("AuctionIQ.db.scans = {}; AuctionIQ.db.scans[205] = { at = STUB.now - 600, ladder = { { 1, 9000 }, { 10, 12000 }, { 50, 20000 } } }")
d = D.Cost(205, 30)
check("order book: between a saved scan's points the cost is a straight line", d.cost == 120000 + 880000 * 20 // 40 and d.source == "scan" and d.age == 600)
d = D.Cost(205, 60)
check("order book: past the saved book it's short at the last step's price", d.short == 10 and d.cost == 1000000 + 10 * 22000)
check("order book: slippage is the average over the cheapest", abs(D.Slippage(205, 30) - (560000 / 30 / 9000 - 1)) < 1e-9)
lad = [tuple(x.values()) for x in AuctionIQ.Scans.Ladder(L.eval("{ { 100, 5 }, { 200, 8 }, { 300, 50 } }")).values()]
check("scan ladder: average to buy 1, 10, 50 and all listed", lad == [(1, 100), (10, 150), (50, 264), (63, 272)])
run("AuctionIQ.db.scans = {}; AuctionIQ.Depth.Forget()")
ok = AuctionIQ.Queue.Craft(q[1], 1)
c = L.eval("STUB.crafted")
check("craft uses the queued reagents and Concentration", ok and c.id == 10 and c.conc == True and c.reagents[1].reagent.itemID == 201 and c.reagents[1].quantity == 4)
run('STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 10)')
check("a finished craft comes off the queue", AuctionIQ.Queue.Count() == 2 and len(list(AuctionIQ.db.queue.values())) == 1)
# enchants: the scroll each quality makes, and the craft goes onto Enchanting Vellum
en = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldOut, oldC, oldCR = ui.GetRecipeInfo, ui.GetRecipeOutputItemData, C_Container, ui.CraftRecipe
  local r = {}
  ui.GetRecipeOutputItemData = function(id, reagents, guid, q) local m = { [1001] = 9101, [1002] = 9102 }; return m[q] and { itemID = m[q] } or nil end
  local outs = AuctionIQ.Advisor.ScrollOutputs(30, { qualityIDs = { 1001, 1002 }, maxQuality = 2 })
  r.q1, r.q2 = outs[1], outs[2]
  ui.GetRecipeInfo = function(id) local i = oldInfo(id); if id == 10 and i then i.isEnchantingRecipe = true end; return i end
  C_Container = { GetContainerNumSlots = function(bag) return bag == 1 and 4 or 0 end,
    GetContainerItemID = function(bag, slot) return (bag == 1 and slot == 3) and 38682 or nil end }
  local loc0 = ItemLocation
  ItemLocation = { CreateFromBagAndSlot = function(_, bag, slot) return { bag = bag, slot = slot } end }
  ui.CraftEnchant = function(id, n, reagents, target, conc) r.enchant = { id = id, n = n, bag = target.bag, slot = target.slot, k = #reagents } end
  ui.CraftRecipe = function() r.recipe = true end
  local e = AuctionIQ.Queue.AddEntry({ char = AuctionIQ.CharacterKey(), recipeID = 10, name = 'Test Enchant', reagents = { { itemID = 201, slot = 1, n = 2 } }, shop = {} }, 1)
  r.ok, r.why = AuctionIQ.Queue.Craft(e, 1)
  -- three scrolls with the vellum split over stacks: no more than the targeted stack holds
  STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", nil, 10)
  AuctionIQ.Queue.Clear()
  local count0 = C_Item.GetItemCount
  C_Item.GetItemCount = function(id, ...) if id == 38682 then return 5 end return count0(id, ...) end
  C_Container.GetContainerItemInfo = function(bag, slot) return (bag == 1 and slot == 3) and { stackCount = 2 } or nil end
  local e3 = AuctionIQ.Queue.AddEntry({ char = AuctionIQ.CharacterKey(), recipeID = 10, name = 'Test Enchant', reagents = { { itemID = 201, slot = 1, n = 2 } }, shop = {} }, 3)
  r.ok3, r.note3 = AuctionIQ.Queue.Craft(e3, 3)
  r.n3 = r.enchant and r.enchant.n
  C_Item.GetItemCount = count0
  AuctionIQ.Queue.Clear()
  ui.GetRecipeInfo, ui.GetRecipeOutputItemData, C_Container, ui.CraftRecipe, ui.CraftEnchant, ItemLocation = oldInfo, oldOut, oldC, oldCR, nil, loc0
  return r
end)()""")
ea = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldSch, oldOut = ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData
  ui.GetRecipeInfo = function(id) local i = oldInfo(id); if id == 10 and i then local c = {}; for k, v in pairs(i) do c[k] = v end
    c.qualityItemIDs = nil; c.isEnchantingRecipe = true; c.qualityIDs = { 1001, 1002 }; return c end; return i end
  ui.GetRecipeSchematic = function(id, ...) local sch = oldSch(id, ...); if id == 10 and sch then local c = {}; for k, v in pairs(sch) do c[k] = v end; c.outputItemID = nil; return c end; return sch end
  ui.GetRecipeOutputItemData = function(id, reagents, guid, q) local m = { [1001] = 100, [1002] = 101 }; return m[q] and { itemID = m[q] } or nil end
  local oldVel = STUB.prices["i:38682"]
  STUB.prices["i:38682"] = oldVel or { formula_value = 300000 }
  AuctionIQ.Prices.ClearCache()
  local res = AuctionIQ.Advisor.Analyze(10, { professionID = AuctionIQ.OpenProfessionID() })
  ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData = oldInfo, oldSch, oldOut
  local b = res and res.best
  local vel = res and AuctionIQ.Advisor.UnitsCost(res.model, 38682, 1)
  local St = AuctionIQ.Stats
  local want = b and vel and (b.required - vel) * St.RES_SAVE * (1 + (b.stats.resExtra or 0))
  STUB.prices["i:38682"] = oldVel; AuctionIQ.Prices.ClearCache()
  return { best = res and res.best and res.best.profit ~= nil, out1 = res and res.model.outputs[1], vel = vel,
    resOk = want and math.abs(b.parts.saved - want) < 1e-6, hasVellum = vel and vel > 0 and b.required >= vel }
end)()""")
check("enchant: a batch on vellum is held to the targeted stack, and says so", en.ok3 is True and en.n3 == 2 and "one stack of Enchanting Vellum" in (en.note3 or ""))
check("enchant: with no output item on the recipe, the scroll is priced and a ranked option comes back", ea.best and ea.out1 == 100)
check("enchant: Resourcefulness saves on the reagents, not the vellum the scroll goes on", ea.hasVellum and ea.resOk)
ec = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldSch, oldOut = ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData
  ui.GetRecipeInfo = function(id) local i = oldInfo(id); if id == 10 and i then local c = {}; for k, v in pairs(i) do c[k] = v end
    c.qualityItemIDs = nil; c.isEnchantingRecipe = true; return c end; return i end
  ui.GetRecipeSchematic = function(id, ...) local sch = oldSch(id, ...); if id == 10 and sch then local c = {}; for k, v in pairs(sch) do c[k] = v end; c.outputItemID = nil; return c end; return sch end
  ui.GetRecipeOutputItemData = function() return { hyperlink = "|cffffffff|Henchant:1234|h[Enchant]|h|r" } end
  STUB.craftingDataID = 3837
  STUB.prices["i:244030"] = { formula_value = 500 * 10000, sold = 5 }; STUB.prices["i:244031"] = { formula_value = 900 * 10000, sold = 5 }
  local res = AuctionIQ.Advisor.Analyze(10, { professionID = AuctionIQ.OpenProfessionID() })
  STUB.craftingDataID = nil
  ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData = oldInfo, oldSch, oldOut
  local o = res and res.model.outputs or {}
  return { o[1], o[2], #o }
end)()""")
check("enchant: the scroll per quality comes from the enchant table by craftingDataID, as CraftSim does (the game's output is an enchant link)", ec[1] == 244030 and ec[2] == 244031 and ec[3] == 2)
e5 = L.eval("""(function()
  local ui = C_TradeSkillUI
  local old = ui.GetRecipeOutputItemData
  ui.GetRecipeOutputItemData = function(id, reagents, guid, q) if q == 2 then return { itemID = 102 } end end
  local out = AuctionIQ.Advisor.ScrollOutputs(10, { maxQuality = 2 })
  ui.GetRecipeOutputItemData = old
  return { out[1], out[2], #out }
end)()""")
e5b = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldSch, oldOut = ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData
  ui.GetRecipeInfo = function(id) local i = oldInfo(id); if id == 10 and i then local c = {}; for k, v in pairs(i) do c[k] = v end
    c.qualityItemIDs = nil; c.isEnchantingRecipe = true; c.maxQuality = 2; return c end; return i end
  ui.GetRecipeSchematic = function(id, ...) local sch = oldSch(id, ...); if id == 10 and sch then local c = {}; for k, v in pairs(sch) do c[k] = v end; c.outputItemID = nil; return c end; return sch end
  ui.GetRecipeOutputItemData = function(id, reagents, guid, q) if q == 2 then return { itemID = 101 } end end
  local ok, res = pcall(AuctionIQ.Advisor.Analyze, 10, { professionID = AuctionIQ.OpenProfessionID() })
  ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData = oldInfo, oldSch, oldOut
  return { ok = ok, err = not ok and tostring(res) or nil }
end)()""")
print(e5b.err or ""); check("enchant: analysing a recipe whose rank 1 scroll is unknown doesn't error", e5b.ok)
check("enchant: with no table entry, a rank-2 scroll the game names is kept when rank 1 is missing (rank 1 left unpriced)", e5[1] is False and e5[2] == 102 and e5[3] == 2)
check("enchant: each quality's scroll comes from the game's output data", en.q1 == 9101 and en.q2 == 9102)
qb = L.eval("""(function()
  local ui, Q = C_TradeSkillUI, AuctionIQ.Queue
  local oldCR, oldCount = ui.CraftRecipe, C_Item.GetItemCount
  local r, calls = {}, 0
  ui.CraftRecipe = function() calls = calls + 1 end
  Q.Clear(); wipe(Q.inflight)
  -- AIQ-01: a batch with none of a required reagent is stopped, named, before the game is asked
  local stock = { [201] = 0, [202] = 7 }
  C_Item.GetItemCount = function(id) return stock[id] or 0 end
  local e1 = Q.AddEntry({ char = AuctionIQ.CharacterKey(), recipeID = 11, name = 'Mix A', reagents = { { itemID = 201, slot = 1, n = 2 } }, shop = { { itemID = 201, n = 2 }, { itemID = 202, n = 3 } } }, 2)
  local ok, why = Q.Craft(e1, 2)
  r.blocked, r.why, r.calls0 = not ok, why, calls
  -- partial: enough for 2 of 3 says so
  stock[201] = 4; stock[202] = 7
  ok, why = Q.Craft(e1, 3)
  r.partialWhy = why
  -- AIQ-02: two mixes of one recipe sent back to back; the first success debits the first one
  stock[201], stock[202] = 99, 99
  local e2 = Q.AddEntry({ char = AuctionIQ.CharacterKey(), recipeID = 11, name = 'Mix B', reagents = { { itemID = 202, slot = 1, n = 2 } }, shop = { { itemID = 202, n = 2 } } }, 2)
  r.sent1 = Q.Craft(e1, 1)
  r.repeatBlocked = not Q.Craft(e1, 1)  -- a fast second press of the same entry
  r.sent2, r.why2 = Q.Craft(e2, 1)
  STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 11)
  r.q1, r.q2 = e1.qty, e2.qty
  STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 11)
  r.q1b, r.q2b = e1.qty, e2.qty
  -- a duplicate late success with nothing in flight changes nothing
  STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 11)
  r.q1c, r.q2c = e1.qty, e2.qty
  -- AIQ-07: a saved step stamped after the current clock (client restarted) has lapsed
  local e3 = { pending = "craft", pendingAt = (GetTime and GetTime() or time()) + 5000 }
  r.stale = Q.Pending(e3)
  Q.Clear(); wipe(Q.inflight)
  ui.CraftRecipe, C_Item.GetItemCount = oldCR, oldCount
  return r
end)()""")
check("queue: Craft with none of a required reagent stops before the game, naming it (AIQ-01)", qb.blocked and qb.calls0 == 0 and "need 4" in qb.why and "have 0" in qb.why)
check("queue: short for the whole batch, Craft says how many you can make now", "can make 2 now" in (qb.partialWhy or ""))
check("queue: two mixes of one recipe sent back to back each lose only their own craft (AIQ-02)",
      qb.sent1 and qb.sent2 and qb.q1 == 1 and qb.q2 == 2 and qb.q2b == 1)
check("queue: a fast second press of the same entry isn't sent again, and a late duplicate success debits nothing",
      qb.repeatBlocked and qb.q1c == qb.q1b and qb.q2c == qb.q2b)
check("queue: a saved pending step from a previous session (clock reset) has lapsed (AIQ-07)", qb.stale is None)
ev = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldSch, oldOut = ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData
  ui.GetRecipeInfo = function(id) local i = oldInfo(id); if id == 10 and i then local c = {}; for k, v in pairs(i) do c[k] = v end
    c.qualityItemIDs = nil; c.isEnchantingRecipe = true; return c end; return i end
  ui.GetRecipeSchematic = function(id, ...) local sch = oldSch(id, ...); if id == 10 and sch then local c = {}; for k, v in pairs(sch) do c[k] = v end; c.outputItemID = nil; return c end; return sch end
  STUB.craftingDataID = 3837
  STUB.prices["i:244030"] = { formula_value = 500 * 10000, sold = 5 }; STUB.prices["i:244031"] = { formula_value = 900 * 10000, sold = 5 }
  local res = AuctionIQ.Advisor.Analyze(10, { professionID = AuctionIQ.OpenProfessionID() })
  STUB.craftingDataID = nil
  ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetRecipeOutputItemData = oldInfo, oldSch, oldOut
  if not (res and res.best) then return { err = tostring(res and res.model and res.model.unpriced) } end
  local e = AuctionIQ.Queue.FromRow(res, res.best)
  local v, sent = 0, false
  for _, s in ipairs(e.shop) do if s.itemID == 38682 then v = v + s.n end end
  for _, r in ipairs(e.reagents) do if r.itemID == 38682 then sent = true end end
  e.qty = 3
  local list = AuctionIQ.Queue.ShoppingList({ e })
  local need = 0
  for _, x in ipairs(list) do if x.itemID == 38682 then need = x.need end end
  return { v = v, sent = sent, need = need }
end)()""")
check("enchant: each scroll's shopping list and cost include one Enchanting Vellum, which isn't sent as a reagent (AIQ-04)",
      ev.v == 1 and not ev.sent and ev.need == 3)
check("enchant: the queue crafts it onto Enchanting Vellum (CraftEnchant), not CraftRecipe",
      en.enchant is not None and en.enchant.id == 10 and en.enchant.bag == 1 and en.enchant.slot == 3 and en.recipe is None)
run('AuctionIQ.Queue.Clear()')
check("clear empties it", AuctionIQ.Queue.Count() == 0)

# ElvUI present: its colours, templates and skins are used
run('''ElvUI = { { media = { rgbvaluecolor = { 0.2, 0.4, 0.6 }, bordercolor = { 0, 0, 0 }, backdropfadecolor = { 0.06, 0.06, 0.06 }, backdropcolor = { 0.1, 0.1, 0.1 } },
  GetModule = function() return { HandleCloseButton = function(_, b) b.skinned = "close" end, HandleButton = function(_, b) b.skinned = "button" end } end } }
AuctionIQ.Theme.Sync()
STUB.p = CreateFrame("Frame"); AuctionIQ.Theme.Panel(STUB.p, "bg")
STUB.b = AuctionIQ.Theme.Button(STUB.p, "Dock"); STUB.x = AuctionIQ.Theme.Button(STUB.p, "x")''')
T = AuctionIQ.Theme
check("no ElvUI: the accent and brand are AuctionIQ blue", L.eval("AuctionIQ.Theme.hex.accent") == "3fc7eb" and T.hex.bg == "292929")
run("AuctionIQ.Theme.Use('auctioniq')")
check("ElvUI: the accent and the brand's IQ follow its theme (value) colour", T.hex.accent == "336699" and T.hex.brand == "336699"
      and "|cff336699IQ|r" in L.eval("AuctionIQ.Theme.Wordmark()") and T.hex.bg == "292929")
gl = L.eval("{ AuctionIQ.Theme.GradientColors() }")
check("ElvUI without ToxiUI: bars shade into its theme colour", abs(gl[2][1] - 0.2) < 1e-6 and abs(gl[1][1] - 0.12) < 1e-6)
run("AuctionIQ.Theme.Follow()")
check("ElvUI: a theme colour change re-colours the brand", "336699" in L.eval("AuctionIQ.Theme.Wordmark()"))
run("AuctionIQ.db.settings.theme = 'elvui'; AuctionIQ.Theme.Use('auctioniq')")
check("ElvUI: /aiq theme takes its value colour as the accent", T.hex.accent == "336699")
run("AuctionIQ.db.settings.theme = nil; AuctionIQ.Theme.Use('auctioniq')")
check("ElvUI: panels use its opaque Default template", L.eval("STUB.p.template") == "Default")
check("ElvUI: buttons use its skins", L.eval("STUB.b.skinned") == "button" and L.eval("STUB.x.skinned") == "close")
run("ElvUI = nil; AuctionIQ.Theme.Use('auctioniq')")
check("no ElvUI again: back to AuctionIQ blue and its gradient", T.hex.accent == "3fc7eb"
      and abs(L.eval("({ AuctionIQ.Theme.GradientColors() })[1][3]") - 0xd7 / 255) < 1e-6)

# CraftSim parity: average profit with Multicraft and Resourcefulness, Ingenuity, finishing reagents
St = AuctionIQ.Stats
check("multicraft: average extra items from the base yield", abs(St.MulticraftExtra(2, 0) - 2.33) < 1e-9 and abs(St.MulticraftExtra(1, 0.25) - 1.8125) < 1e-9)
check("concentration cost from the game's curve", St.ConcentrationCost(1, 100, 25, 0) == 100 and St.ConcentrationCost(1, 100, 25, 0.1) == 90)
run("AuctionIQ.ConcCurves[9901] = { c = { [0] = 100, [200] = 300 }, v = { [0] = 1, [1] = 1 } }")
# CraftSim: bracket by skill (50 is in 0..200), constant read at difficulty 150 -> 250
check("concentration: curve constant as CraftSim reads it", St.ConcentrationCost(9901, 150, 50, 0) == 250)
run("AuctionIQ.ConcCurves[9901] = nil")
# Mechanics: Resourcefulness, Ingenuity and Multicraft measured from your own procs
mx = L.eval("""(function()
  local Mx, St = AuctionIQ.Mechanics, AuctionIQ.Stats
  local old = AuctionIQ.db.mechanics
  AuctionIQ.db.mechanics = nil
  local out = { res0 = St.RES_SAVE, ing0 = St.REFUND, mc0 = St.MC_CONSTANT[1] }
  local ctx = { base = 1, mcExtra = 0.25, resExtra = 0.1, refundExtra = 0.1, required = { [501] = 10, [502] = 10 } }
  for i = 1, Mx.MIN_SAMPLES - 1 do
    Mx.Note({ resourcesReturned = { { itemID = 501, quantity = 4 }, { itemID = 502, quantity = 4 } },
      hasIngenuityProc = true, concentrationSpent = 100, ingenuityRefund = 60, multicraft = 2 }, ctx)
  end
  out.early = St.RES_SAVE
  out.added = Mx.Note({ resourcesReturned = { { itemID = 501, quantity = 4 }, { itemID = 502, quantity = 4 } },
    hasIngenuityProc = true, concentrationSpent = 100, ingenuityRefund = 60, multicraft = 2 }, ctx)
  out.res, out.ing, out.mc = St.RES_SAVE, St.REFUND, St.MC_CONSTANT[1]
  out.skip = Mx.Note({ resourcesReturned = { { itemID = 999, quantity = 4 } }, hasIngenuityProc = true, concentrationSpent = 100, ingenuityRefund = 500 }, ctx)
  out.line = table.concat(Mx.Lines(), "|")
  AuctionIQ.db.mechanics = old
  return out
end)()""")
check("mechanics: the starting values until enough procs are recorded", abs(mx.res0 - 0.30) < 1e-9 and abs(mx.ing0 - 0.5) < 1e-9 and abs(mx.mc0 - 2.1) < 1e-9 and abs(mx.early - 0.30) < 1e-9)
# 8 back of 20 required = 40%, less the 10% perk -> 0.4 / 1.1; 60 of 100 back, less the 10% perk -> 0.5;
# 2 extra items, base 1, 25% perk -> (2 x 2 - 1) / 1.25 = 2.4
check("mechanics: measured from your procs, perks taken out", mx.added == 3 and abs(mx.res - 0.4 / 1.1) < 1e-9 and abs(mx.ing - 0.5) < 1e-9 and abs(mx.mc - 2.4) < 1e-9)
check("mechanics: reagents not in the recipe and impossible refunds are skipped", mx.skip == 0)
check("/aiq mechanics: says what's measured and on how many procs", "measured from 20 of your procs" in mx.line and "Multicraft constant (makes 1): 2.40" in mx.line)
# Stat divisors: measured from what the game reports (rating and the chance it gives)
run("STUB.oldDiv = AuctionIQ.db.statDivisor; AuctionIQ.db.statDivisor = nil")
check("stat divisor: the starting value until the game has reported one", St.Divisor("multicraft") == 1100)
check("stat divisor: rating x 100 / chance from one reading", St.Learn("multicraft", 330, 30) == 1100 and St.Learn("ingenuity", 600, 50) == 1200
      and St.Divisor("ingenuity") == 1200 and St.DIVISOR["ingenuity"] == 1200 and abs(L.eval("AuctionIQ.Stats.Chance({ ingenuity = 600, supports = { ingenuity = true } }, 'ingenuity')") - 0.5) < 1e-9)
check("stat divisor: tiny or impossible readings are ignored", St.Learn("multicraft", 10, 1) is None and St.Learn("multicraft", 500, 1) is None
      and St.Divisor("multicraft") == 1100)
run("AuctionIQ.db.statDivisor = STUB.oldDiv")
import pathlib
_gen = [pathlib.Path(ROOT, "Data/ConcentrationCurves.lua"), pathlib.Path(ROOT, "Professions/AuctionIQ_Enchanting/EnchantScrolls.lua")]
check("crafting data is built from the game's own tables, nothing from CraftSim",
      all(f.read_text().startswith("-- Generated by tools/build_crafting_data.py from Blizzard's game tables") and "CraftSim" not in f.read_text() for f in _gen))
pr = AuctionIQ.Advisor.Analyze(11, L.eval('{ professionID = 2906 }'))
prow = list(pr.rows.values())
best = pr.best
check("average profit adds Multicraft extras and Resourcefulness savings",
      best.quality == 2 and best.cost == 260000 and abs(best.profit - (690000 + 0.35 * 2.33 * 475000 + 0.2 * 0.3 * 180000)) < 1)
check("finishing reagent picked per row: Multicraft one for the plain craft", [f.itemID for f in best.finishing.values()] == [222])
conc = pr.bestConc
check("skill finishing reagent picked for the Concentration craft, less Concentration",
      [f.itemID for f in conc.finishing.values()] == [221] and conc.concentration == 60 and conc.cost == 90000)
check("Ingenuity: average Concentration counts the refund", conc.avgConcentration == 51 and abs(conc.perPoint - conc.profit / 51) < 1e-6)
pl = [(plain(l[1]).strip(), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(pr, best, 5).values()]
check("profit hover shows the Multicraft and Resourcefulness parts",
      any(a.startswith("Multicraft  35% x 2.3 more") for a, _ in pl) and any(a.startswith("Resourcefulness  20% saves") for a, _ in pl))
cl = [plain(l[1]) for l in AuctionIQ.AdvisorUI.BreakdownLines(pr, best, 3).values()]
check("reagent hover lists the finishing reagent", any("item 222" in c for c in cl))
fa = {a.itemID: a for a in AuctionIQ.Advisor.FinishingAdvice(pr).values()}
check("finishing advice: every option with its gain, what you own and the verdict",
      set(fa) == {221, 222} and fa[221].own == 2 and fa[222].own == 0 and fa[222].picked and fa[222].verdict == "buy" and fa[222].gain > 0
      and "Multicraft" in fa[222].effect and "skill" in fa[221].effect)
run("STUB.noConcAnswer = true")
nc = AuctionIQ.Advisor.Analyze(11, L.eval('{ professionID = 2906 }'))
ncr = [r for r in nc.rows.values() if r.concentration]
check("no game answer with Concentration you can't afford: its cost comes from the plain answer",
      len(ncr) > 0 and all(r.concentration > 0 and r.profit is not None for r in ncr))
run("STUB.noConcAnswer = nil")
run("STUB.lockedSlot = 77")
lk = AuctionIQ.Advisor.Analyze(11, L.eval('{ professionID = 2906 }'))
check("a finishing slot the game has locked is never filled", len(list(lk.best.finishing.values())) == 0 and len(list(lk.bestConc.finishing.values())) == 0)
run("STUB.lockedSlot = nil")
fl = [plain(x) for x in AuctionIQ.AdvisorUI.FinishingLines(pr).values()]
check("finishing advice in the advisor notes", any(x.startswith("Finishing: buy item 222") for x in fl) or any("Or buy: buy item 222" in x for x in fl))
run("STUB.prices['i:221'].formula_value = 10000; AuctionIQ.Prices.ClearCache()")   # you could sell yours for only 1g
pr2 = AuctionIQ.Advisor.Analyze(11, L.eval('{ professionID = 2906 }'))
o221 = [o for opts in pr2.model.finishing.values() for o in opts.values() if o.itemID == 221][0]
check("finishing: one you own costs what you'd sell it for", o221.cost == 9500 and o221.buy == 30000)
run("STUB.prices['i:221'].formula_value = nil; AuctionIQ.Prices.ClearCache()")

# Gear with five qualities on one item ID (a rod): each quality priced at its item level
run("STUB.oldGII = C_Item.GetItemInfo; C_Item.GetItemInfo = function(id) if id == 320 then return 'Test Rod', nil, 3, 200 end return STUB.oldGII and STUB.oldGII(id) end")
rod = AuctionIQ.Advisor.Analyze(12, L.eval('{ professionID = 2906 }'))
qs = sorted(set(r.quality for r in rod.rows.values() if not r.concentration))
check("gear: five qualities read from item level bonuses", rod.model.maxQ == 5 and rod.model.supportsQualities)
check("gear: better reagents reach a higher quality", qs[0] == 3 and qs[-1] == 5)
check("gear: each quality priced at its item level", rod.best.quality == 5 and rod.best.price == 160 * 10000)
check("gear: Concentration lifts one quality", any(r.concentration and r.quality == 4 and r['from'] == 3 for r in rod.rows.values()))
run("C_Item.GetItemInfo = STUB.oldGII")

# Simulation: more skill
m10 = AuctionIQ.Advisor.Measure(10)
sim = AuctionIQ.Advisor.Evaluate(m10, L.eval('{ sim = { skill = 30 } }'))
check("simulating +30 skill reaches Q2 with the cheapest reagents", sim.best.quality == 2 and sim.best.cost == 670000 and sim.best.profit == 2180000)
check("quality thresholds come from the game", m10.thresholds[2] == 130)

# Specialization: what ranks give, and a plan
run("""AuctionIQ.SpecData[2906] = { name = "Alchemy", recipes = { [10] = { 900, 9001 }, [11] = { 900, 9001, 901 } },
  nodes = { [900] = { nodeID = 900, maxRank = 20, base = true, stats = { skill = 1 } },
            [9001] = { nodeID = 900, maxRank = 1, stats = { multicraft = 50, additionalitemscraftedwithmulticraft = 25 } },
            [901] = { nodeID = 901, maxRank = 10, base = true, stats = { resourcefulness = 10 } } } }""")
run('STUB.Fire("TRAIT_NODE_CHANGED")')
tree = AuctionIQ.Spec.Read(2906)
check("spec: tree read with ranks, perks and parents", tree.nodes[900].rank == 0 and tree.nodes[901].rank == -1 and tree.nodes[901].parent == 900
      and tree.nodes[900].perks[9001] == 10 and tree.unspent == 10)
ranks = L.eval("{ [900] = 12, [901] = 3 }")
d = AuctionIQ.Spec.Delta(2906, tree, ranks, 11)
check("spec: delta for a recipe at other ranks", d.skill == 12 and d.multicraft == 50 and abs(d.mcExtra - 0.25) < 1e-9 and d.resourcefulness == 30)
cs = AuctionIQ.Spec.CurrentStats(2906, tree, 11)
rs = AuctionIQ.Spec.RecipeStats(2906, tree, AuctionIQ.Spec.Ranks(tree), 11)
check("spec: current stats match RecipeStats at the tree's ranks, worked out once per tree",
      all((cs[k] or 0) == (rs[k] or 0) for k in ("skill", "multicraft", "resourcefulness", "ingenuity", "mcExtra", "resExtra", "refundExtra", "concReduce"))
      and L.eval("function(t) local S = AuctionIQ.Spec; local a = S.CurrentStats(2906, t, 11); return a == S.CurrentStats(2906, t, 11) and a ~= S.CurrentStats(2906, S.Read(2906), 11) end")(tree))
# the planner, presets, tree view and Paths page are AuctionIQ_Paths, loaded the first time Paths opens
check("paths: the planner isn't loaded until it's needed, but groups and yields are",
      AuctionIQ.PathsUI is None and AuctionIQ.Paths.Plan is None and AuctionIQ.Paths.MainGroup("Potions", 2906) == "Potions" and AuctionIQ.Paths.DailyYield(2909) is not None
      and not (L.eval("STUB.addonsLoaded or {}")["AuctionIQ_Paths"]))
check("paths: loading it adds the planner to AuctionIQ.Paths", AuctionIQ.Paths.Load() and AuctionIQ.Paths.Plan is not None and AuctionIQ.PathsUI is not None
      and AuctionIQ.Presets is not None and AuctionIQ.TreeView.StepText(L.eval("{1,2,3,4}")) == "1,2,3,+")
check("goal text matches recipes by category", list(AuctionIQ.Paths.Match("I want to sell potions")[0].values()) == [11]
      and list(AuctionIQ.Paths.Match("flasks")[0].values()) == [10])
plan = AuctionIQ.Paths.Plan(L.eval('{ goal = "flasks", points = 20, sync = true, prof = 2906 }'))
check("plan: puts points where the flask gains", plan.steps[1].name == "Node 900" and plan.final > plan.start and plan.budget == 30)
check("plan: describes itself in words", any("Node 900" in plain(l) for l in plan.text.values()) and "Goal:" in plain(plan.text[1]))
AuctionIQ.AdvisorUI.SetPlan(plan)
AuctionIQ.AdvisorUI.Show(10)
check("advisor simulates the plan", AuctionIQ.AdvisorUI.Current().sim is not None)
run('AuctionIQ.AdvisorUI.RowClick(1)')
sa = AuctionIQ.AdvisorUI.QueueAction()
check("advisor: a simulated row offers to queue the live craft instead", sa[0] == "Queue live craft"
      and (sa[1] is not None or sa[2].quality == AuctionIQ.AdvisorUI.SelectedRow().quality))
run('AuctionIQ.AdvisorUI.SetPlan(nil); AuctionIQ.AdvisorUI.SetSimSkill(0)')
check("spec: the trees' layout is read per tab, with links",
      tree.tabs[1].name == "Test Mastery" and list(tree.tabs[1].nodes.values()) == [900, 901]
      and tree.layout[901].parent == 900 and tree.layout[901].y == 600 and tree.layout[901].rank == -1)
marks = AuctionIQ.Paths.Marks(plan)
check("plan marks: each node's planned rank and steps", marks[900].to == max(s.to for s in plan.steps.values() if s.node == 900) and marks[900].steps[1] == 1)
AuctionIQ.Paths.SetCurrent(plan)
saved = [v for v in L.eval("AuctionIQ.db.plans").values() if v.prof == 2906]
check("plan: a summary is saved for Research", len(saved) == 1 and saved[0].final == plan.final and len(list(saved[0].rows.values())) >= 1 and saved[0].steps[1].name == "Node 900")
prow, pfoot = L.eval("AuctionIQ.LedgerUI.Rows('plans', {})")
prow = list(prow.values())
check("plan comparison: each recipe now against planned, and the plan's gold a day", len(prow) >= 1 and ">" in plain(prow[0].cells[3]) and "a day" in plain(pfoot))
run('AuctionIQ.PathsUI.Open()')
drawn = list(AuctionIQ.PathsUI.DrawTree().values())
check("paths: opens in the main window, Operations > Craft > Paths", AuctionIQ.PathsUI.IsShown() and AuctionIQ.UI.Pages().paths.shown and AuctionIQ.LedgerUI.View() == "paths"
      and AuctionIQ.LedgerUI.Section() == "operations" and AuctionIQ.LedgerUI.Group() == "Craft")
check("Craft: Specialization, the weekly checklist and plan payoff by recipe",
      [AuctionIQ.LedgerUI.ViewDef(v).label for v in ["professions", "paths", "plans"]] == ["Weekly knowledge", "Specialization", "Plan payoff by recipe"])
run('AuctionIQ.UI.Refresh()')
kp = plain(L.eval("AuctionIQ.UI.Pages().paths.kpText:GetText()"))
pay = plain(L.eval("AuctionIQ.UI.Pages().paths.payText:GetText()"))
check("Specialization: Knowledge for the profession, then Plan payoff, above Paths",
      kp.startswith("Knowledge  ") and "unspent" in kp and pay.startswith("Plan payoff  ") and "a day" in pay and "points in" in pay)
spent, total = L.eval("AuctionIQ.PathsUI.PlanProgress")(saved[0], AuctionIQ.Spec.Tree(2906))
check("Plan payoff: how many of the plan's points are in the tree now", total == sum(s.to - s["from"] for s in saved[0].steps.values()) and 0 <= spent < total)
run("AuctionIQ.UI.Pages().paths.byRecipe.scripts.OnClick(AuctionIQ.UI.Pages().paths.byRecipe)")
check("Specialization: By recipe opens plan payoff, still in Craft", AuctionIQ.LedgerUI.View() == "plans" and AuctionIQ.LedgerUI.Group() == "Craft" and AuctionIQ.LedgerUI.Section() == "operations")
pt = L.eval("AuctionIQ.AnalyticsViews.PlanText")
check("a plan's effect on a recipe: Concentration saved, quality without it, else profit",
      plain(pt(L.eval("{ label = 'Flasks', saves = 12, from = 100, to = 100 }"))) == "Your plan (Flasks) saves 12 Concentration a craft."
      and plain(pt(L.eval("{ label = 'Flasks', quality = 2, from = 10000, to = 30000 }"))).startswith("Your plan (Flasks) makes it Q2 without Concentration, +")
      and "takes it from" in plain(pt(L.eval("{ label = 'Flasks', from = 10000, to = 30000 }"))))
run('AuctionIQ.PathsUI.Open()')
check("paths tab draws the tree with the plan on it",
      len(drawn) == 2 and drawn[0].planned and drawn[0].steps.startswith("1") and ">" in drawn[0].rank)
# Paths with the profession window closed: your professions from the game, the tree as you've spent it
run("""STUB.oldOpen = AuctionIQ.OpenProfessionID; AuctionIQ.OpenProfessionID = function() return nil end
function GetProfessions() return 1, 2 end
function GetProfessionInfo(i) if i == 1 then return "Alchemy", 0, 1, 1, 0, 0, 171 end return "Herbalism", 0, 1, 1, 0, 0, 182 end""")
profs = [(p.id, p.name) for p in AuctionIQ.PathsUI.Professions().values()]
check("paths: reads your professions from the game, only ones with trees", profs == [(2906, "Alchemy")])
check("paths: shows a profession without its window open", AuctionIQ.PathsUI.Prof() == 2906 and len(list(AuctionIQ.PathsUI.Refresh().values())) == 2)
run('AuctionIQ.PathsUI.Run("potions")')
check("paths: planning asks for the profession window", "Open Alchemy" in plain(AuctionIQ.PathsUI.Text()))
run("AuctionIQ.OpenProfessionID = STUB.oldOpen; GetProfessions = nil; GetProfessionInfo = nil")
groups = list(AuctionIQ.Paths.GoalGroups(2906).values())
check("paths picker: recipes in main groups", [g.name for g in groups] == ["Potions", "Flasks & Phials", "Oils", "Other"])
check("paths picker: each profession has its own groups", L.eval('AuctionIQ.Paths.MainGroup("Weapon Enchants", 2909)') == "Enchants"
      and L.eval('AuctionIQ.Paths.MainGroup("Armor Kits", 2915)') == "Armor Kits" and L.eval('AuctionIQ.Paths.MainGroup("Leather Armor", 2915)') == "Armor"
      and L.eval('AuctionIQ.Paths.MainGroup("Appendix II - Stats", 2913)') is None and L.eval('AuctionIQ.Paths.MainGroup("Powerful Peridots", 2914)') == "Gems")
# Presets: a build per focus from your market, ranked by Monte Carlo
run("STUB.oldOpenP = AuctionIQ.OpenProfessionID; AuctionIQ.OpenProfessionID = function() return 2906 end")
foc = [f.key for f in AuctionIQ.Presets.Focuses(2906).values()]
check("presets: one per main group with recipes (Other left out)", foc == ["Potions", "Flasks & Phials", "Oils"] or foc == ["Potions", "Flasks & Phials"])
ok = L.eval("AuctionIQ.Presets.Build(2906, nil, true)")
pl, stale = L.eval("AuctionIQ.Presets.List(2906)")
pl = list(pl.values())
check("presets: worked out and saved, fresh", ok is True and len(pl) >= 2 and stale is False and all(p.steps is not None for p in pl))
check("presets: each has gold a day with a range from the simulations, and wins adding up to all of them",
      all(p.p10 <= p.mean <= p.p90 for p in pl) and abs(sum(p.wins for p in pl) - 1) < 1e-9)
fl = L.eval("AuctionIQ.Presets.Get(2906, 'Flasks & Phials')")
check("presets: the flask build puts points in the flask node", fl is not None and len(fl.steps) > 0 and fl.steps[1].node == 900 and fl.final > fl.start)
check("presets: the same draw for the same item and run (a fair head to head)",
      L.eval("AuctionIQ.Presets.Draw(7, 10, 1, 0.2)") == L.eval("AuctionIQ.Presets.Draw(7, 10, 1, 0.2)")
      and L.eval("AuctionIQ.Presets.Draw(7, 10, 1, 0.2)") != L.eval("AuctionIQ.Presets.Draw(8, 10, 1, 0.2)"))
mean = L.eval("""(function() local s = 0 for r = 1, 4000 do s = s + AuctionIQ.Presets.Draw(r, 55, 1, 0.3) end return s / 4000 end)()""")
check("presets: a price draw averages out to the price itself", abs(mean - 1) < 0.03)
check("presets: a plan to show from a saved preset, without planning again", len(L.eval("AuctionIQ.Presets.AsPlan(2906, AuctionIQ.Presets.Get(2906, 'Flasks & Phials'))").steps) == len(fl.steps))
memo_n = L.eval("""(function()
  local P = AuctionIQ.Paths
  local memo = {}
  local a = P.Plan({ goal = "flasks", points = 20, sync = true, prof = 2906, memo = memo })
  local n1 = P.stats.evals
  local b = P.Plan({ goal = "flasks", points = 20, sync = true, prof = 2906, memo = memo })
  local n2 = P.stats.evals
  local c = P.Plan({ goal = "flasks", points = 20, sync = true, prof = 2906 })
  local same = #a.steps == #b.steps and a.final == b.final and b.final == c.final and #c.steps == #a.steps
  return n2 - n1, same
end)()""")
check("paths: a recipe at the same ranks is worked out once (a plan sharing the answers asks the advisor nothing new), same plan",
      memo_n[0] == 0 and memo_n[1] is True)
bg = L.eval("""(function()
  local AuctionIQ = AuctionIQ
  local function dump()
    local out = {}
    for _, p in ipairs((AuctionIQ.Presets.List(2906))) do
      local st = {}
      for _, s in ipairs(p.steps) do st[#st + 1] = s.node .. ":" .. s.from .. ">" .. s.to end
      out[#out + 1] = string.format("%s %.4f %.4f %.4f|%s", p.key, p.final, p.mean, p.wins, table.concat(st, ","))
    end
    return table.concat(out, ";")
  end
  local before = dump()
  local saved = AuctionIQ.db.presets
  AuctionIQ.db.presets = {}
  -- a frame budget of 0: every advisor run ends the frame, the most a plan can be split
  local budget = AuctionIQ.Paths.BUDGET_MS
  AuctionIQ.Paths.BUDGET_MS = 0
  AuctionIQ.Presets.Build(2906)
  local frames = 0
  while AuctionIQ.Presets.Running() and frames < 100000 do STUB.RunTimers(); frames = frames + 1 end
  AuctionIQ.Paths.BUDGET_MS = budget
  local after = dump()
  AuctionIQ.db.presets = saved
  return before == after, frames
end)()""")
check("presets: worked out in the background, split over frames, they come out the same as all at once", bg[0] is True and bg[1] > 5)
check("presets: not worked out with the profession closed", L.eval("(AuctionIQ.Presets.Build(2909, nil, true))") is None)
run("AuctionIQ.Paths.ClearCurrent(2906); AuctionIQ.PathsUI.Open(); AuctionIQ.PathsUI.Pick('Flasks & Phials', { 10 })")
pt = [plain(l) for l in AuctionIQ.PathsUI.Text().split("\n")]
check("specialization: picking a group with a preset shows it at once, with its simulations",
      pt[0].startswith("Preset: Flasks & Phials") and any("market simulations" in l for l in pt) and AuctionIQ.Paths.Current(2906).preset is not None)
run("AuctionIQ.Paths.ClearCurrent(2906); AuctionIQ.UI.Pages().paths.presets.scripts.OnClick()")
pt = plain(AuctionIQ.PathsUI.Text())
check("specialization: the presets list, best on your market first", "Presets for your market" in pt and "1. " in pt and "best in" in pt)
cp, spent = L.eval("AuctionIQ.PathsUI.NodeClick(900, 'LeftButton', true)")
ct = plain(AuctionIQ.PathsUI.Text())
check("tree calculator: shift-click adds 5 points, marked on the tree, with gold a day for the focus",
      spent == 5 and cp.steps[1].node == 900 and "Tree calculator: +5 points" in ct and "a day, now" in ct)
cp, spent = L.eval("AuctionIQ.PathsUI.NodeClick(900, 'RightButton', false)")
check("tree calculator: right-click takes one off", spent == 4)
for _ in range(6): L.eval("AuctionIQ.PathsUI.NodeClick(900, 'RightButton', false)")
cp, spent = L.eval("AuctionIQ.PathsUI.NodeClick(900, 'RightButton', false)")
check("tree calculator: never below the points you've spent", spent == 0)
run("AuctionIQ.Paths.ClearCurrent(2906)")
run("AuctionIQ.OpenProfessionID = STUB.oldOpenP")
# Disenchanting: a gathering path, valued by the share of rank 2 materials
run("""STUB.oldTree = AuctionIQ.Spec.Tree
AuctionIQ.SpecData[2909] = { name = "Enchanting", recipes = {}, nodes = {
  [107649] = { nodeID = 107649, maxRank = 10, base = true, stats = { gatherskill = 1 } },
  [107648] = { nodeID = 107648, maxRank = 10, base = true, stats = { gatherskill = 1 } },
  [107647] = { nodeID = 107647, maxRank = 10, base = true, stats = { gatherskill = 1 } },
  [107646] = { nodeID = 107646, maxRank = 10, base = true, stats = { gatherskill = 1 } },
  [107634] = { nodeID = 107648, maxRank = 1, unlock = 5, stats = {}, text = "You have a chance to create more Eversinging Dust." } } }
AuctionIQ.Spec.Tree = function(prof) if prof ~= 2909 then return STUB.oldTree(prof) end
  return { unspent = 10, nodes = { [107649] = { name = "Disenchanting Delegate", rank = 0, max = 10, perks = {}, available = true },
    [107648] = { name = "Dust Deliverer", rank = 0, max = 10, perks = { [107634] = 5 }, parent = 107649 },
    [107647] = { name = "Shard Supplier", rank = -1, max = 10, perks = {}, parent = 107649 },
    [107646] = { name = "Crystal Collector", rank = -1, max = 10, perks = {}, parent = 107649 } } } end
STUB.prices['i:243599'] = { formula_value = 10000 }; STUB.prices['i:243600'] = { formula_value = 30000 }
AuctionIQ.Prices.ClearCache()""")
check("disenchanting: a goal for Enchanting", L.eval('(AuctionIQ.Paths.Yield(2909, "disenchanting"))') is not None
      and L.eval('(AuctionIQ.Paths.Yield(2906, "disenchanting"))') is None and L.eval('(AuctionIQ.Paths.Yield(2909, "potions"))') is None)
check("disenchanting: in the Enchanting picker", any(g.name == "Disenchanting" and g["yield"] for g in AuctionIQ.Paths.GoalGroups(2909).values()))
dp = AuctionIQ.Paths.Plan(L.eval('{ goal = "disenchanting", points = 0, sync = true, prof = 2909 }'))
check("disenchanting: plan puts points into dust when only dust sells", dp.steps[1].name in ("Disenchanting Delegate", "Dust Deliverer")
      and dp.final > dp.start and all(s.name not in ("Shard Supplier", "Crystal Collector") for s in dp.steps.values()))
check("disenchanting: describes the rank 2 share and the perk", any("rank 2 share" in plain(l) for l in dp.text.values())
      and any("more Eversinging Dust" in plain(l) for l in dp.text.values()))
check("disenchanting: default points finish its paths", AuctionIQ.Paths.PathCost(2909, L.eval("{}"), "disenchanting") == 42)
# Disenchanting: what you really loot from items is recorded and used instead of the guess
check("disenchanting: a starting guess before anything is seen", L.eval("(select(2, AuctionIQ.Paths.DailyYield(2909)))") == "guess")
run("""local loot = { { "item:243599", 3, "Item-1-2-3" }, { "item:243600", 1, "Item-1-2-3" }, { "item:243600", 5, "Creature-0-1" } }
GetNumLootItems = function() return #loot end
GetLootSlotLink = function(i) return loot[i][1] end
GetLootSlotInfo = function(i) return nil, nil, loot[i][2] end
GetLootSourceInfo = function(i) return loot[i][3], 1 end
AuctionIQ.Paths.RecordLoot(86400 * 100)""")
ob = L.eval("(AuctionIQ.Paths.Observed(2909, 86400 * 100))")
check("disenchanting: only loot out of items counts", ob.dust.n == 4 and abs(ob.dust.share - 0.25) < 1e-9 and ob.shard.n == 0)
run("STUB.realTime = time; time = function() return 86400 * 100 end")
check("disenchanting: plans use what was really disenchanted", L.eval("(select(2, AuctionIQ.Paths.DailyYield(2909)))") == "seen")
dp2 = AuctionIQ.Paths.Plan(L.eval('{ goal = "disenchanting", points = 0, sync = true, prof = 2909 }'))
check("disenchanting: the plan starts from your real rank 2 share", any("you really got (Eversinging Dust 25%)" in plain(l) for l in dp2.text.values())
      and dp2.startPer.dust.share == 0.25)
run("AuctionIQ.Paths.SetDailyYield(2909, { dust = 10, shard = 1, crystal = 0 })")
check("disenchanting: /aiq de by hand wins", L.eval("(select(2, AuctionIQ.Paths.DailyYield(2909)))") == "set")
run("AuctionIQ.Paths.SetDailyYield(2909, nil); time = STUB.realTime; GetNumLootItems = nil")
run("AuctionIQ.Spec.Tree = STUB.oldTree")
cost = AuctionIQ.Paths.PathCost(2906, L.eval("{ 10 }"))
check("paths: default points finish the path for the goal", cost > 0 and AuctionIQ.Paths.PathCost(2906, L.eval("{ }")) == 0)
run('AuctionIQ.PathsUI.Pick("Flasks & Phials", { 10 })')
check("picking a group plans it", AuctionIQ.PathsUI.DefaultPoints(L.eval("{ 10 }")) == max(0, cost - AuctionIQ.Spec.Tree(2906).unspent))
run("""STUB.btn = CreateFrame("Button"); STUB.btn:Show()
ProfessionsFrame = CreateFrame("Frame"); ProfessionsFrame.SpecPage = CreateFrame("Frame"); ProfessionsFrame.SpecPage:Show()
function ProfessionsFrame.SpecPage:GetTalentButtonByNodeID(id) return id == 900 and STUB.btn or nil end""")
check("game's spec tab gets a badge on each planned node", AuctionIQ.SpecOverlay.Refresh() == 1)
run('AuctionIQ.Paths.ClearCurrent(2906)')
check("clearing the plan takes the badges off", AuctionIQ.SpecOverlay.Refresh() == 0)
run('ProfessionsFrame = nil; AuctionIQ.PathsUI.Toggle()')

# Top gear
c = AuctionIQ.Gear.Candidates()
check("gear: worn and bag items found", len(list(c.tools.values())) == 2 and len(list(c.gear.values())) == 2)
g = AuctionIQ.Gear.Best(m10, None, c)
check("gear: the better tool wins for the flask", g.set is not None and g.gain > 0 and "404" in AuctionIQ.Gear.SwapText(g.set))
# a bag full of gear: the best few are paired, not every pair (900 sets froze the game)
gb = L.eval("""(function(m, c)
  local big = { tools = {}, gear = {}, slots = c.slots }
  for _, t in ipairs(c.tools) do table.insert(big.tools, t) end
  for _, g in ipairs(c.gear) do table.insert(big.gear, g) end
  for k = 1, 6 do table.insert(big.tools, { link = 'item:' .. (700 + k), itemID = 700 + k, stats = AuctionIQ.Stats.New(), bag = 1, bagSlot = k }) end
  for k = 1, 24 do table.insert(big.gear, { link = 'item:' .. (800 + k), itemID = 800 + k, stats = AuctionIQ.Stats.New(), bag = 2, bagSlot = k }) end
  local n, f = 0, AuctionIQ.Advisor.Evaluate
  AuctionIQ.Advisor.Evaluate = function(...) n = n + 1; return f(...) end
  local g = AuctionIQ.Gear.Best(m, nil, big)
  AuctionIQ.Advisor.Evaluate = f
  return { n = n, text = g and g.set and AuctionIQ.Gear.SwapText(g.set) or "" }
end)""")(m10, c)
check("gear: a bag full of gear tries a short list, and the better tool still wins", gb.n <= 80 and "404" in gb.text)
AuctionIQ.Gear.Equip(g.set, c)
check("gear: equip puts the bag tool in the tool slot", L.eval("STUB.equipped[20]") == "item:404")

# Crafting orders
o = AuctionIQ.Orders.Analyze(L.eval("""{ orderID = 77, spellID = 10, minQuality = 2, tipAmount = 1000000, consortiumCut = 100000, customerName = "Bob",
  reagents = { { reagentInfo = { reagent = { itemID = 205 }, dataSlotIndex = 3, quantity = 2 } } } }"""))
orows = list(o.rows.values())
check("order: the customer's reagents aren't charged, the commission is the value",
      o.best.quality == 2 and o.best.cost == 2100000 and o.best.value == 900000 and o.best.profit == 900000 - 2100000)
check("order: qualities under the minimum are marked", orows[0].short == True and L.eval("STUB.orderCall") == 77)
AuctionIQ.AdvisorUI.Render(o)
check("advisor: an order selects its best craft that reaches the quality", AuctionIQ.AdvisorUI.SelectedRow().quality == 2)
run('AuctionIQ.AdvisorUI.RowClick(1)')
oa = AuctionIQ.AdvisorUI.QueueAction()
check("advisor: a row under the order's quality can be selected but not queued", oa[1] is not None and "below the Q2" in oa[1]
      and AuctionIQ.AdvisorUI.QueueSelected()[0] is None and AuctionIQ.Queue.Count() == 0)
check("advisor: order proceeds say they're what the order pays", "what the order pays" in plain(AuctionIQ.AdvisorUI.SourceLine(o)))
# the customer gives part of a slot: we pay for the rest (slot 3 needs 2 of item 205 at 1g, they give 1)
op = AuctionIQ.Orders.Analyze(L.eval("""{ orderID = 77, spellID = 10, minQuality = 2, tipAmount = 1000000, consortiumCut = 100000, customerName = "Bob",
  reagents = { { reagentInfo = { reagent = { itemID = 205 }, dataSlotIndex = 3, quantity = 1 } } } }"""))
check("order: part of a slot from the customer, the rest is ours to pay", op.best.cost == o.best.cost + 10000)
run("STUB.savedQueue = AuctionIQ.db.queue; AuctionIQ.db.queue = {}")
AuctionIQ.Queue.Add(op, op.best, 1)
need205 = [x for x in AuctionIQ.Queue.ShoppingList()[0].values() if x.itemID == 205]
check("order: the queue and shopping list ask for the same remaining units", len(need205) == 1 and need205[0].need == 1)
run("AuctionIQ.db.queue = STUB.savedQueue")
# 3 of the 4 in the quality slot from the customer: only 1 left to pick
oq = AuctionIQ.Orders.Analyze(L.eval("""{ orderID = 77, spellID = 10, minQuality = 1, tipAmount = 1000000, consortiumCut = 0,
  reagents = { { reagentInfo = { reagent = { itemID = 201 }, dataSlotIndex = 1, quantity = 3 } } } }"""))
q1 = [sl for sl in oq.model.qual.values() if sl.index == 1]
check("order: a quality slot the customer part-fills keeps the rest to pick", len(q1) == 1 and q1[0].qty == 1)

# Concentration on the mix with the most gold per point, not just the cheapest mix for the quality:
# with this curve each point of skill makes Concentration much cheaper
run("AuctionIQ.ConcCurves[9902] = { c = { [0] = 1000 }, v = { [0] = 1, [1] = 0 } }; STUB.craftingDataID = 9902")
cm = AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }'))
plain1 = [r for r in cm.rows.values() if r.quality == 1 and not r.concentration][0]
conc1 = [r for r in cm.rows.values() if r.concentration and r["from"] == 1][0]
check("concentration: picks a mix with more skill when it pays more per point", conc1.skill > plain1.skill and conc1.cost > plain1.cost)
run("AuctionIQ.ConcCurves[9902] = nil; STUB.craftingDataID = nil")

# Subrecipes: a reagent an alt crafts for less than buying it is priced at the craft
base10 = AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }')).best.cost
run("""AuctionIQ.db.characters['Sub-Realm'] = { name = 'Sub', professions = { [77] = { name = 'Test Smithing', scan = { at = STUB.now, rows = {
  { recipeID = 50, name = 'Make 205', item = 205, craftEach = 4000 } } } } } }; AuctionIQ.Scan.ClearCrafted()""")
sub10 = AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }'))
check("subrecipe: a reagent you craft for less is priced at the craft", sub10.best.cost == base10 - 2 * (10000 - 4000))
cl = [x for x in AuctionIQ.Advisor.CostLines(sub10, sub10.best.picks).values() if x.name == "item 205"]
check("subrecipe: the reagent line says who crafts it", len(cl) == 1 and cl[0].crafted and cl[0].crafted.char == "Sub")
run("AuctionIQ.db.settings.subrecipes = false")
check("subrecipe: off in Settings, reagents are bought", AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }')).best.cost == base10)
run("AuctionIQ.db.settings.subrecipes = nil")
run("AuctionIQ.db.characters['Sub-Realm'].professions[77].scan.at = STUB.now - 30 * 86400; AuctionIQ.Scan.ClearCrafted()")
check("subrecipe: a stale scan isn't used", AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }')).best.cost == base10)
run("AuctionIQ.db.characters['Sub-Realm'].professions[77].scan.at = STUB.now; AuctionIQ.db.characters['Sub-Realm'].professions[77].scan.rows[1].viaCraft = true; AuctionIQ.Scan.ClearCrafted()")
check("subrecipe: one level deep, a craft priced by crafted reagents isn't used", AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }')).best.cost == base10)
run("AuctionIQ.db.characters['Sub-Realm'] = nil; AuctionIQ.Scan.ClearCrafted()")

# Recraft
rc = AuctionIQ.Advisor.Analyze(10, L.eval('{ allocationGUID = "g1", recraftQuality = 1 }'))
check("recraft: profit is the better item less the one you have", rc.best.quality == 2 and rc.best.profit == 2850000 - 2120000 - 950000)

# The cheapest-reagent frontier is worked out once per recipe and price set, then reused
run("STUB.fm = AuctionIQ.Advisor.Measure(10, { professionID = 2906 }) or AuctionIQ.Advisor.Analyze(10).model")
f1 = L.eval("(function() local m = STUB.fm; m.frontierCache = nil; local a = AuctionIQ.Advisor.Cheapest(m, 0); local c1 = m.frontierCache; local b = AuctionIQ.Advisor.Cheapest(m, 20); return { same = m.frontierCache == c1, n = #a } end)()")
check("optimizer: the frontier is reused between calls at different skill", f1.same and f1.n > 0)
f2 = L.eval("""(function() local m = STUB.fm; local c1 = m.frontierCache; local id = m.qual[1].items[1]
  local old = STUB.prices['i:' .. id]; STUB.prices['i:' .. id] = { mat = 1 }; AuctionIQ.Prices.ClearCache()
  AuctionIQ.Advisor.Cheapest(m, 0); local changed = m.frontierCache ~= c1
  STUB.prices['i:' .. id] = old; AuctionIQ.Prices.ClearCache(); return changed end)()""")
check("optimizer: a reagent price change rebuilds the frontier", f2)
# Recipe scan
run('AuctionIQ.ScanUI.Toggle(); for i = 1, 20 do STUB.RunTimers() end')
sr = AuctionIQ.Scan.Results(2906)
names = [r.name for r in sr.rows.values()]
check("scan: every learned recipe with a result, saved", "Test Flask" in names and "Test Potion" in names)
pot = [r for r in sr.rows.values() if r.name == "Test Potion"][0]
# a scan that runs out of frame time pauses inside a recipe and finishes it next frame, same results
before = sorted((r.name, r.profit) for r in sr.rows.values())
run("""STUB.tick = 0; STUB.scanSteps = 0; debugprofilestop = function() STUB.tick = STUB.tick + 10; return STUB.tick end
AuctionIQ.Scan.Run(function() STUB.scanSteps = STUB.scanSteps + 1 end)
for i = 1, 400 do if AuctionIQ.Scan.IsRunning() then STUB.RunTimers() end end
debugprofilestop = nil""")
after = sorted((r.name, r.profit) for r in AuctionIQ.Scan.Results(2906).rows.values())
check("scan: a slow frame pauses part-way through a recipe and the results come out the same",
      not AuctionIQ.Scan.IsRunning() and after == before and L.eval("STUB.scanSteps") > len(before))
sf = L.eval("""(function()
  local A = AuctionIQ.Advisor
  local oldM, oldK = A.Measure, AuctionIQ.AdvisorUI.KNOWN_AGE
  local out = {}
  -- one recipe errors: it keeps its last row, the others are rescanned, and the scan says so
  A.Measure = function(id, ...) if AuctionIQ.Scan.Results(2906) and id == 11 then error("boom") end return oldM(id, ...) end
  AuctionIQ.Scan.Run(nil, function(rows, why, report) out.why1, out.failed1 = why, report and report.failed end)
  for i = 1, 40 do if AuctionIQ.Scan.IsRunning() then STUB.RunTimers() end end
  local names = {}
  for _, r in ipairs(AuctionIQ.Scan.Results(2906).rows) do names[r.name] = r.stale and "stale" or "fresh" end
  out.potion, out.flask = names["Test Potion"], names["Test Flask"]
  -- every recipe errors: nothing is saved over the last scan, and the callback says it failed
  local before = #AuctionIQ.Scan.Results(2906).rows
  A.Measure = function() error("boom") end
  AuctionIQ.Scan.Run(nil, function(rows, why) out.why2 = why end)
  for i = 1, 40 do if AuctionIQ.Scan.IsRunning() then STUB.RunTimers() end end
  out.kept = #AuctionIQ.Scan.Results(2906).rows == before
  A.Measure = oldM
  return out
end)()""")
check("scan: a recipe that errors keeps its last row (marked stale), the rest rescan, and the scan reports it",
      sf.why1 is None and sf.failed1 == 1 and sf.potion == "stale" and sf.flask == "fresh")
check("scan: when every recipe errors the last good scan is kept and the callback names the failure",
      sf.kept and sf.why2 is not None and "boom" in sf.why2)
run("""AuctionIQ.Scan.Run(); for i = 1, 40 do if AuctionIQ.Scan.IsRunning() then STUB.RunTimers() end end""")
run("""AuctionIQ.Scan.Run(); AuctionIQ.Scan.Stop(); for i = 1, 20 do STUB.RunTimers() end""")
check("scan: Stop ends a running scan", not AuctionIQ.Scan.IsRunning())
# a craft makes its base 2 plus Multicraft's average extra, as the profit per craft counts them
yb = 2 + (pot.accounts.extraItems or 0)
yc = 2 + (pot.concAccounts.extraItems or 0)
plainDay = pot.profit * 10 / yb
cc = min(10 / yc, L.eval("AuctionIQ.CONC_PER_HOUR") * 24 / pot.avgConcentration)
concDay = cc * pot.concProfit + max(0, 10 / yb - cc * yc / yb) * pot.profit
check("scan: gold a day = profit x units sold (up to the cap) / items per craft, Multicraft included",
      (pot.accounts.extraItems or 0) > 0 and abs(pot.perDay - max(plainDay, concDay)) < 1e-3)
# Concentration making a better item: it sells to its own buyers, on top of the plain crafts
run("""STUB.oldSold = AuctionIQ.Advisor.SoldPerDay; AuctionIQ.Advisor.SoldPerDay = function(id) return id == 900 and 10 or 2 end""")
sm = L.eval("""AuctionIQ.Scan.Summary({ recipeID = 1, name = 'x', made = 2,
  best = { profit = 100, cost = 50, item = 900, quality = 1, parts = { mc = 0.2, extraItems = 2.33 } },
  bestConc = { profit = 300, item = 901, quality = 2, avgConcentration = 1, concentration = 1, parts = { mc = 0, extraItems = 0 } } })""")
run("AuctionIQ.Advisor.SoldPerDay = STUB.oldSold")
check("scan: a better item from Concentration adds its own sales to the plain crafts",
      abs(sm.perDay - (100 * 10 / 2.466 + 300 * 2 / 2)) < 1e-6)
top = list(AuctionIQ.Scan.Top(2906, 1).values())
tl = [(plain(l[1]), plain(l[2])) for l in AuctionIQ.TooltipBreakdown("i:302").values()]
names = [t[0] for t in tl]
acc = pot = [r for r in sr.rows.values() if r.item == 302 or r.concItem == 302][0]
short_n = len(list(AuctionIQ.TooltipShort("i:302").values()))
check("tooltip, Shift: the short lines, then the scan's breakdown: break-even, then each reagent",
      names[0] == "AuctionIQ" and "Breakdown" in names and names.index("Breakdown") >= short_n
      and names.index("  Break-even, each") < min(i for i, n in enumerate(names) if n.startswith("  item 20") and "\u00d7" in n)
      and all(not n.startswith("Crafting, per craft") and n != "  Revenue after cut" for n in names))
flask = [r for r in sr.rows.values() if r.item == 302][0]
check("scan: crafting cost per item, Resourcefulness and Multicraft counted", flask.craftEach and 0 < flask.craftEach <= flask.cost)
run('STUB.prices["i:302"].mat = 10000; AuctionIQ.Prices.ClearCache()')
bc = AuctionIQ.Scan.BuyOrCraft(flask)
check("buy or craft: a listing under the crafting cost says buy", bc.buy == 10000 and bc.save > 0 and bc.flip == 3000000 * 0.95 - 10000)
run('STUB.prices["i:302"].mat = nil; AuctionIQ.Prices.ClearCache()')
check("scan: top recipe by profit", len(top) == 1 and top[0].profit == max(r.profit or 0 for r in sr.rows.values()))

# Queue on a Concentration budget
run('AuctionIQ.Queue.Clear()')
dry = AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 100, dry = true }"))
check("fill: a dry run lists the plan (Craft window's Fill queue hover) and queues nothing",
      AuctionIQ.Queue.Count() == 0 and dry.conc == 1 and sum(x.n for x in dry.entries.values()) == dry.conc + dry.plain and list(dry.entries.values())[0].conc)
plan = AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 100 }"))
qs = list(AuctionIQ.db.queue.values())
cq = [e for e in qs if e.concentration]
check("fill: Concentration crafts stay within the budget", plan.conc == 1 and plan.points == 80 and plan.conc == sum(e.qty for e in cq))
check("fill: profitable crafts without Concentration are added too", plan.plain > 0 and any(not e.concentration for e in qs))
check("fill: crafts per recipe stop at what sells in a day", all(e.qty <= 10 for e in qs))
run('AuctionIQ.Queue.Clear()')
plan0 = AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 0 }"))
check("fill: no Concentration, no Concentration crafts", plan0.conc == 0 and plan0.points == 0)
run('AuctionIQ.Queue.Clear()')
scan_cols = list(AuctionIQ.ScanUI.Refresh().values())
# Crafting window: a bag change re-prices every row. The redraw works out rows for ROW_BUDGET_MS,
# shows the last numbers for the rest, and finishes them over the next frames, then draws once.
bgr = L.eval("""(function()
  local SUI = AuctionIQ.ScanUI
  local dps = debugprofilestop
  debugprofilestop = dps or function() return os.clock() * 1000 end
  SUI.Open()
  local sync = SUI.Refresh()
  SUI.background, SUI.ROW_BUDGET_MS, SUI.ROW_AGE = true, -1, 60
  SUI.InvalidateRows()
  local out = { during = SUI.Refresh(), waiting = SUI.waiting, steps = 0 }
  while SUI.waiting > 0 and out.steps < 50 do STUB.RunTimers(); out.steps = out.steps + 1 end
  out.after = SUI.Refresh()
  out.same = #out.after == #sync
  for i = 1, #sync do if out.after[i] ~= sync[i] or out.during[i] ~= sync[i] then out.same = false end end
  -- closing the window stops the job: nothing is left scheduled
  SUI.InvalidateRows(); SUI.Refresh()
  out.waiting2 = SUI.waiting
  SUI.Toggle() -- hide
  STUB.RunTimers()
  out.stopped = AuctionIQ.ScanUI.IsShown() == false
  SUI.Open()
  SUI.background, SUI.ROW_BUDGET_MS, SUI.ROW_AGE = false, 4, -1
  SUI.InvalidateRows(); SUI.Refresh()
  debugprofilestop = dps
  return out
end)()""")
check("crafting window: a bag change shows the last numbers at once and finishes re-pricing over the next frames, same result",
      bgr.waiting > 0 and bgr.steps >= 1 and bgr.same and bgr.waiting2 > 0 and bgr.stopped)
# One craft plan: the plan the scan saved and the plan the live advisor makes are the same craft
# (who, rank, Concentration, exact reagents and shopping), for every scanned recipe, plain and
# Concentration; and each says where its numbers come from.
pl = L.eval("""(function()
  local P, A = AuctionIQ.Plan, AuctionIQ.Advisor
  local s = AuctionIQ.Scan.Results(AuctionIQ.OpenProfessionID())
  local out = { checked = 0, same = true, shop = true, ing = true, bad = {} }
  local function shopKey(e) local t = {}; for _, x in ipairs(e.shop) do t[#t + 1] = x.itemID .. "x" .. x.n end; table.sort(t); return table.concat(t, ",") end
  for _, row in ipairs(s.rows) do
    local res = A.Analyze(row.recipeID, { professionID = AuctionIQ.OpenProfessionID() })
    for _, conc in ipairs({ false, true }) do
      local fromScan = P.FromScan(AuctionIQ.CharacterKey(), AuctionIQ.Me(), row, conc)
      local live = conc and res.bestConc or res.best
      if fromScan and live then
        local fromLive = P.FromAdvisor(res, live)
        out.checked = out.checked + 1
        if not P.Same(fromScan, fromLive) then out.same = false; out.bad[#out.bad + 1] = row.name .. (conc and " conc" or "") end
        if shopKey(fromScan) ~= shopKey(fromLive) then out.shop = false end
        if conc and not (fromScan.ingenuity and fromScan.refund) then out.ing = false end
      end
    end
  end
  local e = P.FromScan(AuctionIQ.CharacterKey(), AuctionIQ.Me(), s.rows[1], false)
  out.label, out.stale = P.Provenance(e, (e.at or 0) + 7200)
  out.label2, out.stale2 = P.Provenance(e, (e.at or 0) + 3 * 86400)
  out.src = e.source
  return out
end)()""")
check("craft plan: the saved scan's plan and the live advisor's are the same craft, plain and Concentration",
      pl.checked >= 2 and pl.same and pl.shop)
check("craft plan: a scan's Concentration plan carries its Ingenuity chance and refund, as the advisor's does", pl.ing)
check("craft plan: says who, how old and which prices (2h ago, fresh; 3 days ago, stale)",
      pl.src == "scan" and pl.label.startswith("Seyko, scanned 2h ago") and not pl.stale and "3 days ago" in pl.label2 and pl.stale2)
# The batch decision a scan row's panel shows: the same numbers Decide works out for that batch
pb = L.eval("""(function()
  local P, D = AuctionIQ.Plan, AuctionIQ.Decide
  local s = AuctionIQ.Scan.Results(AuctionIQ.OpenProfessionID())
  local row
  for _, r in ipairs(s.rows) do if r.concProfit and r.profit and D.ScanInputs(r, false) then row = r; break end end
  local out = { found = row ~= nil }
  if not row then return out end
  local b = P.Batch(row, false, 4, { gold = 10^9, now = row.at + 60 })
  local inp = D.ScanInputs(row, false)
  local mat, cash = D.BatchCost(inp, 4)
  local sc = D.Scenarios(inp, 4, { held = inp.have(inp.item) })
  out.n, out.cashOk, out.netOk, out.leftOk = b.n, b.cashNow == cash and b.material == mat, math.abs(b.net - sc.expected.net) < 1e-6, math.abs(b.stockLeft - sc.expected.left) < 1e-6
  out.be = b.breakEven == row.breakEven
  out.firstChoice = b.choices[1].key
  out.fresh = not b.stale
  out.noWait = true; for _, c in ipairs(b.choices) do if c.key == "wait" then out.noWait = false end end
  local old = P.Batch(row, false, 4, { now = row.at + 3 * 86400 })
  out.oldWait = false; for _, c in ipairs(old.choices) do if c.key == "wait" then out.oldWait = true end end
  -- Concentration: against the plain craft only when you can make it now
  local r2 = setmetatable({ canMake = 5 }, { __index = row })
  local r0 = setmetatable({ canMake = 0 }, { __index = row })
  local gp, g0 = P.Batch(r2, true, 1).gain, P.Batch(r0, true, 1).gain
  out.versus = gp and gp.versus, g0 and g0.versus
  out.v1, out.v0 = gp and gp.versus, g0 and g0.versus
  local avg = row.avgConcentration or row.concentration
  out.ppOk = gp and math.abs(gp.perPoint - (row.concProfit - math.max(0, row.profit)) / avg) < 1e-6
  out.p0Ok = g0 and math.abs(g0.perPoint - row.concProfit / avg) < 1e-6
  -- the panel rows (profession window closed: the scan's numbers, not the live card)
  local SUI = AuctionIQ.ScanUI
  local lc = SUI.LiveCard; SUI.LiveCard = function() return nil end
  local panel = SUI.RecipePanel(row, 4)
  SUI.LiveCard = lc
  out.labels = {}
  for _, x in ipairs(panel.tiles) do out.labels[#out.labels + 1] = x.head end
  out.chips = {}
  for _, x in ipairs(panel.chips) do out.chips[#out.chips + 1] = x.text end
  out.nbest = 0
  for _, x in ipairs(panel.tiles) do if x.best then out.nbest = out.nbest + 1 end end
  out.tipped = panel.tiles[1].tip ~= nil and panel.tiles[2].tip ~= nil
  out.nofigs = panel.figures == nil
  out.queue = panel.actions[1].label
  return out
end)()""")
check("crafting plan panel: a scan row has a batch to decide on", pb.found)
check("crafting plan panel: cash now, material, expected net and stock left are Decide's numbers for that batch, break-even the scan's",
      pb.n == 4 and pb.cashOk and pb.netOk and pb.leftOk and pb.be)
check("crafting plan panel: craft comes first among the choices; wait appears only when the numbers are stale (or stock covers)",
      pb.firstChoice == "craft" and pb.fresh and pb.noWait and pb.oldWait)
check("crafting plan panel: Concentration gain per point is over the plain craft when you can make it, else over not crafting",
      pb.v1 == "plain" and pb.v0 == "nothing" and pb.ppOk and pb.p0Ok)
labels = list(pb.labels.values())
chips = [plain(x) for x in pb.chips.values()]
check("craft card: two tiles, with and without Concentration, one called out BEST, each hovering its statement",
      len(labels) == 2 and re.search(r" \d+$", labels[0]) is not None and labels[1] == "No Conc" and pb.nbest == 1 and pb.tipped)
dl = L.eval("""(function()
  local e = { units = 1.4, source = "blend", sold = 12, listed = 9, region = 340, cap = 10, capped = true, low = 0.9, high = 2.1, weight = 0.5 }
  local out = {}
  for _, l in ipairs(AuctionIQ.Demand.Lines(e)) do out[#out + 1] = tostring(l[1]) .. "=" .. tostring(l[2]) end
  return table.concat(out, "|") end)()""")
check("sells a day hover: the rate, its likely range, your sales and the region's, a figure a line",
      dl == "Sells a day=1.4|  Likely=0.9 to 2.1|  Your sales=12 in 9 days|  Region=340 (capped at 10)")
check("craft card: chips for what sells a day and how many you are able to craft",
      len(chips) == 2 and chips[0].endswith("sell a day") and chips[1].endswith("able to craft"))
check("craft card: no big figures (the list shows profit and gold a day), and Queue with the amount asked", pb.nofigs
      and plain(pb.queue).startswith("Queue 4"))
check("scan shows profit with Concentration", any(r.concProfit for r in sr.rows.values()))
check("scan: each recipe tagged with the expansion the window has open", sr.currentLine == 2906
      and all(r.line == 2906 for r in sr.rows.values()))
ex = L.eval("""(function()
  local ui = C_TradeSkillUI
  STUB.oldLine11 = true
  local mid = {}
  for _, id in ipairs(AuctionIQ.Scan.Recipes()) do mid[id] = true end
  local oldChild = ui.GetChildProfessionInfo
  ui.GetChildProfessionInfo = function() local c = oldChild(); c.professionID = 2871; return c end
  local ka = AuctionIQ.Scan.Recipes()
  ui.GetChildProfessionInfo = oldChild
  -- a saved row from another expansion stays out of the list
  local rows = AuctionIQ.Scan.Results(2906).rows
  local keep = rows[1].line
  rows[1].line = 2871
  AuctionIQ.ScanUI.InvalidateRows()
  local shown = AuctionIQ.ScanUI.Refresh()
  rows[1].line = keep
  AuctionIQ.ScanUI.InvalidateRows()
  STUB.oldLine11 = nil
  local hid = true
  for _, t in ipairs(shown) do if t:find(rows[1].name, 1, true) == 1 then hid = false end end
  return { midHas11 = mid[11] == true, midHas10 = mid[10] == true, ka = #ka == 1 and ka[1] == 11, hid = hid }
end)()""")
check("scan: only the expansion the profession window has open is scanned (Midnight by default, Khaz Algar when switched)",
      not ex.midHas11 and ex.midHas10 and ex.ka)
check("scan: a saved row from another expansion stays out of the list", ex.hid)
# Scan to queue: the selected recipe's plain and Concentration crafts, each queued as shown
pot = [r for r in AuctionIQ.Scan.Results(2906).rows.values() if r.name == "Test Potion"][0]
run(f"AuctionIQ.Queue.Clear(); AuctionIQ.ScanUI.Select({pot.recipeID})")
check("scan: a click selects the recipe, the strip shows it", AuctionIQ.ScanUI.Selected() == pot.recipeID and AuctionIQ.ScanUI.SelectedRow().name == "Test Potion")
idx = [i for i, t in enumerate(list(AuctionIQ.ScanUI.Refresh().values())) if t.startswith("Test Flask")][0]
run(f"STUB.shift = true; AuctionIQ.ScanUI.Click({idx + 1}); STUB.shift = false")
check("scan: shift-clicking a recipe selects it and queues nothing", AuctionIQ.Queue.Count() == 0 and AuctionIQ.ScanUI.SelectedRow().name == "Test Flask")
run(f"AuctionIQ.ScanUI.Select({pot.recipeID}); AuctionIQ.ScanUI.SetQty(2); AuctionIQ.ScanUI.QueueSelected(true)")
qc = list(AuctionIQ.db.queue.values())
check("scan: Queue with Concentration queues the Concentration craft the row shows",
      len(qc) == 1 and qc[0].concentration == pot.concentration and qc[0].quality == pot.concQuality and qc[0].qty == 2)
run("AuctionIQ.ScanUI.QueueSelected(false, 1)")
qp = [e for e in AuctionIQ.db.queue.values() if not e.concentration]
check("scan: Queue plain queues the plain craft, apart from the Concentration one",
      len(qp) == 1 and qp[0].quality == pot.quality and qp[0].qty == 1 and AuctionIQ.Queue.Count() == 3)
noconc = [r for r in AuctionIQ.Scan.Results(2906).rows.values() if not r.concProfit]
if noconc:
    e, why = AuctionIQ.ScanUI.ScanEntry(noconc[0], True)
    check("scan: no Concentration craft, nothing to queue with it", e is None and "no Concentration craft" in why)
run("AuctionIQ.Queue.Clear()")
sl = [x for x in AuctionIQ.ScanUI.Refresh().values() if not x.startswith("== ")]
days = [int(x.rsplit("day=", 1)[1]) for x in sl]
profits = [int(x.split(" profit=", 1)[1].split(" ")[0]) for x in sl]
check("scan: one list, ranked by profit", len(sl) > 0 and profits == sorted(profits, reverse=True) and all(" day=" in x for x in sl))
check("scan: the potion is on the list", any(x.startswith("Test Potion profit=") for x in AuctionIQ.ScanUI.Refresh().values()))
# the Craft list is the narrow window of the render: a strip, the list, the card under it, a footer
nw = L.eval("""(function()
  local S = AuctionIQ.ScanUI
  local f = _G.AuctionIQScan
  local out = { w = f.w, h = f.h }
  out.conc, out.orders, out.first = S.DrawStrip()
  out.short = { AuctionIQ.ShortMoney(11400000), AuctionIQ.ShortMoney(960000, true), AuctionIQ.ShortMoney(-230000), AuctionIQ.ShortMoney(8500) }
  local r = { name = 'x', recipeID = 1, profit = 20000, bestCan = 0, accounts = {} }
  out.buy = S.RecipePanel(r, 3).actions[1].label
  r.bestCan = 2
  out.max = S.RecipePanel(r, 3).actions[1].label
  return out end)()""")
check("craft list: a narrow window, 430 wide", nw.w == 430 and nw.h > 400)
check("craft list: the strip says Concentration and links Orders and First crafts",
      plain(nw.orders).startswith("Orders") and plain(nw.first).startswith("First crafts") and nw.conc is not None)
check("craft list: short gold, signed gains", list(nw.short.values()) == ["1,140g", "+96g", "-23g", "85s"])
check("craft card: Queue says buy reagents when you can make none now, Max when some",
      plain(nw.buy) == "Queue 3, buy reagents" and plain(nw.max) == "Queue 3 \u00b7 Max 2")


# Cooldowns
run('STUB.Fire("TRADE_SKILL_SHOW"); STUB.RunTimers()')
cd = list(AuctionIQ.Cooldowns.All().values())
check("cooldowns recorded and listed", len(cd) == 1 and cd[0].name == "Phoenix Oil" and cd[0].ready == False)

# The recipe walk: a profession's recipes over frames, and not again within a few minutes
wk = L.eval("""(function()
  local AuctionIQ, P = AuctionIQ, AuctionIQ.Professions
  local p = AuctionIQ.Me().professions[2906]
  local frames, keepMs, keepIDs = 0, P.WALK_MS, STUB.recipeIDs
  local ids = {}
  for i = 1, 40 do ids[i] = ({ 1, 2, 3, 10, 11 })[(i - 1) % 5 + 1] end
  STUB.recipeIDs = ids
  P.WALK_MS = 0 -- a pause every 8 recipes
  local keepClock = debugprofilestop
  debugprofilestop = function() return os.clock() * 1000 end
  local best = AuctionIQ.BestCrafts()
  p.walkAt = nil
  local started = P.Walk(2906, p, true)
  local doneAfter
  for i = 1, 20 do STUB.RunTimers(); frames = frames + 1; if p.walkAt and not doneAfter then doneAfter = frames end end
  P.WALK_MS, STUB.recipeIDs, debugprofilestop = keepMs, keepIDs, keepClock
  local again = P.Walk(2906, p)
  local cd = p.cooldowns[1]
  local same = #best == #p.crafts
  for i, x in ipairs(best) do same = same and p.crafts[i].recipeID == x.recipeID and p.crafts[i].profit == x.profit end
  return { started = started, frames = doneAfter, same = same, again = again, cd = cd and cd.name }
end)()""")
check("recipe walk: spread over frames, a pause every 8 recipes, and the same best crafts", wk.started and wk.frames == 5 and wk.same)
check("recipe walk: not again within a few minutes, but its cooldowns are read again", wk.again is False and wk.cd == "Phoenix Oil")
perf = L.eval("(function() STUB.Fire('PLAYER_LOGOUT'); return AuctionIQ.db.debug and AuctionIQ.db.debug.perf end)()")
check("perf: the costliest timings are kept in the saved variables at logout", perf is not None and len(list(perf.by.values())) >= 1)
pm = L.eval("""(function()
  AuctionIQ.PerfReset()
  AuctionIQ.Measure("craft window redraw", function() end)
  AuctionIQ.MeasureAdd("craft window redraw", 12)
  AuctionIQ.MeasureAdd("item tooltip", 3)
  -- three frames: 10 ms, 40 ms, 120 ms
  STUB.printed = {}; local oldP = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end
  for _, ms in ipairs({ 10, 40, 120 }) do AuctionIQ.PerfFrame(ms / 1000) end
  SlashCmdList.AUCTIONIQ("perf mark Craft clicks")
  SlashCmdList.AUCTIONIQ("perf mark")
  AuctionIQ.Print = oldP
  local e = AuctionIQ.db.debug.baseline["craft clicks"]
  return { top = e.by[1].name, max = e.by[1].max, n = #e.by, frames = e.frames.n, b1 = e.frames.bands[1], b3 = e.frames.bands[3], b5 = e.frames.bands[5],
    fmax = e.frames.max, after = next(AuctionIQ.perf.by) == nil, said = STUB.printed[1], usage = STUB.printed[2] }
end)()""")
check("perf mark: a workload's timings and frame times are saved under its name, slowest first, then reset",
      pm.top == "craft window redraw" and pm.max == 12 and pm.n == 2 and pm.frames == 3 and pm.b1 == 1 and pm.b3 == 1 and pm.b5 == 1
      and pm.fmax == 120 and pm.after and 'saved "craft clicks"' in pm.said and "1 over 50 ms" in pm.said and "/aiq perf mark <workload>" in pm.usage)

# unit events: AuctionIQ hears its UNIT_ events for the player only, so a raid's or a city's
# nameplates never reach Lua
ue = L.eval("""(function()
  local got = {}
  AuctionIQ.OnPlayer("UNIT_TEST_EVENT", function(_, unit, x) table.insert(got, unit .. ":" .. tostring(x)) end)
  STUB.Fire("UNIT_TEST_EVENT", "nameplate3", 1)
  STUB.Fire("UNIT_TEST_EVENT", "raid12", 2)
  STUB.Fire("UNIT_TEST_EVENT", "player", 3)
  local onAll = 0
  for _, list in pairs(AuctionIQ.handlers) do onAll = onAll + #list end
  return { n = #got, first = got[1], auraOnShared = AuctionIQ.handlers.UNIT_AURA == nil,
    castOnShared = AuctionIQ.handlers.UNIT_SPELLCAST_SUCCEEDED == nil, aura = #(AuctionIQ.unitHandlers.UNIT_AURA or {}) }
end)()""")
check("unit events: only the player's reach AuctionIQ's handlers", ue.n == 1 and ue.first == "player:3")
check("unit events: auras and casts are heard for the player only, not on the shared frame",
      ue.auraOnShared and ue.castOnShared and ue.aura >= 2)

# the game's add-on profiler in /aiq perf
pf = L.eval("""(function()
  local vals = { [0] = 0.08, [1] = 0.21, [4] = 212.5, [5] = 40, [6] = 12, [7] = 5, [8] = 2, [9] = 1 }
  C_AddOnProfiler = { IsEnabled = function() return true end,
    GetAddOnMetric = function(name, m) return name == "AuctionIQ" and vals[m] or 0 end,
    GetOverallMetric = function(m) return m == 1 and 0.84 or 0 end }
  local lines = AuctionIQ.PerfLines()
  local m = AuctionIQ.ProfilerMetrics()
  AuctionIQ.PerfReset()
  local e = AuctionIQ.PerfMark("profiler check")
  C_AddOnProfiler = nil
  local none = AuctionIQ.ProfilerLines()[1]
  local found
  for _, l in ipairs(lines) do if l:find("Game profiler", 1, true) then found = l end end
  local counts
  for _, l in ipairs(lines) do if l:find("over 5 ms", 1, true) then counts = l end end
  return { line = found, counts = counts, peak = m.addon.PeakTime, over5 = m.addon.CountTimeOver5Ms, saved = e.profiler and e.profiler.addon.CountTimeOver5Ms, none = none }
end)()""")
check("perf: /aiq perf shows the game profiler's recent average, its share of all add-ons and the peak",
      pf.line is not None and "0.210 ms a frame lately, 25% of all add-ons" in pf.line and "peak 212.5 ms" in pf.line)
check("perf: and how many frames went over 1, 5, 10, 50 and 100 ms", pf.counts is not None and "over 5 ms 12" in pf.counts and "over 100 ms 1" in pf.counts)
check("perf: a perf mark keeps the profiler's readings with the workload", pf.saved == 12 and pf.peak == 212.5 and pf.over5 == 12)
check("perf: a client without the profiler says so", pf.none == "Game profiler: not available on this client")
pi = L.eval("""(function()
  STUB.printed = {}; local oldP = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end
  local kb = 1000
  local oldU, oldG = UpdateAddOnMemoryUsage, GetAddOnMemoryUsage
  UpdateAddOnMemoryUsage = function() end
  GetAddOnMemoryUsage = function() kb = kb + 30; return kb end
  SlashCmdList.AUCTIONIQ("perf idle")
  STUB.RunTimers()
  AuctionIQ.Print = oldP
  UpdateAddOnMemoryUsage, GetAddOnMemoryUsage = oldU, oldG
  return { a = STUB.printed[1], b = STUB.printed[2] }
end)()""")
check("perf idle: memory now, and a minute later as KB a minute", pi.a is not None and "Stand still" in pi.a and pi.b is not None and "KB a minute" in pi.b)

# Craft results log
AuctionIQ.AdvisorUI.Show(10)
run('C_TradeSkillUI.CraftRecipe(10, 1, {}, nil, nil, false)')
run('STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 2, multicraft = 1, resourcesReturned = { { itemID = 204, quantity = 1 } } })')
lr = list(AuctionIQ.Log.Rows().values())[0]
check("results log: craft, Multicraft proc and saved reagents counted",
      lr.crafts == 1 and lr.e.mcProcs == 1 and lr.e.saved == 300000 and lr.e.value == 2 * 3000000 * 0.95 and lr.expected == 730000)

# Decisions: break-even, Concentration over plain, evidence, Concentration forecast, batch outcomes
check("craft log: the forecast's yield is kept with the craft", lr.e.fcCrafts == 1 and lr.e["fcItems"] == 2 and abs(lr.e.expItems - 1) < 1e-9)
st = AuctionIQ.Log.Stages("Seyko", 10, lr.e)
check("craft log: forecast, actual and realized are kept apart", st.forecast == 730000 and st.actual == lr.actual
      and st.produced["items"] == 2 and abs(st.produced.gold - 2850000) < 1 and st.realized.made == 2 and st.realized.sold == 0 and st.realized.unsold == 2)
sl3 = [plain(x[1]) for x in AuctionIQ.Log.StageLines(L.eval("function(s) return { name = 'Test Flask', char = 'Seyko', stages = s } end")(st)).values()]
check("craft log: the hover says unsold items aren't realized and the matching is estimated",
      any("unsold, estimated value (not realized)" in x for x in sl3) and any("Estimated attribution" in x for x in sl3))
wf = list(AuctionIQ.Log.Waterfall(st).values())
def wsum(a, b): return sum(x[2] for x in wf[a:b])
ai = [i for i, x in enumerate(wf) if x[1] == "Actual at market"][0]
check("waterfall: the steps add up from forecast to actual to realized",
      wf[0][1] == "Forecast at craft time" and wf[-1][1] == "Realized" and abs(wf[0][2] + wsum(1, ai) - wf[ai][2]) < 1
      and abs(wf[ai][2] + wsum(ai + 1, len(wf) - 1) - wf[-1][2]) < 1)
check("waterfall: the cost basis has its own step, named after the basis the forecast used",
      any(x[1].startswith("Cost basis: ") and "to today's price" in x[1] for x in wf) and st.basis is not None)
# A queued craft costed on another basis than today's price: the difference is its own step, not "market"
cb = L.eval("""(function()
  local Lg = AuctionIQ.Log
  local me = AuctionIQ.Me(); local oldLog = me.log; me.log = {}
  local oldStore = AuctionIQ.db.batches; AuctionIQ.db.batches = {}
  local cur = AuctionIQ.AdvisorUI.Current()
  -- the queue's forecast: reagents at 1,000,000 on the paid basis; the same reagents at today's price differ
  Lg.Expect({ recipeID = 10, cost = 1000000, profit = 500000, name = 'Test Flask', item = 302, basis = 'paid' })
  C_TradeSkillUI.CraftRecipe(10, 1, {}, nil, nil, false)
  local p = Lg.Pending()
  local repl, basis = p and p.costRepl, p and p.basis
  STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 1 })
  local e = me.log[10]
  local st = Lg.Stages(nil, 10, e)
  local w = Lg.Waterfall(st) or {}
  local step, market, actualAt
  for _, x in ipairs(w) do
    if x[1]:find("^Cost basis") then step = x end
    if x[1] == "Market by craft time" then market = x[2] end
  end
  local lines = {}
  for _, l in ipairs(Lg.StageLines({ name = 'Test Flask', char = 'Seyko', stages = st })) do lines[#lines + 1] = l[1] end
  local b = AuctionIQ.db.batches[#AuctionIQ.db.batches]
  me.log = oldLog; AuctionIQ.db.batches = oldStore; AuctionIQ.Forecast.Clear()
  return { repl = repl, basis = basis, cost = e.cost, costRepl = e.costRepl, actual = st.actual, value = e.value, saved = e.saved,
    bd = st.basisGold, label = st.basis, step = step and step[1], stepGold = step and step[2], market = market,
    lines = table.concat(lines, "\\n"), bCost = b and b.cost, bRepl = b and b.costRepl, hasW = #w > 0 }
end)()""")
check("cost basis: the log keeps the basis the forecast used and the same reagents at today's price",
      cb.basis == "paid" and cb.repl is not None and cb.repl != 1000000 and cb.cost == 1000000 and cb.costRepl == cb.repl)
check("cost basis: actual is at market, with reagents at today's price, not the forecast's basis",
      cb.actual == cb.value + cb.saved - cb.repl)
check("cost basis: the waterfall's basis step is the forecast's cost less the same reagents at today's price",
      cb.hasW and cb.step == "Cost basis: paid to today's price" and abs(cb.stepGold - (1000000 - cb.repl)) < 1 and cb.label == "paid")
check("cost basis: the batch keeps both costs, so realized uses the same prices as actual",
      cb.bCost == 1000000 and cb.bRepl == cb.repl)
check("cost basis: the hover names each stage's basis", "reagents at paid" in cb.lines and "at today's price, when made" in cb.lines)
D = L.eval("AuctionIQ.Decide")
be = res.best.breakEven
check("break-even: the sale price per item where the plain craft makes nothing (cut included)",
      abs(be.price - 2120000 / 0.95) < 1 and be.estimate == 3000000 and abs(be.cushion - (1 - 2120000 / 2850000)) < 1e-9)
bpd = L.eval("""(function() local P = AuctionIQ.Prices; local oh, op = P.Held, P.PaidEach
  P.Held = function() return 999 end; P.PaidEach = function() return 1 end
  local r = AuctionIQ.Advisor.Analyze(10); local be = r.best.breakEven
  P.Held, P.PaidEach = oh, op
  return { price = be.price, today = be.today, paid = be.paid } end)()""")
check("break-even: what you paid for the reagents you hold, with today's prices beside it",
      bpd.paid is not None and bpd.price < bpd.today and abs(bpd.today - 2120000 / 0.95) < 1)
check("break-even: profit at the break-even price is zero", abs(D.ProfitAt(D.RowParts(res, res.best), 3000000, be.price)) < 1)
bp = L.eval("{ revenue = 130, consumed = 100, returned = 20, deposits = 10, fixed = 0 }")
bpe = D.BreakEvenParts(bp, 13)
check("break-even: Resourcefulness lowers it, deposits raise it", abs(bpe.factor - 90 / 140) < 1e-12 and abs(D.ProfitAt(bp, 13, bpe.price)) < 1e-9)
g = res.bestConc.gain
check("Concentration: extra profit over the best plain craft, and per expected point", g.gain == 1450000 and g.perPoint == 18125 and g.total == 27250)
check("Concentration: when no plain craft pays, the gain is over not crafting", D.ConcGain(L.eval("{ profit = 100, avgConcentration = 10 }"), -50).gain == 100)
sm = [plain(x) for x in AuctionIQ.AdvisorUI.SummaryLines(res).values()]
check("advisor summary: craft, break-even against the estimate, downside, then Concentration",
      sm[0].startswith("Craft Q2: 73g expected profit per craft") and "Break-even 223g per item, estimated sale price 300g per item" in sm[1]
      and sm[2].startswith("  Downside") and "price falls 10%" in sm[2] and any("more per craft than the plain craft" in x and "per expected point" in x for x in sm))
pl5 = [(plain(l[1]), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, res.bestConc, 5).values()]
check("profit hover keeps the whole profit per point for CraftSim, and the extra over plain",
      ("  Extra per expected point", "1g 81s") in pl5 and ("  Whole profit per point (as CraftSim)", "2g 72s") in pl5
      and ("  Over the best plain craft", "145g per craft") in pl5)
pl6 = [(plain(l[1]).strip(), plain(l[2])) for l in AuctionIQ.AdvisorUI.BreakdownLines(res, res.best, 5).values()]
check("profit hover: margin is profit over proceeds, and the break-even price", ("Margin  profit / proceeds", "26%") in pl6 and ("Break-even sale price", "223g per item") in pl6)
ev = D.EvidenceText(D.Evidence(302))
check("evidence: source and how much of the sell rate is yours", ev.price.startswith("Price: TSM, ") and "none known" in ev.rate and ev.volume.startswith("Sales: 5 a day: the region's 5 a day; you haven't listed it"))
check("evidence: the advisor's source line names it", "Sell rate:" in plain(AuctionIQ.AdvisorUI.SourceLine(res)) and "Sales: " in plain(AuctionIQ.AdvisorUI.SourceLine(res)))
cf = D.ConcForecast(100, 30, 0.5, 15)
check("Concentration forecast: 3 now, exact chance of a 4th (2 refunds in 3) and a 5th (4 in 4)",
      cf.now == 3 and abs(cf.chance[1] - 0.5) < 1e-12 and abs(cf.chance[2] - 0.0625) < 1e-12)
check("Concentration forecast: without Ingenuity, only what the points cover", D.ConcForecast(100, 30, 0, 15).now == 3 and D.ConcForecast(100, 30, 0, 15).chance[1] is None)
check("Concentration forecast text", D.ConcForecastText(cf) == "Max 3 now, 50% chance of a 4th with Ingenuity refunds")
bi = L.eval("""{ made = 1, mc = 0, maxExtra = 1, res = 0, saved = 0, price = 100, deposit = 0, unit = 95, daily = 5, seed = 3,
  reagents = { { id = 1, n = 1, unit = 50, finishing = true } }, evidence = {} }""")
bo = list(D.Batch(bi, L.eval("{ sizes = { 10, 100 }, runs = 400, price = 0 }")).values())
check("batch: a small batch sells out in a week and pays back", bo[0].recover == 1 and bo[0].spend == 500 and bo[0].left == 0 and bo[0].net.p50 == 450)
check("batch: a big one can't sell in a week: cash back stays under spend, stock is left",
      bo[1].recover == 0 and bo[1].spend == 5000 and 55 <= bo[1].left <= 75 and bo[1].cashBack.p50 < 5000 and bo[1].leftValue == bo[1].left * 95)
bo2 = list(D.Batch(bi, L.eval("{ sizes = { 10, 100 }, runs = 400, price = 0 }")).values())
check("batch: the same batch gives the same answer each time", bo2[1].net.p50 == bo[1].net.p50)
# Multicraft and Resourcefulness odds: 30% Multicraft (1 to 3 extra) and 25% Resourcefulness saving
# 20 a proc, over 100 crafts that all sell: about 100 x (1 + 0.3 x 2) = 160 items, 100 x 0.25 x 20 saved
bp = L.eval("""{ made = 1, mc = 0.3, maxExtra = 3, res = 0.25, saved = 20, price = 100, deposit = 0, unit = 95, daily = 1000, seed = 5,
  reagents = { { id = 1, n = 1, unit = 50, finishing = true } }, evidence = {} }""")
bq = list(D.Batch(bp, L.eval("{ sizes = { 100 }, runs = 600, price = 0 }")).values())[0]
exp_items = 100 * (1 + 0.3 * (1 + (3 - 1) / 2))
exp_net = exp_items * 100 * AuctionIQ.AH_CUT - (5000 - 100 * 0.25 * 20)
check("batch: Multicraft's odds and extras give about the expected items (160 for 100 crafts)", abs(bq["items"] - exp_items) <= 6)
check("batch: Resourcefulness and Multicraft move the median net to about its expectation, with a spread",
      abs(bq.net.p50 - exp_net) < 0.05 * exp_net and bq.net.p10 < bq.net.p50 < bq.net.p90)
bz = list(D.Batch(L.eval("""{ made = 1, mc = 0, maxExtra = 1, res = 0, saved = 0, price = 100, deposit = 0, unit = 95, daily = 1000, seed = 5,
  reagents = { { id = 1, n = 1, unit = 50, finishing = true } }, evidence = {} }"""), L.eval("{ sizes = { 100 }, runs = 200, price = 0 }")).values())[0]
check("batch: without procs there's no spread when every item sells at a fixed price", bz.net.p10 == bz.net.p90)
AuctionIQ.AdvisorUI.Render(res)
run('for i, r in ipairs(AuctionIQ.AdvisorUI.Current().rows) do if r.recommended then AuctionIQ.AdvisorUI.RowClick(i) end end')
check("advisor: the break-even chart pane", AuctionIQ.AdvisorUI.SetPane("chart") == "chart"
      and any("No Concentrate: 223g breaks even, 26% under 300g estimate" in plain(x) for x in AuctionIQ.AdvisorUI.RenderPane().values()))
bl = [plain(x) for x in AuctionIQ.AdvisorUI.SetPane("batch") and AuctionIQ.AdvisorUI.RenderPane().values()]
check("advisor: Analyze batch leads with how many to make, then half, that and double", len(bl) == 7 and bl[0].startswith("Make 50: ")
      and "at risk if it sells slowly" in bl[0] and "Left after a week: " in bl[0] and bl[1].startswith("More than 50 ")
      and bl[2].startswith("25 crafts: ") and bl[3].startswith("50 crafts: ") and bl[4].startswith("100 crafts: ")
      and "pay back" in bl[2] and "left unsold" in bl[4] and bl[5].startswith("Sales "))
ttl = plain(L.eval("AuctionIQ.AdvisorUI.PaneTitle()"))
check("advisor: the batch pane's title is the suggestion", ttl.startswith("Make 50: ") and "(slow / expected / fast)" in ttl)
# How many to make: three labelled scenarios, worked out directly
sg = D.Suggest(bi, L.eval("{ held = 0, fall = 0.1 }"))
check("suggest: the biggest batch leaving at most 3 days of sales after a week (35 sell, 15 left)", sg.n == 50 and sg.limit == "stock"
      and sg.scenarios.expected.left == 15 and sg.scenarios.fast.left == 0)
check("suggest: gold at risk is the reagents not back in a slow week (half the sales, price -10%)",
      abs(sg.scenarios.slow.atRisk - (2500 - 17.5 * 100 * 0.9 * 0.95)) < 1e-6 and sg.scenarios.slow.left == 32.5)
check("suggest: stock you already hold sells first and counts toward what's left", D.Suggest(bi, L.eval("{ held = 40, fall = 0.1 }")).n == 10)
check("suggest: Concentration caps it at the crafts your points cover", D.Suggest(bi, L.eval("{ held = 0, concCrafts = 8 }")).n == 8
      and D.Suggest(bi, L.eval("{ held = 0, concCrafts = 8 }")).limit == "conc")
run("STUB.cheap = { made = 1, mc = 0, maxExtra = 1, res = 0, saved = 0, price = 55, deposit = 0, unit = 52, daily = 5, seed = 3, reagents = { { id = 1, n = 1, unit = 50, finishing = true } }, evidence = {} }")
sc0 = D.Suggest(L.eval("STUB.cheap"), L.eval("{ held = 0, fall = 0.1 }"))
check("suggest: don't craft when a 10% fall stops it paying for its reagents", sc0.n == 0 and sc0.limit == "price" and D.SuggestText(sc0).startswith("Don't craft"))
run("STUB.cheap.daily = 0")
check("suggest: no sale rate, no size", D.Suggest(L.eval("STUB.cheap"), L.eval("{ held = 0 }")).limit == "rate")
check("suggest: a Concentration craft says what Concentration adds", "Concentration adds " in plain(D.SuggestText(D.Suggest(bi, L.eval("{ held = 0, gain = { gain = 400 } }")))))
# How many: can make, can afford and the suggestion kept apart; the suggestion as specific as the evidence
run("""STUB.qi = function(daily, demand, held) return { item = 990011, made = 1, mc = 0, maxExtra = 1, res = 0, saved = 0, price = 100, deposit = 0, unit = 95,
  daily = daily, seed = 3, reagents = { { id = 1, n = 1, unit = 50, finishing = true } }, evidence = { demand = demand },
  have = function(id) if id == 990011 then return held or 0 end return 0 end } end
STUB.strong = { source = 'own', listed = 20, sold = 100, units = 5, weight = 0.8, window = 30, cap = 10 }
STUB.region = { source = 'region', listed = 0, sold = 0, units = 5, region = 5, cap = 10, weight = 0, window = 30 }""")
Q = lambda daily, dem, held, gold, extra="": D.Quantity(L.eval(f"STUB.qi({daily}, {dem}, {held})"), L.eval(f"{{ gold = {gold}, canMake = 3 {extra} }}"))
q1 = Q(5, "STUB.strong", 0, 10**9)
check("quantity: strong evidence, plenty of gold: the sales-backed batch (50), with can make (3) and can afford (999+) beside it",
      q1.action == "make" and q1.n == 50 and q1.suggested == 50 and q1.canMake == 3 and q1.canAfford == 999 and q1.strength == "strong"
      and D.QuantityLabel(q1) == "Make 50")
q2 = Q(5, "STUB.strong", 0, 1000)
check("quantity: gold buys reagents for 20 (50g each): the suggestion stops there and says why",
      q2.canAfford == 20 and q2.n == 20 and q2.binding == "afford" and "your gold buys the reagents for 20 of the 50" in q2.text)
q3 = Q(5, "STUB.region", 0, 10**9)
check("quantity: only the region's figure: a trial of about two days' sales (10), not the precise 50",
      q3.action == "trial" and q3.n == 10 and q3.suggested == 50 and q3.strength == "weak" and D.QuantityLabel(q3) == "Try 10"
      and "thin" in q3.text)
q4 = Q(5, "STUB.strong", 60, 10**9)
check("quantity: 60 held at 5 a day: hold off, it covers about 12 days, and says what would change that",
      q4.action == "hold" and q4.n == 0 and "Hold off: your 60 cover about 12 days at 5 a day" in q4.text and "selling faster than 5 a day" in q4.changes)
q5 = Q(0, "nil", 0, 10**9)
check("quantity: no sales rate: a small trial to learn one", q5.action == "trial" and q5.n == 1 and "No sales rate" in q5.text)
run("STUB.qcheap = STUB.qi(5, STUB.strong, 0); STUB.qcheap.price = 55; STUB.qcheap.unit = 52")
q6 = D.Quantity(L.eval("STUB.qcheap"), L.eval("{ gold = 1e9 }"))
check("quantity: doesn't pay at the slow price: skip, and why", q6.action == "skip" and q6.n == 0 and q6.text.startswith("Don't craft"))
q7 = Q(5, "STUB.strong", 0, 10**9, ", custom = 7")
ex = [(e.n, e.custom) for e in q7.explore.values()]
check("quantity: explore shows 5, 10 and 20 and your own number, each with its week", [n for n, _ in ex] == [5, 7, 10, 20] and ex[1][1] is True
      and all(e.expected is not None and e.slow is not None for e in q7.explore.values()))
check("quantity: assumptions name the sales rate's source and the downside price", any("Sales:" in a for a in q1.assumptions.values())
      and any("lower" in a for a in q1.assumptions.values()))
aff = L.eval("""(function()
  local bad = 0
  for gold = 0, 3000, 37 do
    local inp = STUB.qi(5, STUB.strong, 0)
    local a = AuctionIQ.Decide.Affordable(inp, gold, 200)
    local brute = 0
    for n = 1, 200 do local _, c = AuctionIQ.Decide.BatchCost(inp, n); if c <= gold then brute = n end end
    if a ~= brute then bad = bad + 1 end
  end
  return bad end)()""")
check("quantity: can afford matches a brute-force walk, for gold from 0 to 3,000", aff == 0)
inv = L.eval("""(function()
  local u, bad = AuctionIQ.Decide.RNG(23), 0
  for run = 1, 200 do
    local dem = ({ STUB.strong, STUB.region, nil })[1 + math.floor(u() * 3)]
    local inp = STUB.qi(math.floor(u() * 12), dem, math.floor(u() * 40))
    local gold = math.floor(u() * 5000)
    local q = AuctionIQ.Decide.Quantity(inp, { gold = gold })
    if q.n < 0 then bad = bad + 1 end
    if q.action == "make" and (q.n > q.suggested or q.n > q.canAfford) then bad = bad + 1 end
    if q.action == "trial" and q.suggested > 0 and q.n > q.suggested then bad = bad + 1 end
    if (q.action == "hold" or q.action == "skip") and q.n ~= 0 then bad = bad + 1 end
  end
  return bad end)()""")
check("quantity (200 seeded cases): the suggestion never exceeds what the sales support or your gold affords", inv == 0)
check("advisor: back to the notes", AuctionIQ.AdvisorUI.SetPane("notes") == "notes")
run('AuctionIQ.Queue.Clear(); AuctionIQ.AdvisorUI.Show(10); AuctionIQ.AdvisorUI.RowClick(2); AuctionIQ.AdvisorUI.SetQty(9); AuctionIQ.AdvisorUI.QueueSelected()')
bg = AuctionIQ.Queue.Budget()
check("queue budget: gold, reagents and Concentration, on hand against needed", bg.gold.need > bg.gold.have and bg.reagents.need > bg.reagents.have
      and bg.conc.need == 720)
check("queue budget: the first craft that hits a limit", bg.stop.why == "gold" and bg.stop.n == 5)
bll = [plain(x) for x in AuctionIQ.QueueUI.BudgetLines(bg).values()]
check("queue budget: shopping cost against your gold, missing materials, Concentration by character and profession",
      bll[0] == "410g, you have 123g: 286g short" and bll[1] == "67 reagents short (3 kinds)" and bll[2].startswith("Seyko ") and bll[2].endswith("720 of 400"))
rd, rt = AuctionIQ.Queue.Readiness()
e9 = AuctionIQ.db.queue[1]
check("readiness: each craft takes what's on hand in queue order; the rest is blocked with its shortfall",
      rt.now == 1 and rt.blocked == 8 and rd[e9].why == "reagents" and rd[e9].shortN == sum(rd[e9].short.values()))
blk = plain(AuctionIQ.QueueUI.BlockerLine(None, None, bg))
check("next blocker: the batch, what's ready now, the exact shortfall and the gold", blk.startswith("Next blocker: Test Flask x9: craft 1 now · 8 blocked, short ")
      and blk.endswith("Buying it all costs 410g, you have 123g"))
st, tipl = AuctionIQ.QueueUI.RowState(e9, rd[e9], True, None, "Craft", AuctionIQ.Queue.ShoppingList()[0])
check("row status: part ready says how many now and how many blocked", plain(st) == "1 now · 8 blocked"
      and any(plain(l[1]).startswith("Short ") for l in tipl.values()))
st2, _ = AuctionIQ.QueueUI.RowState(L.eval("{ name = 'X', qty = 2, charName = 'Alt' }"), L.eval("{ now = 0, blocked = 2, why = 'switch', short = {} }"), False, "on Alt", "Craft", None)
check("row status: another character's craft says to switch", plain(st2) == "Switch character")
run('STUB.money = 999999999')
bg2 = AuctionIQ.Queue.Budget()
run('STUB.money = 1234567')
check("queue budget: with gold, Concentration is next to block", bg2.stop is None or bg2.stop.why == "conc")
seq = list(D.ConcSequence(100, L.eval("{ { cost = 30, ing = 0.5, refund = 15 }, { cost = 30, ing = 0.5, refund = 15 }, { cost = 30, ing = 0.5, refund = 15 }, { cost = 30, ing = 0.5, refund = 15 }, { cost = 30, ing = 0.5, refund = 15 } }")).values())
check("queue Concentration: exact chance each craft can start, refunds landing after the craft that earns them",
      seq[:3] == [1, 1, 1] and abs(seq[3] - 0.5) < 1e-12 and abs(seq[4] - 0.0625) < 1e-12)
prows = list(L.eval("AuctionIQ.TradingUI.PlanRows({ runs = 200 })")[0].values())
labels = [plain(r.cells[1]) for r in prows]
check("restock plans (Operations, Queue): as queued against lean, with gold up front, gold back by day 7 and stock left",
      "As queued" in labels and any(x.startswith("Lean (") for x in labels) and all(len(list(r.cells.values())) == 7 for r in prows))
pq = L.eval("AuctionIQ.Decide.Plans()")
check("restock plans: lean never queues more than the queue", sum(e.qty for e in pq[2].entries.values()) <= sum(e.qty for e in pq[1].entries.values()))
run("AuctionIQ.db.batchForecasts = nil; AuctionIQ.AdvisorUI.SetQty(2); AuctionIQ.AdvisorUI.QueueSelected()")
fc = list(L.eval("AuctionIQ.Decide.Forecasts()").values())
check("batch forecast: queueing saves what the simulation said", len(fc) == 1 and fc[0].n == 2 and fc[0].p50 is not None)
dec = list(L.eval("AuctionIQ.Forecast.Decisions()").values())[-1]
check("batch decision: queueing saves batch size, yield, reagents, price, sale rate and what's left after a week",
      dec.n == 2 and dec.itemsEach > 0 and dec.costEach > 0 and dec.priceEach > 0 and dec.netEach > 0 and dec.daily is not None
      and dec.leftWeek is not None and dec.profit is not None and dec.crafts == 0 and dec.key >= 1)
run("AuctionIQ.db.decisions = nil")
run("AuctionIQ.db.batchForecasts[1].at = time() - 8 * 86400")
run("""STUB.oldLA, STUB.oldLR = AuctionIQ.Ledger.Available, AuctionIQ.Ledger.Records
AuctionIQ.Ledger.Available = function() return true end
AuctionIQ.Ledger.Records = function() return { { id = AuctionIQ.db.batchForecasts[1].item, time = time() - 7 * 86400, quantity = 1, price = 100 } } end""")
cal = L.eval("AuctionIQ.Decide.Calibration()")
run("AuctionIQ.Ledger.Available, AuctionIQ.Ledger.Records = STUB.oldLA, STUB.oldLR")
check("batch forecast: a week on, checked against what the item really sold for", cal is not None and cal.checked == 1 and cal.under + cal.over == 1)
ov = L.eval("""(function()
  local oldLA, oldLR, oldNet = AuctionIQ.Ledger.Available, AuctionIQ.Ledger.Records, AuctionIQ.Ledger.Net
  AuctionIQ.Ledger.Available = function() return true end
  local t = time()
  AuctionIQ.db.batchForecasts = { { at = t - 10 * 86400, item = 777, p10 = 50, p50 = 90, p90 = 150 },
                                  { at = t - 9 * 86400, item = 777, p10 = 50, p50 = 90, p90 = 150 } }
  AuctionIQ.Ledger.Records = function() return { { id = 777, time = t - 8 * 86400, quantity = 1, price = 100 } } end
  AuctionIQ.Ledger.Net = function(s) return s.price end
  local c = AuctionIQ.Decide.Calibration(t)
  AuctionIQ.Ledger.Available, AuctionIQ.Ledger.Records, AuctionIQ.Ledger.Net = oldLA, oldLR, oldNet
  AuctionIQ.db.batchForecasts = nil
  return c
end)()""")
check("batch forecast: one sale in two overlapping forecasts' windows counts once, toward the newer (AIQ-08)",
      ov.checked == 2 and ov.inside == 1 and ov.under == 1)
run("AuctionIQ.db.batchForecasts = nil")
run('AuctionIQ.Queue.Clear(); AuctionIQ.AdvisorUI.SetQty(1)')
run("""AuctionIQ.db.characters['Be-Realm'] = { name = 'Be', professions = { [2906] = { name = 'Alchemy', conc = 500, concMax = 1000, concAt = time(),
  scan = { rows = { { name = 'Cheap Flask', recipeID = 99, item = 100, profit = 10, breakEven = 99999999, concProfit = 900, avgConcentration = 30 } } } } } }""")
nx = [x for x in L.eval("AuctionIQ.Next.List()").values() if x.title == "Below break-even"]
check("dashboard: a craft now under its break-even price gets a card that opens Scenarios",
      len(nx) == 1 and "Cheap Flask" in plain(nx[0].detail) and nx[0].go[2] == "scenarios")
check("dashboard: the card hands Craft the recipe and character, and names its biggest uncertainty",
      nx[0].go[3].name == "Cheap Flask" and nx[0].go[3].char == "Be" and nx[0].risk is not None)
allnx = list(L.eval("AuctionIQ.Next.List()").values())
check("dashboard: every card that opens a view hands over what it's about", all(x.go[3] is not None for x in allnx if x.go))
check("dashboard: where a card opens, in words", AuctionIQ.UI.PlaceName(nx[0].go) == "Crafting > Craft")
cb = [x for x in L.eval("AuctionIQ.UI.ConcentrationBars()").values() if x.char == "Be"]
check("dashboard: Concentration by character, with time to full and the best extra per point",
      len(cb) == 1 and cb[0].cur == 500 and cb[0].hours == 48 and abs(cb[0].best.gain - 890 / 30) < 1e-9)
run("AuctionIQ.db.characters['Be-Realm'] = nil")

# Escape closes AuctionIQ's windows, like the game's own
run("AuctionIQ.UI.Page('today'); AuctionIQ.db.settings.advisor.hide = false; AuctionIQ.AdvisorUI.Show(10, true)")
esc = [n for n in L.globals().UISpecialFrames.values()]
check("escape: every AuctionIQ window is on the game's close-on-Escape list",
      all(n in esc for n in ("AuctionIQFrame", "AuctionIQAdvisor", "AuctionIQQueue")))
fr = L.globals().AuctionIQFrame
if fr.scripts and fr.scripts.OnKeyDown:
    run('AuctionIQFrame.scripts.OnKeyDown(AuctionIQFrame, "ESCAPE")')
    check("escape: one press closes the window and the advisor", not AuctionIQ.UI.IsShown() and not AuctionIQ.AdvisorUI.IsShown())
run("AuctionIQ.UI.Page('today'); AuctionIQ.UI.Toggle()")

# Tabs: one window at a time, the queue can pop out
run('AuctionIQ.ScanUI.Open()')
check("tabs: opening Scan hides the others", AuctionIQ.ScanUI.IsShown() and not AuctionIQ.AdvisorUI.IsShown() and not AuctionIQ.QueueUI.IsShown() and AuctionIQ.Window.Active() == "scan")
labels = list(AuctionIQ.Window.Arrange().values())
check("tabs: two windows, Craft and Queue (Scan is a button)", labels == ["Craft", "Queue"])
# docked beside the profession: TSM's crafting window when TSM's UI is up (the game's is off screen)
run("""STUB.oldPF = ProfessionsFrame; ProfessionsFrame = CreateFrame("Frame"); ProfessionsFrame:Show()
STUB.tsmFrame = CreateFrame("Frame"); STUB.placed = CreateFrame("Frame")
AuctionIQ.db.settings.advisor.docked = nil; AuctionIQ.Window.Place(STUB.placed)""")
check("dock: beside the game's profession window with no TSM window", L.eval("STUB.placed.point[2] == ProfessionsFrame"))
run("STUB.tsmFrame:Show(); AuctionIQ.CraftFrame.Changed(true, STUB.tsmFrame); STUB.RunTimers(); AuctionIQ.Window.Place(STUB.placed)")
check("dock: beside TSM's crafting window when it's up", L.eval("STUB.placed.point[2] == STUB.tsmFrame"))
run("STUB.tsmFrame:Hide(); AuctionIQ.CraftFrame.Changed(false); STUB.RunTimers(); AuctionIQ.Window.Place(STUB.placed)")
check("dock: back beside the game's window when TSM's closes", L.eval("STUB.placed.point[2] == ProfessionsFrame"))
run("ProfessionsFrame = STUB.oldPF")
run('AuctionIQ.AdvisorUI.Show(10)')
check("tabs: a recipe click selects it in the Craft window", AuctionIQ.ScanUI.IsShown() and not AuctionIQ.AdvisorUI.IsShown() and AuctionIQ.ScanUI.Selected() == 10)
lc = L.eval("AuctionIQ.ScanUI.lastPanel")
check("Craft card: the open recipe's slim card: profit with and without Concentration, a point, sales and how many",
      lc is not None and lc.kicker is None and lc.figures is None and len(list(lc.tiles.values())) >= 1
      and [plain(x.text).split("  ")[1] for x in lc.chips.values()] == ["sell a day", "able to craft"]
      and lc.section is None and [plain(x.label).split(" ")[0] for x in lc.actions.values()] == ["Queue", "Details"])
check("Craft card: Queue starts at the suggestion (a week of sales, capped by what you can make)",
      plain(lc.actions[1].label).startswith("Queue %d" % AuctionIQ.ScanUI.Suggest(AuctionIQ.ScanUI.SelectedRow() or L.eval("{}"))))
run("AuctionIQ.ScanUI.SetQty(3)")
lp3 = L.eval("AuctionIQ.ScanUI.lastPanel")
check("Craft card: the stepper sets how many Queue adds", plain(lp3.actions[1].label).startswith("Queue 3"))
cn = L.eval("""(function() local old, oldCount = C_TradeSkillUI.CraftRecipe, C_Item.GetItemCount; local got
  C_TradeSkillUI.CraftRecipe = function(id, n, reagents, _, _, conc) got = { id = id, n = n, conc = conc, k = #reagents } end
  C_Item.GetItemCount = function() return 999 end -- every reagent on hand: Craft checks first now
  local res = AuctionIQ.AdvisorUI.Current(); local ok, why = AuctionIQ.Queue.CraftNow(res, res.rows[2], 2)
  wipe(AuctionIQ.Queue.inflight)
  C_TradeSkillUI.CraftRecipe, C_Item.GetItemCount = old, oldCount; return { ok = ok, why = why, got = got, q = AuctionIQ.Queue.Count() } end)()""")
check("Craft card: Craft crafts the picked rank now, with its reagents and Concentration, without queueing it",
      cn.ok and cn.got.id == 10 and cn.got.n == 2 and cn.got.conc == (L.eval("AuctionIQ.AdvisorUI.Current().rows[2].concentration ~= nil")) and cn.got.k > 0)
run('STUB.Fire("UNIT_SPELLCAST_FAILED", "player", "cast", 10)')
# the card's item name: its quality colour, white while the game doesn't know it, never the theme's
det_t = L.eval("AuctionIQ.ScanUI.lastDetail").title
check("Craft card: an item's name is white until its quality is known", list(det_t.color.values()) == [1, 1, 1])
run("STUB.items[999001] = { quality = 4 }")
run("AuctionIQ.ScanUI.DrawCard(AuctionIQ.ScanUI.lastDetail, { title = 'Epic Thing', item = 999001 })")
check("Craft card: an item's name takes its quality colour", [round(x, 2) for x in det_t.color.values()] == [0.64, 0.21, 0.93])
run("AuctionIQ.ScanUI.DrawCard(AuctionIQ.ScanUI.lastDetail, { title = 'Pick a row' })")
tc = L.eval("AuctionIQ.Theme.accent")
check("Craft card: a title that isn't an item keeps the theme colour", list(det_t.color.values()) == [tc[1], tc[2], tc[3]])
run("AuctionIQ.UI.Refresh()")
run("AuctionIQ.ScanUI.SetQty(1); AuctionIQ.AdvisorUI.Show(10)")
run('AuctionIQ.QueueUI.Show(); AuctionIQ.AdvisorUI.Show(10)')
check("tabs: a recipe click while the Queue shows updates quietly", AuctionIQ.QueueUI.IsShown() and not AuctionIQ.ScanUI.IsShown())
run('AuctionIQ.AdvisorUI.Open()')
check("tabs: the old Advisor command opens the Craft window", AuctionIQ.ScanUI.IsShown() and not AuctionIQ.AdvisorUI.IsShown())
run('AuctionIQ.Window.CloseTabs(); AuctionIQ.db.settings.advisor.hide = true; AuctionIQ.db.settings.advisor.twoWindows = nil; AuctionIQ.AdvisorUI.Show()')
check("two windows: closing the old Advisor window before the update doesn't keep the Craft window shut", AuctionIQ.ScanUI.IsShown())
run('AuctionIQ.db.settings.advisor.classic = true')
check("tabs: the old Advisor window comes back as a tab when Settings turns it on", list(AuctionIQ.Window.Arrange().values()) == ["Advisor", "Craft", "Queue"])
run('AuctionIQ.db.settings.advisor.classic = nil')
run('AuctionIQ.QueueUI.Show(); AuctionIQ.Window.ToggleQueuePop()')
labels = list(AuctionIQ.Window.Arrange().values())
check("pop-out: the queue leaves the tabs and shows beside the Craft window",
      AuctionIQ.QueueUI.IsShown() and AuctionIQ.ScanUI.IsShown() and "Queue" not in labels)
run('AuctionIQ.ScanUI.Open()')
check("pop-out: switching tabs leaves the queue open", AuctionIQ.ScanUI.IsShown() and AuctionIQ.QueueUI.IsShown() and not AuctionIQ.AdvisorUI.IsShown())
run('AuctionIQ.Window.ToggleQueuePop()')
check("back in the tabs: the queue takes the spot", AuctionIQ.QueueUI.IsShown() and not AuctionIQ.ScanUI.IsShown() and AuctionIQ.Window.Active() == "queue")
run('AuctionIQ.Window.CloseTabs()')
check("closing the profession closes the tabs", not AuctionIQ.QueueUI.IsShown() and AuctionIQ.Window.Active() is None)

# Midnight reports craftingQuality as a quality ID (13, 14), not 1, 2: quality comes from skill instead
run('STUB.qualityOffset = 12')
mq = AuctionIQ.Advisor.Analyze(10)
check("quality from skill, not the game's quality ID", [r.quality for r in mq.rows.values()] == [1, 2, 2] and mq.best.item == 302 and mq.bestConc.perPoint == 27250)
run('STUB.qualityOffset = nil')
# the Concentration craft with what you hold: Concentrate ticked on the reagents the game fills in
hc = L.eval("(function() local res = AuctionIQ.Advisor.Analyze(10); local h = AuctionIQ.Advisor.HeldConcRow(res); return { h = h, best = res.bestConc } end)()")
check("held Concentration: a row with your own reagents, lowest rank first, and the points the game charges for them",
      hc.h is None or (hc.h.fromBags and hc.h.concentration > 0 and hc.h.quality == hc.h["from"] + 1))
ac = L.eval("""(function() local res = AuctionIQ.Advisor.Analyze(10); local n = #res.rows
  local old = C_Item.GetItemCount; C_Item.GetItemCount = function(id) if id == 201 then return 2 end return 99 end
  AuctionIQ.AdvisorUI.AddHeldConc(res); C_Item.GetItemCount = old
  local h; for _, r in ipairs(res.rows) do if r.fromBags then h = r end end
  return { before = n, after = #res.rows, h = h } end)()""")
check("held Concentration: added when the advisor's Concentration mix needs a rank you don't hold",
      ac.after == ac.before + 1 and ac.h is not None and ac.h.concentration > 0)
hs = L.eval("""(function() local res = AuctionIQ.Advisor.Analyze(10)
  local old = C_Item.GetItemCount; C_Item.GetItemCount = function(id) if id == 201 then return 2 end return 99 end
  AuctionIQ.AdvisorUI.AddHeldConc(res); C_Item.GetItemCount = old
  local A = AuctionIQ.AdvisorUI; A.Render(res)
  local hi; for i, r in ipairs(res.rows) do if r.fromBags then hi = i end end
  if not hi then return nil end
  A.RowClick(hi); local n = 0; for _, r in ipairs(res.rows) do if A.IsSelected(r) then n = n + 1 end end
  return { bags = A.SelectedRow() and A.SelectedRow().fromBags, n = n } end)()""")
check("held Concentration: clicking the yours row picks it alone, not the mix of the same rank",
      hs is not None and hs.bags and hs.n == 1)
hm = L.eval("""(function()
  local A = AuctionIQ.AdvisorUI; local cur = A.Current; A.Current = function() return nil end -- not the card's recipe
  local oldP = AuctionIQ.OpenProfessionID; AuctionIQ.OpenProfessionID = function() return 2906 end
  local res = AuctionIQ.Advisor.Analyze(10); local h = AuctionIQ.Advisor.HeldConcRow(res)
  local want = h and AuctionIQ.Advisor.MaxCraftable(res, h, 1000) or nil
  local got = AuctionIQ.ScanUI.HeldMax(10, 1000)
  A.Current, AuctionIQ.OpenProfessionID = cur, oldP
  return { want = want, got = got } end)()""")
check("Max: any recipe's Concentration craft with your own reagents, not only the one on the card", hm.want == hm.got and hm.got == 1)
hb = L.eval("""(function()
  local A = AuctionIQ.AdvisorUI; local cur = A.Current; A.Current = function() return nil end
  local oldP = AuctionIQ.OpenProfessionID; AuctionIQ.OpenProfessionID = function() return 2906 end
  local S = AuctionIQ.ScanUI; S.background = true
  local first = S.HeldMax(10, 1001)
  -- a newer background job (the card's gear search) mustn't lose it
  local gearDone = false
  AuctionIQ.Scan.Background(function() return 1 end, function() gearDone = true end)
  for i = 1, 50 do STUB.RunTimers() end
  local after = S.HeldMax(10, 1001)
  S.background = false
  A.Current, AuctionIQ.OpenProfessionID = cur, oldP
  return { first = first, after = after, gear = gearDone } end)()""")
check("craft window: the own-reagent craft is worked out in the background, not in the redraw, and a newer job doesn't drop it",
      hb.first is None and hb.after == 1 and hb.gear)

# Dashboard and Ledger from TSM's saved data (read only)
run(r"""
local now = STUB.now
local m = math.floor(now / 60)
local function lines(t) return table.concat(t, "\n") end
TradeSkillMasterDB = {
  ["s@Courtizy - Alliance - Emerald Dream@internalData@money"] = 5000000,
  ["s@Luxaren - Alliance - Emerald Dream@internalData@money"] = 3000000,
  ["s@Other - Horde - Area 52@internalData@money"] = 99990000,
  ["g@ @internalData@warbankMoney"] = 2000000,
  ["s@Courtizy - Alliance - Emerald Dream@internalData@goldLog"] = lines({ "minute,copper", (m - 3000) .. ",1000000", (m - 600) .. ",5000000" }),
  ["s@Luxaren - Alliance - Emerald Dream@internalData@goldLog"] = lines({ "minute,copper", (m - 3000) .. ",3000000" }),
  ["g@ @internalData@warbankGoldLog"] = lines({ "minute,copper", (m - 3000) .. ",2000000" }),
  ["r@Emerald Dream@internalData@csvSales"] = lines({ "itemString,stackSize,quantity,price,otherPlayer,player,time,source",
    "i:302,1,2,3000000,Buyer,Courtizy," .. (now - 3600) .. ",Auction",
    "i:301,1,1,1000000,Buyer,Luxaren," .. (now - 3 * 86400) .. ",Auction",
    "i:301,1,4,1000000,Buyer,Luxaren," .. (now - 400 * 86400) .. ",Auction" }),
  ["r@Emerald Dream@internalData@csvBuys"] = lines({ "itemString,stackSize,quantity,price,otherPlayer,player,time,source",
    "i:201,1,10,100000,Seller,Courtizy," .. (now - 7200) .. ",Auction" }),
  ["r@Emerald Dream@internalData@csvIncome"] = lines({ "type,amount,otherPlayer,player,time",
    "Money Transfer,500000,Luxaren,Courtizy," .. (now - 100) }),
  ["r@Emerald Dream@internalData@csvExpense"] = lines({ "type,amount,otherPlayer,player,time",
    "Money Transfer,500000,Courtizy,Luxaren," .. (now - 100), "Repair Bill,20000,Merchant,Courtizy," .. (now - 50) }),
  ["r@Emerald Dream@internalData@csvExpired"] = lines({ "itemString,stackSize,quantity,player,time", "i:302,1,1,Courtizy," .. (now - 3500) }),
  ["r@Emerald Dream@internalData@csvCancelled"] = "itemString,stackSize,quantity,player,time",
  ["s@Courtizy - Alliance - Emerald Dream@internalData@bagQuantity"] = { ["i:302"] = 3 },
  ["s@Luxaren - Alliance - Emerald Dream@internalData@mailQuantity"] = { ["i:302::q2"] = 1 },
  ["g@ @internalData@warbankQuantity"] = { ["i:301"] = 2 },
}
""")
LG = AuctionIQ.Ledger
names = sorted(c.name for c in LG.Characters().values())
check("ledger: this realm's characters only", names == ["Courtizy", "Luxaren"] and LG.Gold() == 10000000)
gs = list(LG.GoldSeries(L.eval("STUB.now") - 2 * 86400, L.eval("STUB.now"), 3).values())
check("ledger: gold history adds up every character's log", gs[0].v == 6000000 and gs[2].v == 10000000)
run("AuctionIQ.UI.SetRange('1M')")
d = AuctionIQ.UI.DashboardData()
s = d.summary
check("dashboard: sales, buys and real expenses in range; own transfers left out",
      s.sales == 6650000 and s.buys == 1000000 and s.income == 0 and s.expense == 20000 and s.cash == 5630000 and s.topItem == 302)
check("ledger: auction sales count after the 5% cut, vendor and trade sales as they are",
      LG.Net(L.eval("{ amount = 1000, source = 'Auction' }")) == 950 and LG.Net(L.eval("{ amount = 1000, source = 'Vendor' }")) == 1000)
check("dashboard: top sale, top purchase, 52 week high and low", d.topSale == 6000000 and d.topBuy == 1000000 and d.high == 10000000 and 0 < d.low <= d.high)
run("AuctionIQ.UI.SetRange('All')")
check("dashboard: All reaches back past TSM's year", AuctionIQ.UI.DashboardData().summary.sales == 10450000)
check("activity log: gone from the addon (the Dashboard shows Recommendations only)", L.eval("AuctionIQ.Ledger.Activity == nil and AuctionIQ.Ledger.ActivityRecent == nil and AuctionIQ.Ledger.ActivityNow == nil"))
inv = {e.id: e for e in LG.Inventory().values()}
v302 = AuctionIQ.Prices.Get("aiqvalue", "i:302")
check("inventory: bags, mail and warband, qualities merged", inv[302].total == 4 and inv[302].bags == 3 and inv[302].mail == 1 and inv[301].warband == 2 and inv[302].value == v302 * 4)
w1 = LG.Snapshot(L.eval("STUB.now") - 5 * 86400)
LG.Snapshot()
check("net worth change counts gold and inventory", LG.WorthChange(L.eval("STUB.now") - 6 * 86400)[0] == 0 and w1[0] > 10000000)
rep = LG.Report()
check("morning report: last day's sales and what came back", rep.sold == 2 and rep.earned == 5700000 and rep.bought == 10
      and list(rep.expired.values())[0].id == 302 and len(list(rep.restock.values())) == 0)
pl = {e.id: e for e in LG.ProductPL(-1e12).values()}
check("product P&L: crafted sales after cut less cost at what you paid", 302 in pl and pl[302].sold == 2
      and abs(pl[302].revenue - 6000000 * 0.95) < 1 and abs(pl[302].profit - (pl[302].revenue - pl[302].cost)) < 1
      and pl[302].line == "Flasks & Phials")
# a purchase after the sale doesn't change what that sale cost (cost at the time, not today's pool);
# one before it does
k = "r@Emerald Dream@internalData@csvBuys"
run(f"""STUB.oldBuys = TradeSkillMasterDB["{k}"]
TradeSkillMasterDB["{k}"] = STUB.oldBuys .. "\\ni:202,1,10,9000000,Seller,Courtizy," .. STUB.now .. ",Auction"
AuctionIQ.Ledger.ClearStats()""")
pl2 = {e.id: e for e in LG.ProductPL(-1e12).values()}
run(f"""TradeSkillMasterDB["{k}"] = STUB.oldBuys .. "\\ni:202,1,10,9000000,Seller,Courtizy," .. (STUB.now - 7000) .. ",Auction"
AuctionIQ.Ledger.ClearStats()""")
pl3 = {e.id: e for e in LG.ProductPL(-1e12).values()}
check("product P&L: a later purchase leaves an earlier sale's cost alone", abs(pl2[302].cost - pl[302].cost) < 1)
check("product P&L: a purchase before the sale sets its cost", pl3[302].cost > pl[302].cost + 1 and pl3[302].paidShare > 0)
run(f"""TradeSkillMasterDB["{k}"] = STUB.oldBuys; AuctionIQ.Ledger.ClearStats()""")
dead = list(LG.DeadStock(L.eval("STUB.now"), 1).values())
check("dead stock: held, not sold in the window", [e.id for e in dead] == [301] and dead[0].advice.startswith("Slow"))
o = LG.Overhead(-1e12)
check("overhead: repairs, not your own transfers", o.total == 20000 and len(list(o.types.values())) == 1 and o.afterOverhead == o.profit - 20000)
# Phase 2: forecast vs actual
logged = [b for b in AuctionIQ.Forecast.Store().values() if b.id == 302]
check("forecast: a craft saves its forecast with the batch", len(logged) == 1 and logged[0].qty == 2 and logged[0].cost and logged[0].expectEach)
run("""
AuctionIQ.db.batches = {
  { at = STUB.now - 2 * 86400, id = 302, qty = 1, cost = 1000000, expectEach = 4000000 },
  { at = STUB.now - 86400, id = 302, qty = 3, cost = 3000000, expectEach = 4000000 },
}
AuctionIQ.Forecast.Clear()
""")
bs = list(AuctionIQ.Forecast.Batches(302).values())
check("forecast: sales match crafts oldest first", bs[0].sold == 1 and bs[1].sold == 1)
pf = {e.id: e for e in AuctionIQ.Forecast.Performance().values()}[302]
check("forecast: made, sold, sold-each against forecast, realized profit",
      pf.made == 4 and pf.sold == 2 and abs(pf.accuracy - 0.7125) < 1e-6 and abs(pf.realized - 3700000) < 1 and abs(pf.days - 1.4583) < 0.01)
check("forecast: no shading before anything has sold", AuctionIQ.Forecast.Shade(999) is None)
# Historical costing: cost booked at the craft, never revalued; sales matched once each; unsold kept apart
hc = L.eval("""(function()
  local Fc, out = AuctionIQ.Forecast, {}
  local saved = AuctionIQ.db.batches
  AuctionIQ.db.batches = {}
  local oldCE = AuctionIQ.Groups.CostEach
  AuctionIQ.Groups.CostEach = function(id) return id == 302 and 500000 or nil end
  out.craft = Fc.Record(302, 1, { cost = 900000 }).costFrom
  out.est = Fc.Record(302, 2, {}).costFrom
  AuctionIQ.Groups.CostEach = function() return nil end
  local m = Fc.Record(302, 1, {})
  out.missing, out.missingCost = m.costFrom, m.cost
  AuctionIQ.Groups.CostEach = oldCE
  for _, b in ipairs(AuctionIQ.db.batches) do b.at = STUB.now - 3 * 86400 end
  Fc.Clear()
  local function perf() for _, e in ipairs(Fc.Performance()) do if e.id == 302 then return e end end end
  local a = perf()
  out.estimated, out.missingN, out.unsold, out.sold, out.made = a.estimated, a.missing, a.unsold, a.sold, a.made
  out.realized1 = a.realized
  -- today's prices change: what's booked stays as it was
  local oldGet = AuctionIQ.Prices.Get
  AuctionIQ.Prices.Get = function(k, s) return 99999999 end
  Fc.Clear()
  out.realized2 = perf().realized
  AuctionIQ.Prices.Get = oldGet
  -- matching again from TSM's records gives the same answer: no sale counted twice
  Fc.Clear(); local s1 = perf().sold
  Fc.Clear(); local s2 = perf().sold
  out.same = s1 == s2
  local total = 0
  for _, r in ipairs(AuctionIQ.Ledger.Records("Sales")) do if r.id == 302 then total = total + r.quantity end end
  out.atMostOnce = s1 + Fc.OtherSold(302) <= total
  AuctionIQ.db.batches = saved
  Fc.Clear()
  return out
end)()""")
check("costing: a craft's cost is booked from its reagents, else marked an estimate, else missing",
      hc.craft == "craft" and hc.est == "estimate" and hc.missing is None and hc.missingCost is None)
check("costing: estimated and missing costs are counted, and unsold stock is kept out of realized",
      hc.estimated == 1 and hc.missingN == 1 and hc.unsold == hc.made - hc.sold)
check("costing: booked costs don't move when today's prices do", abs(hc.realized1 - hc.realized2) < 1)
check("costing: matching sales again gives the same result, and no sale goes to more than one batch", hc.same and hc.atMostOnce)
# Batch decisions: crafts link back to what was queued; the miss splits into price, sell-through, reagents, yield
run("""AuctionIQ.db.decisions = { { key = 1, at = STUB.now - 3 * 86400, item = 302, name = 'Test Elixir', char = 'Seyko', n = 4,
  itemsEach = 2, costEach = 2000000, netEach = 4000000, priceEach = 4210527, daily = 1, crafts = 2, made = 4, paid = 4000000,
  first = STUB.now - 2 * 86400 } }
AuctionIQ.db.batches[1].decision = 1; AuctionIQ.db.batches[2].decision = 1; AuctionIQ.Forecast.Clear()""")
ex = L.eval("AuctionIQ.Forecast.Explain(AuctionIQ.db.decisions[1], STUB.now)")
check("batch results: forecast by now (2 of 4 sold at 400g, less 400g reagents) and actual (570g back)",
      abs(ex.forecast - 4000000) < 1 and abs(ex.actual - 1700000) < 1 and ex.sold == 2 and ex.soldForecast == 2)
check("batch results: the four causes add up to the miss, here all sale price",
      abs(sum(ex.causes[k] for k in ["price", "sell", "reagents", "yield"]) - ex.miss) < 1e-6 and abs(ex.causes.price + 2300000) < 1
      and ex.main == "price" and ex.takeaway == "Sold under the forecast price")
run("AuctionIQ.db.decisions[1].daily = 3; AuctionIQ.db.decisions[1].paid = 5000000")
ex2 = L.eval("AuctionIQ.Forecast.Explain(AuctionIQ.db.decisions[1], STUB.now)")
check("batch results: slower than forecast and dearer reagents show as their own causes",
      abs(ex2.causes.sell - (2 - 4) * 4000000) < 1 and abs(ex2.causes.reagents + 1000000) < 1
      and abs(sum(ex2.causes[k] for k in ["price", "sell", "reagents", "yield"]) - ex2.miss) < 1e-6 and ex2.main == "sell")
run("AuctionIQ.db.decisions[1].daily = 1; AuctionIQ.db.decisions[1].paid = 4000000; AuctionIQ.db.decisions[1].itemsEach = 3")
ex3 = L.eval("AuctionIQ.Forecast.Explain(AuctionIQ.db.decisions[1], STUB.now)")
check("batch results: fewer items than expected only costs what couldn't sell", abs(ex3.causes['yield']) < 1e-6 and ex3.expItems == 6)
brows, bfoot = L.eval("AuctionIQ.LedgerUI.Rows('batches', {})")
brows = list(brows.values())
check("batch results view: a row per batch with its main cause, explained on hover", len(brows) == 1 and plain(brows[0].cells[8]) == "Sale price"
      and plain(brows[0].cells[3]) == "2/4" and "1 batches" in plain(bfoot)
      and any("Sale price" in plain(l[1]) for l in brows[0].tip().values()))
run("AuctionIQ.db.decisions = nil")
AuctionIQ.Forecast.SaveDecision(L.eval("{ item = 777, name = 'Linked', n = 2, itemsEach = 1, costEach = 10, netEach = 20, daily = 1 }"))
b1 = AuctionIQ.Forecast.Record(777, 1, L.eval("{ cost = 12 }"))
b2 = AuctionIQ.Forecast.Record(777, 1, L.eval("{ cost = 12 }"))
b3 = AuctionIQ.Forecast.Record(777, 1, L.eval("{ cost = 12 }"))
d777 = list(L.eval("AuctionIQ.Forecast.Decisions()").values())[0]
check("batch decision: crafts fill it up to the crafts queued, then stop linking", b1.decision == d777.key and b2.decision == d777.key
      and b3.decision is None and d777.crafts == 2 and d777.made == 2 and d777.paid == 24)
# the plan you ran against the suggestion: both saved, the forecast for what you chose
pr = L.eval("AuctionIQ.Decide.PlanRecord({ n = 8, action = 'make', strength = 'strong', canMake = 30, canAfford = 5000, held = 2 })")
check("plan record: the suggestion, its evidence and the limits kept, can afford capped at 999",
      pr.suggested == 8 and pr.action == "make" and pr.strength == "strong" and pr.canMake == 30 and pr.canAfford == 999 and pr.held == 2)
check("plan record: nothing to keep without a suggestion", L.eval("AuctionIQ.Decide.PlanRecord({ action = 'unknown' })") is None
      and L.eval("AuctionIQ.Decide.PlanRecord(nil)") is None)
run("""AuctionIQ.db.decisions = nil
for i = #AuctionIQ.db.batches, 1, -1 do if AuctionIQ.db.batches[i].id == 777 then table.remove(AuctionIQ.db.batches, i) end end
AuctionIQ.Forecast.Clear()""")
dd = AuctionIQ.Forecast.SaveDecision(L.eval("{ item = 777, name = 'Departed', n = 20, itemsEach = 1, costEach = 10, netEach = 20, daily = 100, plan = { suggested = 8, action = 'make', strength = 'some' } }"), L.eval("STUB.now") - 86400)
run("local d = AuctionIQ.Forecast.Decisions()[1]; d.crafts, d.made, d.paid, d.first = 20, 20, 200, STUB.now - 86400")
dep = L.eval("AuctionIQ.Forecast.Departure(AuctionIQ.Forecast.Decisions()[1])")
check("departure: queue 20 when 8 was suggested says so", dep.kind == "more" and dep.text == "You chose 20 (suggested 8)")
xd = L.eval("AuctionIQ.Forecast.Explain(AuctionIQ.Forecast.Decisions()[1], STUB.now)")
check("departure: the forecast is for the 20 you chose; the suggested 8 is modeled beside it",
      xd.expItems == 20 and abs(xd.forecast - (20 * 20 - 200)) < 1e-6 and abs(xd.atSuggested - (8 * 20 - 80)) < 1e-6 and xd.departure.suggested == 8)
el = [plain(l[1]) for l in L.eval("AuctionIQ.AnalyticsViews.ExplainLines(AuctionIQ.Forecast.Decisions()[1], AuctionIQ.Forecast.Explain(AuctionIQ.Forecast.Decisions()[1], STUB.now))").values()]
check("departure: the batch's hover says what you chose against what was suggested, and that the forecast is yours",
      any(t.startswith("You chose 20 (suggested 8)") and "evidence: some" in t for t in el)
      and any("forecast above is for the crafts you chose" in t for t in el) and any("At the suggested 8" in t for t in el))
dep_of = L.eval("function(n, s, a) return AuctionIQ.Forecast.Departure({ n = n, plan = { suggested = s, action = a } }) end")
check("departure: fewer than suggested", dep_of(3, 8, "make").kind == "fewer" and dep_of(3, 8, "make").text == "You chose 3 (suggested 8)")
check("departure: making some after hold off or skip goes against it, in its words",
      dep_of(5, 0, "hold").kind == "against" and dep_of(5, 0, "hold").text == "You chose 5 (suggested hold off)"
      and dep_of(5, 0, "skip").text == "You chose 5 (suggested skip it)")
check("departure: a trial reads as one", dep_of(10, 2, "trial").text == "You chose 10 (suggested try 2)")
check("departure: none when you queued the suggestion, or there was none", dep_of(8, 8, "make") is None
      and L.eval("AuctionIQ.Forecast.Departure({ n = 8 })") is None)
run("AuctionIQ.Forecast.Decisions()[1].plan.suggested = 20")
el2 = [plain(l[1]) for l in L.eval("AuctionIQ.AnalyticsViews.ExplainLines(AuctionIQ.Forecast.Decisions()[1], AuctionIQ.Forecast.Explain(AuctionIQ.Forecast.Decisions()[1], STUB.now))").values()]
check("departure: queueing the suggestion says so, with no comparison", "You queued what AuctionIQ suggested." in el2 and not any("At the suggested" in t for t in el2))
run("""AuctionIQ.db.decisions = nil
for i = #AuctionIQ.db.batches, 1, -1 do if AuctionIQ.db.batches[i].id == 777 then table.remove(AuctionIQ.db.batches, i) end end
AuctionIQ.Forecast.Clear()""")
# each sale counts with a 30-day half-life, and the ratio is shrunk toward 1 by PRIOR units
now = L.eval("STUB.now")
wn = wexp = wrev = 0
for b in bs:
    if b.sold > 0:
        w = 0.5 ** ((now - b.at) / (30 * 86400))
        wn += w * b.sold; wexp += w * b.expectEach * b.sold; wrev += w * b.revenue
r_ = wrev / wexp
want = (wn * r_ + 5) / (wn + 5)
sh = AuctionIQ.Forecast.Shade(302)
check("forecast: an item that sells under forecast is shaded down, shrunk toward 1",
      abs(sh[0] - want) < 1e-9 and 0.7125 < sh[0] < 1 and "2 sold at" in sh[1])
prow, pfoot = AuctionIQ.LedgerUI.Rows("perf", L.eval("{ }"))
check("forecast: the Performance view", len(list(prow.values())) == 1 and "Sold -29% vs forecast" in plain(pfoot))
pick = "(function() local r = AuctionIQ.Advisor.Analyze(10, {}); for _, x in ipairs(r.rows) do if x.item == 302 and not x.concentration then return x.unit, x.shade, r.best.item end end end)()"
run("AuctionIQ.Forecast.PRIOR = 1e15"); u0 = L.eval(pick)
run("AuctionIQ.Forecast.PRIOR = 5"); u5 = L.eval(pick)
run("AuctionIQ.Forecast.PRIOR = 0"); u1 = L.eval(pick)
check("forecast: the advisor values the item at what it really fetches", abs(u5[0] / u0[0] - want) < 1e-6 and abs(u1[0] / u0[0] - r_) < 1e-6)
check("forecast: a shaded item can lose its place as the best craft", u0[2] == 302 and u1[2] == 301)
run("AuctionIQ.Forecast.PRIOR = 5")

rows, foot = AuctionIQ.LedgerUI.Rows("pl", L.eval("{ }"))
check("CFO views draw rows", len(list(rows.values())) == 1 and "best line: Flasks" in plain(foot))
run("AuctionIQ.Par.Refresh()")
# 1 sold a week: Poisson(1) stays at or under 2 about 92% of the time, so 2 at 90%; half a week (301) needs 1
check("stock target: a week's demand at a 90% service level, by default", AuctionIQ.Par.Target(302)[0] == 2 and AuctionIQ.Par.Target(301)[0] == 1 and AuctionIQ.Par.Target(201) is None)
run("AuctionIQ.Settings.Model('service', 9); AuctionIQ.Par.Refresh()")
check("stock target: the service level is a setting (99% needs 4)", AuctionIQ.Par.Target(302)[0] == 4 and AuctionIQ.Settings.Model("service")[1] == "99%")
run("AuctionIQ.Settings.Model('service', -9); AuctionIQ.Par.Refresh()")
run("AuctionIQ.Par.Set(302, 6); AuctionIQ.Par.Refresh()")
par = {e.id: e for e in AuctionIQ.Par.List().values()}
check("par: set by hand, short counts stock on every character", par[302].manual and par[302].held == 4 and par[302].short == 2)
check("par view: shift-click +1, alt-click back to automatic", AuctionIQ.LedgerUI.ParClick(302, "shift")[0] == 7 and AuctionIQ.LedgerUI.ParClick(302, "alt")[0] == 2)
run("AuctionIQ.Par.Set(302, 6); AuctionIQ.Par.Refresh()")
pdet = AuctionIQ.TradingUI.PostDetail(L.eval("{ x = { plan = { id = 302, post = 1, held = 4, up = 0, cap = 5 } } }"))
prow = {plain(r[1]): plain(r[2]) for r in pdet.section.rows.values()}
check("Trade item panel: the stock target, set by you, with shift-click to change it", prow.get("Stock target", "").startswith("6 (you)"))
run("AuctionIQ.Par.Set(302, nil); AuctionIQ.Par.Refresh()")
# Groups and auctioning
n = AuctionIQ.Groups.Rebuild()
check("groups: built from scans, reagents and resale", n > 0 and AuctionIQ.Groups.Path(302).startswith("Crafted/") and AuctionIQ.Groups.Path(201).startswith("Reagents/"))
check("groups: crafted goods post, reagents don't", AuctionIQ.Groups.Prices(302).post and not AuctionIQ.Groups.Prices(201).post)
run("AuctionIQ.Groups.Move(302, 'Mine/Flasks')")
check("groups: moving an item sticks", AuctionIQ.Groups.Path(302) == "Mine/Flasks" and any(g.path == "Mine/Flasks" for g in AuctionIQ.Groups.Tree().values()))
run("AuctionIQ.Groups.Move(302, nil)")
p302 = AuctionIQ.Groups.Prices(302)
check("prices: min is the cost to make after the cut", p302.min and p302.why == "cost to make" and p302.normal == 3000000 and p302.max == 9000000)
check("warband listed: TSM's counts per character", AuctionIQ.Auction.Listed(302) == 0)
run("AuctionIQ.Groups.Store().ops.Crafted.cap = 5")
# Post scan: gear splits by item level (five rank 4 rods and ten rank 3 rods are two posts)
run("""STUB.oldC, STUB.oldII = C_Container, C_Item.GetItemInfoInstant
local bags = { [0] = {} }
for i = 1, 5 do bags[0][i] = { itemID = 302, stackCount = 1, hyperlink = "item:302:645" } end
for i = 6, 15 do bags[0][i] = { itemID = 302, stackCount = 1, hyperlink = "item:302:642" } end
bags[0][16] = { itemID = 201, stackCount = 20, hyperlink = "item:201" }
C_Container = { GetContainerNumSlots = function(b) return b == 0 and 16 or 0 end, GetContainerItemInfo = function(b, s) return bags[b] and bags[b][s] end }
C_Item.GetItemInfoInstant = function(id) return id, nil, nil, nil, nil, id == 302 and 2 or 7 end
C_Item.GetDetailedItemLevelInfo = function(link) return tonumber(link:match("item:%d+:(%d+)")) end
STUB.prices['i:302::i645'] = { formula_value = 4000000 }""")
check("post scan: each item level priced on its own", AuctionIQ.Groups.Prices(302, None, 645).normal == 4000000 and AuctionIQ.Groups.Prices(302).normal != 4000000)
run("C_Container, C_Item.GetItemInfoInstant, C_Item.GetDetailedItemLevelInfo = STUB.oldC, STUB.oldII, nil")
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 2900000, qty = 3, mine = false }, { price = 2950000, qty = 1, mine = true } }"), 10)
check("auction: undercut the cheapest seller outside the account", d.action == "post" and d.price == 2899900 and d.qty == 5)
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 2800000, qty = 1, mine = true }, { price = 2900000, qty = 3, mine = false } }"), 10)
check("auction: never undercut your own Warband, match it", d.action == "post" and d.price == 2800000)
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 10, qty = 3, mine = false } }"), 10)
check("auction: skip when the cheapest is under your min", d.action == "skip" and "min" in d.why)
run("AuctionIQ.Auction.RecordOwned({ { id = 302, qty = 3 } })")
d = AuctionIQ.Auction.Decide(302, L.eval("{ }"), 10)
check("auction: the Warband's live auctions count toward the cap", AuctionIQ.Auction.Listed(302) == 3 and d.qty == 2 and d.price == 3000000)
# Formulas in TSM's syntax
FV = lambda f, id=302: L.eval(f"AuctionIQ.Formula.Value({f!r}, {id})")
check("formula: money, percent, functions", FV("1g50s") == 15000 and FV("150% 2g") == 30000 and FV("max(1g, 2g, 3s)") == 20000
      and FV("first(nosuchsource, 5s)") == 500 and FV("ifgte(10, 5, 1g, 2g)") == 10000 and FV("check(0, 1g, 2g)") == 20000
      and FV("0.25*avg(4g, 8g)") == 15000 and FV("400%2c") == 8)
check("formula: a missing source makes the whole thing missing, bad syntax reads as invalid",
      FV("2 * nosuchsource") is None and not L.eval("(AuctionIQ.Formula.Valid('max(1g,'))"))

# TSM's auctioning setup, imported once (TSM's data only read)
run("""
AuctionIQ.Auction.RecordOwned({})
TradeSkillMasterDB["_currentProfile"] = { ["Courtizy - Emerald Dream"] = "Warband" }
TradeSkillMasterDB["p@Warband@userData@items"] = { ["i:302"] = "Alch`Flasks", ["i:301"] = "Loot`Pets" }
TradeSkillMasterDB["p@Warband@userData@groups"] = { [""] = { Auctioning = { "Sell Loot", override = true } },
  ["Alch"] = { Auctioning = { "Flask Op", override = true } }, ["Alch`Flasks"] = { Auctioning = { "Flask Op" } }, ["Loot"] = { Auctioning = { "Sell Loot", override = true } } }
TradeSkillMasterDB["g@ @userData@sharedOperations"] = { Auctioning = {
  ["Flask Op"] = { minPrice = "2950000", normalPrice = "flaskstep", maxPrice = "4000000", postCap = "2", undercut = "1s", duration = 2,
    keepQuantity = "0", maxExpires = "0", priceReset = "none", aboveMax = "maxPrice" },
  ["Sell Loot"] = { minPrice = "1g", normalPrice = "5g", maxPrice = "10g", postCap = "5", undercut = "1s", duration = 3,
    keepQuantity = "1", maxExpires = "1", priceReset = "none", aboveMax = "maxPrice" } } }
TradeSkillMasterDB["g@ @userData@customPriceSources"] = { flaskstep = "ifgte(numexpires, 1, 90% 3500000, 3500000)" }
AuctionIQ.Groups.ResetTSM()
AuctionIQ.Ledger.ClearStats()
""")
imp = L.eval("AuctionIQ.Groups.ImportTSM()")
check("import: TSM operations, custom sources and group assignments copied", imp.ops == 2 and imp.sources == 1 and imp.groups >= 3)
run("TradeSkillMasterDB['g@ @userData@sharedOperations'] = nil; TradeSkillMasterDB['g@ @userData@customPriceSources'] = nil")
tp = AuctionIQ.Groups.Prices(302)
check("import: TSM's groups win and price by the copied formulas, with TSM gone",
      AuctionIQ.Groups.Path(302) == "TSM/Alch/Flasks" and tp.op == "Flask Op" and tp.min == 2950000 and tp.max == 4000000 and tp.cap == 2 and tp.undercut == 100)
check("import: a custom source steps the price down after an expiry", tp.normal == 3150000)
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 2900000, qty = 3, mine = false } }"), 10)
check("rules: under min and set not to reset means no post", d.action == "skip" and "min" in d.why)
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 3600000, qty = 3, mine = false } }"), 10)
check("rules: undercut and post cap", d.action == "post" and d.price == 3599900 and d.qty == 2)
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 9000000, qty = 3, mine = false } }"), 10)
check("rules: above max posts at max", d.action == "post" and d.price == 4000000)
run("AuctionIQ.Groups.Store().ops['Flask Op'].priceReset = 'normalPrice'")
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 2900000, qty = 3, mine = false } }"), 10)
check("rules: below min resets to normal when set", d.action == "post" and d.price == 3150000)
run("AuctionIQ.Groups.Store().ops['Flask Op'].maxExpires = 1")
d = AuctionIQ.Auction.Decide(302, L.eval("{ }"), 5)
check("rules: max expires stops posting after too many expiries without a sale", d.action == "skip" and "expired 1 times" in d.why)
run("AuctionIQ.Groups.Store().ops['Flask Op'].maxExpires = 0; AuctionIQ.Groups.Store().ops['Sell Loot'].maxExpires = 0")
d = AuctionIQ.Auction.Decide(301, L.eval("{ }"), 5)
check("rules: keep in bags holds some back", d.action == "post" and d.qty == 4)
run("AuctionIQ.Groups.Store().ops['Flask Op'].learn = true; STUB.ledgerLearn = true")
lf, lwhy = L.eval("AuctionIQ.Groups.Learn(302)"), None
check("learn: too few sales and expiries changes nothing", lf == 1)
run("AuctionIQ.Groups.Store().ops['Flask Op'].learn = false")

# Variants: TSM can put two item levels of one item in different groups
run("""TradeSkillMasterDB["p@Warband@userData@items"] = { ["i:302::i645"] = "Alch`Gear645", ["i:302::i642"] = "Alch`Gear642", ["i:301"] = "Loot`Pets" }
AuctionIQ.Groups.ResetTSM()""")
check("variants: each item level follows its own TSM group",
      AuctionIQ.Groups.Path(302, 645) == "TSM/Alch/Gear645" and AuctionIQ.Groups.Path(302, 642) == "TSM/Alch/Gear642")
check("variants: no base entry and the variants disagree, so no base-item fallback from TSM",
      AuctionIQ.Groups.TSMGroups()[302] is None and AuctionIQ.Groups.TSMPath(302) is None)
check("variants: a variant counts in its own group", 302 in list(AuctionIQ.Groups.Items("TSM/Alch/Gear645").values()))
run("""TradeSkillMasterDB["p@Warband@userData@items"]["i:302"] = "Alch`Flasks"; AuctionIQ.Groups.ResetTSM()""")
check("variants: the explicit base-item entry is the fallback, the variant still wins at its level",
      AuctionIQ.Groups.Path(302) == "TSM/Alch/Flasks" and AuctionIQ.Groups.Path(302, 645) == "TSM/Alch/Gear645" and AuctionIQ.Groups.Path(302, 700) == "TSM/Alch/Flasks")
run("""TradeSkillMasterDB["p@Warband@userData@items"] = { ["i:302::i645"] = "Alch`Flasks", ["i:302::i642"] = "Alch`Flasks" }; AuctionIQ.Groups.ResetTSM()""")
check("variants: when every variant shares a group, that group is the fallback", AuctionIQ.Groups.TSMPath(302) == "TSM/Alch/Flasks")

# Operation order, cancel rules and settings AuctionIQ can't follow
run("""
TradeSkillMasterDB["p@Warband@userData@items"] = { ["i:302"] = "Alch`Flasks", ["i:301"] = "Loot`Pets" }
TradeSkillMasterDB["p@Warband@userData@groups"]["Alch`Flasks"] = { Auctioning = { "Alt Only", "Flask Op", override = true } }
TradeSkillMasterDB["g@ @userData@sharedOperations"] = { Auctioning = {
  ["Alt Only"] = { minPrice = "1g", normalPrice = "2g", maxPrice = "3g", postCap = "1", undercut = "1s", duration = 1,
    ignorePlayer = { ["Seyko - Emerald Dream"] = true } },
  ["Flask Op"] = { minPrice = "2950000", normalPrice = "3150000", maxPrice = "4000000", postCap = "2", undercut = "1s", duration = 2,
    priceReset = "none", aboveMax = "maxPrice", cancelUndercut = false, cancelRepost = true, cancelRepostThreshold = "10g",
    bidPercent = 0.8, blacklist = "Goblin" } } }
""")
imp = L.eval("AuctionIQ.Groups.ImportTSM()")
check("import: a group's operations kept in TSM's order", list(AuctionIQ.Groups.Store().assignAll["TSM/Alch/Flasks"].values()) == ["Alt Only", "Flask Op"] and imp.multi >= 1)
check("import: settings AuctionIQ can't follow are reported", imp.unsupported["Flask Op"] is not None
      and any("bid" in x for x in imp.unsupported["Flask Op"].values()) and any("blacklist" in x for x in imp.unsupported["Flask Op"].values()))
head, lines = L.eval("AuctionIQ.Groups.ImportSummary(AuctionIQ.Groups.ImportTSM())")
check("import: the summary names each difference", "operations" in head and any("Flask Op differs" in l for l in lines.values()))
check("operations: the first that applies to this character is used", L.eval("select(2, AuctionIQ.Groups.Operation(302))") == "Flask Op")
run("AuctionIQ.Groups.Store().ops['Flask Op'].priceReset = 'ignore'")
d = AuctionIQ.Auction.Decide(302, L.eval("{ { price = 100, qty = 1, mine = false }, { price = 3600000, qty = 3, mine = false } }"), 10)
check("rules: ignore auctions below min undercuts the next seller", d.action == "post" and d.price == 3599900)
run("AuctionIQ.Groups.Store().ops['Flask Op'].priceReset = 'none'")
c = AuctionIQ.Groups.Assign("TSM/Alch/Flasks", "Alt Only")
check("operations: assigning one yourself replaces TSM's list", AuctionIQ.Groups.Store().assignAll["TSM/Alch/Flasks"] is None
      and L.eval("select(2, AuctionIQ.Groups.Operation(302))") == "Alt Only")
run("AuctionIQ.Groups.Assign('TSM/Alch/Flasks', 'Flask Op')")

# The advisor's market estimate and the posting decision are shown apart
run("AuctionIQ.Depth.Remember(302, { { price = 2900000, qty = 2 } })")
pc = AuctionIQ.Auction.PostCheck(302)
check("post check: the operation skips when the fresh AH is under its min", pc.op == "Flask Op" and pc.action == "skip" and pc.source == "ah" and pc.cheapest == 2900000)
pl = [plain(l[1]) for l in AuctionIQ.AdvisorUI.PostingLines(302, None, 3150000).values()]
check("advisor: posting lines show min/normal/max and that it won't post", any("Min / normal / max" in l for l in pl) and any("Would not post" in l for l in pl))
run("AuctionIQ.Depth.Remember(302, { { price = 3600000, qty = 2 } })")
pc = AuctionIQ.Auction.PostCheck(302)
check("post check: posts by the operation when the AH allows", pc.action == "post" and pc.price == 3599900)
run("AuctionIQ.Depth.Forget(302)")
run("AuctionIQ.Depth.Remember(205, { { price = 20000, qty = 1 }, { price = 40000, qty = 5 } })")
bl = [(plain(l[0+1]), plain(l[1+1])) for l in AuctionIQ.AdvisorUI.BuyNowLines(L.eval("{ id = 205, n = 2, unit = 10000, total = 20000 }")).values()]
check("advisor: buy-now cost from listings seen, apart from the estimate", len(bl) == 1 and "buy now" in bl[0][0] and "3g ea" in bl[0][1] and "6g" in bl[0][1])
run("AuctionIQ.Depth.Forget(205)")

# TSM Crafting and Shopping operations: queue and shopping rules
run("""
TradeSkillMasterDB["p@Warband@userData@items"] = { ["i:302"] = "Alch`Flasks", ["i:205"] = "Mats" }
TradeSkillMasterDB["p@Warband@userData@groups"]["Alch`Flasks"].Crafting = { "Restock Flasks", override = true }
TradeSkillMasterDB["p@Warband@userData@groups"]["Mats"] = { Shopping = { "Cheap Mats", override = true } }
local ops = TradeSkillMasterDB["g@ @userData@sharedOperations"]
ops.Crafting = { ["Restock Flasks"] = { minRestock = 1, maxRestock = 1000, minProfit = "1c" } }
ops.Shopping = { ["Cheap Mats"] = { maxPrice = "1s", showAboveMaxPrice = true, restockQuantity = 50 } }
""")
imp = L.eval("AuctionIQ.Groups.ImportTSM()")
cr = AuctionIQ.Groups.CraftRule(302)
check("import: TSM Crafting operations become queue rules", imp.craftOps == 1 and imp.shopOps == 1 and cr.op == "Restock Flasks" and cr.maxRestock == 1000 and cr.minProfit == 1)
check("import: a Shopping restock quantity is reported as not followed", imp.unsupported["Shopping Cheap Mats"] is not None)
run("AuctionIQ.Queue.Clear()")
AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 0 }"))
q302 = sum(e.qty for e in AuctionIQ.db.queue.values() if e.item == 302 and not e.concentration)
check("restock: queues up to the operation's max, past a day's sales", q302 > 10)
run("AuctionIQ.Queue.Clear(); AuctionIQ.Groups.Store().craftOps['Restock Flasks'].minRestock = 100000")
AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 0 }"))
check("restock: nothing when what's missing is under the min restock", not any(e.item == 302 for e in AuctionIQ.db.queue.values()))
run("AuctionIQ.Queue.Clear(); AuctionIQ.Groups.Store().craftOps['Restock Flasks'].minRestock = 1; AuctionIQ.Groups.Store().craftOps['Restock Flasks'].minProfit = '100000g'")
AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 0 }"))
check("restock: nothing under the operation's minimum profit", not any(e.item == 302 for e in AuctionIQ.db.queue.values()))
run("AuctionIQ.Groups.Store().craftOps['Restock Flasks'].minProfit = '1c'")
sr205 = AuctionIQ.Groups.ShopRule(205)
check("shopping rule: the operation's max price", sr205.op == "Cheap Mats" and sr205.maxPrice == 100)

# Tune TSM: how TSM itself is set up for an item or group, read from its saved data
TS = AuctionIQ.TSMSetup
su = TS.Item(302)
a = su.Auctioning
check("tsm setup: the item's group, its own operation and the one skipped for this character",
      su.group == "TSM/Alch/Flasks" and a.op == "Flask Op" and a.own and list(a.skipped.values()) == ["Alt Only"])
sv = {s.key: s for s in a.settings.values()}
check("tsm setup: each setting as TSM saved it and what it comes to now",
      sv["postCap"].raw == "2" and sv["minPrice"].value == 2950000 and sv["duration"].text == "24 hours" and sv["cancelRepost"].text == "on"
      and sv["undercut"].value == 100 and not sv["keepQuantity"].saved)
check("tsm setup: other groups setting the same operation", list(a.shared.values()) == ["TSM/Alch", "TSM/Alch/Flasks"])
lim = list(a.limits.values()) + list(su.limits.values())
check("tsm setup: what can't be read reliably (bid, blacklist, per character, defaults, saved-data age)",
      any("bid" in l for l in lim) and any("blacklist" in l for l in lim) and any("Seyko" in l for l in lim)
      and any("defaults apply" in l for l in lim) and any("/reload" in l for l in lim))
check("tsm setup: crafting from the group, no shopping operation", su.Crafting.op == "Restock Flasks" and su.Shopping.op is None)
run("""TradeSkillMasterDB["p@Warband@userData@items"]["i:301"] = "Loot`Pets"; AuctionIQ.Groups.ResetTSM()
TradeSkillMasterDB["g@ @userData@sharedOperations"].Auctioning["Sell Loot"] = { minPrice = "1g", normalPrice = "5g", maxPrice = "10g", postCap = "5" }""")
su = TS.Item(301)
check("tsm setup: a group without its own operations uses its parent's",
      su.group == "TSM/Loot/Pets" and su.Auctioning.op == "Sell Loot" and not su.Auctioning.own and getattr(su.Auctioning, "from") == "TSM/Loot"
      and list(su.Auctioning.shared.values()) == ["TSM", "TSM/Loot"])
gm = TS.Group("TSM/Mats")
check("tsm setup: a group alone shows formulas as saved, not worked out",
      gm.Shopping.op == "Cheap Mats" and gm.Shopping.settings[1].raw == "1s" and gm.Shopping.settings[1].value is None)
check("tsm setup: the base group has no crafting or shopping", TS.Group("TSM").Crafting is None and TS.Group("TSM").Auctioning.op == "Sell Loot")
run("AuctionIQ.Groups.Store().ops['Flask Op'].cap = 3")
check("tsm setup: says where AuctionIQ's copy differs from TSM", any("Post cap: TSM has 2" in l for l in TS.Item(302).differs.values()))
run("AuctionIQ.Groups.Store().ops['Flask Op'].cap = 2")
check("tsm setup: no differences when the copy matches", len(TS.Item(302).differs) == 0)
run("""local ops = TradeSkillMasterDB["g@ @userData@sharedOperations"].Auctioning
STUB.fn = ops["Flask Op"].normalPrice; ops["Flask Op"].normalPrice = "2 * nosuchsource"
TradeSkillMasterDB["p@Warband@userData@groups"]["Loot`Pets"] = { Auctioning = { "Gone Op", override = true } }""")
su = TS.Item(302)
check("tsm setup: a price with no value now is named", any("Normal price" in l and "no value" in l for l in su.Auctioning.limits.values()))
su = TS.Item(301)
check("tsm setup: an operation named on a group but not saved is named", su.Auctioning.op is None and any("Gone Op" in l for l in su.Auctioning.limits.values()))
run("""TradeSkillMasterDB["g@ @userData@sharedOperations"].Auctioning["Flask Op"].normalPrice = STUB.fn
TradeSkillMasterDB["p@Warband@userData@groups"]["Loot`Pets"] = nil""")
check("tsm setup: an item outside TSM's groups falls to the base group", any("isn't in a TSM group" in l for l in TS.Item(999999).limits.values()))
run("STUB.printed = {}; STUB.oldPrint = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end; SlashCmdList.AUCTIONIQ('tsm Alch/Flasks'); SlashCmdList.AUCTIONIQ('tsm 302'); AuctionIQ.Print = STUB.oldPrint")
tp_ = [str(t) for t in L.globals().STUB.printed.values()]
check("/aiq tsm prints a group's and an item's setup, keeping the group's case",
      any("TSM setup for group TSM/Alch/Flasks" in l for l in tp_) and any("Auctioning: Flask Op (its own)" in l for l in tp_)
      and any("Minimum: 2950000 = " in l or "Auctioning minimum: 2950000 = " in l for l in tp_) and any("Can't read reliably" in l for l in tp_))

# A hover never stalls on reading TSM's groups or records: until login's warm-up has read them, the
# tooltip says so; the warm-up reads them a few milliseconds a frame
run("AuctionIQ.Ledger.NumExpires(302); AuctionIQ.Groups.ResetTSM()")
tw_ = [plain(l[1]) for l in AuctionIQ.TooltipShort("item:302").values()]
check("tooltip: before TSM's groups are read, no posting line and nothing read",
      not any(x.startswith("Posting") for x in tw_) and not AuctionIQ.Groups.TSMReady())
run("STUB.wt = false; AuctionIQ.Groups.WarmTSM(function() STUB.wt = true end); for i = 1, 50 do if STUB.wt then break end; STUB.RunTimers() end")
tw_ = [plain(l[1]) for l in AuctionIQ.TooltipShort("item:302").values()]
check("tsm warm-up: groups read in the background; the tooltip has no posting line",
      L.globals().STUB.wt and AuctionIQ.Groups.TSMReady() and AuctionIQ.Groups.Path(302) == "TSM/Alch/Flasks" and not any(x.startswith("Posting") for x in tw_))
run("AuctionIQ.Ledger.ClearStats()")
check("ledger: stats readiness is asked without building them", AuctionIQ.Ledger.StatsReady() is False and AuctionIQ.Ledger.StatsReady() is False)
run("AuctionIQ.Ledger.WarmStats(); for i = 1, 200 do STUB.RunTimers() end")
check("ledger: a hover after the records changed rebuilds the stats in the background", AuctionIQ.Ledger.StatsReady() is True)
run("AuctionIQ.Ledger.NumExpires(302)")
check("ledger: ready once built", AuctionIQ.Ledger.StatsReady() is True)

# Tune TSM: one change per group, from the window's records, strongest evidence first
run("""
STUB.tune = { LA = AuctionIQ.Ledger.Available, LR = AuctionIQ.Ledger.Records, LP = AuctionIQ.Ledger.Paid, AS = AuctionIQ.Ledger.AvgSell, CE = AuctionIQ.Groups.CostEach }
local now = time()
local recs = { Sales = {}, Expired = {}, Cancelled = {}, Buys = {}, Income = {}, Expense = {} }
local function add(kind, id, h, q, amount, src) table.insert(recs[kind], { id = id, time = now - h * 3600, quantity = q, amount = amount, price = q > 0 and amount / q or 0, source = src }) end
-- 301 posts 5 at a time and mostly expires
for i = 1, 2 do add("Sales", 301, i * 20, 1, 50000, "Auction") end
for i = 1, 12 do add("Expired", 301, i * 24, 1, 0) end
-- 302 sells below what it costs to make, and is canceled far more than it sells
for i = 1, 6 do add("Sales", 302, i * 30, 1, 2000000, "Auction") end
for i = 1, 12 do add("Cancelled", 302, i * 10, 1, 0) end
-- 205 is bought above what it resells for
for i = 1, 6 do add("Buys", 205, i * 12, 10, 5000) end
-- outside the window: not counted
add("Expired", 302, 40 * 24, 1, 0)
AuctionIQ.Ledger.Available = function() return true end
AuctionIQ.Ledger.Records = function(kind) return recs[kind] or {} end
AuctionIQ.Ledger.Paid = function() return {} end
AuctionIQ.Ledger.AvgSell = function(id) return id == 205 and 200 or nil end
AuctionIQ.Groups.CostEach = function(id) return id == 302 and 3000000 or nil end
""")
TU = AuctionIQ.Tune
tl, tw = TU.Diagnose(None, None, True)[0], TU.Diagnose(None, None, True)[1]
tg = {r.path: r for r in tl.values()}
t301, t302, t205 = tg["TSM/Loot/Pets"].suggest, tg["TSM/Alch/Flasks"].suggest, tg["TSM/Mats"].suggest
check("tune: mostly expiring, the post cap comes down to what a listing's duration sells",
      t301.lever == "post cap down" and t301.current == "5" and t301.suggest == "1" and t301.actions == 10
      and any(o.lever == "duration" for o in tg["TSM/Loot/Pets"].others.values()))
check("tune: sales below cost put the minimum at cost, with TSM's own source to copy",
      t302.lever == "auctioning minimum" and t302.suggest == "max(2950000, 106% crafting)" and t302.gold == 6 * (3000000 - 1900000))
check("tune: the weaker lever on the same group is kept, not suggested",
      any(o.lever == "repost threshold" and o.suggest == "20g" for o in tg["TSM/Alch/Flasks"].others.values()))
check("tune: buying above resale lowers the shopping maximum", t205.lever == "shopping maximum" and t205.suggest == "min(1s, 90% avgsell)"
      and tg["TSM/Mats"].op == "Cheap Mats" and abs(t205.gold - 6 * 10 * (500 - 190)) < 1)
check("tune: strongest first, by gold over the window", tl[1].path == "TSM/Alch/Flasks" and tw.days == 30)
ll = list(TU.Lines(tg["TSM/Loot/Pets"]).values())
check("tune: each suggestion shows the window, the evidence, that the effect is projected, and where else the operation applies",
      "Post cap 5 -> 1" in ll[0] and any("last 30 days" in l for l in ll) and any("12 expired" in l for l in ll)
      and any("projected, not observed" in l for l in ll) and any("set on TSM/Loot" in l for l in ll))
check("tune: and the same measures as every other opportunity: gold expected over the window, no gold needed",
      any("measures: +" in l and "over 30 days; no gold needed; active time not measured" in l for l in ll))
run("AuctionIQ.Tune.Step('minEvents', 10)")
check("tune settings: raising the events a change needs drops the thinly backed ones",
      AuctionIQ.Tune.Get("minEvents") == 15 and not any(r.path == "TSM/Loot/Pets" for r in TU.Diagnose()[0].values()))
run("AuctionIQ.Tune.Step('minEvents')")
run("AuctionIQ.Tune.Step('expireShare', 20); AuctionIQ.Tune.Step('days', -100)")
check("tune settings: kept within bounds, and the window follows", AuctionIQ.Tune.Get("expireShare") == 0.9 and TU.Window().days == 7)
run("AuctionIQ.Tune.Step('expireShare'); AuctionIQ.Tune.Step('days')")
check("tune settings: back to the defaults", AuctionIQ.Tune.Get("minEvents") == 5 and AuctionIQ.Tune.Get("days") == 30 and AuctionIQ.Tune.Get("expireShare") == 0.5)
check("tune: copper written in TSM's syntax", TU.Money(125005) == "12g50s5c" and TU.Money(7500) == "75s" and TU.Money(0) == "0c")
# Tune TSM's record: what was suggested, what changed, before against after
run("AuctionIQ.db.tune = nil")
tp = [r for r in TU.Diagnose()[0].values() if r.path == "TSM/Loot/Pets"][0]
te = TU.Note(tp)
check("tune log: a suggestion is recorded once, with what it was suggested from",
      te.n == 1 and te.status == "suggested" and te["from"] == "5" and te.to == "1" and TU.Note(tp).n == 1 and len(TU.Store().log) == 1)
check("tune log: nothing changed in TSM, nothing seen", TU.CheckChanges() == 0)
run("""TradeSkillMasterDB["g@ @userData@sharedOperations"].Auctioning["Sell Loot"].postCap = "1" """)
check("tune log: a change in TSM is seen, with the value TSM has", TU.CheckChanges() == 1 and te.status == "changed" and te.value == "1" and te.how == "seen")
c0 = TU.Compare(1)
check("tune log: too early to compare right after the change", c0.ready is False and "0 of 7 days" in c0.why)
tnow = L.eval("time()")
run("AuctionIQ.Tune.Snapshot(); AuctionIQ.Tune.Visit({ [301] = 2 }); AuctionIQ.Tune.Visit({ [301] = 2 }, time() + 60); AuctionIQ.Tune.Visit({ [301] = 1 }, time() + 3 * 3600); AuctionIQ.Tune.Visit({ [999] = 1 }, time() + 6 * 3600)")
check("tune log: one posting session per AH visit with the items up, half an hour apart", len(TU.Store().visits[1]) == 2)
c10 = TU.Compare(1, tnow + 10 * 86400)
check("tune log: like periods, the same whole days each side, from TSM's records",
      c10.ready and c10.days == 10 and c10.before.expired == 10 and c10.before.sold == 2 and c10.after.sold == 0 and c10.after.sessions == 2 and c10.before.sessions == 0)
cl = list(TU.CompareLines(c10).values())
check("tune log: measured lines are observed, the estimate stays projected",
      any("observed net profit" in l for l in cl) and any("observed units expired: 10 before, 0 after" in l for l in cl)
      and any("observed posting sessions" in l for l in cl) and any(l.strip().startswith("projected when suggested") for l in cl)
      and any("gold tied up was recorded on 0 of the 10 days before" in l for l in cl))
check("tune log: without enough similar unchanged items, it says there's no control rather than guess",
      any("no control:" in l and "market's own move" in l for l in cl))
ct = L.eval("""(function(tnow)
  local TU, G = AuctionIQ.Tune, AuctionIQ.Groups
  local e = TU.Entry(1)
  local oldE, oldG = TU.Evidence, G.TSMGroups
  G.TSMGroups = function() return { [301] = e.group, [501] = "TSM/Other", [502] = "TSM/Other", [503] = "TSM/More" } end
  local c = e.changedAt
  TU.Evidence = function(win, want)
    local after = win.from >= c
    local by = {}
    for id in pairs(want) do
      local x = { sold = 0, net = 0, paid = 0, expired = 0, cancelRows = 0, bought = 0, saleRows = 0 }
      if id == 301 then x.sold = after and 8 or 4; x.net = x.sold * 100
      elseif id >= 501 then x.sold = after and 15 or 10; x.net = after and 1650 or 1000 end
      by[id] = x
    end
    return by
  end
  local r = TU.Compare(1, tnow + 10 * 86400)
  local lines = TU.CompareLines(r)
  TU.Evidence, G.TSMGroups = oldE, oldG
  local t = {}
  for _, l in ipairs(lines) do t[#t + 1] = l end
  return { ok = r.control.ok, nitems = r.control.items, exp = r.expectedSold, eff = r.effectSold, effRev = r.effectRevenue,
    pm = r.priceMove, cpm = r.controlPriceMove, lines = table.concat(t, " | ") }
end)""")(tnow)
check("tune compare: a control of similar unchanged items says what the market did; the change is read against it",
      ct.ok and ct.nitems == 3 and abs(ct.exp - 6) < 1e-9 and abs(ct.eff - 2) < 1e-9 and abs(ct.effRev - (800 - 400 * 1.65)) < 1e-6)
check("tune compare: price moves are shown for both, and the lines say all of it",
      abs(ct.pm) < 1e-9 and abs(ct.cpm - 0.1) < 1e-9 and "control: 3 similar unchanged items sold 30 before, 45 after (+50%)" in ct.lines
      and "against the control: +2 units sold" in ct.lines and "your sale price moved +0%, the control's +10%" in ct.lines)
run("STUB.printed = {}; STUB.oldPrint = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end; SlashCmdList.AUCTIONIQ('tune'); SlashCmdList.AUCTIONIQ('tune log'); SlashCmdList.AUCTIONIQ('tune drop 2'); SlashCmdList.AUCTIONIQ('tune changed 99'); AuctionIQ.Print = STUB.oldPrint")
tpr = [str(t) for t in L.globals().STUB.printed.values()]
check("/aiq tune numbers what it shows and records it; log, drop and a wrong number answer in chat",
      any(l.startswith("#2 ") for l in tpr) and any("#1 " in l and "changed to 1" in l for l in tpr) and any("#2 " in l and "dropped" in l for l in tpr)
      and any("no suggestion 99" in l for l in tpr) and TU.Entry(2).status == "dropped")
e3 = TU.MarkChanged(3) if TU.Entry(3) else None
check("tune log: marking it changed yourself counts from now", e3 is None or (e3.status == "changed" and e3.how == "marked"))
run("""TradeSkillMasterDB["g@ @userData@sharedOperations"].Auctioning["Sell Loot"].postCap = "5"; AuctionIQ.db.tune = nil""")
run("AuctionIQ.Ledger.Records = function() return {} end")
check("tune: no records, nothing suggested", len(TU.Diagnose()[0]) == 0)
run("STUB.printed = {}; STUB.oldPrint = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end; SlashCmdList.AUCTIONIQ('tune'); AuctionIQ.Print = STUB.oldPrint")
check("/aiq tune says when there's nothing to suggest", any("nothing to suggest" in str(t) for t in L.globals().STUB.printed.values()))
run("""local t = STUB.tune
AuctionIQ.Ledger.Available, AuctionIQ.Ledger.Records, AuctionIQ.Ledger.Paid, AuctionIQ.Ledger.AvgSell, AuctionIQ.Groups.CostEach = t.LA, t.LR, t.LP, t.AS, t.CE""")
run("AuctionIQ.Queue.Clear()")
AuctionIQ.Queue.FillPlan(2906, L.eval("{ budget = 0 }"))
run("AuctionIQ.Depth.Remember(205, { { price = 15000, qty = 50 } })")
row205 = [r for r in AuctionIQ.Queue.ShoppingList()[0].values() if r.itemID == 205]
if row205 and row205[0].buy > 0:
    tip = [plain(l) for l in AuctionIQ.QueueUI.CostLines(row205[0]).values()]
    check("shopping: over the operation's max price is flagged", row205[0].overMax and row205[0].underMax == 0 and any("Max price" in t for t in tip))
else:
    check("shopping: the queue needs item 205 to test the max price", False)
run("AuctionIQ.Depth.Forget(205); AuctionIQ.Queue.Clear()")

# Costing basis: replacement, TSM's material cost, what you paid
run("STUB.prices['i:205'].matprice = 7000; AuctionIQ.Prices.ClearCache()")
check("basis: what you hold at paid by default, buying at replacement", AuctionIQ.Prices.CostBasis() == "held" and AuctionIQ.Prices.ReagentCost(205)[0] == 10000)
check("basis: TSM's material cost when chosen", L.eval("(AuctionIQ.Prices.ReagentCost(205, 'tsm'))") == 7000
      and L.eval("select(2, AuctionIQ.Prices.ReagentCost(201, 'tsm'))") == "replacement")
run("AuctionIQ.Prices.CostBasis('tsm')")
check("basis: the setting prices the advisor's reagents", AuctionIQ.Scan.ReagentPrice(205) == 7000)
bres = AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }'))
bl = [(plain(l[1]), plain(l[2])) for l in AuctionIQ.AdvisorUI.BasisLines(bres, bres.best).values()]
check("advisor: each costing basis totalled, the one in use marked", len(bl) == 5 and any("TSM material cost" in a and "in use" in a for a, _ in bl)
      and any("Replacement" in a for a, _ in bl) and any("paid" in a for a, _ in bl))
run("AuctionIQ.Prices.CostBasis('held'); STUB.prices['i:205'].matprice = nil; AuctionIQ.Prices.ClearCache()")
hc = L.eval("AuctionIQ.Advisor.UnitsCost({ heldCache = { [205] = { n = 5, each = 4000 } } }, 205, 8)")
check("held basis: the units you hold cost what they'd sell for (opportunity cost), only the rest at today's price", hc == 5 * 4000 + 3 * 10000)
hg = L.eval("AuctionIQ.Advisor.UnitsCost({ heldCache = { [205] = { n = 5 } } }, 205, 3)")
check("held basis: no sale price falls back to today's price", hg == 3 * 10000)
run("AuctionIQ.Prices.CostBasis('replacement')")

# Vendor reagents (Stabilized Derivate): no AH price, but a merchant sells it, so the recipe still has a cost
run("STUB.prices['i:242651'] = { vendor = 500 }; AuctionIQ.Prices.ClearCache()")
check("vendor: a vendor-only reagent costs what the merchant charges", L.eval("(AuctionIQ.Prices.ReagentCost(242651))") == 500
      and AuctionIQ.Scan.ReagentPrice(242651) == 500)
check("vendor: units of it are priced in the advisor", L.eval("AuctionIQ.Advisor.UnitsCost({}, 242651, 4)") == 2000)
run("STUB.prices['i:205'].vendor = 2500; AuctionIQ.Prices.ClearCache()")
check("vendor: a merchant cheaper than the AH wins, still on the replacement basis",
      L.eval("(AuctionIQ.Prices.ReagentCost(205))") == 2500 and L.eval("select(2, AuctionIQ.Prices.ReagentCost(205))") == "replacement")
run("STUB.prices['i:205'].vendor = 50000; AuctionIQ.Prices.ClearCache()")
check("vendor: a dearer merchant doesn't raise the AH price", L.eval("(AuctionIQ.Prices.ReagentCost(205))") == 10000)
run("STUB.prices['i:205'].vendor = nil; STUB.prices['i:242651'] = nil; AuctionIQ.Prices.ClearCache()")
check("vendor: Stabilized Derivate is priced even when TSM has no vendorbuy for it", AuctionIQ.Prices.Vendor(242651) == 500
      and L.eval("(AuctionIQ.Prices.ReagentCost(242651))") == 500)
run("""GetMerchantNumItems = function() return 3 end
GetMerchantItemID = function(i) return ({ 242651, 990001, 990002 })[i] end
GetMerchantItemInfo = function(i) if i == 1 then return 'Stabilized Derivate', 1, 600, 1 elseif i == 2 then return 'Pack', 1, 1000, 5
  else return 'Token buy', 1, 0, 1, -1, true, true, true end end
AuctionIQ.Prices.RecordMerchant()""")
check("vendor: a merchant visit records its gold prices per item, not currency buys",
      AuctionIQ.Prices.Vendor(242651) == 600 and AuctionIQ.Prices.Vendor(990001) == 200 and AuctionIQ.Prices.Vendor(990002) is None)
run("AuctionIQ.db.vendorPrices = nil; GetMerchantNumItems, GetMerchantItemID, GetMerchantItemInfo = nil, nil, nil; AuctionIQ.Prices.ClearCache()")
check("replacement basis: every unit at today's price", L.eval("AuctionIQ.Advisor.UnitsCost({ heldCache = { [205] = { n = 5, each = 4000 } } }, 205, 8)") == 80000)
run("AuctionIQ.Prices.CostBasis('held')")
hl = L.eval("AuctionIQ.Advisor.HeldLine({ id = 205, n = 8, buy = 10000 }, { heldCache = { [205] = { n = 5, each = 4000 } } })")
ht = [plain(x[1]).strip() for x in AuctionIQ.Advisor.HeldText(hl).values()]
check("held basis: the hover shows the opportunity cost as its sum, then what isn't in it, then what to buy", hl.own == 5 and hl.buyN == 3
      and ht == ["Opportunity cost (5 yours)", "no sale price, so today's price to buy", "Not in the cost, to compare", "Paid price", "Lowest listing now", "In stock", "To buy (3)"])
hs_ = L.eval("""(function()
  local g = AuctionIQ.Prices.Get
  AuctionIQ.Prices.Get = function(k, item) if k == "aiqvalue" and item == "i:205" then return 5000 end return g(k, item) end
  local out = {}
  for _, x in ipairs(AuctionIQ.Advisor.HeldText({ id = 205, own = 5, ownEach = 4000, sell = 4000, stock = 5, buyN = 0 })) do out[#out + 1] = { x[1], x[2] } end
  AuctionIQ.Prices.Get = g
  return out end)()""")
hsl = [(plain(x[1]).strip(), plain(x[2])) for x in hs_.values()]
check("held basis: the opportunity cost reads as a sum: sell price, less the cut, less deposits and waiting, = what one is worth",
      [a for a, _ in hsl[:5]] == ["Opportunity cost (5 yours)", "Sell price", "less the AH cut (5%)", hsl[3][0], "= what one is worth to you"]
      and hsl[3][0].startswith("less deposits") and hsl[1][1] == "50s" and hsl[2][1] == "-2s" and hsl[3][1] == "-7s" and hsl[4][1] == "40s"
      and hsl[5][0] == "Not in the cost, to compare")
check("held basis: a held reagent is worth its sale price less the cut, deposits and waiting (Expect.Value)",
      L.eval("(function() local v = AuctionIQ.Prices.SellValue(201); local c = AuctionIQ.Prices.Get('aiqvalue', 'i:201'); return v and c and v <= c * AuctionIQ.AH_CUT + 0.5 end)()") is not False)
run("STUB.oldHeld = AuctionIQ.Prices.Held; AuctionIQ.Prices.Held = function(id) if id == 205 then return 4 end return 0 end")
cres = AuctionIQ.Advisor.Analyze(10, L.eval('{ professionID = 2906 }'))
cs = AuctionIQ.Advisor.CraftOrSell(cres, cres.best)
check("craft or sell: crafting's proceeds against selling the reagents you hold", cs is not None and abs(cs.craft - cs.sell - cres.best.profit) < 1 and cs.sell > 0)
csl = [plain(l[1]).strip() for l in AuctionIQ.Advisor.CraftOrSellLines(cres, cres.best).values()]
check("craft or sell: the profit hover shows both and which earns more", csl[0] == "Craft or sell?" and "Sell your reagents instead" in csl
      and (csl[-1].startswith("Crafting earns more by") or csl[-1].startswith("Selling the reagents earns more by")))
run("AuctionIQ.Prices.Held = STUB.oldHeld")
tcs = L.eval("""(function()
  local old = AuctionIQ.Prices.Held
  AuctionIQ.Prices.Held = function(id) if id == 205 then return 4 end return 0 end
  local cs = AuctionIQ.CraftOrSell({ sales = 50000, mcGold = 0, resGold = 0, reagents = { { itemID = 205, n = 2, cost = 20000 }, { itemID = 201, n = 3, cost = 30000 } } })
  AuctionIQ.Prices.Held = old
  return cs end)()""")
check("item tooltip craft or sell: crafting buys only what you're short of, against selling yours",
      tcs is not None and tcs.craft == 50000 - 30000 and tcs.sell > 0 and abs(tcs.gain - (tcs.craft - tcs.sell)) < 1)
rb = L.eval("""(function()
  local old = AuctionIQ.Prices.Held
  AuctionIQ.Prices.Held = function(id) if id == 205 then return 4 end return 0 end
  local acc = { sales = 50000, mcGold = 0, resGold = 0, profit = 0, reagents = { { itemID = 205, n = 2, cost = 20000 }, { itemID = 201, n = 3, cost = 30000 } } }
  local lines, total = AuctionIQ.ReagentBook(acc)
  local short = AuctionIQ.ReagentBook(acc, { short = true })
  local book, profit = AuctionIQ.CraftBook(acc)
  AuctionIQ.Prices.Held = old
  return { lines = lines, total = total, short = short, book = book, profit = profit } end)()""")
rbl = [plain(l[1]).strip() for l in rb.lines.values()]
v205 = AuctionIQ.Prices.Get("aiqvalue", "i:205")
check("reagent breakdown: yours at what they'd sell for after the cut, the rest at the buy price, under one total",
      rbl[0] == "Reagents" and rbl[-1] == "Total reagents" and "Opportunity cost (2 yours)" in rbl and "In stock" in rbl
      and abs(rb.total - (2 * (v205 * AuctionIQ.AH_CUT if v205 else 10000) + 30000)) < 1)
rbs = [plain(l[1]).strip() for l in rb.short.values()]
check("reagent breakdown, short: one row for yours under the reagent", "2 yours, at sell price" in rbs and "Opportunity cost (2 yours)" not in rbs)
cbl = [plain(l[1]).strip() for l in rb.book.values()]
check("scan profit hover: revenue, costs, profit, then craft or sell", cbl[0] == "Revenue" and "Costs" in cbl and "Profit" in cbl
      and cbl.index("Profit") < cbl.index("Craft or sell?") and abs(rb.profit - (50000 - rb.total)) < 1)
run("AuctionIQ.Prices.CostBasis('held')")
rcl = AuctionIQ.ScanUI.RecipeCellLines(L.eval("{ name = 'x', accounts = { sales = 50000, reagents = { { itemID = 201, n = 3, cost = 30000 } } } }"), 2)
bp2 = L.eval("""(function() local t = {}
  for _, c in ipairs(AuctionIQ.ScanUI.Columns and AuctionIQ.ScanUI.Columns('craft') or {}) do t[#t + 1] = c[1] end return t end)()""")
check("scan list: Recipe, Profit, Make", list(bp2.values()) == ["Recipe", "Profit", "Make"])
check("scan list: every column clears the scroll bar", all(L.eval("function(t) return t[2] + t[3] end")(c) <= 534
      for k in ("craft", "orders", "first") for c in AuctionIQ.ScanUI.Columns(k).values()))
# have/need: the ranks of a reagent count together, and the one really short is named
nd = L.eval("""(function()
  local count0 = C_Item.GetItemCount
  local stock = { [301] = 6, [302] = 5, [401] = 0, [501] = 4 }
  C_Item.GetItemCount = function(id) return stock[id] or 0 end
  local row = { name = 'Ench', recipeID = 9001, accounts = { sales = 1, reagents = {
    { itemID = 302, n = 10, rank = 2, tiers = 2, ranks = { 301, 302 } },
    { itemID = 401, n = 1 }, { itemID = 501, n = 4 } } } }
  local can, _, short = AuctionIQ.Scan.Craftable(row)
  local needs = AuctionIQ.Scan.Needs(row.accounts, row.recipeID)
  local names = AuctionIQ.ScanUI.ShortNames(row.accounts, row.recipeID)
  local lines = AuctionIQ.ScanUI.RecipeCellLines(row, 3)
  stock[401] = 1
  local can2 = AuctionIQ.Scan.Craftable(row)
  C_Item.GetItemCount = count0
  return { can = can, short = short, shard = needs[1], names = names, nlines = #lines, can2 = can2 }
end)()""")
check("have/need: ranks 1 and 2 count together against the slot's need",
      nd.shard.have == 11 and nd.shard.need == 10 and nd.shard.crafts == 1 and nd.shard.exact == 0)
check("have/need: the reagent really short is the one named", nd.can == 0 and nd.short == 401 and nd.names == "item 401")
check("have/need: the Make column hovers each reagent and rank", nd.nlines >= 7)
check("have/need: holding the missing one, a mix of ranks makes the craft", nd.can2 == 1)
check("scan: the Profit column hovers the craft's statement, Recipe the recipe's own hover", rcl is not None
      and any(plain(l[1]).strip() == "Revenue" for l in rcl.values())
      and AuctionIQ.ScanUI.RecipeCellLines(L.eval("{ name = 'x', accounts = { sales = 1 } }"), 1) is None)
lv = L.eval("""(function()
  local saved = { name = 'x', profit = 20000, cost = 30000, perDay = 40000,
    accounts = { sales = 50000, mcGold = 0, resGold = 0, profit = 20000, cost = 30000, reagents = { { itemID = 201, n = 3, cost = 30000 } } } }
  local old = AuctionIQ.Prices.Get
  AuctionIQ.Prices.Get = function(k, l, ...) if l == "i:201" and (k == "aiqvalue") then return 20000 end return old(k, l, ...) end
  local oldH = AuctionIQ.Prices.Held
  AuctionIQ.Prices.Held = function(id) if id == 201 then return 3 end return 0 end
  local v = AuctionIQ.Scan.Live(saved)
  local out = { profit = v.profit, cost = v.cost, perDay = v.perDay, sell = v.sellInstead, savedProfit = saved.profit, name = v.name }
  local book, bp = AuctionIQ.CraftBook(saved.accounts)
  out.hover = bp
  AuctionIQ.Prices.Get, AuctionIQ.Prices.Held = old, oldH
  return out end)()""")
check("scan list at live prices: the columns match the hovers, the saved scan stays as scanned",
      abs(lv.cost - 3 * 20000 * AuctionIQ.AH_CUT) < 1 and abs(lv.profit - lv.hover) < 1 and lv.savedProfit == 20000 and lv.name == "x"
      and lv.profit < 0 and lv.sell and lv.perDay == 0)
rp = AuctionIQ.ScanUI.RecipePanel(L.eval("{ name = 'x', recipeID = 1, profit = 20000, pct = 0.5, accounts = { sales = 50000, reagents = { { itemID = 201, n = 3, cost = 30000 } } } }"), 3)
check("scan card: the name, one tile for a recipe with no Concentration craft (its statement on hover), and Queue n",
      rp is not None and rp.kicker is None and plain(rp.title) == "x" and rp.figures is None
      and len(list(rp.tiles.values())) == 1 and plain(rp.tiles[1].head) == "Profit" and rp.tiles[1].tip is not None and plain(rp.actions[1].label) == "Queue 3" and rp.section is None)
cc = L.eval("""(function() local S = AuctionIQ.ScanUI; local old = S.ConcentrationNow
  local out = {}
  S.ConcentrationNow = function() return 500 end
  local alt = S.RecipePanel({ name = 'a', recipeID = 3, profit = 20000, altConcProfit = 15000, altConcentration = 80, accounts = {} }, 1)
  out.altN, out.altDim, out.altBest = #alt.tiles, alt.tiles[1].dim, alt.tiles[2].best
  S.ConcentrationNow = function() return 40 end
  local sh = S.RecipePanel({ name = 'b', recipeID = 4, profit = 20000, concProfit = 50000, concentration = 80, bestConc = true, accounts = {}, concAccounts = {} }, 1)
  out.shDim, out.shSub, out.shBest = sh.tiles[1].dim, sh.tiles[1].sub, sh.tiles[2].best; out.shHead = sh.tiles[1].head
  S.ConcentrationNow = old
  return out end)()""")
check("craft card: the Concentration craft shows even when it doesn't pay, greyed, and Without Conc is BEST",
      cc.altN == 2 and cc.altDim and cc.altBest)
bp = L.eval("""(function() local S = AuctionIQ.ScanUI
  local a = { profit = 20000, concProfit = 50000, concentration = 80 }
  local b = { profit = 20000, concProfit = 50000, concentration = 80 }
  S.BestPick(a, 40); S.BestPick(b, 500)
  return { a.bestProfit, b.bestProfit } end)()""")
check("craft list: Profit is the plain craft's when you haven't the Concentration now, the Conc craft's when you have",
      bp[1] == 20000 and bp[2] == 50000)
check("craft card: not enough Concentration now greys its tile, says what it needs, and Without Conc is the pick",
      cc.shDim and "you have 40" in plain(cc.shSub) and cc.shBest and plain(cc.shHead).endswith(" 80 / 40"))
np = AuctionIQ.ScanUI.RecipePanel(L.eval("{ name = 'Recycle Potions', recipeID = 2 }"), 1)
check("scan card: a craft with no price says so, with no chips or Queue",
      np is not None and len(list(np.tiles.values())) == 0 and "no price" in plain(np.note) and np.chips is None and np.actions is None)
wn = L.eval("""(function() local S = AuctionIQ.ScanUI; local old = AuctionIQ.CraftOrSell
  local out = {}
  out.stale = S.Warning({ at = time() - 13 * 3600, profit = 1 })
  AuctionIQ.CraftOrSell = function() return { verdict = "sell", gain = -14000 } end
  out.sell = S.Warning({ at = time(), profit = 1, accounts = {} })
  AuctionIQ.CraftOrSell = function() return nil end
  out.buy = S.Warning({ at = time(), profit = 1, accounts = {}, bc = { save = 5000 } })
  out.none = S.Warning({ at = time(), profit = 1, accounts = {}, bc = { save = -5000 } })
  out.sub = S.RecipePanel({ name = 'w', recipeID = 1, at = time(), profit = 1, accounts = {}, bc = { save = 5000 } }, 1).warn
  AuctionIQ.CraftOrSell = old
  out.s1 = S.Suggest({ dailyUnits = 2, made = 1, canMake = 5 })
  out.s2 = S.Suggest({ dailyUnits = 2, made = 1, canMake = 0 })
  out.s3 = S.Suggest({ })
  return out end)()""")
check("scan side card: one warning, only when it changes the call: an old scan first, then selling the reagents, then buying",
      "13 hours old" in wn.stale and "over crafting" in plain(wn.sell) and plain(wn.sell).startswith("Selling reagents +") and "under crafting" in plain(wn.buy)
      and wn.none is None and "under crafting" in plain(wn.sub))
check("scan side card: the suggestion is a week of sales, capped by what you can make (when you can make some)",
      wn.s1 == 5 and wn.s2 == 14 and wn.s3 == 1)
# Alternatives: craft, sell the reagents, buy and relist, keep or do nothing, side by side on one basis
alt = L.eval("""(function()
  local P, D = AuctionIQ.Prices, AuctionIQ.Decide
  local oH, oS = P.Held, P.SellValue
  local now = time()
  local out = {}
  local function keys(a) local k = {}; for i, o in ipairs(a.options) do k[i] = o.key .. "=" .. math.floor(o.gain + 0.5) end; return table.concat(k, " ") end
  -- 1. you hold all three reagents, worth 30,000 if sold; crafting brings 20,000: selling wins by 10,000
  P.Held = function() return 3 end; P.SellValue = function() return 10000 end
  local a1 = D.Alternatives({ sales = 20000, made = 1, cost = 30000, profit = -10000, reagents = { { itemID = 201, n = 3, cost = 30000 } } }, { now = now, at = now })
  out.k1, out.v1, out.t1 = keys(a1), a1.verdict, (D.AlternativesText(a1))
  -- 2. you hold none: crafting makes 50,000; buying out the 3 items one craft makes and relisting, 20,000 each
  P.Held = function() return 0 end
  local a2 = D.Alternatives({ sales = 200000, made = 3, cost = 150000, profit = 50000, reagents = { { itemID = 201, n = 3, cost = 150000 } } },
    { now = now, at = now, bc = { buy = 1000, resell = 21000, flip = 20000 } })
  out.k2, out.v2, out.t2 = keys(a2), a2.verdict, (D.AlternativesText(a2))
  out.l2 = a2.options[1].label
  -- 3. you hold none and the craft loses: doing nothing is best
  local a3 = D.Alternatives({ sales = 10000, made = 1, cost = 30000, profit = -20000, reagents = { { itemID = 201, n = 3, cost = 30000 } } }, { now = now, at = now })
  out.k3, out.v3, out.t3, out.l3 = keys(a3), a3.verdict, (D.AlternativesText(a3)), a3.best.label
  -- 4. a scan 13 hours old: refresh is the outcome; 5. no price for the item: refresh too
  local a4 = D.Alternatives({ sales = 200000, made = 1, cost = 150000, profit = 50000, reagents = {} }, { now = now, at = now - 13 * 3600 })
  out.v4, out.t4 = a4.verdict, (D.AlternativesText(a4))
  local a5 = D.Alternatives({ sales = 0, made = 1, cost = 150000, profit = -150000, reagents = {} }, { now = now, at = now })
  out.v5, out.t5 = a5.verdict, (D.AlternativesText(a5))
  local lines = {}
  for _, l in ipairs(D.AlternativesLines(a1)) do lines[#lines + 1] = l[1] .. " | " .. (l[2] or "") end
  out.lines = table.concat(lines, "\\n")
  P.Held, P.SellValue = oH, oS
  return out
end)()""")
check("alternatives: holding reagents worth more sold than crafted, selling them wins; keeping is worth the same, crafting 10,000 less",
      alt.v1 == "sell" and alt.k1 == "sell=0 keep=0 craft=-10000" and alt.t1.startswith("Sell the reagents: they earn"))
check("alternatives: buying out one craft's worth (3) to relist ranks on the same basis and can beat crafting",
      alt.v2 == "flip" and alt.k2 == "flip=60000 craft=50000 keep=0" and alt.l2 == "Buy 3 and relist"
      and plain(alt.t2).startswith("Buy and relist: earns") and "more than craft and sell it" in alt.t2)
check("alternatives: when the craft loses and you hold nothing, doing nothing is the pick",
      alt.v3 == "keep" and alt.l3 == "Do nothing" and alt.k3 == "keep=0 craft=-20000" and alt.t3.startswith("Don't craft it"))
check("alternatives: a scan over 12 hours old, or no price for the item, makes refreshing the outcome",
      alt.v4 == "refresh" and "profession scan is 13 hr old: rescan it" in alt.t4
      and alt.v5 == "refresh" and "no price for the item" in alt.t5)
check("alternatives: the hover lists every option best first, with the basis they share",
      "Your options" in plain(alt.lines) and "gold against keeping what you hold, at today's prices after the AH cut" in plain(alt.lines)
      and plain(alt.lines).index("Sell your reagents") < plain(alt.lines).index("Craft and sell it"))
rq = AuctionIQ.ScanUI.RecipePanel(L.eval("{ name = 'x', recipeID = 1, profit = 20000, canMake = 8, shortItem = 201, accounts = { sales = 50000, reagents = { { itemID = 201, n = 3, cost = 30000 } } } }"), 20)
check("scan side card: queueing more than your bags cover says how many you can make now, and what runs short",
      plain(rq.actions[1].label) == "Queue 20 · Max 8" and "8 of the 20" in rq.actions[1].tip and "runs short" in rq.actions[1].tip)
# the review's queue findings: two mixes for the same recipe and quality stay two entries
mx2 = L.eval("""(function() local Q = AuctionIQ.Queue; Q.Clear()
  local a = { char = 'Me-Realm', recipeID = 10, quality = 2, reagents = { { itemID = 201, slot = 1, n = 3 } }, shop = {} }
  local b = { char = 'Me-Realm', recipeID = 10, quality = 2, reagents = { { itemID = 202, slot = 1, n = 3 } }, shop = {} }
  local c = { char = 'Me-Realm', recipeID = 10, quality = 2, reagents = { { itemID = 201, slot = 1, n = 3 } }, shop = {} }
  Q.AddEntry(a, 2); Q.AddEntry(b, 1); Q.AddEntry(c, 1)
  local q = AuctionIQ.db.queue
  local out = { n = #q, aq = q[1].qty, aid = q[1].reagents[1].itemID, bid = q[2] and q[2].reagents[1].itemID }
  Q.Clear(); return out end)()""")
check("queue: a second mix for the same recipe and quality is its own entry, the first batch's reagents untouched",
      mx2.n == 2 and mx2.aq == 3 and mx2.aid == 201 and mx2.bid == 202)
fs = L.eval("""(function() local Q = AuctionIQ.Queue
  local row = { recipeID = 10, name = 'x', quality = 1, concQuality = 2, concentration = 40, accounts = { queue = { { itemID = 201, slot = 1, n = 3 } }, reagents = {} } }
  return { conc = Q.FromScan('Me-Realm', { name = 'Me' }, row, true) == nil, plain = Q.FromScan('Me-Realm', { name = 'Me' }, row, false) ~= nil } end)()""")
check("queue: a Concentration craft with no saved Concentration mix isn't queued with the plain one", fs.conc and fs.plain)
oa = L.eval("""(function() local Q = AuctionIQ.Queue; local old = C_Item.GetItemCount; C_Item.GetItemCount = function() return 1 end
  local old2 = C_TradeSkillUI.GetRecipeSchematic
  C_TradeSkillUI.GetRecipeSchematic = function() return { reagentSlotSchematics = {
    { dataSlotIndex = 1, required = true }, { dataSlotIndex = 2, required = false } } } end
  local e = { recipeID = 10, reagents = { { itemID = 201, slot = 1, n = 3 } } }
  local a, why = Q.OrderAllocation(e, { reagents = {} })
  local f = { recipeID = 10, reagents = { { itemID = 201, slot = 1, n = 1 }, { itemID = 299, slot = 2, n = 2 } } }
  local b = Q.OrderAllocation(f, { reagents = {} })
  local g = { recipeID = 10, reagents = { { itemID = 201, slot = 1, n = 3 } } }
  local c = Q.OrderAllocation(g, { reagents = { { reagentInfo = { reagent = { itemID = 201 }, quantity = 3 } } } })
  C_Item.GetItemCount = old; C_TradeSkillUI.GetRecipeSchematic = old2
  return { a = a == nil, why = why, bmine = b and #b.mine, bdrop = b and #b.dropped, cmine = c and #c.mine } end)()""")
check("work order: a required reagent you're short of stops the craft and names it", oa.a and "need 3" in str(oa.why) and "item 201" in str(oa.why))
check("work order: a finishing reagent you're short of is left out, and listed as changed", oa.bmine == 1 and oa.bdrop == 1)
check("work order: what the customer supplies comes off yours", oa.cmine == 0)
op = AuctionIQ.ScanUI.OrderPanel(L.eval("{ name = 'o', orderID = 5, kind = 'Patron', from = 'Bob', ok = true, have = true, profit = 7000, cost = 3000, commission = 10000, rewardValue = 0, rewards = {}, costLines = {} }"))
check("scan side card, Work orders: take this order, pays less reagents is profit",
      plain(op.kicker) == "TAKE THIS ORDER?" and plain(op.figures[1][1]) == "PAYS" and plain(op.figures[3][1]) == "PROFIT" and "Take it" in plain(op.sub))
fp = AuctionIQ.ScanUI.FirstPanel(L.eval("{ name = 'f', recipeID = 2, cost = 5000, value = 3000, net = -2000 }"))
check("scan side card, First crafts: worth the knowledge, what the point costs", plain(fp.kicker) == "WORTH THE KNOWLEDGE?" and plain(fp.figures[3][1]) == "POINT COSTS")
ev = L.eval("""(function()
  local oldH, oldS, oldP = AuctionIQ.Prices.Held, AuctionIQ.Prices.SellValue, AuctionIQ.Prices.PaidEach
  AuctionIQ.Prices.Held = function(id) return 10 end
  AuctionIQ.Prices.PaidEach = function(id) return 3000 end
  AuctionIQ.Prices.SellValue = function(id) return 1000 end
  local acc = { sales = 2050, reagents = { { itemID = 201, n = 2, cost = 2000 } } }
  local even = AuctionIQ.CraftOrSell(acc)
  acc.sales = 1500
  local sell = AuctionIQ.CraftOrSell(acc)
  local book = AuctionIQ.CraftOrSellBook(acc)
  AuctionIQ.Prices.Held, AuctionIQ.Prices.SellValue, AuctionIQ.Prices.PaidEach = oldH, oldS, oldP
  return { even = even.verdict, sell = sell.verdict, paid = sell.paid, book = book } end)()""")
bl = [plain(l[1]).strip() for l in ev.book.values()]
check("craft or sell: within 5% is about even, and what you paid shows as sunk, with the loss either way",
      ev.even == "even" and ev.sell == "sell" and ev.paid == 6000 and "You paid for yours" in bl and any("either way" in x for x in bl))
run("TradeSkillMasterDB['g@ @userData@sharedOperations'] = nil")
run("AuctionIQ.Groups.Store().preferTSM = nil; TradeSkillMasterDB['p@Warband@userData@items'] = nil; AuctionIQ.Groups.ResetTSM()")
run("AuctionIQ.GroupsUI.Select('Crafted'); AuctionIQ.UI.Page('settings', 'groups')")
grows = list(AuctionIQ.GroupsUI.Refresh().values())
check("groups page: the group's items with their prices", any(r.id == 302 for r in grows) and AuctionIQ.UI.IsShown())
ef = AuctionIQ.GroupsUI.Effective(302)
el = [plain(x) for x in AuctionIQ.GroupsUI.EffectiveLines(302).values()]
gp302 = AuctionIQ.Groups.Prices(302)
check("groups page: an item shows its group, its operation and where each came from, and min, normal and max",
      ef.path == AuctionIQ.Groups.Path(302) and ef.op == AuctionIQ.Groups.Operation(302)[1] and ef.pathFrom in ("moved", "tsm", "auto")
      and ef.op in el[0] and ef.path in el[0] and "Min " + plain(AuctionIQ.FormatMoney(gp302.min)) in el[1] and "Max " in el[1])
run("AuctionIQ.Groups.Assign(AuctionIQ.Groups.Path(302), 'Default')")
check("groups page: an operation set on the item's own group says so", AuctionIQ.GroupsUI.Effective(302).opFrom == AuctionIQ.Groups.Path(302)
      and "set on this group" in plain(AuctionIQ.GroupsUI.EffectiveLines(302)[1]))
run("AuctionIQ.Groups.Assign(AuctionIQ.Groups.Path(302), nil)")
run("AuctionIQ.GroupsUI.SelectItem(302)")
check("groups page: clicking an item shows its rule under the list", ef.op in plain(AuctionIQ.UI.Pages().groups.info[1].t)
      if AuctionIQ.UI.Pages().groups else True)
check("groups now live in Settings: the old name opens them there", L.eval("AuctionIQ.UI.IsShown()"))
# Trading tab: what to post and mail, before you get to the AH
pp = {r.id: r for r in AuctionIQ.TradingUI.PostPlan().values()}
check("trading: ready to post counts what every character holds in a posting group", 302 in pp and pp[302].held >= 3 and pp[302].verdict in ("post", "hold", "full"))
r302 = pp[302]
check("trading: posts no more than the group's cap less what's up", r302.post <= max(0, (r302.cap or 0) - r302.up))
gp = AuctionIQ.Groups.Prices(302)
if r302.ah:
    want = min(max(r302.ah - (gp.undercut or 1), gp.min or 0), gp.max or 10**12)
    want = max(want, gp.min or 0)
    check("trading: planned price undercuts the AH within min and max, as posting does", r302.price == want)
run("AuctionIQ.UI.Page('operations', 'post')")
check("an old link to Ready to post opens it in Accounting, Markets", AuctionIQ.LedgerUI.View() == "post" and AuctionIQ.LedgerUI.Section() == "ledger" and AuctionIQ.LedgerUI.Group() == "Markets")
pr, pf = L.eval("AuctionIQ.LedgerUI.Rows('post', {})")
check("trading views: rows and a summary line", len(list(pr.values())) > 0 and "to post" in plain(pf))
# Posting advice: post now, post fewer or wait, inside the TSM operation's limits
D = AuctionIQ.Decide
pa = lambda r, o="{}": D.PostAdvice(L.eval(r), L.eval(o))
a1 = pa("{ id = 1, verdict = 'post', post = 10, up = 0, cap = 20, price = 100 }", "{ daily = 10 }")
check("posting advice: post what TSM would when two days of sales cover it", a1.action == "post" and a1.qty == 10 and D.PostLabel(a1) == "Post 10")
a2 = pa("{ id = 1, verdict = 'post', post = 10, up = 2, cap = 20, price = 100 }", "{ daily = 2 }")
check("posting advice: post fewer when that much would sit (2 a day, 2 up: 2 more)", a2.action == "fewer" and a2.qty == 2
      and "your rules allow 10" in a2.reason and D.PostLabel(a2) == "Post 2 (fewer)")
a3 = pa("{ id = 1, verdict = 'post', post = 10, up = 6, cap = 20, price = 100 }", "{ daily = 2 }")
check("posting advice: wait when what's up already covers it", a3.action == "wait" and a3.qty == 0 and "3 days" in a3.reason)
a4 = pa("{ id = 1, verdict = 'hold', post = 5, up = 0, cap = 20, price = 100, ah = 50, min = 80 }", "{ daily = 5 }")
check("posting advice: never under your min: wait, and say why", a4.action == "wait" and "under your min" in a4.reason)
a5 = pa("{ id = 1, verdict = 'full', post = 0, up = 20, cap = 20, price = 100 }", "{ daily = 50 }")
check("posting advice: never past your cap", a5.action == "wait" and a5.qty == 0)
a6 = pa("{ id = 1, verdict = 'post', post = 10, up = 0, cap = 20, price = 100 }", "{ daily = 10, hour = 10, times = { sold = 20, share = 0.6, bestHour = 15 } }")
check("posting advice: wait for a selling window a few hours off", a6.action == "wait" and "15:00" in a6.reason)
a7 = pa("{ id = 1, verdict = 'post', post = 10, up = 0, cap = 20, price = 100 }", "{ daily = 0 }")
check("posting advice: no sale rate, TSM's limits decide", a7.action == "post" and a7.qty == 10 and "no sale rate" in a7.reason)
run("AuctionIQ.db.postAdvice = nil")
D.SaveAdvice(5, a2, 1000000); D.SaveAdvice(5, a3, 1000100); D.SaveAdvice(5, a3, 1000000 + 86400)
log = list(L.eval("AuctionIQ.Decide.AdviceLog()").values())
check("posting advice: saved once an item a day, with what it assumed", len(log) == 2 and log[0].action == "fewer" and log[0].daily == 2 and log[0].up == 2)
run("AuctionIQ.db.postAdvice = nil")
pr2 = list(L.eval("(AuctionIQ.LedgerUI.Rows('post', {}))").values())
check("Ready to post: each row's advice, with the reason on hover", all(plain(r.cells[6]).startswith(("Post", "Wait", "Check")) for r in pr2)
      and all(plain(r.tip[2][1]).startswith("Because ") for r in pr2))
# Trade and the AH panel share one rule check
r302 = pp[302]
res302 = L.eval("(function() local r = AuctionIQ.Auction.Listings(302); return r end)()")
ev302 = AuctionIQ.Auction.Evaluate(302, L.eval("{}") if res302 is None else L.eval("{ results = AuctionIQ.Auction.Listings(302) }"))
check("Ready to post prices with the AH panel's own rule check", r302.price == (ev302.price or r302.price) and r302.why is not None)
ca = pa("{ id = 1, verdict = 'post', post = 3, up = 0, cap = 5, price = 33400000000, check = true }", "{ daily = 0 }")
check("no scan and no sales: Check live price, not Post 1", ca.action == "check" and ca.qty == 0 and D.PostLabel(ca) == "Check live price")
sk = pa("{ id = 1, verdict = 'skip', post = 0, up = 0, cap = 5, price = 100, why = 'expired 3 times since it last sold (max 3)' }", "{ daily = 4 }")
check("a rule that stops posting is the reason given", sk.action == "wait" and "expired 3 times" in sk.reason)
prow = [r for r in pr2 if r.id == 302]
if prow:
    det = AuctionIQ.TradingUI.PostDetail(prow[0])
    labels = [plain(x[1]) for x in det.rows.values()]
    check("Ready to post pane: recommended apart from allowed by your rules, with the price source",
          "Recommended" in labels and "Allowed by your rules" in labels and "Price from" in labels)
tl = [plain(l[1]) for l in AuctionIQ.TooltipBreakdown("i:302").values()]
check("tooltip: no posting line (dropped: the TSM operation's range read as noise)", not any(x.startswith("Posting") for x in tl))
bef = L.eval("(function() local be, row = AuctionIQ.BreakEvenFor(302); return { be = be, has = row ~= nil } end)()")
check("tooltip: a crafted item shows its break-even, each, and the auction side can ask for it",
      bef.has and bef.be is not None and "  Break-even, each" in tl)

st = {e.id: e for e in LG.SaleTimes(-1e12).values()}
check("when it sells: weekday and 4-hour window per item", st[301].sold == 5 and 1 <= st[301].bestDay <= 7 and st[302].share == 1)
comp = {e.id: e for e in LG.Competition(-1e12).values()}
check("competition: post scans count how often you're beaten", comp[302].seen >= 3 and comp[302].beaten >= 1)
for v in ["when", "rivals"]:
    AuctionIQ.LedgerUI.Rows(v, L.eval("{ }"))
run("AuctionIQ.db.token = { price = 2500000000, at = 1 }")
check("token value: gold read as tokens", AuctionIQ.Alerts.InTokens(5000000000) == "2.0 tokens")
run("for _, c in pairs(AuctionIQ.db.characters) do for _, p in pairs(c.professions) do p.conc = p.concMax; p.concAt = STUB.now end end")
fired = list(AuctionIQ.Alerts.Check().values())
again = list(AuctionIQ.Alerts.Check().values())
check("alerts fire once, then wait 6 hours", any("Concentration is full" in f for f in fired) and len(again) == 0)
run("AuctionIQ.Planner.Store().kp['Seyko-Emerald Dream'] = { ['Midnight Enchanting'] = { first = { [AuctionIQ.Planner.WeekStart()] = 20 }, now = 26, unspent = 4 } }")
kn = list(AuctionIQ.Planner.Knowledge().values())
check("knowledge: points gained this week per character and profession", kn[0].gained == 6 and kn[0].unspent == 4 and len(list(kn[0].tasks.values())) == 4)
check("knowledge: tick a weekly source", AuctionIQ.Planner.Tick("Seyko-Emerald Dream", "Midnight Enchanting", "Treatise") == True and list(AuctionIQ.Planner.Knowledge().values())[0].tasks[1].done)
run("SlashCmdList.AUCTIONIQ('event ' .. date('%Y-%m-%d', STUB.now + 3 * 86400) .. ' Season 2 starts')")
up = list(AuctionIQ.Planner.Upcoming().values())
check("calendar: your dates with what they mean for demand", up[0].name.lower() == "season 2 starts" and "potions" in up[0].hint)
run("AuctionIQ.Planner.StartSession('Auction House'); STUB.now = STUB.now + 1800; AuctionIQ.Planner.StopSession('Auction House')")
tm = AuctionIQ.Planner.Time(L.eval("STUB.now") - 86400)
check("gold per hour: time per activity", abs(tm.kinds["Auction House"] - 0.5) < 1e-9 and tm.perHour is not None)
run("AuctionIQ.Planner.StartSession('Auction House'); AuctionIQ.Planner.StartSession('Crafting'); STUB.now = STUB.now + 1800; AuctionIQ.Planner.StopSession('Crafting'); AuctionIQ.Planner.StopSession('Auction House')")
tm = AuctionIQ.Planner.Time(L.eval("STUB.now") - 86400)
check("gold per hour: two windows open together count the time once", abs(tm.hours - 1.0) < 1e-9 and abs(tm.kinds["Crafting"] - 0.5) < 1e-9)
run("AuctionIQ.UI.Page('operations', 'professions')")
check("plan page draws", AuctionIQ.UI.IsShown() and len(list(AuctionIQ.PlanUI.Refresh().values())) == 1)
csvtext, nrows = AuctionIQ.Export.CSV("sales", L.eval("{ }"))
run("AuctionIQ.Export.Export('sales', { days = 30 })")
check("export: a Ledger table as CSV", csvtext.split("\n")[0].startswith("Item,Character") and nrows == 3 and "300.00" in csvtext)
run("AuctionIQ.UI.Page('ledger')")
check("theme: the Accounting tab uses the same palette as the rest", L.eval("AuctionIQ.Theme.palette == 'auctioniq'"))
run("AuctionIQ.UI.Page('operations', 'post')")
check("theme: other pages are ToxiUI graphite with the class accent", L.eval("AuctionIQ.Theme.palette == 'auctioniq' and AuctionIQ.Theme.hex.bg == '292929' and AuctionIQ.Theme.hex.panel == '1a1a1a' and AuctionIQ.Theme.hex.accent == '3fc7eb'"))
# AH scans: any search answered in the AH window is saved (Data/Scans.lua)
run("""C_AuctionHouse.GetNumItemSearchResults = function() return 3 end
C_AuctionHouse.GetItemSearchResultInfo = function(key, i) return ({ { buyoutAmount = 100000, quantity = 1 }, { buyoutAmount = 140000, quantity = 1 },
  { buyoutAmount = 90000, quantity = 1, containsOwnerItem = true } })[i] end""")
run('STUB.Fire("ITEM_SEARCH_RESULTS_UPDATED", { itemID = 302 })')
sc = AuctionIQ.Scans.Get(302)
check("scan: an item search is saved with its cheapest and market price", sc.min == 90000 and sc.market == 90000 and sc.qty == 3 and sc.full and sc.age == 0)
run("STUB.now = STUB.now - 3 * 86400; AuctionIQ.Scans.Record(302, { { price = 110000, qty = 1 } }, false); STUB.now = STUB.now + 3 * 86400")
run("AuctionIQ.Scans.Record(302, { { price = 123400, qty = 1 } }, false)")
sc = AuctionIQ.Scans.Get(302)
check("scan: one market price a day makes a 7-day average", sc.days == 2 and abs(sc.avg7 - (110000 + (90000 + 123400) / 2) / 2) < 1 and sc.change7 > 0)
tl = [l[1] for l in AuctionIQ.TooltipBreakdown("item:302").values()]
ts_ = [(plain(l[1]).strip(), plain(l[2]) if l[2] else "") for l in AuctionIQ.TooltipShort("item:302").values()]
tsl = [a for a, _ in ts_]
check("tooltip, short: at most five lines on TSM's numbers, the full breakdown named on Shift",
      ts_[0] == ("AuctionIQ", "Shift: breakdown") and "Sells for, after cut" in tsl
      and not any(a.startswith("Your scan") or a.startswith("Break-even") or a.startswith("Worth to you") for a in tsl)
      and len(ts_) <= 6 and len(ts_) < len(tl))
tw = L.eval("""(function()
  local L, G, E, P = AuctionIQ.Ledger, AuctionIQ.Groups, AuctionIQ.Expect, AuctionIQ.Prices
  local oR, oT, oV, oW, oG, oA = L.StatsReady, G.TSMReady, E.Value, L.WarmStats, P.Get, AuctionIQ.CraftAccounts
  local out = { called = false }
  L.StatsReady = function() return false end; G.TSMReady = function() return false end
  E.Value = function() out.called = true; return 1 end
  L.WarmStats = function() out.warmed = true end
  AuctionIQ.TooltipForget(); local cold = AuctionIQ.TooltipShort("item:302")
  out.coldSells = cold[2] and cold[2][1]
  L.StatsReady, G.TSMReady, E.Value, L.WarmStats = oR, oT, oV, oW
  -- TSM has no crafting cost: the scan's profit a craft shows instead
  P.Get = function(kind, item) if kind == "crafting" then return nil end return oG(kind, item) end
  AuctionIQ.CraftAccounts = function() local acc = { profit = 12345 }; return { concAccounts = {} }, acc, 0 end
  local t = AuctionIQ.TooltipShort("item:302")
  for _, l in ipairs(t) do if tostring(l[1]):find("AuctionIQ scan") then out.scanProfit = true end end
  P.Get, AuctionIQ.CraftAccounts = oG, oA
  return out end)()""")
check("tooltip, short: before login's warm-up has read TSM's records, the plain cut, no stall, and the warm-up nudged",
      not tw.called and tw.warmed and tw.coldSells == "Sells for, after cut")
check("tooltip, short: a scanned craft TSM hasn't priced shows the scan's profit a craft", tw.scanProfit)
tn = L.eval("""(function()
  local link0, on0 = STUB.tooltipLink, AuctionIQ.db.settings.tooltip; STUB.tooltipLink = "item:302"; AuctionIQ.db.settings.tooltip = true
  GameTooltip.lines = {}; STUB.shift = false; STUB.tooltipFn(GameTooltip); local short = #GameTooltip.lines
  GameTooltip.lines = {}; STUB.shift = true; STUB.tooltipFn(GameTooltip); local full = #GameTooltip.lines
  STUB.shift = false; STUB.tooltipLink = link0; AuctionIQ.db.settings.tooltip = on0
  return { short = short, full = full } end)()""")
check("tooltip: short by default, the full breakdown while Shift is held", tn.short > 0 and tn.full > tn.short)
run("AuctionIQ.Scans.RecordBrowse(302, 50000, 9)")
check("scan: a browse row doesn't replace a fresh full search", AuctionIQ.Scans.Get(302).market == 123400)
run("AuctionIQ.Scans.RecordBrowse(303, 50000, 9)")
check("scan: a browse row is kept as cheapest price", AuctionIQ.Scans.Get(303).min == 50000 and not AuctionIQ.Scans.Get(303).full)
run("STUB.now = STUB.now + 31 * 86400; AuctionIQ.Scans.Prune(); STUB.now = STUB.now - 31 * 86400")
check("scan: items not seen in 30 days are dropped", AuctionIQ.Scans.Get(303) is None)
run("AuctionIQ.db.scans = {}")
run("AuctionIQ.Auction.RecordOwned({})")
LU = AuctionIQ.LedgerUI
rows, foot = LU.Rows("sales", L.eval("{ days = 30 }"))
check("ledger sales: in the time frame only, with the total", len(list(rows.values())) == 2 and plain(foot) == "3 items sold: 700g")
rows, foot = LU.Rows("sales", L.eval("{ char = 'Luxaren' }"))
check("ledger sales: one character", len(list(rows.values())) == 2 and all(r.cells[2] == "Luxaren" for r in rows.values()))
rows, foot = LU.Rows("income", L.eval("{ }"))
check("ledger other income: own transfers shown but kept out of the total", len(list(rows.values())) == 1 and plain(foot).startswith("Total: -") or "moved between" in plain(foot))
rows, foot = LU.Rows("expense", L.eval("{ }"))
check("ledger other expenses: repairs count", "Total: 2g" in plain(foot))
rows, foot = LU.Rows("expired", L.eval("{ }"))
check("ledger failed auctions", len(list(rows.values())) == 1 and plain(foot).startswith("1 items expired") and "deposits lost" in plain(foot))
inv = list(LU.Rows("inventory", L.eval("{ char = 'Courtizy' }"))[0].values())
check("ledger inventory: one character leaves out the others and the warband", len(inv) == 1 and inv[0].cells[2] == 3)
run("AuctionIQ.UI.Page('ledger')")
run("AuctionIQ.LedgerUI.Set({ view = 'sales', days = false, sort = 6, desc = true })")
shown = list(AuctionIQ.LedgerUI.Refresh()[0].values())
check("ledger table sorts by any column", [r.sort[6] for r in shown] == sorted([r.sort[6] for r in shown], reverse=True) and len(shown) == 3)
run("AuctionIQ.LedgerUI.Set({ sort = 6, desc = false })")
shown = list(AuctionIQ.LedgerUI.Refresh()[0].values())
check("and back the other way", [r.sort[6] for r in shown] == sorted(r.sort[6] for r in shown))
check("time frame reads like TSM's", AuctionIQ.LedgerUI.Ago(L.eval("STUB.now") - 3 * 86400 - 7200, L.eval("STUB.now")) == "3 Days 2 Hr")
run("AuctionIQ.UI.Page('today')")
check("dashboard page draws", AuctionIQ.UI.IsShown())
run("AuctionIQ.UI.Page('today')")
pt = AuctionIQ.UI.ChartHover(10000)
check("chart hover: nearest point with who held what", pt.v == LG.Gold() and sorted(b.name for b in pt.by.values()) == ["Courtizy", "Luxaren", "Warband"])
run("AuctionIQ.UI.CharacterMenu(nil, 'Warband'); AuctionIQ.UI.CharacterMenu(nil, 'Luxaren')")
check("characters can be left out, warband too", LG.Gold() == 5000000 and not LG.Included("Warband"))
last = list(LG.GoldSeries(L.eval("STUB.now") - 86400, L.eval("STUB.now"), 2).values())[1]
check("the chart leaves them out too", last.v == 5000000 and len(list(last.by.values())) == 1)
run("AuctionIQ.UI.CharacterMenu(nil, 'Warband'); AuctionIQ.UI.CharacterMenu(nil, 'Luxaren')")
check("and back in", LG.Gold() == 10000000)
run("AuctionIQ.UI.Page('ledger'); AuctionIQ.UI.Page('ledger', 'report')")
check("ledger and briefing pages draw", AuctionIQ.UI.IsShown())

# Three tabs: each view opens in the tab it belongs to, and old tab names are gone
LUI = AuctionIQ.LedgerUI
run("AuctionIQ.UI.Page('ledger', 'perf')")
check("Performance opens in Accounting, Statements", LUI.Section() == "ledger" and LUI.View() == "perf" and LUI.Group() == "Statements")
run("AuctionIQ.UI.Page('operations', 'markets')")
check("a view named on the wrong tab opens where it lives: Market trends in Accounting", LUI.Section() == "ledger" and LUI.View() == "markets" and LUI.Group() == "Markets")
for view, (sec, group) in {"results": ("ledger", "Statements"), "scenarios": ("operations", "Craft"), "paths": ("operations", "Craft"),
        "post": ("ledger", "Markets"), "risk": ("ledger", "Markets"), "professions": ("operations", "Craft")}.items():
    run(f"AuctionIQ.UI.Page('operations', '{view}')")
    check(f"view {view} opens {sec}, {group}", LUI.Section() == sec and LUI.View() == view and LUI.Group() == group and AuctionIQ.UI.IsShown())
check("old tab names (research, markets, analytics) no longer open anything",
      not AuctionIQ.UI.Go("research") and not AuctionIQ.UI.Go("markets") and not AuctionIQ.UI.Go("analytics"))
check("retired views are gone: Resale, Report and Gold per hour",
      AuctionIQ.LedgerUI.ViewDef("resale") is None and AuctionIQ.LedgerUI.ViewDef("report") is None and AuctionIQ.LedgerUI.ViewDef("time") is None)
# Dashboard figures: queued crafts split into ready, short of reagents, and on other characters
run("""STUB.oldQueue = AuctionIQ.db.queue
AuctionIQ.db.queue = { { char = AuctionIQ.CharacterKey(), name = 'A', qty = 3, shop = {} },
  { char = AuctionIQ.CharacterKey(), name = 'B', qty = 2, shop = { { itemID = 987654, n = 5 } } },
  { char = 'Other-Realm', name = 'C', qty = 1, shop = {} } }""")
nb = [e for e in AuctionIQ.Next.List().values() if e.title == "Buy reagents"]
check("do next: the queue's shopping list is a card that opens it", len(nb) == 1 and nb[0].go[2] == "shopping" and "for your queue" in nb[0].detail)
fig = AuctionIQ.UI.DashboardFigures()
check("dashboard figures: queued crafts, ready, short, on other characters", fig.queued == 6 and fig.ready == 1 and fig.short == 1 and fig.elsewhere == 1)
qrows, qfoot = L.eval("AuctionIQ.LedgerUI.Rows('queue', {})")
qr = {plain(r.cells[1]): plain(r.cells[7]) for r in qrows.values()}
check("Queue: one list, each craft with its next step (craft, what to buy, which character)",
      qr.get("A") == "craft" and qr.get("B", "").startswith("buy 10") and qr.get("C") == "log in as Other")
check("Queue footer: ready here, blocked, and the shopping total", "1 ready here, 1 need reagents, 1 on other characters" in plain(qfoot)
      and "reagents to buy" in plain(qfoot))
run("AuctionIQ.UI.Page('today')")
qf = L.eval("AuctionIQ.UI.Pages().dashboard.d.figures.queued")
check("dashboard: the queued figure shows", plain(L.eval("AuctionIQ.UI.Pages().dashboard.d.figures.queued.value:GetText()")) == "6")
run("AuctionIQ.UI.Pages().dashboard.d.figures.queued.hit.scripts.OnClick()")
check("dashboard: clicking it opens Operations, Work queue", AuctionIQ.LedgerUI.View() == "queue" and AuctionIQ.LedgerUI.Section() == "operations")
run("AuctionIQ.db.queue = STUB.oldQueue; AuctionIQ.UI.Page('operations', 'post')")
check("tabs: Overview, Crafting, Accounting", [t[2] for t in L.eval("AuctionIQ.UI.TABS").values()] == ["Overview", "Crafting", "Accounting"])
check("tabs: every tab's icon is a file in Media", all((ROOT / "Media" / ("Tab-%s.tga" % t[3])).exists() for t in L.eval("AuctionIQ.UI.TABS").values()))
for cmd in ("overview", "dashboard"):
    run("AuctionIQ.UI.Page('ledger'); SlashCmdList.AUCTIONIQ('%s')" % cmd)
    check("/aiq %s opens the Overview (dashboard: the old name)" % cmd, ":63:199:235|t Overview" in AuctionIQ.UI.Buttons().today.label)
for cmd in ("crafting", "operations", "craft"):
    run("AuctionIQ.UI.Page('today'); SlashCmdList.AUCTIONIQ('%s')" % cmd)
    check("/aiq %s opens Crafting on Compare crafts (operations: the old name)" % cmd,
          AuctionIQ.LedgerUI.Section() == "operations" and AuctionIQ.LedgerUI.View() == "scenarios")
run("AuctionIQ.UI.Page('operations', 'queue')")
check("Crafting sub-tabs: Craft, Queue", list(L.eval("AuctionIQ.UI.LayoutSubTabs()").values()) == ["Craft", "Queue"])
run("AuctionIQ.UI.Page('ledger', 'markets')")
navshown = [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown]
check("Markets: Market trends, Market by group, Risk, Capital allocation, Ready to post and Manage rules", LUI.Group() == "Markets" and navshown == ["Market trends", "Market by group", "Risk", "Capital allocation", "Ready to post", "Manage rules"])
for cmd in ("markets", "trade"):
    run("AuctionIQ.UI.Page('today'); SlashCmdList.AUCTIONIQ('%s')" % cmd)
    check("/aiq %s opens Accounting > Markets" % cmd, LUI.Section() == "ledger" and LUI.View() == "markets")
run("AuctionIQ.UI.Page('operations', 'professions')")
navshown = [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown]
check("Craft: only Compare crafts and Specialization in the nav; the weekly checklist opens under Craft", navshown == ["Compare crafts", "Specialization"]
      and LUI.Group() == "Craft" and LUI.View() == "professions")
run("AuctionIQ.UI.Page('operations', 'paths'); AuctionIQ.UI.Pages().paths.weekly.scripts.OnClick()")
check("Specialization: its Weekly button opens the weekly knowledge checklist", LUI.View() == "professions" and LUI.Group() == "Craft")
run("AuctionIQ.UI.Page('operations', 'shopping')")
navshown = [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown]
check("Queue: the queue, its shopping list and restock plans", LUI.Group() == "Queue" and navshown == ["Queue", "Shopping list", "Restock plans"])
# Dashboard hand-offs: a recommendation opens its view on the item, character and quantity
run("AuctionIQ.UI.Go('operations', 'scenarios', { name = 'Test Flask', char = 'Alt', qty = 20, title = 'Restock' })")
foot = plain(L.eval("AuctionIQ.UI.Pages().ledger.footer:GetText()") or "")
chars = [plain(r.cells[2]) for r in LUI.Rows("scenarios", L.eval("{ char = 'Seyko' }"))[0].values()]
allc = [plain(r.cells[2]) for r in LUI.Rows("scenarios", L.eval("{}"))[0].values()]
check("Compare crafts: the Character picker keeps only that character's crafts", len(chars) > 0 and set(chars) == {"Seyko"} and len(allc) >= len(chars))
ch = list(L.eval("AuctionIQ.LedgerUI.ViewDef('scenarios').charChoices()").values())
check("Compare crafts: the picker lists each character, then their scanned professions", len(ch) >= 2 and ch[0][1] == "Seyko" and "#" in ch[1][2] and "Seyko - " in ch[1][1])
pc = [r for r in LUI.Rows("scenarios", L.eval("{ char = '%s' }" % ch[1][2]))[0].values()]
check("Compare crafts: picking a profession keeps only its crafts", len(pc) > 0 and all(str(r.x.profID) == ch[1][2].split("#")[1] for r in pc))
check("Compare crafts: the button names the character and profession", L.eval("AuctionIQ.LedgerUI.ViewDef('scenarios').charLabel('%s')" % ch[1][2]) == ch[1][1].strip())
none = list(LUI.Rows("scenarios", L.eval("{ char = 'Nobody' }"))[0].values())
check("Compare crafts: a character with no scans shows none", len(none) == 0)
check("Compare crafts shows a Scan button in Export's place", L.eval("AuctionIQ.UI.Pages().ledger.actionButton:IsShown()")
      and not L.eval("AuctionIQ.UI.Pages().ledger.exportButton:IsShown()") and L.eval("AuctionIQ.UI.Pages().ledger.actionButton.label") == "Scan")
check("hand-off: Craft opens on the recommended recipe, filtered to it, saying what was handed over",
      LUI.View() == "scenarios" and LUI.Group() == "Craft" and LUI.Focus().name == "Test Flask"
      and plain(L.eval("AuctionIQ.UI.Pages().ledger.search:GetText()")) == "Test Flask"
      and foot.startswith("From Overview: Restock, 20 x Test Flask on Alt"))
# Craft detail pane: the handed-over recipe is selected, sized to the Dashboard's quantity, and queues
det = L.eval("AuctionIQ.LedgerUI.lastDetail")
check("Craft pane: the selected recipe, live while the profession window has it, sized to the hand-off",
      det is not None and plain(det.title) == "Craft 20 x Test Flask" and "LIVE" in plain(det.kicker) and plain(det.sub).startswith("Live")
      and det.n == 20 and plain(det.actions[1].label) == "Queue 20 crafts" and L.eval("AuctionIQ.UI.Pages().ledger.detail").shown)
pane = L.eval("AuctionIQ.UI.Pages().ledger.detail")
tbl = L.eval("AuctionIQ.UI.Pages().ledger.rows[1].hit")
check("Craft pane: a panel right of the table, which narrows to make room",
      pane.point[2] > 172 + 400 and pane.point[3] == -32 and tbl.w < 724 - 250)
run("AuctionIQ.AnalyticsViews._LiveFor = AuctionIQ.AnalyticsViews.LiveFor; AuctionIQ.AnalyticsViews.LiveFor = function() return nil end; AuctionIQ.UI.Refresh()")
det = L.eval("AuctionIQ.LedgerUI.lastDetail")
check("Craft pane: otherwise the last scan, labelled with its character and age", re.search(r"^\w+, scanned .+ ago", plain(det.sub)) is not None and det.live is False)
run("AuctionIQ.AnalyticsViews.LiveFor = AuctionIQ.AnalyticsViews._LiveFor; AuctionIQ.UI.Refresh()")
det = L.eval("AuctionIQ.LedgerUI.lastDetail")
figs = [plain(f[1]) for f in det.figures.values()]
rows = {plain(r[1]): plain(r[2]) for r in det.rows.values()}
srows = [r for r in det.section.rows.values()]
check("Craft pane: profit, gold at risk and break-even up top; make, stock left and reagent cost below",
      figs == ["PROFIT", "AT RISK", "BREAK-EVEN"] and "Make" in rows and "Left after a week" in rows and "Reagents for 20" in rows)
check("Craft pane: if prices move, each scenario explaining itself on hover",
      plain(det.section.head) == "IF PRICES MOVE" and [plain(r[1]) for r in srows] == ["Profit now", "Reagents +10%", "Price -10%", "Both", "Room to rise"]
      and all(r.tip is not None and plain(r.tip[1][1]) != "" for r in srows))
acts = [plain(a.label) for a in det.actions.values()]
check("Craft pane: a Rescan button for the scan's profession", acts[-1].startswith("Rescan "))
rs = L.eval("(function() local x = AuctionIQ.LedgerUI.Selected and nil; return { AuctionIQ.AnalyticsViews.Rescan({ charKey = 'Someone-Else', char = 'Someone', prof = 'Alchemy' }) } end)()")
check("Craft pane: Rescan says whose scan it is when another character made it", not rs[1] and "log in as them" in rs[2] and "Someone" in rs[2])
figc = [f[2] for f in det.figures.values()]
check("Craft pane: the figures are coloured (profit green or red, gold at risk red, break-even gold)",
      all("|c" in f for f in figc))
# one selection: the preview, the Queue button and the saved forecast are the same craft
sel = det.selection
check("one selection: the pane's figures, title and Queue button share one batch size",
      sel.n == det.n and plain(det.actions[1].label).startswith("Queue %d " % sel.n))
x = sel.x
nq = L.eval("AuctionIQ.Queue.Count()")
okq = L.eval("function(s) return AuctionIQ.AnalyticsViews.QueueSelection(s) end")(sel)
check("one selection: queueing while live goes through the advisor's own queueing", okq and L.eval("AuctionIQ.Queue.Count()") > nq)
lastd = L.eval("(function() local l = AuctionIQ.Forecast.Decisions(); return l[#l] end)()")
check("one selection: the queued batch keeps the suggestion beside what you chose",
      lastd.n == sel.n and lastd.plan is not None and lastd.plan.suggested is not None and lastd.plan.action in ("make", "trial", "hold", "skip"))
# here the Dashboard handed off 20 (Restock) and your gold buys reagents for fewer: both show, both are saved
check("one selection: a hand-off's quantity is yours, and the pane shows the suggestion beside it when they differ",
      sel.quantity is not None and sel["from"] == "Restock" and sel.n == 20 and sel.quantity.n < 20
      and rows["Make"] == "20  (suggested %d)" % sel.quantity.n and lastd.plan.suggested == sel.quantity.n)
if sel.canConc:
    run("AuctionIQ.AnalyticsViews.SetConc(AuctionIQ.LedgerUI.lastDetail.selection.x, true); AuctionIQ.UI.Refresh()")
    det_c = L.eval("AuctionIQ.LedgerUI.lastDetail")
    check("one selection: Use Concentration switches the whole pane to the Concentration craft",
          det_c.selection.conc and "with Concentration" in plain(det_c.actions[1].label) and plain(det_c.actions[2].label) == "Plain instead")
    run("AuctionIQ.AnalyticsViews.SetConc(AuctionIQ.LedgerUI.lastDetail.selection.x, false); AuctionIQ.UI.Refresh()")
# a hand-off in items becomes crafts by what one craft makes
si = L.eval("function(x) return AuctionIQ.AnalyticsViews.Selection(x, { name = x.name, qty = 9, unit = 'items', title = 'Restock' }) end")(x)
check("hand-off units: 9 items become crafts by what a craft makes", si.n == max(1, math.ceil(9 / si.made - 1e-9)) and "9 items" in si["from"])
sc_ = L.eval("function(x) return AuctionIQ.AnalyticsViews.Selection(x, { name = x.name, qty = 3, unit = 'crafts', conc = true }) end")(x)
check("hand-off: a Concentration recommendation arrives with Concentration chosen", sc_.n == 3 and (sc_.conc or not sc_.canConc))
# Dashboard hand-offs carry their intent: Concentration, the unit of the quantity, the exact items
nl = list(L.eval("AuctionIQ.Next.List()").values())
gos = [e.go[3] for e in nl if e.go is not None and e.go[3] is not None]
check("hand-off payloads: Restock and stock targets say their quantity is in items",
      all(g.unit == "items" for e in nl if e.title in ("Restock", "Below stock target") for g in [e.go[3]]))
check("hand-off payloads: Spend Concentration says crafts, and Concentration when it picked a Concentration craft",
      all(e.go[3].unit == "crafts" for e in nl if e.title == "Spend Concentration" and e.go[2] == "scenarios"))
rk = L.eval("function(ids) return AuctionIQ.LedgerUI.Rows('scenarios', { focus = { ids = ids } }) end")
some = list(LUI.Rows("scenarios", L.eval("{}"))[0].values())
if some:
    one = some[0].id
    kept = list(rk(L.eval("{ [%d] = true }" % one))[0].values())
    check("grouped cards: the view opens on exactly the items the card was about", len(kept) >= 1 and all(r.id == one for r in kept))
# an older scan without a saved sale price still gets a break-even, from today's market price
pa_old = L.eval("AuctionIQ.Decide.AccountParts({ item = 100, accounts = { sales = 120, cost = 100, unit = 12 } })")
check("older scans: break-even falls back to today's market price", pa_old.price is not None and pa_old.priceFrom == "market")
run("AuctionIQ.db.queue = {}; AuctionIQ.db.decisions = {}")
run("local b = AuctionIQ.UI.Pages().ledger.detail.buttons[1]; b.scripts.OnClick(b)")
q = list(L.eval("AuctionIQ.db.queue").values())
dec = list(L.eval("AuctionIQ.db.decisions").values())
check("Craft pane: Queue adds the batch and saves its forecast, from Craft",
      len(q) == 1 and q[0].qty == 20 and len(dec) == 1 and dec[0].n == 20 and dec[0]["from"] == "craft" and dec[0].name == "Test Flask"
      and plain(L.eval("AuctionIQ.UI.Pages().ledger.detail.said:GetText()")).startswith("Queued 20 x Test Flask"))
run("AuctionIQ.db.queue = {}; AuctionIQ.db.decisions = {}")
run("AuctionIQ.UI.Go('operations', 'post')")
check("hand-off: moving to another view lets it go", LUI.Focus() is None)
check("Craft pane hides on a view without one", not L.eval("AuctionIQ.UI.Pages().ledger.detail").shown)
run("AuctionIQ.UI.Pages().ledger.search:SetText('')")
check("hand-off: clearing the filter shows everything again", plain(L.eval("AuctionIQ.UI.Pages().ledger.search:GetText()")) == "")
run("AuctionIQ.UI.Page('settings', 'groups')")
check("Groups and rules lives in Settings", L.eval("AuctionIQ.UI.Pages().groups:IsShown()") is True)
run("AuctionIQ.UI.Page('ledger', 'sales')")
check("Accounting sub-tabs: Statements, Ledger and Markets",
      list(L.eval("AuctionIQ.UI.LayoutSubTabs()").values()) == ["Statements", "Ledger", "Markets"])
run("AuctionIQ.UI.Page('ledger', 'expired')")
navshown = [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown]
check("Ledger: All, then each kind as a filter", LUI.Group() == "Ledger" and navshown == ["All", "Sales", "Other income", "Purchases", "Other expenses", "Expired", "Cancelled"])
arows, afoot = L.eval("AuctionIQ.LedgerUI.Rows('all', {})")
kinds = {plain(r.cells[3]) for r in arows.values()}
check("Ledger All: sales and purchases in one list, gold in and out", "Sale" in kinds and "Purchase" in kinds and "Gold in" in plain(afoot))
run("AuctionIQ.UI.Page('ledger', 'perf')")
navshown = [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown]
check("Reports nav: the three statements, then Performance; the detail views open from it",
      navshown == ["Income Statement", "Balance Sheet", "Cash Flow", "Product P&L", "Inventory", "Performance"] and LUI.Group() == "Statements")
run("AuctionIQ.UI.Page('operations', 'scenarios')")
check("old crafting tab opens Operations, Professions on Compare crafts", LUI.Section() == "operations" and LUI.View() == "scenarios")
run("AuctionIQ.UI.Page('operations', 'professions')")
check("Knowledge shows beside the nav", LUI.View() == "professions" and L.eval("AuctionIQ.UI.Pages().plan:IsShown()") is True)
def market_rows(id):
    d = AuctionIQ.TradingUI.PostDetail(L.eval("{ x = { plan = { id = %d, post = 1, held = 1, up = 0, cap = 5 } } }" % id))
    return {plain(r[1]): plain(r[2]) for r in d.section.rows.values()}
check("market prices without the app come from TSM", AuctionIQ.Prices.MarketAny(301).source == "tsm" and "Market / 7-day avg" in market_rows(301))
run("OEMarketInfo = function(item, t) if item == 'item:301' then t.market = 25000; t.region = 24000; t.days = 1 end return t end")
oe = AuctionIQ.Prices.Oribos(301)
check("Oribos Exchange read directly", oe.market == 25000 and oe.region == 24000)
run("STUB.savedPrices = STUB.prices; STUB.prices = {}; AuctionIQ.Prices.ClearCache()")
m301 = AuctionIQ.Prices.MarketAny(301)
check("market prices fall back to Oribos Exchange without TSM data", m301.market == 25000 and m301.source == "oribos")
run("STUB.prices = STUB.savedPrices; OEMarketInfo = nil; AuctionIQ.Prices.ClearCache()")
run("STUB.now = STUB.now - 2 * 86400; AuctionIQ.Scans.Record(301, { { price = 18000, qty = 40 } }, true); STUB.now = STUB.now + 2 * 86400")
run("AuctionIQ.Scans.Record(301, { { price = 22000, qty = 40 } }, true)")
check("market prices use your AH scans first, with the 7-day change in the item panel",
      AuctionIQ.Prices.MarketAny(301).source == "scan" and "+10%" in market_rows(301).get("Market / 7-day avg", ""))
# Compare prices: AH scan vs TSM vs Oribos (Data/Compare.lua)
tsm301 = AuctionIQ.Prices.Raw("dbmarket", 301)
cr = AuctionIQ.Compare.Row(301)
check("compare: realm prices side by side with a gap", cr.ah == 22000 and cr.tsm == tsm301 and cr.ahFresh and cr.gap is not None and abs(cr.gap - (22000 / tsm301 - 1)) < 1e-9)
run("OEMarketInfo = function(item, t) if item == 'item:301' then t.market = 40000; t.region = 30000 end return t end")
cr = AuctionIQ.Compare.Row(301)
check("compare: Oribos joins and the gap is against the middle of TSM and Oribos", cr.oe == 40000 and cr.oeRegion == 30000 and abs(cr.gap - (22000 / ((tsm301 + 40000) / 2) - 1)) < 1e-9)
check("compare: well under the others reads cheap now", (cr.verdict == "cheap now") == (22000 <= 0.85 * (tsm301 + 40000) / 2))
run("AuctionIQ.db.scans[301].at = STUB.now - 2 * 86400")
cr = AuctionIQ.Compare.Row(301)
check("compare: an old scan is shown but not judged", not cr.ahFresh and cr.gap is None and cr.verdict in ("agree", "disagree"))
check("Trade item panel: Sources reads the price comparison", market_rows(301).get("Sources") == cr.verdict)
check("compare: median of an even list", AuctionIQ.Compare.Median(L.eval("{ 4, 1, 3, 2 }")) == 2.5)
run("OEMarketInfo = nil; AuctionIQ.db.scans = {}; AuctionIQ.Prices.ClearCache()")
run("AuctionIQ.UI.Page('ledger')")
check("Accounting remembers its last view", LUI.Section() == "ledger" and LUI.View() == "perf")
run("AuctionIQ.UI.Page('settings', 'groups')"); run("AuctionIQ.UI.Page('operations', 'professions')"); run("AuctionIQ.UI.Page('today')")
check("old page names open the new tabs", AuctionIQ.UI.IsShown())
nxt = list(AuctionIQ.Next.List().values())
check("do next is ranked, leaking value first", len(nxt) > 0 and all(nxt[i].tier <= nxt[i + 1].tier for i in range(len(nxt) - 1)))
# Do next as decisions: the same action on several items is one card, four cards at most
run("""STUB.oldNextList = AuctionIQ.Next.List
AuctionIQ.Next.List = function() local out = {}
  for i = 1, 9 do table.insert(out, { title = 'Repost', detail = 'Item ' .. i .. ' x1 came back unsold', value = AuctionIQ.Next.Value('gain', i * 10000), tier = 2, risk = 'it expired once',
    go = { 'operations', 'post', { name = 'Item ' .. i, title = 'Repost' } } }) end
  for _, t in ipairs({ 'Relist', 'Cooldown ready', 'Weekly knowledge', 'Rethink' }) do table.insert(out, { title = t, detail = t, tier = t == 'Relist' and 1 or 3, value = AuctionIQ.Next.Value('gain', 5) }) end
  return out end""")
rk, allk = L.eval("AuctionIQ.Next.Ranked()")
rk = list(rk.values())
rep = [e for e in rk if e.title.startswith("Repost")]
check("Do next: nine reposts become one card with their gold summed, four cards at most, urgent first",
      len(rk) == 4 and allk == 5 and rk[0].title == "Relist" and len(rep) == 1 and rep[0].title == "Repost 9 items"
      and rep[0].gold == 450000 and rep[0].risk == "it expired once" and rep[0].go[3].name is None and "and 6 more" in rep[0].detail)
run("AuctionIQ.UI.Page('today')")
c2who = L.eval("AuctionIQ.UI.Pages().dashboard.d.cards[2].who:GetText()")
c2risk = L.eval("AuctionIQ.UI.Pages().dashboard.d.cards[2].l2:GetText()")
check("Next moves: each card shows its reason, then its horizon, its alternative and how old its data is",
      plain(c2who) == "Repost 9 items" and plain(c2risk) == "7-day gain; or hold it; live"
      and "matter most" in plain(L.eval("AuctionIQ.UI.Pages().dashboard.d.heading:GetText()")))
check("Overview: the block is called Next moves, with no Do next or Activity buttons beside it",
      plain(L.eval("AuctionIQ.UI.Pages().dashboard.d.heading:GetText()")).startswith("Next moves")
      and L.eval("AuctionIQ.UI.Pages().dashboard.d.modeButtons") is None and L.eval("AuctionIQ.UI.DashboardData(STUB.now).activity") is None)
run("AuctionIQ.UI.Pages().dashboard.d.cards[2].hit.scripts.OnEnter(AuctionIQ.UI.Pages().dashboard.d.cards[2].hit)")
tip2 = " ".join(plain(str(l)) for l in L.eval("GameTooltip.lines").values())
check("Next moves: a card's hover spells out the horizon, what to do instead and the data's age",
      "Horizon=7-day gain" in tip2 and "Instead: Hold it, or sell it to a vendor." in tip2 and "Data=live" in tip2)
meta = L.eval("""(function()
  local N, now = AuctionIQ.Next, STUB.now
  local a = N.AddMeta({ title = "Restock", kind = "Restock", tier = 2, value = N.Value("gain", 5), scanRow = { at = now - 7200 } }, now)
  local b = N.AddMeta({ title = "Restock", kind = "Restock", tier = 2, scanRow = { at = now - 60 }, alternatives = { verdict = "sell" } }, now)
  local c = N.AddMeta({ title = "Cooldown ready", kind = "Cooldown ready", tier = 1 }, now)
  return { a = a.meta, b = b.meta, blong = b.alternative[2], c = c.meta }
end)()""")
check("Next moves: a scanned craft says its 7-day horizon, the usual alternative and the scan's age",
      meta.a == "7-day gain; or buy it in; scan 2 hr old")
check("Next moves: when selling the reagents beats crafting, that's the alternative it names",
      meta.b == "this week; or sell the reagents; scan 1 min old" and "earns more" in meta.blong)
check("Next moves: a move with no estimate says act now, and live data", meta.c == "act now; or leave it; live")
run("AuctionIQ.Next.List = STUB.oldNextList")
ov = L.eval("""(function()
  local d = AuctionIQ.UI.Pages().dashboard.d
  local f = AuctionIQ.UI.DashboardFigures()
  return { chartY = d.chart.point[3], movesY = d.top.point[3], boxY = d.figures.gold.hit:GetParent().point[3],
    worth = d.figures.worth.value:GetText(), sum = AuctionIQ.FormatMoney(f.gold + f.stock) }
end)()""")
check("Overview: the gold trend and where you stand now on top, Next moves along the bottom",
      ov.chartY == -44 and ov.boxY == 0 and ov.movesY < ov.chartY)
check("Overview: net worth is gold plus stock value", plain(ov.worth) == plain(ov.sum))
wc = L.eval("AuctionIQ.UI.Pages().dashboard.d.whatChanged")
check("What changed: the change in gold and up to three moves behind it, each opening Accounting",
      wc is not None and len(list(wc.moves.values())) <= 3 and all(m.go[1] == "ledger" for m in wc.moves.values())
      and plain(L.eval("AuctionIQ.UI.Pages().dashboard.d.changed.head:GetText()")).startswith("Gold "))
data = L.eval("AuctionIQ.UI.DashboardData()")
w2 = L.eval("AuctionIQ.UI.WhatChanged")(data)
mv = {m.key: m.gold for m in w2.moves.values()}
check("What changed: sales and purchases come from the ledger, the rest of the gold change shows as unclassified",
      all(abs(v) >= 10000 for v in mv.values()) and data.cash is not None
      and ("sales" not in mv or mv["sales"] == data.cash.inflows.auction + data.cash.inflows.other)
      and ("other" not in mv or abs(mv["other"] - data.cash.unclassified) < 1))
cf = AuctionIQ.Statements.Cash(data.since, data.now)
check("What changed and the Cash Flow statement agree: same range, same characters, same unclassified",
      w2.gold == cf.change and abs(cf.unclassified - (cf.change - cf.classified)) < 1)
# Do next cards carry a button that does the job: queue the Concentration craft or the restock
run("""STUB.oldConcNow = AuctionIQ.ConcentrationNow
AuctionIQ.ConcentrationNow = function(p) if p.name == 'Test Alchemy' then return 1000, 1000 end return STUB.oldConcNow(p) end
AuctionIQ.db.characters['Alt-Realm'] = { name = 'Alt', class = 'MAGE', professions = { [99] = { name = 'Test Alchemy', scan = { rows = {
  { recipeID = 10, name = 'Test Flask', item = 100, made = 1, profit = 1000, perPoint = 50, concProfit = 15000, concentration = 300, concQuality = 2,
    accounts = { cost = 500, reagents = { { itemID = 201, n = 2 } }, queue = { { itemID = 201, slot = 1, n = 2 } } },
    concAccounts = { cost = 500, reagents = { { itemID = 201, n = 2 } }, queue = { { itemID = 201, slot = 1, n = 2 } } } } } } } } }
AuctionIQ.Queue.Clear()""")
spend = [e for e in AuctionIQ.Next.List().values() if e.title == "Spend Concentration" and "Alt" in e.detail]
check("do next: full Concentration names the best craft per point and how many", len(spend) == 1 and "x3" in spend[0].detail and spend[0].act is not None)
acted = L.eval("(function() for _, e in ipairs(AuctionIQ.Next.List()) do if e.title == 'Spend Concentration' and e.act and e.detail:find('Alt') then return { e.act.run() } end end end)()")
check("do next: the button says what it did, for the card", acted[1] is True and "Queued 3 x Test Flask with Concentration for Alt" == acted[2])
qe = list(AuctionIQ.db.queue.values())
check("do next: its button queues that craft with Concentration for that character", len(qe) == 1 and qe[0].char == "Alt-Realm" and qe[0].qty == 3
      and qe[0].concentration == 300 and qe[0].reagents[1].slot == 1)
# Do next ranks by one measure: the expected gain from acting now (a week, after fees)
check("do next: Spend Concentration's gold is what the points add over the plain craft, not the whole profit (3 x (15,000 - 1,000))",
      spend[0].gold == 42000 and spend[0].value.kind == "gain" and "plain craft" in spend[0].value.basis)
run("""STUB.oldReport, STUB.oldAvail = AuctionIQ.Ledger.Report, AuctionIQ.Ledger.Available
AuctionIQ.Ledger.Available = function() return true end
AuctionIQ.Ledger.Report = function() return { restock = { { id = 100, sold = 2, gold = 9000000 }, { id = 777777, sold = 50, gold = 99000000 } },
  expired = {}, stale = {} } end""")
nr = {e.go[3].id: e for e in AuctionIQ.Next.List().values() if e.title == "Restock"}
check("do next: Restock's gain is the scan's profit for the crafts it takes; last week's sales are evidence, not gold",
      nr[100].gold == 2 * 1000 and nr[100].evidence.kind == "pastSales" and nr[100].evidence.amount == 9000000)
check("do next: a Restock with no scan has no gold, says to scan, and doesn't outrank a priced one on its past sales",
      nr[777777].gold is None and "scan to price it" in nr[777777].detail
      and [e.go[3].id for e in AuctionIQ.Next.List().values() if e.title == "Restock"] == [100, 777777])
# Recommendations use the same options: a scan too old to act on says refresh; a better option is named
dn = L.eval("""(function()
  local rows = AuctionIQ.db.characters['Alt-Realm'].professions[99].scan.rows
  local r = rows[1]
  local out = {}
  local function card()
    for _, e in ipairs(AuctionIQ.Next.List()) do
      if e.title == 'Restock' and e.go[3].id == 100 then AuctionIQ.Next.AddAlternatives(e); return e end
    end
  end
  r.at = time() - 13 * 3600; AuctionIQ.Next.ClearAlternatives()
  local c = card(); out.oldGold, out.oldDetail = c.gold, c.detail
  r.at = time(); AuctionIQ.Next.ClearAlternatives()
  local P = AuctionIQ.Prices
  local oH, oS, oBC = P.Held, P.SellValue, AuctionIQ.Scan.BuyOrCraft
  -- you hold the reagents, and they'd sell for far more than the craft brings; no listing to buy out
  r.accounts.sales = 100
  P.Held = function() return 2 end; P.SellValue = function() return 1000000 end
  AuctionIQ.Scan.BuyOrCraft = function() return nil end; AuctionIQ.Next.ClearAlternatives()
  c = card(); out.sellDetail, out.sellAlt = c.detail, c.alternatives and c.alternatives.verdict
  AuctionIQ.Scan.BuyOrCraft = function() return { buy = 1, resell = 5000001, flip = 5000000 } end; AuctionIQ.Next.ClearAlternatives()
  c = card(); out.flipDetail = c.detail
  AuctionIQ.Scan.BuyOrCraft = oBC
  P.Held, P.SellValue = oH, oS
  r.at, r.accounts.sales = nil, nil; AuctionIQ.Next.ClearAlternatives()
  return out
end)()""")
check("recommendations: a Restock from a scan over 12 hours old has no gold and says to rescan first",
      dn.oldGold is None and "refresh first: the profession scan is 13 hr old" in dn.oldDetail)
check("recommendations: when selling your reagents beats crafting, the card says so",
      "selling your reagents earns more" in dn.sellDetail and dn.sellAlt == "sell")
check("recommendations: when buying the item out to relist pays more than making it, the card says so",
      "buying it out to relist pays more" in dn.flipDetail)
run("AuctionIQ.Ledger.Report, AuctionIQ.Ledger.Available = STUB.oldReport, STUB.oldAvail")
run("""STUB.oldTimes, STUB.oldAdvice, STUB.oldAvail = AuctionIQ.Ledger.SaleTimes, AuctionIQ.TradingUI.Advice, AuctionIQ.Ledger.Available
AuctionIQ.Ledger.Available = function() return true end
AuctionIQ.Ledger.SaleTimes = function() return { { id = 100, sold = 9, gold = 20000000, share = 0.9, bestHour = tonumber(date('%H', STUB.now)) } } end
AuctionIQ.TradingUI.Advice = function() return { [100] = { action = 'post', qty = 6, reason = 'test' } } end""")
pn = [e for e in AuctionIQ.Next.List().values() if e.title == "Post now"]
ev100 = L.eval("(AuctionIQ.Expect.Value(100, AuctionIQ.Prices.Get('aiqvalue', 'i:100')))")
check("do next: Post now's gain is what Trade would post, each after the cut and expected deposits; 30-day sales are evidence",
      len(pn) == 1 and abs(pn[0].gold - 6 * ev100) < 1 and pn[0].evidence.kind == "pastSales" and pn[0].evidence.amount == 20000000
      and pn[0].go[3].qty == 6)
run("AuctionIQ.Ledger.SaleTimes, AuctionIQ.TradingUI.Advice, AuctionIQ.Ledger.Available = STUB.oldTimes, STUB.oldAdvice, STUB.oldAvail")
# the ordering rule, on made-up cards: within a tier, gains first (biggest first), then the rest as found
ordered = L.eval("""(function()
  local N = AuctionIQ.Next
  local out = N.Order({
    { title = 'Past', detail = 'a', tier = 1, evidence = N.Value('pastSales', 900000) },
    { title = 'Small', detail = 'b', tier = 1, value = N.Value('gain', 100) },
    { title = 'Cost', detail = 'c', tier = 1, value = N.Value('cost', 500000) },
    { title = 'Big', detail = 'd', tier = 1, value = N.Value('gain', 2000) },
    { title = 'Loss', detail = 'f', tier = 1, value = N.Value('gain', -500) },
    { title = 'Later', detail = 'e', tier = 2, value = N.Value('gain', 99999999) } })
  local t = {}; for i, e in ipairs(out) do t[i] = e.title .. '=' .. tostring(e.gold) end
  return table.concat(t, ',') end)()""")
check("do next order: gains rank biggest first; past sales and costs never decide the order; a loss goes last; tiers come first",
      ordered == "Big=2000,Small=100,Past=nil,Cost=nil,Loss=-500,Later=99999999")
bad = L.eval("""(function()
  local N, u, bad = AuctionIQ.Next, AuctionIQ.Decide.RNG(7), 0
  for run = 1, 200 do
    local cards = {}
    for i = 1, 8 do
      local amt = math.floor(u() * 2e7) - 5e6
      local kind = ({ 'gain', 'pastSales', 'cost', 'stock' })[1 + math.floor(u() * 4)]
      cards[i] = { title = 't' .. i, detail = 'd', tier = 1 + math.floor(u() * 2), value = N.Value(kind, amt) }
    end
    local out = N.Order(cards)
    for i = 2, #out do
      local a, b = out[i - 1], out[i]
      local pa, pb = a.gold and a.gold > 0, b.gold and b.gold > 0
      if a.tier == b.tier and ((not pa and pb) or (pa and pb and a.gold < b.gold)) then bad = bad + 1 end
      if a.tier > b.tier then bad = bad + 1 end
    end
  end
  return bad end)()""")
check("do next order (200 seeded random lists, gains and losses): a card without a positive gain never sits above one with a gain in its tier", bad == 0)
grp = L.eval("""(function()
  local N, old = AuctionIQ.Next, AuctionIQ.Next.List
  N.List = function() return {
    { title = 'Repost', detail = 'x1', tier = 2, value = N.Value('gain', 3000), go = { 'operations', 'post', { id = 1 } } },
    { title = 'Repost', detail = 'x2', tier = 2, go = { 'operations', 'post', { id = 2 } } },
    { title = 'Rethink', detail = 'y', tier = 2, evidence = N.Value('pastSales', 1e9) } } end
  local r = N.Ranked()
  N.List = old
  return { r[1].title, r[1].gold, r[1].value.basis, r[2].title, r[2].gold } end)()""")
check("do next grouped: only gains add up, the basis says how many were priced, and past sales don't lift a card",
      grp[1] == "Repost 2 items" and grp[2] == 3000 and grp[3] == "1 of the 2 items priced" and grp[4] == "Rethink" and grp[5] is None)
ga = L.eval("""(function()
  local N, old, oldFor, oldMax = AuctionIQ.Next, AuctionIQ.Next.List, AuctionIQ.Next.AlternativesFor, AuctionIQ.Next.GROUP_ALT_MAX
  local verdicts, asked = { [1] = 'sell', [2] = 'refresh', [3] = 'craft', [4] = 'sell', [5] = 'keep' }, 0
  N.AlternativesFor = function(r) asked = asked + 1; local v = verdicts[r.id]
    return { verdict = v, stale = v == 'refresh' and { 'the profession scan is 13 hr old: rescan it' } or {} } end
  local function cards(n, scanned)
    local t = {}
    for i = 1, n do t[i] = { title = 'Restock', detail = 'item ' .. i, tier = 2, value = N.Value('gain', 1000 * i),
      scanRow = i <= scanned and { id = i } or nil, go = { 'operations', 'scenarios', { id = i, name = 'I' .. i } } } end
    return t
  end
  local out = {}
  N.List = function() return cards(6, 5) end
  local r = N.Ranked()
  out.detail, out.asked, out.row1 = r[1].detail, asked, r[1].rows[1].alternatives and r[1].rows[1].alternatives.verdict
  N.GROUP_ALT_MAX, asked = 2, 0
  N.List = function() return cards(6, 5) end
  r = N.Ranked(); out.capped, out.cappedAsked = r[1].detail, asked
  verdicts = { [1] = 'craft', [2] = 'craft' }
  N.List = function() return cards(2, 2) end
  r = N.Ranked(); out.plain = r[1].detail
  N.List, N.AlternativesFor, N.GROUP_ALT_MAX = old, oldFor, oldMax
  return out end)()""")
check("recommendations grouped: a Restock group counts its items with a better option or a stale scan, by kind",
      ga.detail.endswith("; of the 6 items, 1 need a fresh scan first, selling the reagents earns more for 2, crafting loses at today's prices for 1")
      and ga.asked == 5 and ga.row1 == "sell")
check("recommendations grouped: it checks at most GROUP_ALT_MAX items with a scan, and says so",
      ga.cappedAsked == 2 and ga.capped.endswith("; of the first 2 checked, 1 need a fresh scan first, selling the reagents earns more for 1"))
check("recommendations grouped: when making every item is best, the card adds nothing", "of the" not in ga.plain)
same_idx = L.eval("""(function()
  local idx, bad, n = AuctionIQ.Queue.ScanRowIndex(), 0, 0
  for id, x in pairs(idx) do
    n = n + 1
    local k, c, r = AuctionIQ.Queue.ScanRowFor(id)
    if k ~= x[1] or c ~= x[2] or r ~= x[3] then bad = bad + 1 end
  end
  return { n = n, bad = bad } end)()""")
check("do next: the per-list scan index picks the same best row per item as looking each one up", same_idx.n >= 1 and same_idx.bad == 0)
k = L.eval("{ AuctionIQ.Queue.ScanRowFor(100) }")
check("do next: a restock finds the saved scan that makes the item", k[1] == "Alt-Realm" and k[3].recipeID == 10)
run("AuctionIQ.UI.Page('today')")
d = L.eval("AuctionIQ.UI and nil")
run("AuctionIQ.Queue.Clear(); AuctionIQ.db.characters['Alt-Realm'] = nil; AuctionIQ.ConcentrationNow = STUB.oldConcNow")
check("crafting tab text has Concentration and best crafts", "Concentration" in plain(AuctionIQ.UI.CraftingText()) and "Best crafts" in plain(AuctionIQ.UI.CraftingText()))

# recipe scan: how many you can make now, with finishing reagents and Concentration
run("STUB.bags[901] = 10; STUB.bags[902] = 3; STUB.bags[903] = 1")
cr = L.eval("{ AuctionIQ.Scan.Craftable({ accounts = { reagents = { { itemID = 901, n = 2 }, { itemID = 902, n = 1 } } }, concAccounts = { reagents = { { itemID = 901, n = 2 }, { itemID = 903, n = 1 } } }, concentration = 300 }, 650) }")
check("scan: can make counts the scarcest reagent", cr[1] == 3 and cr[3] == 902)
check("scan: with Concentration, a finishing reagent or the points cap it", cr[2] == 1 and cr[4] == 903)
cr2 = L.eval("{ AuctionIQ.Scan.Craftable({ concAccounts = { reagents = { { itemID = 901, n = 1 } } }, concentration = 300 }, 650) }")
check("scan: Concentration points can be the limit", cr2[2] == 2 and cr2[4] == "concentration")

# paths: profession trees that report every node at 0,0 get a tidy tree layout
lay = L.eval("AuctionIQ.TreeView.Layout({ nodes = { 1, 2, 3, 4 } }, { [1] = { x = 0, y = 0 }, [2] = { x = 0, y = 0, parent = 1 }, [3] = { x = 0, y = 0, parent = 1 }, [4] = { x = 0, y = 0, parent = 2 } })")
check("paths tree: root on top, children a row below, spread out", lay[1].y == 0 and lay[2].y == 1 and lay[4].y == 2 and lay[2].x != lay[3].x and lay[1].x == (lay[2].x + lay[3].x) / 2)
lay2 = L.eval("AuctionIQ.TreeView.Layout({ nodes = { 1, 2 } }, { [1] = { x = 10, y = 5 }, [2] = { x = 40, y = 90, parent = 1 } })")
check("paths tree: the game's own positions win when it gives them", lay2[2].x == 40 and lay2[2].y == 90)

# Queue first crafts and work orders
run("AuctionIQ.Queue.Clear(); STUB.recipeIDs = { 10 }; local g = C_TradeSkillUI.GetRecipeInfo; STUB.oldInfo = g; C_TradeSkillUI.GetRecipeInfo = function(id) local i = g(id); if id == 10 then i.firstCraft = true end return i end")
n1 = L.eval("(AuctionIQ.Queue.FillFirstCrafts())")
fq = list(AuctionIQ.db.queue.values())
check("first crafts: unmade recipes queue once each, cheapest, marked 1KP", n1 == 1 and fq[0].firstCraft and fq[0].qty == 1 and not fq[0].concentration)
run("STUB.RunTimers(); AuctionIQ.Orders.FirstCraftsStale()")
fc0 = list(AuctionIQ.Orders.FirstCrafts().values())
fcw = L.eval("{ AuctionIQ.Orders.FirstCraftsProgress() }")
check("first crafts list: worked out in the background, never inside the call that draws it", len(fc0) == 0 and fcw[1] == True and fcw[3] == 1)
run("STUB.RunTimers()")
fc = list(AuctionIQ.Orders.FirstCrafts().values())
check("first crafts list: each recipe with its cheapest reagents and what the point costs", len(fc) == 1 and fc[0].recipeID == 10 and fc[0].cost == fq[0].cost
      and abs(fc[0].net - ((fc[0].value or 0) - fc[0].cost)) < 1e-6)
run("STUB.fcCalls = 0; local a = AuctionIQ.Advisor.Analyze; STUB.fcAnalyze = a; AuctionIQ.Advisor.Analyze = function(...) STUB.fcCalls = STUB.fcCalls + 1; return a(...) end")
run("AuctionIQ.Orders.FirstCrafts(); AuctionIQ.Orders.FirstCrafts(); STUB.RunTimers()")
check("first crafts list: kept for a minute, so redraws don't work it out again", L.eval("STUB.fcCalls") == 0)
run("STUB.gametime = STUB.gametime + 61; AuctionIQ.Orders.FirstCrafts(); STUB.RunTimers(); AuctionIQ.Advisor.Analyze = STUB.fcAnalyze")
check("first crafts list: worked out again after a minute, the kept list shown meanwhile", L.eval("STUB.fcCalls") == 1)
run("AuctionIQ.Queue.Clear(); AuctionIQ.ScanUI.Open(); AuctionIQ.ScanUI.SetMode('first')")
frows = list(AuctionIQ.ScanUI.Refresh().values())
check("scan tab: First crafts lists the recipe", AuctionIQ.ScanUI.IsShown() and AuctionIQ.ScanUI.Mode() == "first" and len(frows) == 1 and "net=" in frows[0])
check("scan tab: Queue all queues every first craft", AuctionIQ.ScanUI.QueueAll() == 1 and list(AuctionIQ.db.queue.values())[0].firstCraft)
run("C_TradeSkillUI.GetRecipeInfo = STUB.oldInfo; STUB.recipeIDs = nil; AuctionIQ.Queue.Clear()")
run("""C_CraftingOrders = { GetCrafterOrders = function() return { { orderID = 77, spellID = 10, minQuality = 1, tipAmount = 50000000, consortiumCut = 0, customerName = 'Patron', reagents = {} } } end, ClaimOrder = function(id) STUB.claimed = id; STUB.claimedOrder = { orderID = id, isFulfillable = false, reagents = {} } end, FulfillOrder = function(id) STUB.fulfilled = id end,
  GetClaimedOrder = function() return STUB.claimedOrder end }""")
n2 = L.eval("(AuctionIQ.Queue.FillOrders())")
oq = list(AuctionIQ.db.queue.values())
check("orders: a paying order is queued with its order ID", n2 == 1 and oq[0].orderID == "77")
check("orders: the button goes Claim first", AuctionIQ.Queue.OrderStep(oq[0]) == "Claim")
run("AuctionIQ.Queue.FillOrders()")
check("orders: Queue all twice queues each order once", AuctionIQ.Queue.Count() == 1 and AuctionIQ.db.queue[1].qty == 1)
run("AuctionIQ.Queue.Craft(AuctionIQ.db.queue[1])")
check("orders: Claim asks the game and waits: Claiming... until it says yes", L.eval("STUB.claimed") == 77 and AuctionIQ.Queue.OrderStep(oq[0]) == "Claiming..."
      and L.eval("(AuctionIQ.Queue.Craft(AuctionIQ.db.queue[1]))") is False)
run('STUB.Fire("CRAFTINGORDERS_CLAIM_ORDER_RESPONSE", 0, 77)')
check("orders: Claim claims it, then Craft once the game confirms", AuctionIQ.Queue.OrderStep(oq[0]) == "Craft")
run("AuctionIQ.Queue.Craft(AuctionIQ.db.queue[1])")
check("orders: crafting passes the claimed order's ID, and waits on the game", L.eval("STUB.crafted.id") == 10 and L.eval("STUB.crafted.order") == 77
      and AuctionIQ.Queue.OrderStep(oq[0]) == "Crafting...")
run('STUB.claimedOrder.isFulfillable = true; STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 10); STUB.RunTimers()')
check("orders: after the craft it's Turn in", AuctionIQ.Queue.OrderStep(oq[0]) == "Turn in")
run("AuctionIQ.Queue.Craft(AuctionIQ.db.queue[1])")
check("orders: Turn in sends it and keeps it, Turning in..., until the game says yes", L.eval("STUB.fulfilled") == 77 and AuctionIQ.Queue.Count() == 1
      and AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Turning in...")
run('STUB.Fire("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", 5, 77)')
check("orders: a turn-in the game refuses stays, ready to try again", AuctionIQ.Queue.Count() == 1 and AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Turn in")
run("AuctionIQ.Queue.Craft(AuctionIQ.db.queue[1]); STUB.Fire('CRAFTINGORDERS_FULFILL_ORDER_RESPONSE', 0, 77)")
check("orders: the game taking it removes it from the queue", AuctionIQ.Queue.Count() == 0)
run("AuctionIQ.Queue.Clear(); STUB.claimed = nil; STUB.fulfilled = nil; STUB.claimedOrder = nil; C_CraftingOrders.GetClaimedOrder = nil")
# One button: Next step walks claim, craft, turn in
run("AuctionIQ.Queue.FillOrders()")
st = L.eval("(AuctionIQ.Queue.DoNext())")
check("next step: first click claims", st == "Claim" and L.eval("STUB.claimed") == 77)
run('STUB.Fire("CRAFTINGORDERS_CLAIM_ORDER_RESPONSE", 3, 77)')
check("next step: a refused claim goes back to Claim", AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Claim")
run("AuctionIQ.Queue.DoNext(); STUB.Fire('CRAFTINGORDERS_CLAIM_ORDER_RESPONSE', 0, 77)")
run("C_CraftingOrders.GetClaimedOrder = function() return { orderID = 77, isFulfillable = false } end")
st = L.eval("(AuctionIQ.Queue.DoNext())")
check("next step: then crafts", st == "Craft" and L.eval("STUB.crafted.id") == 10)
run("C_CraftingOrders.GetClaimedOrder = function() return { orderID = 77, isFulfillable = true } end")
run('STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 10); STUB.RunTimers()')
check("next step: the game saying it's done means Turn in", AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Turn in")
st = L.eval("(AuctionIQ.Queue.DoNext())")
run('STUB.Fire("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", 0, 77)')
check("next step: then turns it in", st == "Turn in" and L.eval("STUB.fulfilled") == 77 and AuctionIQ.Queue.Count() == 0)
run("C_CraftingOrders.GetClaimedOrder = nil")
# Crafting an order crafts into the live claimed order, leaves out the customer's reagents, and only counts once the game says it's done
run("""AuctionIQ.Queue.Clear(); STUB.claimed = nil; STUB.fulfilled = nil; STUB.crafted = nil; STUB.created = nil; STUB.completed = nil
AuctionIQ.Queue.FillOrders(); AuctionIQ.Queue.DoNext(); STUB.Fire('CRAFTINGORDERS_CLAIM_ORDER_RESPONSE', 0, 77)
STUB.claimedOrder = { orderID = 77, isFulfillable = false, reagents = { { reagentInfo = { reagent = { itemID = 201 } } } } }
C_CraftingOrders.GetClaimedOrder = function() return STUB.claimedOrder end
ProfessionsFrame = ProfessionsFrame or { IsShown = function() return true end }
ProfessionsFrame.OrdersPage = ProfessionsFrame.OrdersPage or {}
ProfessionsFrame.OrdersPage.OrderView = { order = { orderID = 77 }, IsShown = function() return true end,
  CreateButton = { Click = function() STUB.created = true end, IsEnabled = function() return true end },
  CompleteOrderButton = { Click = function() STUB.completed = true end, IsShown = function() return true end, IsEnabled = function() return true end } }""")
st = L.eval("(AuctionIQ.Queue.DoNext())")
check("order craft: crafts into the claimed order", st == "Craft" and L.eval("STUB.crafted.order") == 77)
check("order craft: the customer's reagents aren't sent as ours", L.eval("(function() for _, r in ipairs(STUB.crafted.reagents) do if r.itemID == 201 then return false end end return true end)()"))
# an order needing rank 2 that these reagents only reach with Concentration: say so first, then craft with it on
run('STUB.Fire("UNIT_SPELLCAST_FAILED", "player", "cast", 10)')
cw = L.eval("""(function() STUB.crafted = nil; STUB.claimedOrder.minQuality = 2; STUB.extraSkill = -1000
  local a, b = AuctionIQ.Queue.DoNext(); local first = STUB.crafted; local c = AuctionIQ.Queue.DoNext(); STUB.extraSkill = nil
  return { a = a, why = b, first = first } end)()""")
check("order craft: a craft needing Concentration it didn't plan says so and waits for a second press",
      cw.a is False and "Concentration" in str(cw.why) and "Press again" in str(cw.why) and cw.first is None)
check("order craft: turns Concentration on when the order's rank needs it", L.eval("STUB.crafted.conc") is True and L.eval("STUB.crafted.order") == 77)
run('STUB.Fire("UNIT_SPELLCAST_FAILED", "player", "cast", 10)')
run("STUB.claimedOrder.minQuality = 9; STUB.crafted = nil")
st = L.eval("{ AuctionIQ.Queue.DoNext() }")
check("order craft: refuses, and says why, when even Concentration can't reach the rank", L.eval("STUB.crafted") is None and "needs rank 9" in str(st[2]))
run("STUB.claimedOrder.minQuality = nil")
run('STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 10); STUB.RunTimers()')
check("order craft: a craft that didn't go into the order stays Craft", AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Craft")
run('STUB.claimedOrder.isFulfillable = true')
st = L.eval("(AuctionIQ.Queue.DoNext())")
check("order craft: Turn in asks Blizzard to fulfil the claimed order and waits", st == "Turn in" and L.eval("STUB.fulfilled") == 77 and AuctionIQ.Queue.Count() == 1
      and AuctionIQ.Queue.OrderStep(AuctionIQ.db.queue[1]) == "Turning in...")
run('STUB.Fire("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", 0, 77)')
check("order craft: once Blizzard confirms the turn-in, the order leaves the queue", AuctionIQ.Queue.Count() == 0)
run("C_CraftingOrders.GetClaimedOrder = nil; ProfessionsFrame.OrdersPage.OrderView = nil")
run("STUB.claimed = nil; AuctionIQ.ScanUI.Open(); AuctionIQ.ScanUI.SetMode('orders'); AuctionIQ.ScanUI.Next()")
check("next step button: queues the paying orders and claims the first", AuctionIQ.Queue.Count() == 1 and L.eval("STUB.claimed") == 77)
run("""STUB.viewed = nil; ProfessionsFrame = ProfessionsFrame or { IsShown = function() return true end }
ProfessionsFrame.craftingOrdersTabID = 3; ProfessionsFrame.tab = 1
ProfessionsFrame.GetTab = function(self) return self.tab end; ProfessionsFrame.SetTab = function(self, t) self.tab = t end
ProfessionsFrame.OrdersPage = ProfessionsFrame.OrdersPage or {}
ProfessionsFrame.OrdersPage.ViewOrder = function(_, o) STUB.viewed = o.orderID end
AuctionIQ.Orders.Open({ orderID = 77 }, 10)""")
check("clicking an order opens it on the Crafting Orders tab", L.eval("STUB.viewed") == 77 and L.eval("ProfessionsFrame.tab") == 3)
run("AuctionIQ.ScanUI.SetMode('recipes'); AuctionIQ.Queue.Clear()")
# the recipe list follows each craft: bag and Concentration changes redraw it once a burst, no new scan
lv = L.eval("""(function()
  local SUI = AuctionIQ.ScanUI
  STUB.RunTimers()
  local keep, n = SUI.Refresh, 0
  SUI.Refresh = function(...) n = n + 1; return keep(...) end
  STUB.Fire("BAG_UPDATE_DELAYED"); STUB.Fire("CURRENCY_DISPLAY_UPDATE"); STUB.Fire("BAG_UPDATE_DELAYED")
  local before = n
  STUB.RunTimers()
  local once = n
  SUI.SetMode("orders"); STUB.RunTimers(); local inOrders = n
  STUB.Fire("BAG_UPDATE_DELAYED"); STUB.RunTimers()
  local after = n
  SUI.SetMode("recipes"); STUB.RunTimers()
  SUI.Refresh = keep
  return { shown = SUI.IsShown(), before = before, once = once, orders = after - inOrders }
end)()""")
check("scan list: after a craft's bag and Concentration changes it redraws once, a moment later, without a new scan",
      lv.shown and lv.before == 0 and lv.once == 1)
check("scan list: the live redraw is for the recipe list only", lv.orders == 0)
# Orders tab: every listed order with what it pays and whether it gives a knowledge point
run("""STUB.items = STUB.items or {}
C_Item.GetItemNameByID = function(id) if id == 901 then return "Alchemist's Knowledge Notes" end if id == 902 then return "Spark Shard" end end
STUB.prices['i:902'] = { formula_value = 200000 }
C_CraftingOrders.GetCrafterOrders = function() return {
  { orderID = 77, spellID = 10, minQuality = 1, tipAmount = 50000000, consortiumCut = 0, customerName = 'Pat', orderType = 2, reagents = {} },
  { orderID = 78, spellID = 10, minQuality = 1, tipAmount = 100, consortiumCut = 0, orderType = 3, reagents = {},
    npcOrderRewards = { { itemLink = 'item:901', count = 1 }, { itemLink = 'item:902', count = 2 } } },
  { orderID = 79, spellID = 10, minQuality = 9, tipAmount = 100, consortiumCut = 0, orderType = 3, reagents = {} } } end""")
ol = list(AuctionIQ.Orders.List().values())
by = {o.orderID: o for o in ol}
check("order list: every order, the ones you can fill first", len(ol) == 3 and ol[-1].orderID == 79 and not by[79].ok)
check("order list: a knowledge reward marks it 1KP and sorts ahead of plain profit", by[78].kp and ol[0].orderID == 78 and not by[77].kp)
check("order list: sellable rewards are valued after the cut, knowledge isn't", abs(by[78].rewardValue - 2 * AuctionIQ.Prices.Get("aiqvalue", "i:902") * AuctionIQ.AH_CUT) < 1
      and [r.value for r in by[78].rewards.values()][0] is None)
check("order list: profit and reagent cost come from the advisor's best craft", by[77].profit == by[77].row.profit and by[77].cost == by[77].row.cost and by[77].profit > 0)
pb = L.eval("""AuctionIQ.Advisor.PickBest({ { quality = 1, profit = -100, short = true },
  { quality = 2, profit = -500, concentration = 80, perPoint = -6 } })""")
check("orders: when only Concentration reaches the rank asked, the order is reachable at its loss",
      pb[0] is None and pb[1] is not None and pb[1].profit == -500)
check("order list: who it's from", by[77]["from"] == "Pat" and by[78]["from"] == "Patron")
run("AuctionIQ.ScanUI.SetMode('orders')")
orows = list(AuctionIQ.ScanUI.Refresh().values())
check("scan tab: lists orders with 1KP flagged", len(orows) == 3 and "kp=true" in orows[0])
tip = [plain(l[1]) for l in AuctionIQ.ScanUI.OrderLines(by[78]).values()]
check("scan tab hover: the knowledge reward is named", any("Knowledge Notes" in t and "knowledge" in t for t in tip))
pl = [plain(l[1]).strip() for l in AuctionIQ.ScanUI.OrderCellLines(by[77], 4).values()]
check("orders: hovering Profit reads like a statement: revenue, costs, profit", pl[0] == "Revenue" and pl[1].startswith("Commission") and "Costs" in pl and "Profit" in pl)
cl = [plain(l[1]).strip() for l in AuctionIQ.ScanUI.OrderCellLines(by[77], 5).values()]
check("orders: hovering Crafting costs lists each reagent you supply with how many you have", cl[0] == "Crafting costs" and any("have" in x for x in cl) and "Total" in cl)
rl2 = [plain(l[1]).strip() for l in AuctionIQ.ScanUI.OrderCellLines(by[78], 3).values()]
check("orders: hovering Rewards names each reward", rl2[0] == "Rewards" and any("Knowledge Notes" in x for x in rl2))
ph = [plain(l[1]).strip() for l in AuctionIQ.ScanUI.OrderCellLines(by[78], 4).values()]
hv = L.eval("AuctionIQ.ScanUI.ORDER_HOVER")
check("orders: the Reagents column's hover is the reagents you supply, Profit's lists the rewards", hv[3] == 5 and hv[4] == 4 and any("Knowledge Notes" in x for x in ph))
tw = L.eval("""(function()
  local f = CreateFrame('Frame'); STUB.entered = {}
  local rows = AuctionIQ.Window.Table(f, { { 'A', 12, 50 }, { 'B', 70, 50 } }, 3, 0, 18, nil, function(_, i) table.insert(STUB.entered, i) end, 200)
  local idle = rows[1].button.scripts.OnUpdate == nil and rows[2].button.scripts.OnUpdate == nil
  rows[2].button.scripts.OnEnter(rows[2].button)
  local tracks = rows[2].button.scripts.OnUpdate ~= nil and rows[1].button.scripts.OnUpdate == nil
  rows[2].button.scripts.OnLeave(rows[2].button)
  return idle and tracks and rows[2].button.scripts.OnUpdate == nil and #STUB.entered == 1 and STUB.entered[1] == 2
end)()""")
check("tables: only the row under the mouse follows it across columns (no other row takes the tooltip)", tw)
check("orders: a patron order's customer reads NPC", by[78].customer == "NPC" and by[77].customer == "Pat")
# each order row has its own Claim button: claims that order, then opens it once the game says yes
run("""STUB.claimed = nil; STUB.claimedOrder = nil; STUB.opened = nil
C_CraftingOrders.ClaimOrder = function(id)
  STUB.claimed = id
  for _, o in ipairs(C_CraftingOrders.GetCrafterOrders()) do if o.orderID == id then STUB.claimedOrder = o end end
end
C_CraftingOrders.GetClaimedOrder = function() return STUB.claimedOrder end
STUB.oldOpen = AuctionIQ.Orders.Open; AuctionIQ.Orders.Open = function(o) STUB.opened = o and o.orderID end""")
sk = L.eval("""(function()
  local old = C_TradeSkillUI.GetCraftingOperationInfoForOrder
  -- the customer's reagents add skill only when they're passed in
  C_TradeSkillUI.GetCraftingOperationInfoForOrder = function(id, infos, orderID, conc)
    return { baseSkill = 100, bonusSkill = #infos > 0 and 180 or 0, baseDifficulty = 455 }
  end
  local m = { orderID = 5, recipeID = 10, qual = {}, provided = { { reagent = { itemID = 1 }, itemID = 1, dataSlotIndex = 1, quantity = 5 } } }
  local info = AuctionIQ.Advisor.Operation(m, {}, false)
  C_TradeSkillUI.GetCraftingOperationInfoForOrder = old
  return info.bonusSkill
end)()""")
check("orders: the customer's reagents' quality counts toward skill (a claimed Phoenix Oil read 141 instead of 323)", sk == 180)
# A single-quality reagent in the list makes the game answer nothing (CraftSim leaves them out too)
nq = L.eval("""(function()
  local ui = C_TradeSkillUI
  local old = ui.GetCraftingOperationInfoForOrder
  ui.GetCraftingOperationInfoForOrder = function(id, infos, orderID, conc)
    local skill = 0
    for _, r in ipairs(infos) do
      if r.itemID == 205 then return nil end -- slot 3 has one quality: the game refuses
      if r.itemID == 202 then skill = skill + 20 * r.quantity end
    end
    return { baseSkill = 100, bonusSkill = skill, baseDifficulty = 130 }
  end
  local m = AuctionIQ.Advisor.Measure(10, { order = { orderID = 9, minQuality = 1,
    provided = { { reagent = { itemID = 202 }, itemID = 202, dataSlotIndex = 1, quantity = 4 },
                 { reagent = { itemID = 205 }, itemID = 205, dataSlotIndex = 3, quantity = 2 } } } })
  ui.GetCraftingOperationInfoForOrder = old
  return m and m.skill0
end)()""")
check("orders: the customer's quality reagents count even when a single-quality one is in the order", nq == 180)

# Recipe slots can share a data slot number: the customer's reagents go to the slot listing their item
ds = L.eval("""(function()
  local ui = C_TradeSkillUI
  local old = ui.GetRecipeSchematic
  ui.GetRecipeSchematic = function(id, r)
    local sch = old(id, r)
    if id == 10 then sch.reagentSlotSchematics[2].dataSlotIndex = 1 end -- both quality slots are data slot 1
    return sch
  end
  local m = AuctionIQ.Advisor.Measure(10, { order = { orderID = 9, minQuality = 1,
    provided = { { reagent = { itemID = 202 }, itemID = 202, dataSlotIndex = 1, quantity = 4 },
                 { reagent = { itemID = 204 }, itemID = 204, dataSlotIndex = 1, quantity = 5 } } } })
  ui.GetRecipeSchematic = old
  local n = 0
  for _, r in ipairs(m and m.provided or {}) do n = n + r.quantity end
  return { n = n, qual = m and #m.qual }
end)()""")
check("orders: two recipe slots sharing data slot 1 both take the customer's reagents (none dropped, neither left to you)",
      ds.n == 9 and ds.qual == 0)
# Shatter: a Midnight enchanting craft casts Shatter first when Shattering Essence is missing
sh = L.eval("""(function()
  local ui = C_TradeSkillUI
  local o = { info = ui.GetRecipeInfo, prof = ui.GetProfessionInfoByRecipeID, salv = ui.GetSalvagableItemIDs, cs = ui.CraftSalvage }
  local oldUA, oldC, oldIL, oldCount = C_UnitAuras, C_Container, ItemLocation, C_Item.GetItemCount
  STUB.aura = nil; STUB.salvaged = nil
  ui.GetRecipeInfo = function(id) if id == 1235731 then return { learned = true, name = 'Shatter' } end return o.info(id) end
  ui.GetProfessionInfoByRecipeID = function(id) return { professionID = (id == 1235731 or id == 10) and 2909 or 1 } end
  ui.GetSalvagableItemIDs = function() return { 501, 502 } end
  ui.CraftSalvage = function(id, n, loc) STUB.salvaged = { id = id, bag = loc.bag, slot = loc.slot } end
  C_UnitAuras = { GetPlayerAuraBySpellID = function(id) return STUB.aura end }
  C_Item.GetItemCount = function(id) return (id == 501 or id == 502) and 3 or (oldCount and oldCount(id) or 0) end
  AuctionIQ.db.prices = AuctionIQ.db.prices or {}
  local oldGet = AuctionIQ.Prices.Get
  AuctionIQ.Prices.Get = function(src, key) if key == 'i:501' then return 900 elseif key == 'i:502' then return 300 end return oldGet(src, key) end
  C_Container = { GetContainerNumSlots = function(bag) return bag == 0 and 2 or 0 end,
    GetContainerItemID = function(bag, slot) return slot == 1 and 501 or 502 end }
  ItemLocation = { CreateFromBagAndSlot = function(_, bag, slot) return { bag = bag, slot = slot } end }
  local e = { recipeID = 10 }
  local r = {}
  r.step = AuctionIQ.Queue.OrderStep(e)
  r.other = AuctionIQ.Queue.OrderStep({ recipeID = 99 })
  local m1 = AuctionIQ.Advisor.Measure(10)
  r.shatterModel = m1 and m1.shatter
  r.ing1 = m1 and m1.stats0.ingenuity
  r.cast = AuctionIQ.Queue.Shatter()
  r.salv = STUB.salvaged
  STUB.aura = { spellId = 1235733 }
  r.after = AuctionIQ.Queue.OrderStep(e)
  local m2 = AuctionIQ.Advisor.Measure(10)
  r.ing2 = m2 and m2.stats0.ingenuity
  r.shatter2 = m2 and m2.shatter
  ui.GetRecipeInfo, ui.GetProfessionInfoByRecipeID, ui.GetSalvagableItemIDs, ui.CraftSalvage = o.info, o.prof, o.salv, o.cs
  C_UnitAuras, C_Container, ItemLocation, C_Item.GetItemCount = oldUA, oldC, oldIL, oldCount
  AuctionIQ.Prices.Get = oldGet
  return r
end)()""")
check("shatter: a Midnight enchanting craft without Shattering Essence shows Shatter first (others don't)", sh.step == "Shatter" and sh.other == "Craft")
check("shatter: casts Shatter on the cheapest mote in your bags", sh.cast and sh.salv.id == 1235731 and sh.salv.slot == 2)
check("shatter: with the buff on, the step is Craft again", sh.after == "Craft")
# the game's salvage list can come back empty: the recipe's own slot still names the motes
sc = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldS, oldSch, oldC, oldCount = ui.GetSalvagableItemIDs, ui.GetRecipeSchematic, C_Container, C_Item.GetItemCount
  ui.GetSalvagableItemIDs = function() return {} end
  ui.GetRecipeSchematic = function(id) if id == 1235731 then return { reagentSlotSchematics = { { reagents = { { itemID = 601 }, { itemID = 602 } } } } } end return oldSch(id) end
  C_Item.GetItemCount = function(id) return id == 602 and 2 or 0 end
  C_Container = { GetContainerNumSlots = function(bag) return bag == 5 and 1 or 0 end, GetContainerItemID = function() return 602 end }
  local id, bag = AuctionIQ.Queue.ShatterItem()
  ui.GetSalvagableItemIDs, ui.GetRecipeSchematic, C_Container, C_Item.GetItemCount = oldS, oldSch, oldC, oldCount
  return { id = id, bag = bag }
end)()""")
check("shatter: finds motes from the recipe's slot when the salvage list is empty (reagent bag too)", sc.id == 602 and sc.bag == 5)
# motes only in the warband bank: Shatter takes one from there
wb = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldS, oldC, oldCount, oldE = ui.GetSalvagableItemIDs, C_Container, C_Item.GetItemCount, Enum.BagIndex
  ui.GetSalvagableItemIDs = function() return { 701 } end
  Enum.BagIndex = { ReagentBag = 5, AccountBankTab_1 = 12, AccountBankTab_2 = 13 }
  C_Item.GetItemCount = function(id, bank, uses, reagentBank, account) return (id == 701 and account) and 40 or 0 end
  C_Container = { GetContainerNumSlots = function(bag) return bag == 13 and 3 or 2 end,
    GetContainerItemID = function(bag, slot) return (bag == 13 and slot == 3) and 701 or nil end }
  local id, bag, slot = AuctionIQ.Queue.ShatterItem()
  ui.GetSalvagableItemIDs, C_Container, C_Item.GetItemCount, Enum.BagIndex = oldS, oldC, oldCount, oldE
  return { id = id, bag = bag, slot = slot }
end)()""")
check("shatter: motes only in the warband bank are found there", wb.id == 701 and wb.bag == 13 and wb.slot == 3)
check("shatter: the advisor counts Shattering Essence before it's cast (as CraftSim), and not twice once it's on",
      sh.shatterModel and not sh.shatter2 and sh.ing1 == sh.ing2 + 5)
check("orders: an order's button starts at Claim", AuctionIQ.ScanUI.ClaimState(by[77]) == "claim")
run("AuctionIQ.Queue.Clear()")
check("orders: Claim claims that order (and queues it for the next steps)", AuctionIQ.ScanUI.Claim(by[77]) and L.eval("STUB.claimed") == 77
      and L.eval("AuctionIQ.Queue.ForOrder(77) ~= nil"))
check("orders: until the game answers, the button reads Claiming...", AuctionIQ.ScanUI.ClaimLabel(AuctionIQ.ScanUI.ClaimState(by[77]), by[77]) == "Claiming...")
run('STUB.Fire("CRAFTINGORDERS_CLAIM_ORDER_RESPONSE", 0, 77)')
check("orders: once claimed, the order opens and its button moves on to Craft",
      L.eval("STUB.opened") == 77 and AuctionIQ.ScanUI.ClaimState(by[77]) == "craft" and plain(AuctionIQ.ScanUI.ClaimLines(by[77])[1][1]).startswith("Craft"))
check("orders: another order can't be claimed while one is", AuctionIQ.ScanUI.ClaimState(by[78]) == "busy" and not AuctionIQ.ScanUI.Claim(by[78]) and L.eval("STUB.claimed") == 77)
run("STUB.crafted = nil; STUB.oldCraft = C_TradeSkillUI.CraftRecipe; C_TradeSkillUI.CraftRecipe = function(id, n, r, _, order, conc) STUB.crafted = { id = id, order = order, conc = conc } end")
rp = L.eval("""(function()
  local e = { orderID = '77', recipeID = 10, reagents = {}, concentration = 999 }
  local ok = AuctionIQ.Queue.Replan(e)
  return { ok = ok, conc = e.concentration, n = #e.reagents }
end)()""")
check("orders: Craft works the order out again from the live order (a stale plan's Concentration is dropped)", rp.ok and rp.conc is None and rp.n > 0)
rp2 = L.eval("""(function()
  local e = { orderID = '77', recipeID = 10, reagents = {}, cost = 1, profit = 1, shop = { { itemID = 999, n = 9 } } }
  local ok = AuctionIQ.Queue.Replan(e)
  local stale = false
  for _, s in ipairs(e.shop) do if s.itemID == 999 then stale = true end end
  return { ok = ok, stale = stale, cost = e.cost, n = #e.shop }
end)()""")
check("orders: replanning replaces the cost and shopping list too, not only the reagents (AIQ-06)", rp2.ok and not rp2.stale and rp2.cost != 1 and rp2.n > 0)
check("orders: Craft crafts it into the claimed order", AuctionIQ.ScanUI.Claim(by[77]) and L.eval("STUB.crafted and STUB.crafted.order") == 77)
run("C_TradeSkillUI.CraftRecipe = STUB.oldCraft; STUB.claimedOrder.isFulfillable = true; STUB.fulfilled = nil; C_CraftingOrders.FulfillOrder = function(id) STUB.fulfilled = id end")
check("orders: while the craft is casting, the button reads Crafting... and won't press again",
      AuctionIQ.ScanUI.ClaimState(by[77]) == "pending" and AuctionIQ.ScanUI.ClaimLabel("pending", by[77]) == "Crafting..." and not AuctionIQ.ScanUI.Claim(by[77]))
run('STUB.Fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast", 10); STUB.RunTimers()')
check("orders: when crafted, the button reads Turn in and turns it in", AuctionIQ.ScanUI.ClaimState(by[77]) == "turnin" and AuctionIQ.ScanUI.Claim(by[77]) and L.eval("STUB.fulfilled") == 77)
check("orders: until the game takes it, the button reads Turning in... and the order stays queued",
      AuctionIQ.ScanUI.ClaimLabel(AuctionIQ.ScanUI.ClaimState(by[77]), by[77]) == "Turning in..." and L.eval("AuctionIQ.Queue.ForOrder(77) ~= nil"))
run('STUB.Fire("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", 5, 77)')
check("orders: a refused turn-in leaves the order queued with Turn in to try again",
      L.eval("AuctionIQ.Queue.ForOrder(77) ~= nil") and AuctionIQ.ScanUI.ClaimState(by[77]) == "turnin")
run('STUB.fulfilled = nil'); AuctionIQ.ScanUI.Claim(by[77]); run('STUB.Fire("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", 0, 77)')
check("orders: once the game takes it, it leaves the queue", L.eval("STUB.fulfilled") == 77 and L.eval("AuctionIQ.Queue.ForOrder(77) == nil"))
rel = L.eval("""(function() local Q = AuctionIQ.Queue
  local e = Q.AddEntry({ char = 'Me-Realm', recipeID = 10, orderID = '88', reagents = {}, shop = {}, stage = 'claimed' }, 1)
  STUB.Fire('CRAFTINGORDERS_RELEASE_ORDER_RESPONSE', 0, 88)
  local s = Q.OrderStep(e); Q.Remove(e); return s end)()""")
check("orders: releasing a claimed order (Cancel Order) puts it back to Claim", rel == "Claim")
run("STUB.claimedOrder.isFulfillable = nil; AuctionIQ.Queue.Clear()")
run("AuctionIQ.Orders.Open = STUB.oldOpen; C_CraftingOrders.GetClaimedOrder = nil; STUB.claimedOrder = nil; STUB.claimed = nil")
run("AuctionIQ.Queue.Clear()")
check("scan tab: Queue all queues orders that pay or give knowledge", AuctionIQ.ScanUI.QueueAll() == 2)
# popped out and closed, the Queue window comes up when Queue all adds orders
run("""AuctionIQ.Queue.Clear(); AuctionIQ.QueueUI.Show(); AuctionIQ.Window.ToggleQueuePop()
AuctionIQ.QueueUI.Toggle(); STUB.wasShown = AuctionIQ.QueueUI.IsShown()
AuctionIQ.ScanUI.allButton.scripts.OnClick()""")
check("pop-out: Queue all opens the closed Queue window", not L.globals().STUB.wasShown and AuctionIQ.QueueUI.IsShown() and AuctionIQ.db.queue[1] is not None)
run("AuctionIQ.Window.ToggleQueuePop(); AuctionIQ.ScanUI.Open(); AuctionIQ.ScanUI.SetMode(\"orders\"); AuctionIQ.Queue.Clear()")
run("AuctionIQ.Queue.Clear(); STUB.oldCount = C_Item.GetItemCount; C_Item.GetItemCount = function() return 0 end")
nohave = list(AuctionIQ.Orders.List().values())
check("orders: each says whether you hold the reagents, and which are missing", not nohave[0].have and len(list(nohave[0].missing.values())) > 0)
rc = [plain(L.eval("AuctionIQ.ScanUI.ReagentsCell")(L.eval("{ reagentsHave = %d, reagentsNeed = %d }" % hn))) for hn in [(3, 10), (10, 10), (0, 0)]]
check("orders: the Reagents cell reads simply Need or Have", rc == ["Need", "Have", "Have"])
check("orders: a Reagents column reads have/need in units, for the reagent you're shortest on", nohave[0].reagentsNeed > 0 and nohave[0].reagentsHave < nohave[0].reagentsNeed and nohave[0].reagentsLow is not None)
AuctionIQ.ScanUI.Refresh(); check("orders: Queue all skips orders you don't have the reagents for", AuctionIQ.ScanUI.QueueAll() == 0)
tipm = [plain(l[1]) for l in AuctionIQ.ScanUI.OrderLines(nohave[0]).values()]
check("orders hover: lists the missing reagents", "Missing reagents" in tipm)
run("C_Item.GetItemCount = STUB.oldCount; AuctionIQ.Queue.Clear(); AuctionIQ.ScanUI.Refresh(); AuctionIQ.ScanUI.QueueAll()")
# a recipe this character hasn't learned: never "can make", never queued
run("""STUB.oldInfo = C_TradeSkillUI.GetRecipeInfo
C_TradeSkillUI.GetRecipeInfo = function(id) local i = STUB.oldInfo(id); if id == 10 and i then i.learned = false end; return i end""")
nl = list(AuctionIQ.Orders.List().values())
check("orders: an unlearned recipe isn't craftable", all(not o.ok and o.learned is False for o in nl))
nlrows = list(AuctionIQ.ScanUI.Refresh().values())
check("orders: an unlearned recipe says so and Queue all skips it", AuctionIQ.ScanUI.QueueAll() == 0
      and "You haven't learned this recipe." in [plain(l[1]) for l in AuctionIQ.ScanUI.OrderLines(nl[0]).values()])
run("C_TradeSkillUI.GetRecipeInfo = STUB.oldInfo; AuctionIQ.Queue.Clear(); AuctionIQ.ScanUI.Refresh(); AuctionIQ.ScanUI.QueueAll()")
# orders for another expansion than the one open are tagged and left out
run("""STUB.oldLine = C_TradeSkillUI.GetTradeSkillLineForRecipe
C_TradeSkillUI.GetTradeSkillLineForRecipe = function(id) if id == 10 then return 2871, 'Khaz Algar Alchemy' end return 2906, 'Midnight Alchemy' end
STUB.oldInfos = C_TradeSkillUI.GetChildProfessionInfos
C_TradeSkillUI.GetChildProfessionInfos = function() return { { professionID = 2906, expansionName = 'Midnight' }, { professionID = 2871, expansionName = 'Khaz Algar' } } end""")
olist = list(AuctionIQ.Orders.List().values())
check("orders: each order knows its expansion and whether it's the current one", olist[0].expansion == "Khaz Algar" and not olist[0].current)
check("orders: orders for another expansion are left out of the list", len(list(AuctionIQ.ScanUI.Refresh().values())) == 0)
run("C_TradeSkillUI.GetTradeSkillLineForRecipe = STUB.oldLine; C_TradeSkillUI.GetChildProfessionInfos = STUB.oldInfos")
# the list keeps each order's row between redraws; the game's bag or Concentration events redo it
run("""AuctionIQ.Orders.MAX_AGE = 60; STUB.analyses = 0; STUB.oldAnalyze = AuctionIQ.Orders.Analyze
AuctionIQ.Orders.Analyze = function(o) STUB.analyses = STUB.analyses + 1; return STUB.oldAnalyze(o) end
AuctionIQ.Orders.Invalidate(); AuctionIQ.Orders.List(); STUB.first = STUB.analyses
AuctionIQ.Orders.List(); AuctionIQ.Orders.List(); STUB.again = STUB.analyses""")
run("STUB.Fire('BAG_UPDATE_DELAYED'); AuctionIQ.Orders.List(); STUB.after = STUB.analyses")
S = L.globals().STUB
check("orders: a redraw reuses each order's row; a bag change works them out again",
      S.first > 0 and S.again == S.first and S.after == 2 * S.first)
# a bag change mid-claim: orders already shown keep their last numbers and are worked out a few
# milliseconds a frame, then drawn once more; one at least is worked out at once
bud = L.eval("""(function()
  local O = AuctionIQ.Orders
  local keep = O.LIST_MS
  local n0 = STUB.analyses
  O.LIST_MS = -1
  local keepClock = debugprofilestop
  debugprofilestop = function() return os.clock() * 1000 end
  local drawn = 0
  O.OnList("test", function() drawn = drawn + 1 end)
  O.Invalidate()
  local list = O.List()
  local now, behind = STUB.analyses - n0, O.ListBehind()
  STUB.RunTimers(); STUB.RunTimers(); STUB.RunTimers()
  local later = STUB.analyses - n0
  O.LIST_MS = keep
  debugprofilestop = keepClock
  O.OnList("test", nil)
  return { n = #list, now = now, behind = behind, later = later, caught = not O.ListBehind(), drawn = drawn }
end)()""")
check("orders: after a bag change one order is worked out at once and the rest keep their last numbers",
      bud.now == 1 and bud.behind == (bud.n > 1) and bud.n == S.first)
check("orders: the rest are worked out on the next frames and the list is drawn once more",
      bud.later == bud.n and bud.caught and bud.drawn == (1 if bud.n > 1 else 0))
# opening Work orders with orders not seen before: past the budget they show their name and
# customer, "working out...", no Claim button, and their numbers arrive on the next frames
nw = L.eval("""(function()
  local O = AuctionIQ.Orders
  local keep, keepClock, keepGet = O.LIST_MS, debugprofilestop, C_CraftingOrders.GetCrafterOrders
  O.LIST_MS = -1
  debugprofilestop = function() return os.clock() * 1000 end
  C_CraftingOrders.GetCrafterOrders = function()
    local out = {}
    for _, o in ipairs(keepGet()) do
      local c = {}; for k, v in pairs(o) do c[k] = v end
      c.tipAmount = (c.tipAmount or 0) + 1
      out[#out + 1] = c
    end
    return out
  end
  local list = O.List()
  local pending, named = 0, true
  for _, d in ipairs(list) do if d.pending then pending = pending + 1; named = named and d.name ~= nil and d.name ~= "?" and d.ok == false end end
  STUB.RunTimers(); STUB.RunTimers(); STUB.RunTimers()
  local after = 0
  for _, d in ipairs(O.List()) do if d.pending then after = after + 1 end end
  C_CraftingOrders.GetCrafterOrders = keepGet
  O.LIST_MS, debugprofilestop = keep, keepClock
  O.Invalidate(); O.List(true)
  return { n = #list, pending = pending, named = named, after = after }
end)()""")
check("orders: new orders past the budget show their name with numbers to come, and all are worked out on the next frames",
      nw.pending == nw.n - 1 and nw.named and nw.after == 0)
# a turned-in order leaves the list at once, though the game lists it for a while yet
gone = L.eval("""(function()
  local O = AuctionIQ.Orders
  local keepCache, keepSeen = {}, {}
  for k, v in pairs(O.cache) do keepCache[k] = v end
  for k, v in pairs(O.seen) do keepSeen[k] = v end
  local all = O.All()
  local id = all[1] and all[1].orderID
  local before = #all
  -- the game still answers the turned-in order as your claimed one, crafted
  local keepClaimed = C_CraftingOrders.GetClaimedOrder
  local copy = {}; for k, v in pairs(all[1]) do copy[k] = v end
  copy.isFulfillable = true
  C_CraftingOrders.GetClaimedOrder = function() return copy end
  local keepGet = C_CraftingOrders.GetCrafterOrders
  C_CraftingOrders.GetCrafterOrders = function() return {} end
  O.Forget(id, true)
  local listed = false
  for _, o in ipairs(O.All()) do if tostring(o.orderID) == tostring(id) then listed = true end end
  local inList = false
  for _, d in ipairs(O.List(true)) do if tostring(d.orderID) == tostring(id) then inList = true end end
  local keepNow = STUB.now
  STUB.now = STUB.now + O.GONE_SECS + 1
  local back = false
  for _, o in ipairs(O.All()) do if tostring(o.orderID) == tostring(id) then back = true end end
  STUB.now = keepNow
  C_CraftingOrders.GetClaimedOrder, C_CraftingOrders.GetCrafterOrders = keepClaimed, keepGet
  O.cache, O.seen, O.gone = keepCache, keepSeen, {}
  O.Invalidate()
  return { before = before, listed = listed, inList = inList, back = back }
end)()""")
check("orders: a turned-in order is off the list at once, though the game still answers it as your claimed order",
      gone.before > 0 and not gone.listed and not gone.inList)
check("orders: and after a couple of minutes the game's answer counts again", gone.back)
# the Scan list's "with your own reagents" count for the recipe on the craft card: the card's own
# count while it's current, worked out again once a craft has spent the reagents it counted
hm = L.eval("""(function()
  local A, SUI = AuctionIQ.AdvisorUI, AuctionIQ.ScanUI
  local keepCur, keepT = A.Current, STUB.gametime
  local card = { recipeID = 10, rows = { { fromBags = true, max = 5 } } }
  A.Current = function() return card end
  STUB.gametime = 100; card.drawnAt = 100
  STUB.Fire("BAG_UPDATE_DELAYED")
  local fresh = SUI.HeldMax(10, 500)
  STUB.gametime = 110; STUB.Fire("BAG_UPDATE_DELAYED")
  local stale = SUI.HeldMax(10, 500)
  A.Current, STUB.gametime = keepCur, keepT
  STUB.RunTimers()
  return { fresh = fresh, stale = stale }
end)()""")
check("scan list: the craft card's own-reagents count is used while it's current", hm.fresh == 5)
check("scan list: after a craft it isn't, so the list's Max drops with your reagents", hm.stale != 5)
run("AuctionIQ.Orders.Analyze = STUB.oldAnalyze; AuctionIQ.Orders.MAX_AGE = -1")
run("AuctionIQ.ScanUI.SortBy('from')")
srt = list(AuctionIQ.ScanUI.Refresh().values())
check("scan tab: clicking a header sorts by that column", srt[0].startswith("Test Flask from=Pat ") and "from=Patron" in srt[-1])
run("AuctionIQ.ScanUI.SortBy('from')")
check("scan tab: clicking the same header flips it", "from=Patron" in list(AuctionIQ.ScanUI.Refresh().values())[0])
run("AuctionIQ.ScanUI.SetMode('recipes')")
check("scan tab: back to recipes", AuctionIQ.ScanUI.Mode() == "recipes" and len(list(AuctionIQ.ScanUI.Refresh().values())) > 0)
# Fetching: every kind of order is asked for in turn and kept, like CraftSim, even when the game lists only the last one
run("""STUB.requests = {}; Enum.CraftingOrderResult = { Ok = 0, ThrottleViolation = 3, Timeout = 4 }
C_TradeSkillUI.GetChildProfessionInfo = function() return { profession = 3 } end
C_CraftingOrders.RequestCrafterOrders = function(req)
  table.insert(STUB.requests, req.orderType)
  STUB.lastList = { { orderID = 500 + req.orderType, spellID = 10, minQuality = 1, tipAmount = 100, consortiumCut = 0, orderType = req.orderType, reagents = {} } }
  local throttle = req.orderType == 0 and not STUB.throttled
  if throttle then STUB.throttled = true end
  C_Timer.After(0, function() req.callback(throttle and 3 or 0) end)
end
STUB.oldList = C_CraftingOrders.GetCrafterOrders
C_CraftingOrders.GetCrafterOrders = function() return STUB.lastList or {} end
AuctionIQ.Orders.cache = {}
STUB.fetched = nil
AuctionIQ.Orders.Fetch(function(n) STUB.fetched = n end)
for i = 1, 40 do STUB.Fire("CRAFTINGORDERS_CAN_REQUEST"); STUB.RunTimers() end""")
check("orders fetch: asks for patron, personal, public and guild, retrying a throttle", L.eval("STUB.fetched") == 4
      and len(list(L.eval("STUB.requests").values())) == 5)
check("orders fetch: the list holds every kind, not just the last one shown", len(list(AuctionIQ.Orders.List().values())) == 4)
check("/aiq orders explains each order without erroring", L.eval("(pcall(AuctionIQ.Orders.Debug))"))
dbg = L.eval("AuctionIQ.db.debug and AuctionIQ.db.debug.orders")
check("/aiq orders keeps its lines in the saved variables, with each recipe's quality setup, for a bug report",
      dbg is not None and dbg.at and any("needs rank" in l for l in dbg.lines.values()) and any("maxQuality" in l for l in dbg.lines.values()))
check("orders fetch: order IDs compare as text", L.eval("AuctionIQ.Orders.Same(77, '77')") and not L.eval("AuctionIQ.Orders.Same(77, nil)"))
run("C_CraftingOrders.GetCrafterOrders = STUB.oldList; C_CraftingOrders.RequestCrafterOrders = nil; AuctionIQ.Orders.cache = {}")
run("AuctionIQ.Queue.Clear(); C_CraftingOrders = nil; C_Item.GetItemNameByID = nil")

# warbound and soulbound items can't go on the AH: no value, and the tooltip says so
run("C_Item.GetItemInfo = function(id) if id == 302 then return 'Warbound Cloak', nil, nil, nil, nil, nil, nil, nil, nil, nil, nil, nil, nil, 7 end end")
inv2 = {e.id: e for e in LG.Inventory().values()}
check("warbound items count as held but worth nothing", 302 in inv2 and inv2[302].bound and inv2[302].value == 0)
check("the tooltip says it can't go on the AH", "can't go on the AH" in plain(AuctionIQ.TooltipShort("i:302")[1][2]))
check("other items keep their value", AuctionIQ.Unsellable(100) is False or AuctionIQ.Unsellable(100) is None or not AuctionIQ.Unsellable(100))
run("C_Item.GetItemInfo = nil")

# Settings: what the commands did, as buttons; operations and price sources without commands
S = AuctionIQ.Settings
run("AuctionIQ.UI.Page('settings')")
names = list(AuctionIQ.SettingsUI.Refresh().values())
check("settings: opens from the window and lists the operations, Default first", names[0] == "Default" and "Crafted" in names)
was = S.Get("coins")
run("AuctionIQ.Settings.Flip('coins')")
check("settings: a toggle does what /aiq coins did", S.Get("coins") == (not was) and L.eval("AuctionIQ.db.settings.coins") == (not was))
run("AuctionIQ.Settings.Flip('coins')")
run("AuctionIQ.Settings.DailyCap(20)")
check("settings: gold a day cap", L.eval("AuctionIQ.db.settings.scan.dailyCap") == 20)
check("settings: a new operation copies Default", S.NewOp("Flasks") == "Flasks" and AuctionIQ.Groups.Store().ops.Flasks.floorPct == AuctionIQ.Groups.Store().ops.Default.floorPct)
check("settings: names can't repeat", S.NewOp("Flasks")[0] is None)
run("AuctionIQ.Settings.OpStep('Flasks', 'priceReset', 1); AuctionIQ.Settings.OpStep('Flasks', 'duration', 1); AuctionIQ.Settings.OpStep('Flasks', 'undercut', 1)")
fl = AuctionIQ.Groups.Store().ops.Flasks
check("settings: picks cycle and numbers step", fl.priceReset == "minPrice" and fl.duration == 3 and fl.undercut == 101)
ok, err = S.SetOpFormula("Flasks", "minPrice", "max(")
check("settings: a bad formula is refused with the reason", ok is False and err and fl.minPrice is None)
check("settings: a good formula saves", S.SetOpFormula("Flasks", "minPrice", "80% aiqvalue") is True and fl.minPrice == "80% aiqvalue")
run("AuctionIQ.Groups.Assign('Crafted', 'Flasks')")
check("settings: renaming keeps the groups that use it", S.RenameOp("Flasks", "Flask rules") == "Flask rules" and AuctionIQ.Groups.Store().assign.Crafted == "Flask rules")
check("settings: built-in operations can't be deleted", S.DeleteOp("Default")[0] is None and S.DeleteOp("Crafted")[0] is None)
check("settings: deleting one sends its groups back to inheriting", S.DeleteOp("Flask rules") == 1 and AuctionIQ.Groups.Store().assign.Crafted is None)
check("settings: a price source saves", S.SetSource("MyFloor", "max(vendorsell, 1g)") is True and AuctionIQ.Formula.Custom().myfloor == "max(vendorsell, 1g)")
check("settings: a source can't take a built-in name", S.SetSource("dbmarket", "1g")[0] is False)
check("settings: a source with a bad formula is refused", S.SetSource("broken", "min(")[0] is False)
check("settings: the source works in formulas", AuctionIQ.Formula.Value("myfloor", 302) == 10000)
run("AuctionIQ.Settings.DeleteSource('myfloor')")
check("settings: delete a source", AuctionIQ.Formula.Custom().myfloor is None)
run("AuctionIQ.Settings.UseTSM(false)")
check("settings: TSM groups off", AuctionIQ.Groups.Store().useTSM is False)
run("AuctionIQ.Settings.UseTSM(true)")

# layout: nothing outside its panel, no one-line text cut off, button labels fit
# footer Concentration: every character, current expansion only, smaller as the warband grows
run("""STUB.savedChars = AuctionIQ.db.characters
local chars = {}
local function prof(name, parent, conc) return { name = name, parent = parent, conc = conc, concMax = 1000, concAt = time() } end
for i, n in ipairs({ 'Seyko', 'Velanthir', 'Serynko', 'Verathis', 'Courtizy', 'Luxaren' }) do
  chars[n .. '-Realm'] = { name = n, class = 'DRUID', professions = {
    [2906] = prof('Midnight Alchemy', 'Alchemy', 100 * i), [2909] = prof('Midnight Enchanting', 'Enchanting', 50 * i) } }
end
chars['Serynko-Realm'].professions[2871] = prof('Khaz Algar Alchemy', 'Alchemy', 1000)
chars['Luxaren-Realm'].professions[2874] = prof('Khaz Algar Enchanting', 'Enchanting', 1000)
chars['Alt-Realm'] = { name = 'Alt', professions = { [2871] = prof('Khaz Algar Alchemy', 'Alchemy', 1000) } }
AuctionIQ.db.characters = chars""")
cf = [x for x in L.eval("AuctionIQ.UI.RenderConcFooter()").values()]
cfb = [[b for b in x.bars.values()] for x in cf]
check("footer: a Concentration slot for every character with a current-expansion profession, A to Z",
      [x.char for x in cf] == ["Courtizy", "Luxaren", "Serynko", "Seyko", "Velanthir", "Verathis"]
      and all([y.prof for y in b] == ["Midnight Alchemy", "Midnight Enchanting"] for b in cfb))
check("footer: only the current expansion's professions, one bar each",
      all(len(b) == 2 and all(y.prof.startswith("Midnight") for y in b) and all(0 <= y.share <= 1 for y in b) for b in cfb))
check("footer: older expansions' full Concentration isn't counted as wasted on the Dashboard",
      AuctionIQ.UI.DashboardFigures().conc == 0)
check("footer: full names, the bars 50 wide, in columns that fit right of the help line",
      all(x.name == x.char for x in cf) and len({x.width for x in cf}) == 1
      and max(x.col for x in cf) * cf[0].width + (max(x.col for x in cf) - 1) * L.eval("AuctionIQ.UI.CONC_GAP") <= L.eval("AuctionIQ.UI.concRoom"))
rows6 = L.eval("AuctionIQ.UI.concRows")
check("footer: two rows when one won't fit, A to Z along the top row first",
      rows6 in (1, 2) and [x.row for x in cf] == sorted(x.row for x in cf)
      and (rows6 == 1 or [x.col for x in cf] == [1, 2, 3, 1, 2, 3]))
run("for i = 1, 8 do AuctionIQ.db.characters['More' .. i .. '-Realm'] = { name = 'More' .. i, professions = { [2913] = { name = 'Midnight Inscription', parent = 'Inscription', conc = 10, concMax = 1000, concAt = time() } } } end")
cf14 = [x for x in L.eval("AuctionIQ.UI.RenderConcFooter()").values()]
per = max(x.col for x in cf14)
check("footer: with more characters every one still shows, on two rows that stay clear of the help line",
      len(cf14) == 14 and max(x.row for x in cf14) == 2 and per == 7
      and per * cf14[0].width + (per - 1) * L.eval("AuctionIQ.UI.CONC_GAP") <= L.eval("AuctionIQ.UI.concRoom") <= 920 - 12 - 16 - 28)
run("AuctionIQ.db.characters = STUB.savedChars; AuctionIQ.UI.RenderConcFooter()")
run("AuctionIQ.db.characters['Foot-Realm'] = { name = 'Foot', class = 'MAGE', professions = { [2906] = { name = 'Midnight Alchemy', parent = 'Alchemy', conc = 300, concMax = 1000, concAt = time() } } }; AuctionIQ.UI.RenderConcFooter()")
L.execute((ROOT / "tests" / "layout_audit.lua").read_text())
audit_all = []
def audit(where):
    roots = L.eval("(function() local r = {} for _, f in ipairs(STUB.frames) do if (f.parent == nil or f.parent == UIParent) and f.w > 0 then table.insert(r, f) end end return r end)()")
    for p in L.eval("STUB.Audit")(roots).values():
        audit_all.append(where + ": " + p)
    for p in L.eval("STUB.Overlaps")(roots).values():
        audit_all.append(where + ": " + p)
for tab in ["today", "research", "operations", "markets", "crafting", "trading", "analytics", "ledger", "report", "settings"]:
    run(f"AuctionIQ.UI.Page('{tab}')")
    audit(tab)
run("AuctionIQ.AdvisorUI.Show(10); AuctionIQ.AdvisorUI.RowClick(2); AuctionIQ.AdvisorUI.SetPane('batch')")
check("layout: the advisor's batch pane is showing a suggestion", plain(L.eval("AuctionIQ.AdvisorUI.PaneTitle()")).startswith(("Make ", "Don't craft", "No sale rate")))
audit("advisor batch pane")
run("AuctionIQ.AdvisorUI.SetPane('notes')")
for v in ["inventory", "sales", "income", "purchases", "expense", "expired", "cancelled", "pl", "all", "perf", "results", "post", "performance", "batches", "drivers", "capital", "crafting", "scenarios", "queue", "shopping", "restock", "professions", "paths", "plans", "overview", "statement", "balance", "cashflow"]:
    run(f"AuctionIQ.UI.Page('ledger', '{v}')")
    audit("view " + v)
check("resize: a grip in the corner, the size kept between 0.6 and 1.6 and saved",
      AuctionIQ.UI.Pages().ledger.parent.sizer is not None and AuctionIQ.UI.SetScale(3) == 1.6 and AuctionIQ.db.settings.window.scale == 1.6 and AuctionIQ.UI.SetScale(1) == 1)
run("AuctionIQ.UI.Page('ledger', 'sales')")
check("resize: taller shows more table rows, the footer stays inside the page",
      AuctionIQ.UI.SetHeight(900) == 900 and AuctionIQ.LedgerUI.SetRows(None) > 30 and AuctionIQ.UI.Pages().ledger.h == 900 - 54 - 26
      and AuctionIQ.UI.SetHeight(100) == 600 and AuctionIQ.LedgerUI.SetRows(None) == 24)
w2, h2 = AuctionIQ.UI.SetSize(1400, 900)
check("resize: wider and taller, every page laid out again for the size",
      (w2, h2) == (1400, 900) and AuctionIQ.UI.Pages().ledger.w == 1376 and AuctionIQ.UI.Pages().paths.w == 1376 - 172
      and AuctionIQ.UI.Pages().dashboard.w == 1376 and AuctionIQ.UI.IsShown())
run("AuctionIQ.UI.Page('ledger', 'sales')")
heads = [h for h in AuctionIQ.UI.Pages().ledger.heads.values() if h.shown]
check("resize: table columns spread across a wider window", len(heads) > 2 and max(h.point[2] for h in heads) > 172 + 800)
for tab in ["today", "research", "operations", "ledger", "report", "settings"]:
    run(f"AuctionIQ.UI.Page('{tab}')")
    audit("large " + tab)
for v in ["professions", "paths", "plans", "sales", "queue"]:
    run(f"AuctionIQ.UI.Page('ledger', '{v}')")
    audit("large view " + v)
check("resize: never smaller than the normal size", AuctionIQ.UI.SetSize(100, 100) == (920, 600) or tuple(AuctionIQ.UI.SetSize(100, 100)) == (920, 600))
run("AuctionIQ.UI.Page('today')")
navs = list(AuctionIQ.UI.Pages().ledger.nav.values())
long = [plain(b.text.t) for b in navs if b.text and not b.fits]
check("nav: every label fits its button on one line", len(navs) >= 12 and long == [] and all(b.text.wrap is False for b in navs if b.text))
run("AuctionIQ.UI.Page('today')")
for w in ["ScanUI", "QueueUI", "LogUI"]:
    run(f"if AuctionIQ.{w} and AuctionIQ.{w}.Toggle then pcall(AuctionIQ.{w}.Toggle) end")
    audit(w)
# the Craft window's Details view: one item, laid out on the table card's grid
run("AuctionIQ.AdvisorUI.Show(10, true); AuctionIQ.ScanUI.SetMode('recipes'); AuctionIQ.ScanUI.Select(10); AuctionIQ.ScanUI.SetDetails(true)")
dd = L.eval("AuctionIQ.ScanUI.lastDetails")
check("details: break-even chart, price check, will it sell and what drives the cost, for the picked recipe",
      dd is not None and dd.chart is not None and len(list(dd.chartLines.values())) >= 1 and dd.price.verdict and dd.sell.verdict
      and len(list(dd.sell.rows.values())) >= 3 and len(list(dd.cost.rows.values())) >= 1 and "%" in plain(dd.cost.verdict))
prl = [plain(r[1]) for r in dd.price.rows.values()]
check("details price check: Today, the N-day Average, Region Average, Lowest Listing",
      len(prl) >= 1 and prl[0] == "Today" and all(x in ("Today", "7-day Average", "60-day Average", "Region Average", "Lowest Listing") for x in prl))
check("details: the reagents are ranked by their share of the cost", all("%" in plain(r[2]) for r in dd.cost.rows.values()))
check("details: showing while on", AuctionIQ.ScanUI.DetailsShown())
hov = L.eval("(function() local ch = AuctionIQ.ScanUI.DetailsChart(); local pl = ch.plot; return AuctionIQ.AdvisorUI.ChartHover(ch, pl.x0 + pl.X(1)) end)()")
hl = [plain(l[1]) for l in hov.values()]
check("break-even chart hover: the price step under the mouse, and each craft's profit and break-even there",
      hl[0] in ("Sale price at 99% of the estimate", "Sale price at 100% of the estimate", "Sale price at 101% of the estimate") and "  Profit a craft" in hl and "  Breaks even at" in hl)
audit("craft details")
run("AuctionIQ.ScanUI.SetDetails(false)")
check("details: Back returns to the list", L.eval("AuctionIQ.ScanUI.DetailsOn()") is False and not AuctionIQ.ScanUI.DetailsShown())
# Review fixes ---------------------------------------------------------------------------------
# 1. a browse doesn't make an old buying ladder look fresh, and a browse at a different price drops it
run("""AuctionIQ.db.scans = AuctionIQ.db.scans or {}
AuctionIQ.Scans.Record(950, { { price = 10000, qty = 100 }, { price = 20000, qty = 100 } }, true)""")
lad, at = L.eval("AuctionIQ.Scans.Depth(950)")
run("AuctionIQ.db.scans[950].ladderAt = AuctionIQ.db.scans[950].ladderAt - 7200; AuctionIQ.db.scans[950].at = AuctionIQ.db.scans[950].at - 7200")
run("AuctionIQ.Scans.RecordBrowse(950, 10000, 200)")
lad2, at2 = L.eval("AuctionIQ.Scans.Depth(950)")
check("scans: a browse at the same price keeps the ladder with its own, older time", lad2 is not None and L.eval("time()") - at2 >= 7200)
run("AuctionIQ.Scans.RecordBrowse(950, 90000, 50)")
check("scans: a browse at a different cheapest price drops the stale ladder", L.eval("AuctionIQ.Scans.Depth(950)") is None)
# 3. the same name on two realms: separate sellers, and only this realm counts
run("""AuctionIQ.db.auctions = {}
AuctionIQ.Auction.RecordOwned({ { id = 951, qty = 3 } })
STUB.oldRealm = GetRealmName; GetRealmName = function() return 'Other Realm' end
AuctionIQ.Auction.RecordOwned({ { id = 951, qty = 7 } })""")
check("auctions: the same name on another realm doesn't overwrite this realm's record", L.eval("AuctionIQ.Auction.Listed(951)") == 7)
run("GetRealmName = STUB.oldRealm")
check("auctions: each realm counts its own listings", L.eval("AuctionIQ.Auction.Listed(951)") == 3)
run("AuctionIQ.db.auctions = {}")
# 5. the ledger sees a record that changed without changing length
run("""STUB.oldSales = TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"]
TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = [[itemString,stackSize,quantity,price,otherPlayer,player,time,source\ni:952,1,1,10000,Bob,Courtizy,100,Auction]]
""")
p1 = L.eval("(function() for _, r in ipairs(AuctionIQ.Ledger.Records('Sales')) do if r.id == 952 then return r.price end end end)()")
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = [[itemString,stackSize,quantity,price,otherPlayer,player,time,source\ni:952,1,1,90000,Bob,Courtizy,100,Auction]]
""")
p2 = L.eval("(function() for _, r in ipairs(AuctionIQ.Ledger.Records('Sales')) do if r.id == 952 then return r.price end end end)()")
check("ledger: an edited record of the same length is read again", p1 == 10000 and p2 == 90000)
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = STUB.oldSales; AuctionIQ.Ledger.ClearStats()""")
# 6. ranges read from a time-ordered view: the same answers as walking every record, on records
# in TSM's order, in reverse and shuffled (with ties), and the login work spread across frames
run("""STUB.ledgerKeep = {}
STUB.clockKeep = debugprofilestop
debugprofilestop = function() return os.clock() * 1000 end
for _, k in ipairs({ "Sales", "Buys", "Expired", "Cancelled", "Income", "Expense" }) do
  local key = "r@Emerald Dream@internalData@csv" .. k
  STUB.ledgerKeep[key] = TradeSkillMasterDB[key]
end
STUB.daysKeep = AuctionIQ.db.ledger and AuctionIQ.db.ledger.days
function STUB.synthLedger(order)
  math.randomseed(11)
  local chars = { "Courtizy", "Luxaren", "Verathis" }
  local s, b, e, c, inc, ex = {}, {}, {}, {}, {}, {}
  for i = 1, 1500 do
    local t = STUB.now - math.random(0, 120 * 24) * 3600 - (i % 3) * 5
    s[#s + 1] = { t, string.format("i:%d,1,%d,%d,Buyer,%s,%d,%s", 300 + i % 40, 1 + i % 4, 1000 + (i * 37) % 90000, chars[1 + i % 3], t, i % 9 == 0 and "Vendor" or "Auction") }
  end
  for i = 1, 600 do
    local t = STUB.now - math.random(0, 120 * 24) * 3600
    b[#b + 1] = { t, string.format("i:%d,1,%d,%d,Seller,%s,%d,%s", 300 + i % 40, 1 + i % 3, 500 + i, chars[1 + i % 3], t, i % 5 == 0 and "Vendor" or "Auction") }
    e[#e + 1] = { t - 60, string.format("i:%d,1,%d,%s,%d", 300 + i % 40, 1 + i % 2, chars[1 + i % 3], t - 60) }
    c[#c + 1] = { t - 90, string.format("i:%d,1,1,%s,%d", 300 + i % 40, chars[1 + i % 3], t - 90) }
    inc[#inc + 1] = { t, string.format("Quest,%d,%s,%s,%d", 100 + i, i % 7 == 0 and "Luxaren" or "Merchant", chars[1 + i % 3], t) }
    ex[#ex + 1] = { t, string.format("Repair,%d,%s,%s,%d", 50 + i, i % 6 == 0 and "Verathis" or "Merchant", chars[1 + i % 3], t) }
  end
  local function csv(head, rows)
    if order == "asc" then table.sort(rows, function(x, y) return x[1] < y[1] end)
    elseif order == "desc" then table.sort(rows, function(x, y) return x[1] > y[1] end) end
    local out = { head }
    for _, r in ipairs(rows) do out[#out + 1] = r[2] end
    return table.concat(out, "\\n")
  end
  local R = "r@Emerald Dream@internalData@csv"
  TradeSkillMasterDB[R .. "Sales"] = csv("itemString,stackSize,quantity,price,otherPlayer,player,time,source", s)
  TradeSkillMasterDB[R .. "Buys"] = csv("itemString,stackSize,quantity,price,otherPlayer,player,time,source", b)
  TradeSkillMasterDB[R .. "Expired"] = csv("itemString,stackSize,quantity,player,time", e)
  TradeSkillMasterDB[R .. "Cancelled"] = csv("itemString,stackSize,quantity,player,time", c)
  TradeSkillMasterDB[R .. "Income"] = csv("type,amount,otherPlayer,player,time", inc)
  TradeSkillMasterDB[R .. "Expense"] = csv("type,amount,otherPlayer,player,time", ex)
  AuctionIQ.Ledger.ClearStats()
end
-- references: every record, the way these were computed before the time-ordered view
function STUB.refSaleTimes(since, char)
  local t = {}
  for _, s in ipairs(AuctionIQ.Ledger.Records("Sales")) do
    if s.id and s.time >= since and (not char or s.player == char) then
      local x = t[s.id] or { sold = 0, gold = 0, days = {}, hours = {} }; t[s.id] = x
      local d = date("*t", s.time)
      x.sold, x.gold = x.sold + s.quantity, x.gold + s.amount
      x.days[d.wday] = (x.days[d.wday] or 0) + s.quantity
      x.hours[d.hour] = (x.hours[d.hour] or 0) + s.quantity
    end
  end
  return t
end
function STUB.sameSaleTimes(since, char)
  local ref, n = STUB.refSaleTimes(since, char), 0
  for _, e in ipairs(AuctionIQ.Ledger.SaleTimes(since, char)) do
    local r = ref[e.id]
    if not r or r.sold ~= e.sold or r.gold ~= e.gold then return false end
    for d = 1, 7 do if (r.days[d] or 0) ~= (e.days[d] or 0) then return false end end
    for h = 0, 23 do if (r.hours[h] or 0) ~= (e.hours[h] or 0) then return false end end
    n = n + 1
  end
  for _ in pairs(ref) do n = n - 1 end
  return n == 0
end
function STUB.refCash(from, to)
  local L, inc = AuctionIQ.Ledger, AuctionIQ.Ledger.Included
  local own = {}; for _, c in ipairs(L.Characters()) do own[c.name] = true end
  local function ok(r) return r.time >= from and r.time < to + 1 and (not r.player or inc(r.player)) end
  local a, o, i, b, x = 0, 0, 0, 0, 0
  for _, r in ipairs(L.Records("Sales")) do if ok(r) then if r.source == nil or r.source == "Auction" then a = a + L.Net(r) else o = o + L.Net(r) end end end
  for _, r in ipairs(L.Records("Income")) do if ok(r) and not own[r.other] then i = i + r.amount end end
  for _, r in ipairs(L.Records("Buys")) do if ok(r) then b = b - r.amount end end
  for _, r in ipairs(L.Records("Expense")) do if ok(r) and not own[r.other] then x = x - r.amount end end
  return a, o, i, b, x
end
function STUB.sameCash(from, to)
  local c = AuctionIQ.Statements.Cash(from, to)
  local a, o, i, b, x = STUB.refCash(from, to)
  local function near(p, q) return math.abs(p - q) < 1e-6 * math.max(1, math.abs(q)) end
  return near(c.inflows.auction, a) and near(c.inflows.other, o) and c.inflows.income == i and c.outflows.buys == b and c.outflows.expenses == x
end
function STUB.sameDashboard()
  local now = STUB.now
  for _, r in ipairs({ "1D", "1W", "1M", "3M", "1Y", "All" }) do
    AuctionIQ.UI.SetRange(r)
    local d = AuctionIQ.UI.DashboardData(now)
    local since = d.since
    local first, top, topB, spent = now, 0, 0, {}
    for _, s in ipairs(AuctionIQ.Ledger.Records("Sales")) do if s.time < first then first = s.time end end
    for _, s in ipairs(AuctionIQ.Ledger.Records("Sales")) do if s.time >= since and s.amount > top then top = s.amount end end
    for _, s in ipairs(AuctionIQ.Ledger.Records("Buys")) do
      if s.time >= since then if s.amount > topB then topB = s.amount end; if s.id then spent[s.id] = (spent[s.id] or 0) + s.amount end end
    end
    local bi, bv = nil, 0
    for id, v in pairs(spent) do if v > bv then bi, bv = id, v end end
    if r == "All" and since ~= first then return false, r end
    if d.topSale ~= top or d.topBuy ~= topB or d.topSpentItem ~= bi then return false, r end
  end
  AuctionIQ.UI.SetRange("1M")
  return true
end
function STUB.sameDays(a, b)
  for k, x in pairs(a) do
    local y = b[k]
    if not y or math.abs(x.sales - y.sales) > 1e-6 or x.buys ~= y.buys or x.income ~= y.income or x.expense ~= y.expense or x.sold ~= y.sold then return false end
    for id, g in pairs(x.items) do if math.abs(g - (y.items[id] or 0)) > 1e-6 then return false end end
  end
  for k in pairs(b) do if not a[k] then return false end end
  return true
end""")
for order in ("asc", "desc", "shuffled"):
    run(f"STUB.synthLedger('{order}')")
    bt = L.eval("""(function()
      local L = AuctionIQ.Ledger
      local recs, list = L.Records("Sales"), L.ByTime("Sales")
      local ok = #list == #recs
      for i = 2, #list do if list[i].time < list[i - 1].time then ok = false end end
      local n0 = L.sorts; L.ByTime("Sales"); local again = L.sorts == n0
      return { ok = ok, same = list == recs, again = again }
    end)()""")
    check(f"time order ({order}): every record, oldest first, made once per records list"
          + (" (TSM's own list when already in order)" if order == "asc" else ""),
          bt.ok and bt.again and (bt.same if order == "asc" else not bt.same))
    check(f"time order ({order}): sale times by weekday and hour, for any range and character, match every record's own date",
          all(L.eval(f"STUB.sameSaleTimes(STUB.now - {d} * 86400{c})") for d in (1, 7, 30, 365) for c in ("", ", 'Luxaren'")))
    check(f"time order ({order}): Cash Flow over a range matches walking every record",
          all(L.eval(f"STUB.sameCash(STUB.now - {d} * 86400, STUB.now - {e} * 86400)") for d, e in ((1, 0), (7, 0), (30, 0), (90, 30), (400, 0))))
    check(f"time order ({order}): the Dashboard's first sale, top sale, top buy and most-bought item match, every range", L.eval("STUB.sameDashboard()"))
    ad = L.eval("""(function()
      local L = AuctionIQ.Ledger
      AuctionIQ.db.ledger.days = {}
      local whole = L.ArchiveJob().step()
      local copy = {}; for k, v in pairs(whole) do copy[k] = v end
      AuctionIQ.db.ledger.days = {}
      local job, steps, days = L.ArchiveJob(), 0, nil
      repeat days = job.step(0.01); steps = steps + 1 until days or steps > 100000
      return { same = STUB.sameDays(copy, days), steps = steps }
    end)()""")
    check(f"time order ({order}): the archive built a sliver at a time equals the archive built at once", ad.same and ad.steps > 1)
    sj = L.eval("""(function()
      local L = AuctionIQ.Ledger
      local want = L.ByTime("Buys")
      L.ClearStats()
      local job, steps, list = L.ByTimeJob("Buys"), 0, nil
      repeat list = job.step(0.001); steps = steps + 1 until list or steps > 100000
      if #list ~= #want then return { ok = false } end
      for i = 1, #list do if list[i].time ~= want[i].time then return { ok = false } end end
      return { ok = true, steps = steps }
    end)()""")
    check(f"time order ({order}): sorting a sliver at a time gives the same order", sj.ok)
# a stable sort: records with the same time keep TSM's order
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = "itemString,stackSize,quantity,price,otherPlayer,player,time,source\\n"
  .. "i:1,1,1,1,B,A,50,Auction\\ni:2,1,1,1,B,A,10,Auction\\ni:3,1,1,1,B,A,50,Auction\\ni:4,1,1,1,B,A,30,Auction\\ni:5,1,1,1,B,A,50,Auction"
AuctionIQ.Ledger.ClearStats()""")
ids = [r.id for r in L.eval("AuctionIQ.Ledger.ByTime('Sales')").values()]
check("time order: same-time records keep TSM's order", ids == [2, 4, 1, 3, 5])
fr = L.eval("(function() local l = AuctionIQ.Ledger.ByTime('Sales'); local F = AuctionIQ.Ledger.From; return { F(l, 0), F(l, 10), F(l, 11), F(l, 50), F(l, 51), F(l, nil) } end)()")
check("time order: From finds the first record at or after a time", list(fr.values()) == [1, 1, 2, 3, 6, 1])
# login's warm-up: in frames, then the Dashboard's first open reads only what it needs
run("STUB.synthLedger('shuffled'); AuctionIQ.db.ledger.days = {}")
wu = L.eval("""(function()
  local done, frames, worst = false, 0, 0
  AuctionIQ.Ledger.FRAME_MS = 0.05
  AuctionIQ.Ledger.WarmAll(function() done = true end)
  while not done and frames < 100000 do STUB.RunTimers(); frames = frames + 1 end
  AuctionIQ.Ledger.FRAME_MS = 6
  local n0 = AuctionIQ.Ledger.sorts
  AuctionIQ.Ledger.ByTime("Sales"); AuctionIQ.Ledger.ByTime("Buys")
  return { done = done, frames = frames, days = next(AuctionIQ.db.ledger.days) ~= nil, sorted = AuctionIQ.Ledger.sorts == n0 }
end)()""")
check("login warm-up: time order, archive and demand finish over many short frames, ready for the Dashboard",
      wu.done and wu.frames > 10 and wu.days and wu.sorted)
run("""for k, v in pairs(STUB.ledgerKeep) do TradeSkillMasterDB[k] = v end
if AuctionIQ.db.ledger then AuctionIQ.db.ledger.days = STUB.daysKeep or {} end
AuctionIQ.Ledger.ClearStats(); AuctionIQ.UI.SetRange("1M")
debugprofilestop = STUB.clockKeep""")

# UI pass: visible scroll position
run("""STUB.sb = AuctionIQ.Window.ScrollBar(UIParent, 100, -10, 100)
STUB.sb:Set(17, 17, 83)""")
check("scroll bar: says which rows are showing", L.eval("STUB.sb.text") == "18-34 of 83")
run("STUB.sb:Set(0, 17, 10)")
check("scroll bar: hides when everything fits", L.eval("STUB.sb.text") is None)

# Craft results live in Analytics, for every character
run("""AuctionIQ.db.characters['Alt-Realm'] = { name = 'Alt', professions = {}, log = { [10] = { name = 'Test Flask', crafts = 4, items = 4,
  mcProcs = 1, extraItems = 1, resProcs = 0, saved = 0, ingProcs = 0, concSpent = 0, concRefund = 0, value = 50000, cost = 20000,
  expected = 25000, expMc = 0.8, expRes = 0.4, expIng = 0, concCrafts = 0 } } }""")
res = [r for r in L.eval("AuctionIQ.Log.AllRows()").values() if r.char == "Alt"]
check("results: every character's crafts are listed", len(res) == 1 and res[0].crafts == 4 and res[0].actual == 30000)
run("AuctionIQ.LogUI.Open()")
check("results: /aiq results opens the Analytics view", L.eval("AuctionIQ.LedgerUI.View()") == "results")
run("AuctionIQ.db.characters['Alt-Realm'] = nil; AuctionIQ.UI.Page('today')")

# Values: MV, RV, EV and RZ (realized, from your own sales) explain a price
run("""STUB.oldSales2 = TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"]
TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = "itemString,stackSize,quantity,price,otherPlayer,player,time,source\\ni:100,1,2,100000,Bob,Courtizy," .. (time() - 86400) .. ",Auction"
AuctionIQ.Ledger.ClearStats()""")
vals = L.eval("AuctionIQ.Prices.Values(100)")
check("values: realized is what you sold it for after the cut", vals.realized == 95000 and vals.n == 2 and vals.mv is not None and vals.ev is not None)
bg = L.eval("""(function()
  local P = AuctionIQ.Prices
  P.background = true
  local first = P.Values(100, time() + 700).realized
  for _ = 1, 20 do STUB.RunTimers() end
  local later = P.Values(100, time() + 700).realized
  P.background = false
  return { first = first or -1, later = later or -1 }
end)()""")
check("values: in a click the sales are added up over the next frames (the last totals meanwhile)", bg.first == 95000 and bg.later == 95000)
vl = [plain(l[0+1]) for l in L.eval("AuctionIQ.Prices.ValueLines(100)").values()]
check("values: short codes in the tooltip", vl[0] == "Values" and any(x.startswith("  MV") for x in vl) and any(x.startswith("  RZ  Realized, 2 sold, last 1d ago") for x in vl))
check("values: each code has its full meaning for the hover", all(L.eval(f"AuctionIQ.GLOSSARY.{c} ~= nil") for c in ["MV", "RV", "EV", "RZ"]))
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = STUB.oldSales2; AuctionIQ.Ledger.ClearStats()""")

# Analytics views: performance, drivers, capital, crafting efficiency, scenarios
run("""STUB.oldSales3 = TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"]
local t = time()
TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = "itemString,stackSize,quantity,price,otherPlayer,player,time,source\\n"
  .. "i:100,1,4,20000,Bob,Courtizy," .. (t - 2 * 86400) .. ",Auction\\n"
  .. "i:100,1,2,10000,Bob,Courtizy," .. (t - 10 * 86400) .. ",Auction"
AuctionIQ.Ledger.ClearStats()
AuctionIQ.db.characters['Alt-Realm'] = { name = 'Alt', professions = { [99] = { name = 'Test Alchemy', scan = { rows = {
  { recipeID = 10, name = 'Test Flask', item = 100, made = 1, profit = 1000, cost = 5000,
    accounts = { cost = 5000, reagents = { { itemID = 201, n = 2, cost = 5000 } } } } } } } },
  log = { [10] = { name = 'Test Flask', crafts = 2, items = 2, mcProcs = 0, extraItems = 0, resProcs = 0, saved = 0, ingProcs = 0,
    concSpent = 100, concRefund = 0, concGold = 5000, value = 20000, cost = 10000, expected = 9000, expMc = 0, expRes = 0, expIng = 0, concCrafts = 1 } } }""")
ctx = "{ now = time(), since = time() - 7 * 86400, opts = {}, keepName = function() return true end }"
perf = L.eval(f"(function() local l, t, p = AuctionIQ.AnalyticsViews.Performance({ctx}) return {{ t = t, p = p }} end)()")
check("analytics performance: this week's crafted profit against the week before", perf.p != 0 and perf.t != perf.p)
drv = [x for x in L.eval(f"AuctionIQ.AnalyticsViews.Drivers({ctx})").values() if x.id == 100][0]
check("analytics drivers: price, volume and cost effects add up to the change", abs(drv.price + drv.volume + drv.cost - drv.change) < 1 and drv.driver in ("price", "volume"))
run("""STUB.oldInvC = AuctionIQ.Ledger.Inventory
AuctionIQ.Ledger.Inventory = function() return { { id = 100, total = 10, value = 999999 } } end""")
capl = list(L.eval(f"AuctionIQ.AnalyticsViews.Capital({ctx})")[0].values())
run("AuctionIQ.Ledger.Inventory = STUB.oldInvC")
check("analytics capital: days of stock is units held over units sold a day", any(x.daysOfStock and abs(x.daysOfStock - 17.5) < 1e-6 for x in capl))
cr = [x for x in L.eval(f"AuctionIQ.AnalyticsViews.Crafting({ctx})").values() if x.char == "Alt"][0]
check("analytics crafting: gold per Concentration point from the Concentration crafts", cr.perPoint == 50 and cr.each == 5000)
sc = [x for x in L.eval(f"AuctionIQ.AnalyticsViews.Scenarios({ctx})").values() if x.name == "Test Flask" and x.char == "Alt"][0]
check("analytics scenarios: reagents +10% and price -10% from the scan", abs(sc.reagentsUp - 500) < 1e-6 and abs(sc.priceDown - 400) < 1e-6 and abs(sc.both + 100) < 1e-6 and abs(sc.breakEven - 0.2) < 1e-9)
run("AuctionIQ.UI.Page('ledger', 'performance')")
check("analytics: Performance view opens", LUI.View() == "performance" and LUI.Section() == "ledger")
nav = [n[1] for k, n in sorted((k, n) for k, n in L.eval("AuctionIQ.LedgerUI.SECTIONS.ledger").items() if isinstance(k, int))]
rep = nav[nav.index("Statements") + 1:]
check("Reports nav: Performance after the statements; the old Performance sub-tab is gone",
      rep[:6] == ["statement", "balance", "cashflow", "pl", "inventory", "overview"] and "Performance" not in nav and "batches" not in nav)
run("AuctionIQ.db.avail = nil; AuctionIQ.Demand.Clear()")  # these checks are about listed days, not run-outs
srows = list(L.eval("(AuctionIQ.LedgerUI.Rows('scenarios', {}))").values())
made = {plain(r.cells[1]): r for r in srows if plain(r.cells[6]) != "-"}
# Make: one listed day with no sale pulls the demand under the region's 5 a day:
# (0 sold + 5 days x 5) / (1 day + 5) = 4.2 a day, so 41 crafts where the region alone gave 50
dm302 = L.eval("AuctionIQ.Demand.Estimate(302)")
check("Compare crafts: the demand behind Make is the blend of your listed day with the region's figure",
      dm302.sold == 0 and dm302.listed == 1 and dm302.source == "blend" and abs(dm302.units - 25 / 6) < 1e-9)
check("Compare crafts: a Make column from each scan, the scenarios on hover", "Test Flask" in made and plain(made["Test Flask"].cells[6]) == "41"
      and any(plain(l[1]).startswith("Make 41: ") for l in made["Test Flask"].cellTip(6).values()))
# Compare crafts hover: the craft's name shows the item, every other column what it is and how it was worked out
ft = made["Test Flask"]
def money_of(t):
    t = letters(plain(t)).replace(",", "")
    sign = -1 if t.startswith("-") else 1
    g = re.search(r"(\d+)g", t); sv = re.search(r"(\d+)s", t); c = re.search(r"(\d+)c", t)
    return sign * ((int(g.group(1)) * 10000 if g else 0) + (int(sv.group(1)) * 100 if sv else 0) + (int(c.group(1)) if c else 0))
heads = [plain(ft.cellTip(j)[1][1]) for j in range(2, 7)] + [plain(ft.cellTip(k)[1][1]) for k in ["up", "down", "both", "room"]]
check("Compare crafts: each column after the craft, and each price scenario, explains itself on hover",
      heads == ["Character", "Profit now", "Break-even per item", "Cushion", "Make", "Reagents +10%", "Price -10%", "Both", "Room"])
pn = [l for l in ft.cellTip(3).values()][2:]
pn = pn[:[plain(l[1]) for l in pn].index("Profit a craft") + 1] # craft or sell follows, when you hold its reagents
check("Compare crafts: Profit now's breakdown adds up to the profit shown",
      abs(sum(money_of(l[2]) for l in pn[:-1]) - money_of(pn[-1][2])) <= len(pn) and plain(pn[-1][1]) == "Profit a craft")
ru = [l for l in ft.cellTip("up").values()][2:]
check("Compare crafts: Reagents +10% starts from profit now and ends at the column's number",
      plain(ru[0][1]) == "Profit now" and abs(sum(money_of(l[2]) for l in ru[:-1]) - money_of(ru[-1][2])) <= len(ru))
run("STUB.hit = { id = 12345, cellTip = function(j) return AuctionIQ.AnalyticsViews.ScenarioTip(STUB.lastX, j) end }")
L.globals().STUB.lastX = ft.x
check("Compare crafts: hovering the craft name shows the item, another column its explanation",
      L.eval("AuctionIQ.LedgerUI.ShowCellTip(STUB.hit, 1)") == 1 and L.eval("AuctionIQ.LedgerUI.ShowCellTip(STUB.hit, 3)") == 3
      and L.eval("AuctionIQ.LedgerUI.ColumnAt(0)") == 1)
# Scenarios reprice revenue, consumed reagents and what Resourcefulness gives back separately:
# 130 revenue - 100 reagents + 20 back = 50; reagents +10% = 42, price -10% = 37, both = 29
parts = L.eval("{ revenue = 130, consumed = 100, returned = 20, deposits = 0 }")
rp = L.eval("AuctionIQ.AnalyticsViews.Reprice")
check("scenarios: Resourcefulness's returns are repriced with the reagents",
      abs(rp(parts, 0, 0) - 50) < 1e-9 and abs(rp(parts, 0.1, 0) - 42) < 1e-9 and abs(rp(parts, 0, 0.1) - 37) < 1e-9 and abs(rp(parts, 0.1, 0.1) - 29) < 1e-9)
pa = L.eval("AuctionIQ.AnalyticsViews.Parts({ profit = 50, cost = 100, accounts = { sales = 120, mcGold = 10, cost = 100, resGold = 20, unit = 13, deposit = 1 } })")
sb = L.eval("AuctionIQ.Decide.BreakEvenParts(AuctionIQ.Decide.AccountParts({ profit = 50, cost = 100, accounts = { sales = 120, mcGold = 10, cost = 100, resGold = 20, unit = 13, deposit = 1, price = 14 } }), 14)")
check("scenarios: break-even sale price per item from a scan's accounts (deposits stay, returns help)",
      abs(sb.factor - 90 / 140) < 1e-12 and abs(sb.price - 14 * 90 / 140) < 1e-9)
check("scenarios: a scan's accounts split into revenue, reagents, returns and deposits",
      pa.revenue == 130 and pa.consumed == 100 and pa.returned == 20 and abs(pa.deposits - 10) < 1e-9 and abs(rp(pa, 0, 0.1) - 36) < 1e-9)
# Scenarios: editable, saved, and the headings follow
run("AuctionIQ.UI.Page('operations', 'scenarios')")
ctl = L.eval("AuctionIQ.UI.Pages().ledger.controls")
check("scenarios: two setting buttons show", ctl[1].shown and ctl[2].shown and plain(ctl[1].label) == "Reagents +10%")
run("AuctionIQ.UI.Pages().ledger.controls[1].scripts.OnClick(AuctionIQ.UI.Pages().ledger.controls[1], 'LeftButton')")
sc2 = [x for x in L.eval(f"AuctionIQ.AnalyticsViews.Scenarios({ctx})").values() if x.name == "Test Flask" and x.char == "Alt"][0]
check("scenarios: left-click raises reagents to +15% and the numbers follow", abs(sc2.reagentsUp - 250) < 1e-6
      and L.eval("AuctionIQ.db.scenario.reagents") == 0.15 and plain(ctl[1].label) == "Reagents +15%")
run("AuctionIQ.UI.Pages().ledger.controls[2].scripts.OnClick(AuctionIQ.UI.Pages().ledger.controls[2], 'RightButton')")
check("scenarios: right-click lowers prices to -5%", L.eval("AuctionIQ.AnalyticsViews.Scenario().price") == 0.05)
run("SlashCmdList.AUCTIONIQ('scenario 10 10')")
check("scenarios: /aiq scenario 10 10 sets both", L.eval("AuctionIQ.AnalyticsViews.Scenario().reagents") == 0.10 and L.eval("AuctionIQ.AnalyticsViews.Scenario().price") == 0.10)
run("AuctionIQ.UI.Page('operations', 'queue')")
check("scenario controls hide on other views", not L.eval("AuctionIQ.UI.Pages().ledger.controls")[1].shown)
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = STUB.oldSales3; AuctionIQ.Ledger.ClearStats()
AuctionIQ.db.characters['Alt-Realm'] = nil""")

# Second and third review fixes -------------------------------------------------------------------
# the exact cheapest mix: greedy cost-per-skill takes 19, the cheapest that clears the threshold is 13
run("""STUB.prices['i:961'] = { mat = 1 }; STUB.prices['i:962'] = { mat = 10 }
STUB.prices['i:963'] = { mat = 1 }; STUB.prices['i:964'] = { mat = 3 }; AuctionIQ.Prices.ClearCache()
STUB.cm = { qual = { { qty = 1, items = { 961, 962 } }, { qty = 3, items = { 963, 964 } } }, fixed = {},
  perUnit = { { [1] = 0, [2] = 10 }, { [1] = 0, [2] = 3 } }, maxQ = 2, thresholds = { [2] = 10 } }""")
cheap = L.eval("AuctionIQ.Advisor.Cheapest(STUB.cm, 0)")
q2 = cheap[2]
cost2 = (q2[1][1] or 0) * 1 + (q2[1][2] or 0) * 10 + (q2[2][1] or 0) * 1 + (q2[2][2] or 0) * 3
check("advisor: the exact cheapest mix for a quality, not the greedy one", cost2 == 13 and (q2[1][2] or 0) == 1)
# fractional skill: 3.5 + 2.5 reaches 6, though each slot rounded down would only make 5
run("""for id, p in pairs({ [971] = 1, [972] = 31, [973] = 1, [974] = 31, [975] = 1, [976] = 67 }) do STUB.prices['i:' .. id] = { mat = p } end
AuctionIQ.Prices.ClearCache()
STUB.cf = { qual = { { qty = 1, items = { 971, 972 } }, { qty = 1, items = { 973, 974 } }, { qty = 1, items = { 975, 976 } } }, fixed = {},
  perUnit = { { [1] = 0, [2] = 3.5 }, { [1] = 0, [2] = 2.5 }, { [1] = 0, [2] = 6 } }, maxQ = 2, thresholds = { [2] = 6 } }""")
cf = L.eval("AuctionIQ.Advisor.Cheapest(STUB.cf, 0)")[2]
costf = sum(n * {1: {1: 1, 2: 31}, 2: {1: 1, 2: 31}, 3: {1: 1, 2: 67}}[i][q] for i in (1, 2, 3) for q, n in cf[i].items())
check("advisor: fractional skill from two slots adds up to a threshold", costf == 63)

# one evaluation with no finishing reagents asks the game once per mix, not twice
run("STUB.m10 = AuctionIQ.Advisor.Measure(10)")
run("""STUB.opCalls = 0; STUB.oldOp = C_TradeSkillUI.GetCraftingOperationInfo
C_TradeSkillUI.GetCraftingOperationInfo = function(...) STUB.opCalls = STUB.opCalls + 1; return STUB.oldOp(...) end""")
run("AuctionIQ.Advisor.Evaluate(STUB.m10)")
calls = L.eval("STUB.opCalls")
run("C_TradeSkillUI.GetCraftingOperationInfo = STUB.oldOp")
check("advisor: no finishing reagents means one build, not two", calls > 0 and calls <= 11)

# opening an order for another recipe keeps the order in the advisor
run("AuctionIQ.AdvisorUI.Show(11, true)")
run("AuctionIQ.AdvisorUI.ShowOrder({ orderID = 88, spellID = 10, minQuality = 1, tipAmount = 50000000, consortiumCut = 0, reagents = {} })")
check("advisor: opening an order for a different recipe keeps its order", L.eval("AuctionIQ.AdvisorUI.Current() and AuctionIQ.AdvisorUI.Current().order ~= nil") is True)

# knowledge paths: a day's Concentration can't sell more than demand
run("""STUB.oldDU = AuctionIQ.Scan.DailyUnits; AuctionIQ.Scan.DailyUnits = function() return 1 end
STUB.oldEval = AuctionIQ.Advisor.Evaluate
AuctionIQ.Advisor.Evaluate = function() return { made = 1, best = { profit = 1000, item = 1 },
  bestConc = { profit = 1100, perPoint = 1100 / 30, avgConcentration = 30, concentration = 30, item = 1 } } end
STUB.oldDelta = AuctionIQ.Spec.Delta; AuctionIQ.Spec.Delta = function() return {} end""")
pv = L.eval("AuctionIQ.Paths.Value({ recipes = { 1 }, models = { [1] = {} }, prof = 2906, tree = {} }, {})")
run("AuctionIQ.Scan.DailyUnits = STUB.oldDU; AuctionIQ.Advisor.Evaluate = STUB.oldEval; AuctionIQ.Spec.Delta = STUB.oldDelta")
check("paths: Concentration only replaces crafts the demand can sell", abs(pv[0] - 1100) < 1e-6)

# the craft log prices the reagents the craft really used
run("AuctionIQ.AdvisorUI.Show(10, true)")
r10 = L.eval("AuctionIQ.AdvisorUI.Current()")
check("craft log: a matching row is found for the test recipe", r10 is not None)
other = L.eval("(function() for _, r in ipairs(AuctionIQ.AdvisorUI.Current().rows) do if not r.concentration and r ~= AuctionIQ.AdvisorUI.Current().best then return r end end end)()")
if other is not None:
    run("""STUB.logOther = (function() for _, r in ipairs(AuctionIQ.AdvisorUI.Current().rows) do if not r.concentration and r ~= AuctionIQ.AdvisorUI.Current().best then return r end end end)()
local infos = {}
for i, slot in ipairs(AuctionIQ.AdvisorUI.Current().qual) do
  for q, id in ipairs(slot.items) do local n = STUB.logOther.picks[i][q] or 0; if n > 0 then table.insert(infos, { itemID = id, quantity = n }) end end
end
AuctionIQ.Log.Started(10, 1, false, infos, nil)""")
    check("craft log: the row matching the craft's reagents is the one expected", L.eval("AuctionIQ.Log.Pending().cost") == other.cost)

# craft log: an order's craft is worth its pay (commission after the cut + rewards), not the item at market,
# and the reagents the customer provided cost you nothing
run("""STUB.oldCO = C_CraftingOrders
C_CraftingOrders = { GetClaimedOrder = function() return { orderID = 91, spellID = 10, tipAmount = 500000, consortiumCut = 50000, reagents = {} } end }
AuctionIQ.Log.Clear(); AuctionIQ.AdvisorUI.Show(10)
AuctionIQ.Log.Started(10, 1, false, { { itemID = 202, quantity = 1, dataSlotIndex = 1 } }, 91)""")
po = L.eval("AuctionIQ.Log.Pending()")
check("craft log: an order craft knows what the order pays", po.order and po.orderIncome == 450000)
run('STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 1 })')
oe = list(AuctionIQ.Log.Rows().values())[0].e
check("craft log: the order's pay is counted once, not the item at market", oe.value == 450000 and oe.orderIncome == 450000 and oe.orderCrafts == 1)
run("""C_CraftingOrders = { GetClaimedOrder = function() return { orderID = 89, spellID = 10, tipAmount = 0, reagents = {
  { reagentInfo = { reagent = { itemID = 202 }, quantity = 1, dataSlotIndex = 1 } } } } end }
AuctionIQ.Log.Started(10, 1, false, { { itemID = 202, quantity = 1, dataSlotIndex = 1 } }, 89)""")
check("craft log: customer-provided reagents aren't your cost", L.eval("AuctionIQ.Log.Pending().cost") < L.eval("(function() local x = AuctionIQ.Prices.Get('aiqbuy', 'i:202'); return x end)()") or L.eval("AuctionIQ.Log.Pending().cost") == 0)
run("C_CraftingOrders = STUB.oldCO; AuctionIQ.Log.Clear()")

# batch results credit only crafted units: stock held before a craft and stock bought after it sell first
run("""STUB.atKeep = { sales = TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"], buys = TradeSkillMasterDB["r@Emerald Dream@internalData@csvBuys"],
  batches = AuctionIQ.db.batches, decisions = AuctionIQ.db.decisions }
function STUB.attrib(batches, sales, buys)
  local s, b = { "itemString,stackSize,quantity,price,otherPlayer,player,time,source" }, { "itemString,stackSize,quantity,price,otherPlayer,player,time,source" }
  for _, r in ipairs(sales) do s[#s + 1] = string.format("i:960,1,%d,%d,Buyer,Courtizy,%d,Auction", r[2], r[3] or 10000, r[1]) end
  for _, r in ipairs(buys or {}) do b[#b + 1] = string.format("i:960,1,%d,500,Seller,Courtizy,%d,Auction", r[2], r[1]) end
  TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = table.concat(s, "\\n")
  TradeSkillMasterDB["r@Emerald Dream@internalData@csvBuys"] = table.concat(b, "\\n")
  AuctionIQ.Ledger.ClearStats()
  AuctionIQ.db.batches, AuctionIQ.db.decisions = {}, nil
  for _, x in ipairs(batches) do table.insert(AuctionIQ.db.batches, { at = x[1], id = 960, qty = x[2], held = x[3], cost = 100 * x[2], expectEach = 9500 }) end
  AuctionIQ.Forecast.Clear()
  local out = {}
  for i, x in ipairs(AuctionIQ.Forecast.Batches(960)) do out[i] = { sold = x.sold, revenue = x.revenue } end
  out.other = AuctionIQ.Forecast.OtherSold(960)
  return out
end""")
T = "STUB.now - 20 * 86400"
base = L.eval(f"STUB.attrib({{ {{ {T}, 10, 0 }} }}, {{}}, {{}})")
resold = L.eval(f"STUB.attrib({{ {{ {T}, 10, 0 }} }}, {{ {{ {T} + 7200, 20, 30000 }} }}, {{ {{ {T} + 3600, 20 }} }})")
check("batch results: a bought stack that sells after a craft doesn't lift the batch's revenue",
      base[1].revenue == 0 and resold[1].revenue == 0 and resold[1].sold == 0 and resold.other == 20)
held = L.eval(f"STUB.attrib({{ {{ {T}, 10, 15 }} }}, {{ {{ {T} + 3600, 15 }}, {{ {T} + 7200, 5 }} }})")
check("batch results: the 15 you already held sell before the 10 you crafted; the next 5 are the batch's",
      held[1].sold == 5 and held.other == 15 and abs(held[1].revenue - 5 * 10000 * 0.95) < 1e-6)
two = L.eval(f"STUB.attrib({{ {{ {T}, 10, 0 }}, {{ {T} + 86400, 10, 10 }} }}, {{ {{ {T} + 2 * 86400, 12 }} }})")
check("batch results: what you held before a craft doesn't count an earlier batch's unsold units twice",
      two[1].sold == 10 and two[2].sold == 2 and two.other == 0)
old = L.eval(f"STUB.attrib({{ {{ {T}, 10 }} }}, {{ {{ {T} + 7200, 8 }} }}, {{ {{ {T} - 86400, 50 }}, {{ {T} + 3600, 3 }} }})")
check("batch results: a batch from before the snapshot counts only buys after it, not your whole buying history",
      old[1].sold == 5 and old.other == 3)
sh = L.eval(f"(function() STUB.attrib({{ {{ {T}, 10, 0 }} }}, {{ {{ {T} + 7200, 10, 30000 }} }}, {{ {{ {T} + 3600, 10 }} }}); return AuctionIQ.Forecast.Shade(960, STUB.now) end)()")
check("batch results: resold stock no longer moves the advisor's price shading for the crafted item", sh is None)
run(f"STUB.attrib({{ {{ {T}, 10, 15 }} }}, {{ {{ {T} + 3600, 15 }}, {{ {T} + 7200, 5 }} }})")
xl = [plain(l[1]) for l in L.eval(f"AuctionIQ.AnalyticsViews.ExplainLines({{ item = 960, name = 'X', crafts = 1, n = 1, itemsEach = 1 }}, {{ days = 1, takeaway = 'x', forecast = 0, actual = 0, causes = {{ price = 0, sell = 0, yield = 0, reagents = 0 }}, sold = 5, made = 10, soldForecast = 5, left = 5, leftWorth = 0 }})").values()]
check("batch results: the hover says how many sales went to stock you held or bought", any("15 sold of this item came out of stock you held or bought" in t for t in xl))
# the craft log keeps what you held before the run, on its first craft only
run("""STUB.oldParHeld = AuctionIQ.Par.Held; AuctionIQ.Par.Held = function(id) return id == 302 and 7 or 0 end
AuctionIQ.Log.Clear(); AuctionIQ.db.batches = {}; AuctionIQ.Forecast.Clear()
AuctionIQ.Log.Expect({ recipeID = 10, item = 302, cost = 100, profit = 50, name = "Test Flask" })
AuctionIQ.Log.Started(10, 2, false, nil, nil)""")
run('STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 1 }); STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 1 })')
run("""STUB.mxOld = AuctionIQ.db.mechanics; AuctionIQ.db.mechanics = nil
AuctionIQ.Log.Started(10, 1, false, nil, nil)
AuctionIQ.Log.Pending().mech = { base = 1, mcExtra = 0, resExtra = 0, refundExtra = 0 }""")
run('STUB.Fire("TRADE_SKILL_ITEM_CRAFTED_RESULT", { itemID = 302, quantity = 3, multicraft = 2 })')
check("craft log: a craft's Multicraft proc is measured for /aiq mechanics", L.eval("AuctionIQ.db.mechanics.mc['1'].n") == 1)
run("AuctionIQ.db.mechanics = STUB.mxOld")
hb = [b.held for b in L.eval("AuctionIQ.db.batches").values()]
check("craft log: a batch saves what you held before the run of crafts, on the first craft only", hb == [7, None])
run("""AuctionIQ.Par.Held = STUB.oldParHeld
TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"], TradeSkillMasterDB["r@Emerald Dream@internalData@csvBuys"] = STUB.atKeep.sales, STUB.atKeep.buys
AuctionIQ.db.batches, AuctionIQ.db.decisions = STUB.atKeep.batches, STUB.atKeep.decisions
AuctionIQ.Ledger.ClearStats(); AuctionIQ.Forecast.Clear(); AuctionIQ.Log.Clear()""")

# gear with no copy in the bags is searched as an item, not a commodity
run("STUB.oldBagSlots = AuctionIQ.Auction.BagSlots; AuctionIQ.Auction.BagSlots = function() return {} end")
check("auction search: gear at an item level isn't a commodity", L.eval("AuctionIQ.Auction.IsCommodity(999999, 645)") is False)
run("AuctionIQ.Auction.BagSlots = STUB.oldBagSlots")

# a fulfilled order leaves the cache, and an old sighting isn't live
run("""AuctionIQ.Orders.cache = {}; AuctionIQ.Orders.seen = {}
STUB.oldCO = C_CraftingOrders; C_CraftingOrders = C_CraftingOrders or {}
STUB.oldList = C_CraftingOrders.GetCrafterOrders
C_CraftingOrders.GetCrafterOrders = function() return { { orderID = 501, spellID = 10 } } end
AuctionIQ.Orders.All()
C_CraftingOrders.GetCrafterOrders = function() return {} end""")
live1 = L.eval("AuctionIQ.Orders.Live(501) ~= nil")
run("STUB.Fire('CRAFTINGORDERS_FULFILL_ORDER_RESPONSE', 0, 501)")
check("orders: a fulfilled order leaves the list", live1 is True and L.eval("AuctionIQ.Orders.Live(501)") is None)
run("""C_CraftingOrders.GetCrafterOrders = function() return { { orderID = 502 } } end; AuctionIQ.Orders.All()
C_CraftingOrders.GetCrafterOrders = function() return {} end
AuctionIQ.Orders.seen['502'] = time() - 3600""")
check("orders: an order the game hasn't listed for an hour isn't live", L.eval("AuctionIQ.Orders.Live(502)") is None)
run("C_CraftingOrders.GetCrafterOrders = STUB.oldList; C_CraftingOrders = STUB.oldCO; AuctionIQ.Orders.cache = {}; AuctionIQ.Orders.seen = {}")

# opening a page refreshes it once
run("""STUB.refreshes = 0; STUB.oldRefresh = AuctionIQ.UI.Refresh
AuctionIQ.UI.Refresh = function(...) STUB.refreshes = STUB.refreshes + 1; return STUB.oldRefresh(...) end""")
run("AuctionIQ.UI.Page('today')")
n1 = L.eval("STUB.refreshes")
run("AuctionIQ.UI.Refresh = STUB.oldRefresh")
check("ui: opening a page refreshes it once", n1 == 1)


# Market: trend, volatility and liquidity per item and group --------------------------------------
import math as _m
mk = L.eval("""(function()
  local Mk, out = AuctionIQ.Market, {}
  -- a price rising 1% a day, every day: a line through it rises (1.01^7 - 1) a week, with no spread
  local up, flat, jumpy = {}, {}, {}
  for d = 1, 10 do up[d] = { 100 + d, 10000 * 1.01 ^ d }; flat[d] = { 100 + d, 5000 }; jumpy[d] = { 100 + d, d % 2 == 0 and 12000 or 10000 } end
  out.upTrend, out.upVol = Mk.Fit(up)
  out.flatTrend, out.flatVol = Mk.Fit(flat)
  out.jTrend, out.jVol = Mk.Fit(jumpy)
  -- a two-day gap counts as two days' move: 2% over two days is the same daily spread as 1% a day
  -- (a random walk's two-day move is sqrt(2) times a day's)
  local two, one = math.exp(0.01 * math.sqrt(2)), math.exp(0.01)
  local gap = { { 1, 10000 }, { 3, 10000 * two }, { 4, 10000 * two * one }, { 6, 10000 * two ^ 2 * one }, { 7, 10000 * two ^ 2 * one ^ 2 } }
  local _, gv = Mk.Fit(gap); out.gapVol = gv
  out.short = select(1, Mk.Fit({ up[1], up[2], up[3], up[4] })) == nil
  -- an item: 4 days scanned, TSM's market against its 60-day price until there are 5
  local G = 10000
  STUB.prices["i:860"] = { formula_value = 110 * G, hist = 100 * G, sold = 4, salerate = 0.25 }
  STUB.prices["i:861"] = { formula_value = 20 * G, sold = 0.05 }
  AuctionIQ.Prices.ClearCache()
  local today = math.floor(STUB.now / 86400)
  AuctionIQ.db.scans[860] = { at = STUB.now, min = 110 * G, market = 110 * G, qty = 5, daily = {} }
  for d = 3, 0, -1 do table.insert(AuctionIQ.db.scans[860].daily, { today - d, 100 * G * 1.02 ^ (3 - d), 1 }) end
  local x = Mk.Item(860)
  out.tsmFrom, out.tsmTrend, out.units, out.rate, out.gold = x.trendFrom, x.trend, x.units, x.saleRate, x.goldDay
  out.tsmText = AuctionIQ.Theme.Plain and AuctionIQ.Theme.Plain(Mk.TrendText(x)) or Mk.TrendText(x)
  table.insert(AuctionIQ.db.scans[860].daily, 1, { today - 4, 100 * G / 1.02, 1 })
  x = Mk.Item(860)
  out.scanFrom, out.scanTrend, out.read, out.days = x.trendFrom, x.trend, x.read, x.days
  -- holding 8 and 4 up at 4 a day lasts 3 days
  local oldHeld, oldListed = AuctionIQ.Par.Held, AuctionIQ.Auction.Listed
  AuctionIQ.Par.Held = function(id) return id == 860 and 8 or 0 end
  AuctionIQ.Auction.Listed = function(id) return id == 860 and 4 or 0 end
  local oldAll = AuctionIQ.Auction.ListedAll
  AuctionIQ.Auction.ListedAll = function() return { [860] = 4 } end
  out.dts = Mk.Item(860).daysToSell
  out.thin = Mk.Item(861).read
  -- scanned once: it counts in the views (an unscanned item you don't hold has no line)
  AuctionIQ.db.scans[861] = { at = STUB.now, min = 20 * G, market = 20 * G, qty = 1, daily = { { today, 20 * G, 1 } } }
  -- groups: two items in Herbs under Gathering, weighed by gold a day
  local oldMembers = AuctionIQ.Groups.Members
  AuctionIQ.Groups.Members = function() return { [860] = "Gathering/Herbs", [861] = "Gathering/Herbs", ["i:860::i600"] = "Other" } end
  -- the list starts from what's scanned, held and up, and keeps what's grouped
  local oldPath, oldHA = AuctionIQ.Groups.Path, AuctionIQ.Par.HeldAll
  local paths = { [860] = "Gathering/Herbs", [861] = "Gathering/Herbs" }
  AuctionIQ.Groups.Path = function(id) return paths[id] end
  AuctionIQ.Par.HeldAll = function() return { [860] = 8, [999] = 5 } end
  Mk.Clear()
  local items = Mk.Items()
  out.cached = Mk.Items() == items
  out.nItems, out.firstItem = #items, items[1] and items[1].id
  local groups = Mk.Groups(items)
  out.nGroups = #groups
  for _, g in ipairs(groups) do if g.path == "Gathering/Herbs" then out.gN, out.gGold, out.gHeld, out.gDays, out.gDepth = g.n, g.goldDay, g.heldValue, g.daysToSell, g.depth end end
  out.parent = groups[1] and groups[1].path
  -- the views: Market trends' rows, and the selected item's panel with its chart
  local MUI = AuctionIQ.MarketsUI
  local ctx = { now = STUB.now, keepName = function() return true end }
  local rows, foot = MUI.VIEWS.markets.rows(ctx)
  out.rows, out.foot = #rows, foot
  local d = MUI.ItemDetail(rows[1])
  out.chartN, out.figTrend = d.chart and #d.chart.values, d.figures[2][1]
  local det = AuctionIQ.Window.SidePanel(AuctionIQ.UI.Pages().ledger.body, 260, 420, { rows = 7, srows = 6 })
  AuctionIQ.Window.DrawSidePanel(det, d, "")
  local shown = 0
  for _, l in pairs(det.chartLines) do if l and l.shown ~= false then shown = shown + 1 end end
  out.chartShown, out.lines = det.chartShown, shown
  local grows = MUI.VIEWS.marketgroups.rows(ctx)
  out.grows = #grows
  local gd = MUI.GroupDetail(grows[2])
  out.gdTop = gd and gd.section and #gd.section.rows
  AuctionIQ.Window.DrawSidePanel(det, gd, "")
  out.chartAfter = det.chartShown
  AuctionIQ.Groups.Members, AuctionIQ.Par.Held, AuctionIQ.Auction.Listed, AuctionIQ.Auction.ListedAll = oldMembers, oldHeld, oldListed, oldAll
  AuctionIQ.Groups.Path, AuctionIQ.Par.HeldAll = oldPath, oldHA
  Mk.Clear()
  return out
end)()""")
check("market: a price rising 1% a day trends +7.2% a week, and doesn't move about the line",
      abs(mk.upTrend - (1.01 ** 7 - 1)) < 1e-9 and mk.upVol < 1e-9)
check("market: a flat price has no trend and no volatility; one jumping 20% every other day is volatile",
      abs(mk.flatTrend) < 1e-12 and mk.flatVol < 1e-12 and mk.jVol > 0.15 and abs(mk.jTrend) < 0.05)
check("market: a two-day gap counts as two days' move", mk.gapVol is not None and mk.gapVol < 1e-3)
check("market: under 5 days scanned there's no trend line of its own", mk.short)
check("market: until then the trend is TSM's market against its 60-day price (+10%)", mk.tsmFrom == "tsm" and abs(mk.tsmTrend - 0.1) < 1e-9)
check("market: from 5 days scanned, a line through them (+2% a day is about +15% a week): rising",
      mk.scanFrom == "scans" and abs(mk.scanTrend - (1.02 ** 7 - 1)) < 1e-6 and mk.read == "rising" and mk.days == 5)
check("market: liquidity is units a day, the region's sale rate and gold a day", mk.units > 0 and mk.rate == 0.25 and mk.gold == mk.units * 110 * 10000)
check("market: days to sell what you hold and have up", mk.dts is not None and abs(mk.dts - 12 / mk.units) < 1e-9)
check("market: under 0.2 a day selling is thin", mk.thin == "thin")
check("market: items in your groups you scanned or hold (not an ungrouped one you hold), biggest gold a day first, kept a minute", mk.nItems == 2 and mk.firstItem == 860 and mk.cached)
check("market by group: sub-groups roll up into their parents", mk.nGroups == 2 and mk.parent == "Gathering" and mk.gN == 2 and mk.gDepth == 1)
check("market by group: days held is the gold held over the gold a day", mk.gHeld == 12 * 110 * 10000 and abs(mk.gDays - mk.gHeld / mk.gGold) < 1e-9)
check("Market trends: a row per item and a footer that counts what's rising", mk.rows == 2 and "1 rising" in plain(mk.foot))
check("Market trends: the item's panel charts its daily price", mk.chartN == 5 and mk.figTrend == "TREND" and mk.chartShown and mk.lines == 4)
check("Market by group: its panel lists the biggest sellers, with no chart", mk.grows == 2 and mk.gdTop == 2 and not mk.chartAfter)
run("STUB.prices['i:860'], STUB.prices['i:861'] = nil, nil; AuctionIQ.db.scans[860], AuctionIQ.db.scans[861] = nil, nil; AuctionIQ.Prices.ClearCache()")

# Market in the background: the views never work the list out in one frame
mb = L.eval("""(function()
  local Mk, out, G = AuctionIQ.Market, {}, 10000
  STUB.prices["i:870"] = { formula_value = 30 * G, sold = 2 }
  AuctionIQ.db.scans[870] = { at = STUB.now, min = 30 * G, market = 30 * G, qty = 1, daily = { { math.floor(STUB.now / 86400), 30 * G, 1 } } }
  local oldPath = AuctionIQ.Groups.Path
  AuctionIQ.Groups.Path = function(id) return id == 870 and "X" or nil end
  AuctionIQ.Prices.ClearCache(); Mk.Clear(); Mk.background = nil
  local ctx = { now = STUB.now, keepName = function() return true end }
  local rows, foot = AuctionIQ.MarketsUI.VIEWS.markets.rows(ctx)
  out.first, out.foot = #rows, foot
  for i = 1, 20 do STUB.RunTimers() end
  rows = AuctionIQ.MarketsUI.VIEWS.markets.rows(ctx)
  out.after = #rows
  -- your auctions counted once for every item, the same as item by item
  local all = AuctionIQ.Auction.ListedAll()
  local same = true
  for id, n in pairs(all) do if AuctionIQ.Auction.Listed(id) ~= n then same = false end end
  out.same = same
  Mk.background = false; Mk.Clear()
  AuctionIQ.Groups.Path = oldPath
  AuctionIQ.db.scans[870], STUB.prices["i:870"] = nil, nil; AuctionIQ.Prices.ClearCache()
  return out
end)()""")
check("Market trends: the first open says it's working the list out, then fills in a few frames later",
      mb.first == 0 and "Working out" in plain(mb.foot) and mb.after == 1)
check("market: your auctions counted for every item at once match counting them one at a time", mb.same)

# Risk: downside price from volatility, and stock exposed ------------------------------------------
rk = L.eval("""(function()
  local Mk, out = AuctionIQ.Market, {}
  -- 2% a day, 4 days to sell: 95% of the time above price x e^(-1.645 x 0.02 x 2)
  local r = Mk.Risk({ price = 10000, vol = 0.02, held = 8, up = 0, daysToSell = 4 })
  out.down, out.atRisk, out.exposed, out.h = r.downside, r.atRisk, r.exposed, r.horizon
  -- no volatility of its own: the typical one stands in; never sells: 30 days
  local t = Mk.TypicalVol({ { vol = 0.01 }, { vol = 0.03 }, {}, { vol = 0.05 } })
  local a = Mk.Risk({ price = 10000, held = 1, up = 0, daysToSell = math.huge }, t)
  out.typ, out.assumed, out.ah = t, a.assumed, a.horizon
  -- the view: only what you hold
  local oldMembers, oldHeld = AuctionIQ.Groups.Members, AuctionIQ.Par.Held
  STUB.prices["i:880"] = { formula_value = 50000, sold = 2 }; STUB.prices["i:881"] = { formula_value = 50000, sold = 2 }
  AuctionIQ.Prices.ClearCache(); Mk.Clear()
  AuctionIQ.Groups.Members = function() return { [880] = "A", [881] = "A" } end
  AuctionIQ.Par.Held = function(id) return id == 880 and 3 or 0 end
  local oldPath, oldHA = AuctionIQ.Groups.Path, AuctionIQ.Par.HeldAll
  AuctionIQ.Groups.Path = function(id) return (id == 880 or id == 881) and "A" or nil end
  AuctionIQ.Par.HeldAll = function() return { [880] = 3 } end
  local rows, foot = AuctionIQ.MarketsUI.VIEWS.risk.rows({ now = STUB.now, keepName = function() return true end })
  out.rows, out.foot = #rows, foot
  AuctionIQ.Groups.Members, AuctionIQ.Par.Held = oldMembers, oldHeld
  AuctionIQ.Groups.Path, AuctionIQ.Par.HeldAll = oldPath, oldHA
  STUB.prices["i:880"], STUB.prices["i:881"] = nil, nil; AuctionIQ.Prices.ClearCache(); Mk.Clear()
  return out
end)()""")
import math as _m2
check("risk: the 95% downside is price x e^(-1.645 x vol x sqrt(days to sell))", abs(rk.down - 10000 * _m2.exp(-1.6448536 * 0.02 * 2)) < 0.5
      and rk.h == 4 and rk.exposed == 80000 and abs(rk.atRisk - 8 * (10000 - rk.down)) < 1e-6)
check("risk: without a volatility of its own an item takes the middle of yours; what never sells has 30 days", abs(rk.typ - 0.03) < 1e-12 and rk.assumed and rk.ah == 30)
check("Risk: a row for each item you hold, with the gold exposed and at risk", rk.rows == 1 and "at risk" in plain(rk.foot))

# By profession and inventory turnover ------------------------------------------------------------
bp2 = L.eval("""(function()
  local L, AV, out, G, D = AuctionIQ.Ledger, AuctionIQ.AnalyticsViews, {}, 10000, 86400
  -- what a scanned profession makes is filed under it
  local any
  for id, c in pairs(L.Crafted()) do any = any or c.prof end
  out.prof = any
  -- the average of the inventory snapshots in the time frame
  local w = AuctionIQ.db.ledger.worth
  local keep = {}
  for k, v in pairs(w) do keep[k] = v; w[k] = nil end
  local today = math.floor(STUB.now / D)
  w[today - 2], w[today - 1], w[today] = { gold = 0, inventory = 100 * G }, { gold = 0, inventory = 200 * G }, { gold = 0, inventory = 300 * G }
  w[today - 40] = { gold = 0, inventory = 9000 * G }
  out.avg, out.n = L.AverageInventory(STUB.now - 7 * D, STUB.now)
  -- two professions' sales and stock
  local oldPL, oldInv, oldCr, oldInc = L.ProductPL, L.Inventory, L.Crafted, AuctionIQ.Statements.Income
  L.Crafted = function() return { [890] = { prof = "Alchemy" }, [891] = { prof = "Alchemy" }, [892] = { prof = "Inscription" } } end
  L.ProductPL = function() return { { id = 890, prof = "Alchemy", sold = 10, revenue = 700 * G, cost = 400 * G, profit = 300 * G },
    { id = 891, prof = "Alchemy", sold = 5, revenue = 0, cost = 0, profit = 0 }, { id = 892, prof = "Inscription", sold = 2, revenue = 100 * G, cost = 120 * G, profit = -20 * G } } end
  L.Inventory = function() return { { id = 890, value = 200 * G }, { id = 892, value = 50 * G }, { id = 999, value = 1000 * G } } end
  AuctionIQ.Statements.Income = function() return { cogsTotal = 400 * G } end
  local ctx = { now = STUB.now, since = STUB.now - 7 * D, opts = {}, keepName = function() return true end }
  local list, total = AV.Professions(ctx)
  for _, x in ipairs(list) do out[x.name] = { sold = x.sold, profit = x.profit, held = x.held, margin = x.margin, days = x.daysToTurn, turns = x.turns } end
  out.totalHeld, out.totalProfit = total.held, total.profit
  local tv = AV.Turnover(ctx)
  out.turns, out.tdays = tv and tv.turns, tv and tv.days
  local rows, foot = AuctionIQ.LedgerUI.ViewDef("byprofession").rows(ctx)
  out.rows, out.foot = #rows, foot
  L.ProductPL, L.Inventory, L.Crafted, AuctionIQ.Statements.Income = oldPL, oldInv, oldCr, oldInc
  for k in pairs(w) do w[k] = nil end
  for k, v in pairs(keep) do w[k] = v end
  return out
end)()""")
check("by profession: what each scanned profession makes is filed under it", bp2.prof is not None)
check("inventory turnover: the average of the time frame's daily snapshots", bp2.avg == 200 * 10000 and bp2.n == 3)
al, ins = bp2["Alchemy"], bp2["Inscription"]
check("by profession: sales, profit and margin add up per profession", al.sold == 15 and al.profit == 300 * 10000 and abs(al.margin - 3 / 7) < 1e-9
      and ins.profit == -20 * 10000 and bp2.totalProfit == 280 * 10000)
check("by profession: crafted stock held, and days to turn it at its sales a day (200g over 100g a day = 2)",
      al.held == 200 * 10000 and abs(al.days - 2) < 1e-9 and abs(al.turns - 3.5) < 1e-9 and bp2.totalHeld == 250 * 10000)
check("inventory turnover: cost of what sold over the average inventory (400g / 200g = 2 turns, every 3.5 days)",
      abs(bp2.turns - 2) < 1e-9 and abs(bp2.tdays - 3.5) < 1e-9)
check("By profession: a row each, with the turnover in the footer", bp2.rows == 2 and "Inventory turned 2.0 times" in plain(bp2.foot))

# Companion app: a daily price history past the addon's 30 days ---------------------------------
import importlib.util, tempfile, sqlite3 as _sq
_spec = importlib.util.spec_from_file_location("companion", ROOT / "Companion" / "AuctionIQ_History" / "companion.py")
comp = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(comp)
# the game's own way of writing saved variables
SV = """
AuctionIQDB = {
["scans"] = {
[900] = {
["at"] = 1762000000,
["daily"] = {
{
20390, -- [1]
12000.5, -- [2]
2, -- [3]
}, -- [1]
{
20399, -- [1]
13000, -- [2]
1, -- [3]
}, -- [2]
},
["market"] = 13000,
},
["bad"] = "x",
},
["itemNames"] = {
[900] = "Flask of \\"Tests\\"",
},
["debug"] = { ["x"] = -1.5e-3, ["y"] = true, ["z"] = nil, },
}
OtherGlobal = nil
"""
g = comp.read_saved_variables(SV)
check("companion: reads the game's saved variables (strings with escapes, numbers, nested tables)",
      g["AuctionIQDB"]["itemNames"][900] == 'Flask of "Tests"' and g["AuctionIQDB"]["debug"]["x"] == -1.5e-3 and g["AuctionIQDB"]["debug"]["y"] is True
      and g["AuctionIQDB"]["scans"][900]["daily"][1][2] == 12000.5)
rows_sv = list(comp.daily_prices(g["AuctionIQDB"]))
check("companion: each item's days from the saved scans", rows_sv == [(900, 20390, 12000.5, 2), (900, 20399, 13000.0, 1)])
with tempfile.TemporaryDirectory() as _td:
    _td = Path(_td)
    retail = _td / "_retail_"
    for acct, text in (("ONE", SV), ("TWO", SV.replace("20390", "20250").replace("12000.5", "9000"))):
        (retail / "WTF" / "Account" / acct / "SavedVariables").mkdir(parents=True)
        (retail / "WTF" / "Account" / acct / "SavedVariables" / "AuctionIQ.lua").write_text(text)
    check("companion: finds every account's saved variables", [f.parent.parent.name for f in comp.saved_variables(retail)] == ["ONE", "TWO"])
    con = comp.open_db(_td / "h.sqlite")
    today = 20400
    for f in comp.saved_variables(retail):
        comp.merge(con, comp.daily_prices(comp.read_saved_variables(f.read_text())["AuctionIQDB"]), today=today)
    again = comp.merge(con, comp.daily_prices(g["AuctionIQDB"]), today=today)
    days_db = con.execute("SELECT day, price, scans FROM prices WHERE item = 900 ORDER BY day").fetchall()
    check("companion: the history keeps both accounts' days, and a second run changes nothing",
          days_db == [(20250, 9000.0, 2), (20390, 12000.5, 2), (20399, 13000.0, 1)])
    comp.merge(con, [(900, 20399, 13500.0, 3), (900, 20399, 1.0, 1), (900, today - 400, 5.0, 1)], today=today)
    check("companion: a day seen more often wins; days past a year are dropped",
          con.execute("SELECT price FROM prices WHERE item = 900 AND day = 20399").fetchone()[0] == 13500.0
          and con.execute("SELECT COUNT(*) FROM prices WHERE day <= ?", (today - 365,)).fetchone()[0] == 0)
    out_lua = _td / "History.lua"
    n_items = comp.write_history(con, out_lua, 180, today=today)
    comp.write_csv(con, _td / "p.csv")
    csv_lines = (_td / "p.csv").read_text().splitlines()
    check("companion: writes the last 180 days back for the game, and a CSV of everything",
          n_items == 1 and '[900]="' in out_lua.read_text() and csv_lines[0] == "item,date,price_gold,scans" and len(csv_lines) == 4)
    con.close()
    hist_src = out_lua.read_text()
L.execute(hist_src)
hs = L.eval("""(function()
  local H, Mk, out = AuctionIQ.History, AuctionIQ.Market, {}
  local keepNow = STUB.now
  STUB.now = 20400 * 86400 + 3600
  H.Clear()
  out.avail = H.Available()
  local pts = H.Points(900)
  out.n, out.first, out.last = #pts, pts[1][1], pts[#pts][2]
  -- today's scans: the history's days, and the scans' on top (a day in both takes the scans')
  AuctionIQ.db.scans[900] = { at = STUB.now, min = 14000, market = 14000, qty = 3, daily = { { 20399, 13900, 4 }, { 20400, 14000, 1 } } }
  local s = H.Series(900)
  out.sn, out.s399, out.sLast = #s, s[3][2], s[#s][2]
  STUB.prices["i:900"] = { formula_value = 14000, sold = 3 }
  AuctionIQ.Prices.ClearCache()
  local x = Mk.Item(900)
  out.span, out.hi, out.lo, out.change90, out.recent = x.span, x.hi, x.lo, x.change90, x.days
  out.chart = #AuctionIQ.MarketsUI.Chart(x).values
  AuctionIQ.db.scans[900], STUB.prices["i:900"] = nil, nil
  AuctionIQ_HistoryData = nil; H.Clear(); AuctionIQ.Prices.ClearCache()
  out.gone = H.Series(900) == nil
  STUB.now = keepNow
  return out
end)()""")
check("history: the companion's file loads in the game, the days within 180 of today", hs.avail and hs.n == 3 and hs.first == 20250 and hs.last == 13500)
check("history: an item's series is the history's days and today's scans, a day in both the scans'", hs.sn == 4 and hs.s399 == 13900 and hs.sLast == 14000)
check("history: Market trends charts all of it, with the high and low and the change over 90 days; the trend uses the last 30 days",
      hs.span == 151 and hs.hi == 14000 and hs.lo == 9000 and abs(hs.change90 - (14000 / 9000 - 1)) < 1e-9 and hs.recent == 3 and hs.chart == 4)
check("history: without the companion's file, just the scans", hs.gone)

# Capital allocation: where gold earns the most a day for the gold tied up ------------------------
cp = L.eval("""(function()
  local Cp, out, G = AuctionIQ.Capital, {}, 10000
  local AV, Sc = AuctionIQ.AnalyticsViews, AuctionIQ.Scan
  local oldS, oldD, oldM = AV.Scenarios, Sc.DailyUnits, GetMoney
  -- a craft: 10 crafts at 10g of reagents each, 5g profit a craft, 2 sell a day (5 days)
  AV.Scenarios = function() return { { id = 870, name = "Flask", char = "Ann", profit = 5 * G,
    suggest = { n = 10, scenarios = { expected = { cost = 100 * G, items = 10, each = 15 * G },
      slow = { cost = 100 * G, cash = 5 * 12 * G, stockValue = 5 * 12 * G } } } },
    -- a bigger profit at a worse return: ranked first by profit, second by return
    { id = 872, name = "Robe", char = "Ann", profit = 30 * G, suggest = { n = 2, scenarios = { expected = { cost = 200 * G, items = 2, each = 115 * G } } } },
    -- a craft with no sales rate isn't counted: there's no telling when the gold comes back
    { id = 871, name = "Odd", char = "Ann", profit = 5 * G, suggest = { n = 2, scenarios = { expected = { cost = 20 * G, items = 2 } } } } } end
  Sc.DailyUnits = function(id) return (id == 870 and 2) or (id == 872 and 0.2) or 0 end
  local byGain = Cp.Opportunities()
  out.order = { byGain[1].id, byGain[2] and byGain[2].id }
  local f = byGain[2]
  out.measures = { f.gain, f.cash, f.back, f.downside, byGain[1].downside == nil }
  Cp.StepRank(); out.rank = Cp.Rank()
  local byRate = Cp.Opportunities()
  out.rateOrder = { byRate[1].id, byRate[2].id }
  AV.Scenarios = function() return { { id = 870, name = "Flask", char = "Ann", profit = 5 * G,
    suggest = { n = 10, scenarios = { expected = { cost = 100 * G, items = 10, each = 15 * G } } } },
    { id = 871, name = "Odd", char = "Ann", profit = 5 * G, suggest = { n = 2, scenarios = { expected = { cost = 20 * G, items = 2 } } } } } end
  local list = Cp.Opportunities()
  out.n, out.first = #list, list[1] and list[1].kind
  out.craftRate, out.craftDays = list[1].rate, list[1].days
  -- 80g: 8 of the 10 crafts (10g each), 0 idle
  local plan = Cp.Allocate(list, 80 * G)
  out.craftTake, out.spent, out.idle, out.gain = list[1].take, plan.spent, plan.idle, plan.gain
  out.perDay = plan.perDay
  -- the view: your gold less 10% back, by default
  GetMoney = function() return 200 * G end
  local rows, foot = AuctionIQ.MarketsUI.VIEWS.capitalplan.rows({ now = STUB.now, keepName = function() return true end })
  out.rows, out.foot = #rows, foot
  out.rateFoot = foot
  Cp.StepRank(); out.rankBack = Cp.Rank()
  local _, foot2 = AuctionIQ.MarketsUI.VIEWS.capitalplan.rows({ now = STUB.now, keepName = function() return true end })
  out.gainFoot = foot2
  Cp.StepReserve(1); out.reserve = Cp.Reserve(); Cp.StepReserve(-1); out.back = Cp.Reserve()
  AV.Scenarios, Sc.DailyUnits, GetMoney = oldS, oldD, oldM
  return out
end)()""")
check("capital: ranked by expected profit by default (the 60g robes before the 50g flasks), by return when you pick it",
      list(cp.order.values()) == [872, 870] and cp.rank == "rate" and list(cp.rateOrder.values()) == [870, 872] and cp.rankBack == "gain")
check("capital: the common measures on a craft: profit, gold in, days until the gold is back, the slow case",
      cp.measures[1] == 50 * 10000 and cp.measures[2] == 100 * 10000 and abs(cp.measures[3] - (100 / 15) / 2) < 1e-9
      and cp.measures[4] == 20 * 10000 and cp.measures[5])
check("Capital allocation: the footer says which ranking", "Ranked by return" in plain(cp.rateFoot) and "Ranked by expected profit" in plain(cp.gainFoot))
fp = L.eval("""(function()
  local Cp, Sc, G = AuctionIQ.Capital, AuctionIQ.Scan, 10000
  local oldB, oldD = Sc.BuyOrCraft, Sc.DailyUnits
  Sc.BuyOrCraft = function(r) return r.item == 873 and { buy = 10 * G, resell = 14 * G, flip = 4 * G } or nil end
  Sc.DailyUnits = function(id) return id == 873 and 1 or 0 end
  -- 3 at 10g, 2 at 13g, then 15g (over the 14g it relists for): buy 5
  AuctionIQ.Depth.Remember(873, { { price = 10 * G, qty = 3 }, { price = 13 * G, qty = 2 }, { price = 15 * G, qty = 10 } })
  local o = Cp.Flip(873, { item = 873, name = "Gem" })
  local none = Cp.Flip(874, { item = 874 })
  AuctionIQ.Depth.Forget(873)
  Sc.BuyOrCraft, Sc.DailyUnits = oldB, oldD
  return { o.kind, o.units, o.cost, o.profit, o.days, o.back, o.downside, none == nil, o.against }
end)()""")
check("capital: buy and relist takes the listings under its resale value (5 of them), on the same measures",
      fp[1] == "flip" and fp[2] == 5 and fp[3] == 56 * 10000 and fp[4] == 14 * 5 * 10000 - 56 * 10000 and fp[5] == 5
      and abs(fp[6] - 4) < 1e-9 and abs(fp[7] - (14 * 0.9 * 5 - 56) * 10000) < 1e-6 and fp[8] and "not buying" in fp[9])
st = L.eval("""(function()
  local Cp, G = AuctionIQ.Capital, 10000
  local oldF, oldD = AuctionIQ.Flow.Weekly, AuctionIQ.Scan.DailyUnits
  AuctionIQ.Flow.Weekly = function(id) return id == 875 and { verdict = "faster", made = 80, weeks = { 1, 2, 3, 4, 5, 6, 7, 8 }, stockNow = 40 }
    or { verdict = "even", made = 8, weeks = { 1 }, stockNow = 0 } end
  AuctionIQ.Scan.DailyUnits = function(id) return id == 875 and 2 or 0 end
  -- 10 a week made at 4g of reagents an item; 40 held at 2 a day is 20 days; 1% a day carry
  local x = { id = 875, name = "Ink", profit = 3 * G, suggest = { n = 5, scenarios = { expected = { cost = 20 * G, items = 5 } } } }
  local o = Cp.Stop(x)
  local none = Cp.Stop({ id = 876, name = "Even", profit = G, suggest = { n = 1, scenarios = { expected = { cost = G, items = 1 } } } })
  AuctionIQ.Flow.Weekly, AuctionIQ.Scan.DailyUnits = oldF, oldD
  return { o.kind, o.freed, o.profit, o.cash, o.downside, none == nil, o.against }
end)()""")
check("capital: stop making something made faster than it sells frees a week's reagents and avoids their carry",
      st[1] == "stop" and st[2] == 40 * 10000 and abs(st[3] - 40 * 10000 * 0.01 * 20) < 1e-6 and st[4] == 0
      and st[5] == -30 * 10000 and st[6] and "making 10 this week" in st[7])
check("capital: only crafts with a sales rate count, at gold a day per gold in",
      cp.n == 1 and cp.first == "craft" and abs(cp.craftRate - 0.1) < 1e-9 and cp.craftDays == 5)
check("capital: the gold goes in whole crafts at a time", cp.craftTake == 8 and cp.spent == 80 * 10000 and cp.idle == 0
      and cp.gain == 40 * 10000 and abs(cp.perDay - 40 / 5 * 10000) < 1e-6)
check("Capital allocation: a row each, and a footer with the gold in, the profit and what's idle", cp.rows == 1 and "keeping 10% back" in plain(cp.foot) and "idle" in plain(cp.foot))
check("Capital allocation: the reserve steps 10% -> 25% and back", abs(cp.reserve - 0.25) < 1e-9 and abs(cp.back - 0.1) < 1e-9)

# Math engine: probability helpers, Bayesian sell-through, expected value -----------------------
P = AuctionIQ.Prob
check("prob: Beta CDF matches known values", abs(P.BetaCDF(0.5, 2, 2) - 0.5) < 1e-9 and abs(P.BetaCDF(0.3, 1, 1) - 0.3) < 1e-9
      and abs(P.BetaCDF(0.8, 9, 3) - 0.6174015488) < 1e-8)
check("prob: Poisson quantile (2 a day for 7 days at 90% is 19)", P.PoissonQuantile(14, 0.9) == 19 and P.PoissonQuantile(0, 0.9) == 0
      and P.PoissonQuantile(1, 0.5) == 1)
check("prob: big means use the normal approximation", abs(P.PoissonQuantile(10000, 0.9) - 10128) <= 1 and abs(P.NormInv(0.975) - 1.95996) < 1e-4)
# sell-through counts days of evidence, not units: a stack sells or expires together
run("""STUB.stKeep = { TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"], TradeSkillMasterDB["r@Emerald Dream@internalData@csvExpired"] }
function STUB.setST(sales, expired)
  local s, e = { "itemString,stackSize,quantity,price,otherPlayer,player,time,source" }, { "itemString,stackSize,quantity,player,time" }
  for _, r in ipairs(sales) do s[#s + 1] = string.format("i:%d,1,%d,1000,Buyer,Courtizy,%d,%s", r[1], r[2], r[3], r[4] or "Auction") end
  for _, r in ipairs(expired) do e[#e + 1] = string.format("i:%d,1,%d,Courtizy,%d", r[1], r[2], r[3]) end
  TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"] = table.concat(s, "\\n")
  TradeSkillMasterDB["r@Emerald Dream@internalData@csvExpired"] = table.concat(e, "\\n")
  AuctionIQ.Ledger.ClearStats()
end
function STUB.st(id) local a, b, d = AuctionIQ.Ledger.SellThrough(id); return { a, b, d.sold, d.expired, d.days } end""")
t0 = "math.floor(STUB.now / 86400) * 86400 - 5 * 86400 + 3600"
run(f"STUB.setST({{}}, {{ {{ 950, 20, {t0} }} }})")
one = list(L.eval("STUB.st(950)").values())
bel = L.eval("AuctionIQ.Prob.SellThrough(select(1, AuctionIQ.Ledger.SellThrough(950)), select(2, AuctionIQ.Ledger.SellThrough(950)), 0.5)")
old = L.eval("AuctionIQ.Prob.SellThrough(0, 20, 0.5)")
check("sell-through: one expired stack of 20 is one day against the item, not 20 failures",
      one[0] == 0 and abs(one[1] - 1) < 1e-12 and one[3] == 20 and one[4] == 1
      and abs(bel.mean - 2 / 5) < 1e-9 and old.mean < 0.1 and old.pDown > 0.99 and bel.pDown < 0.7)
run(f"STUB.setST({{}}, {{ {{ 950, 1, {t0} }} }})")
check("sell-through: so one expired stack weighs the same as one expired unit", list(L.eval("STUB.st(950)").values())[:2] == one[:2])
# the per-item stats are kept until a record they counted ages out of the 30 days, then rebuilt
edge = "STUB.now - 30 * 86400 + 3600"
run(f"STUB.setST({{ {{ 951, 1, {edge} }} }}, {{}})")
inside = list(L.eval("STUB.st(951)").values())
run("STUB.now = STUB.now + 2 * 3600")
outside = list(L.eval("STUB.st(951)").values())
run("STUB.now = STUB.now - 2 * 3600; AuctionIQ.Ledger.ClearStats()")
check("sell-through: a sale counts while it's in the last 30 days, and stops counting once it ages out, with no reload",
      inside[2] == 1 and outside[2] == 0)
# built a few milliseconds at a time (login's warm-up), the stats come out the same as in one go
stepped = L.eval(f"""(function()
  local sales = {{}}
  for i = 1, 3000 do sales[i] = {{ 900 + i % 7, 1 + i % 3, {t0} - (i % 40) * 86400 }} end
  local exp = {{}}
  for i = 1, 1500 do exp[i] = {{ 900 + i % 5, 1, {t0} - (i % 35) * 86400 }} end
  STUB.setST(sales, exp)
  local keep, tick = debugprofilestop, 0
  debugprofilestop = function() tick = tick + 1; return tick end
  local job, steps, built = AuctionIQ.Ledger.StatsJob(), 0, nil
  while not built and steps < 10000 do steps = steps + 1; built = job.step(0.5) end
  debugprofilestop = keep
  local a = {{}}
  for id = 900, 906 do a[#a + 1] = table.concat(STUB.st(id), ",") .. "," .. AuctionIQ.Ledger.NumExpires(id) end
  AuctionIQ.Ledger.ClearStats()
  local b = {{}}
  for id = 900, 906 do b[#b + 1] = table.concat(STUB.st(id), ",") .. "," .. AuctionIQ.Ledger.NumExpires(id) end
  return {{ steps = steps, same = table.concat(a, ";") == table.concat(b, ";"), sample = a[1] }}
end)()""")
check("sell-through: the stats built in small steps match the stats built in one go",
      stepped.steps > 3 and stepped.same)
# when each item sells: kept between asks, rebuilt as the window moves, the same built in steps
st = L.eval(f"""(function()
  local sales = {{}}
  for i = 1, 3000 do sales[i] = {{ 900 + i % 7, 1 + i % 3, {t0} - (i % 40) * 86400 - (i % 24) * 3600 }} end
  sales[#sales + 1] = {{ 960, 4, STUB.now - 30 * 86400 + 3600 }}
  STUB.setST(sales, {{}})
  local L, out = AuctionIQ.Ledger, {{}}
  local function sig(list)
    local t = {{}}
    for _, e in ipairs(list) do t[#t + 1] = e.id .. ":" .. e.sold .. ":" .. e.bestHour .. ":" .. e.bestDay end
    table.sort(t); return table.concat(t, ",")
  end
  local function find(list, id) for _, e in ipairs(list) do if e.id == id then return e end end end
  local a = L.SaleTimes(STUB.now - 30 * 86400)
  out.kept = L.SaleTimes(STUB.now - 30 * 86400) == a
  out.edgeIn = find(a, 960) and find(a, 960).sold
  local keep, tick = debugprofilestop, 0
  debugprofilestop = function() tick = tick + 1; return tick end
  L.ClearStats()
  local job, steps, built = L.SaleTimesJob(STUB.now - 30 * 86400), 0, nil
  while not built and steps < 10000 do steps = steps + 1; built = job.step(0.5) end
  debugprofilestop = keep
  out.steps, out.same = steps, sig(built) == sig(a)
  STUB.now = STUB.now + 2 * 3600
  out.edgeOut = find(L.SaleTimes(STUB.now - 30 * 86400), 960) == nil
  STUB.now = STUB.now - 2 * 3600
  -- stock targets read the last two weeks; a sale leaves them once it's older
  sales = {{ {{ 961, 6, STUB.now - 14 * 86400 + 3600 }}, {{ 961, 2, STUB.now - 86400 }} }}
  STUB.setST(sales, {{}})
  AuctionIQ.Par.Clear()
  out.parIn = AuctionIQ.Par.Weekly(STUB.now)[961]
  out.parOut = AuctionIQ.Par.Weekly(STUB.now + 2 * 3600)[961]
  AuctionIQ.Par.Clear()
  return out
end)()""")
check("sale times: asked again, the same answer comes back without a rebuild", st.kept)
check("sale times: built in small steps it matches the one-go answer", st.steps > 3 and st.same)
check("sale times: a sale in the 30 days counts, and drops out once it's older, with no reload", st.edgeIn == 4 and st.edgeOut)
check("stock targets: two weeks' sales count half a week each, and a sale drops out once it's over two weeks old",
      st.parIn == 4 and st.parOut == 1)
# property: a day's sales and expiries, split into any number of rows, give the same belief
bad = L.eval(f"""(function()
  math.randomseed(23)
  local bad = 0
  for trial = 1, 200 do
    local days, rows1, rowsN, rowsE1, rowsEN = math.random(1, 12), {{}}, {{}}, {{}}, {{}}
    for d = 1, days do
      local t = {t0} - d * 86400
      local q, x = math.random(0, 30), math.random(0, 30)
      if q > 0 then
        rows1[#rows1 + 1] = {{ 951, q, t }}
        local left = q
        while left > 0 do local k = math.random(1, left); rowsN[#rowsN + 1] = {{ 951, k, t + math.random(0, 3000) }}; left = left - k end
      end
      if x > 0 then
        rowsE1[#rowsE1 + 1] = {{ 951, x, t + 4000 }}
        local left = x
        while left > 0 do local k = math.random(1, left); rowsEN[#rowsEN + 1] = {{ 951, k, t + 4000 + math.random(0, 3000) }}; left = left - k end
      end
    end
    STUB.setST(rows1, rowsE1); local a = STUB.st(951)
    STUB.setST(rowsN, rowsEN); local b = STUB.st(951)
    if math.abs(a[1] - b[1]) > 1e-9 or math.abs(a[2] - b[2]) > 1e-9 or a[1] + a[2] > 30 + 1e-9 then bad = bad + 1 end
  end
  return bad
end)()""")
check("sell-through (200 seeded ledgers): splitting a day's stacks into any number of rows doesn't move the belief, and it never counts more than 30 days", bad == 0)
run(f"STUB.setST({{ {{ 952, 6, {t0} }}, {{ 952, 50, {t0} + 60, 'Vendor' }} }}, {{ {{ 952, 2, {t0} + 86400 }} }})")
v = list(L.eval("STUB.st(952)").values())
check("sell-through: only auction sales count as posts that sold (a vendor sale was never listed)",
      v[2] == 6 and v[3] == 2 and v[4] == 2 and abs(v[0] - 2 * 6 / 8) < 1e-12 and abs(v[1] - 2 * 2 / 8) < 1e-12)
run(f"STUB.rows = {{}}; for d = 1, 20 do STUB.rows[d] = {{ 953, 3, {t0} - d * 86400 }} end; STUB.setST(STUB.rows, {{}})")
lf3 = L.eval("AuctionIQ.Groups.Learn(953)")
check("sell-through: Learn says what it rests on: units and the days they came on", lf3[0] > 1 and "60 sold, 0 expired over 20 days" in lf3[1])
run("""TradeSkillMasterDB["r@Emerald Dream@internalData@csvSales"], TradeSkillMasterDB["r@Emerald Dream@internalData@csvExpired"] = STUB.stKeep[1], STUB.stKeep[2]
AuctionIQ.Ledger.ClearStats()""")
st = P.SellThrough(16, 4, 0.5)
check("prob: sell-through belief", abs(st.mean - 18 / 24) < 1e-9 and st.n == 20 and 0 < st.pUp < 1 and st.pDown < 0.01)
run("""
STUB.sellThrough = {}
AuctionIQ.Ledger.SellThrough = function(id) local t = STUB.sellThrough[id]; if t then return t[1], t[2] end return 0, 0 end
STUB.sellThrough[901] = { 40, 2 }; STUB.sellThrough[902] = { 3, 1 }; STUB.sellThrough[903] = { 2, 30 }; STUB.sellThrough[904] = { 1, 1 }
""")
f901, f902, f903, f904 = (AuctionIQ.Groups.Learn(i) for i in (901, 902, 903, 904))
check("learn: a strong record raises the price, by up to 5%", 1.03 <= f901[0] <= 1.05 and "sure" in f901[1])
check("learn: four posts are not enough to move it", f902 == 1 and f904 == 1)
check("learn: mostly expiring cuts it, by up to 10%", 0.9 <= f903[0] <= 0.93)
run("""
STUB.items[905] = STUB.items[905] or {}
local gi = C_Item.GetItemInfo
C_Item.GetItemInfo = function(id) if id == 905 then return "Thing", "link", 3, 1, 1, "", "", 20, "", 0, 400000 end return gi and gi(id) end
STUB.sellThrough[905] = { 5, 15 }
""")
ev, d = AuctionIQ.Expect.Value(905, 1000000, 24)
# p = (4*0.5 + 5) / (4 + 20) = 7/24; deposit 15% of 40g for 24h = 12g a listing
p_ = 7 / 24
want = 950000 - 120000 * (1 - p_) / p_ - 950000 * 0.01 * (24 / (24 * p_))
check("expect: value = price after cut, less lost deposits and carrying", abs(ev - want) < 1 and abs(d.p - p_) < 1e-9 and abs(d.days - 1 / p_) < 1e-9)
check("expect: no sale rate means just the cut", AuctionIQ.Expect.Value(906, 1000000)[0] == 950000)
check("expect: carrying cost is a setting", AuctionIQ.Settings.Model("carry")[1] == "1.00%" and AuctionIQ.Settings.Model("carry", 2)[1] == "1.50%")
run("AuctionIQ.Settings.Model('carry', -2)")
lines = [plain(l[1]) for l in AuctionIQ.AdvisorUI.ExpectLines(d).values()]
check("expect: the advisor hover shows each step", any("Deposits lost" in x for x in lines) and any("Gold tied up" in x for x in lines) and lines[-1] == "Expected each")
check("failed auctions: deposits lost", AuctionIQ.Expect.LostDeposit(905, 3) == 360000)
run("STUB.sellThrough = {}")

# One theme across the addon: every window's main action is the filled button, and the main blocks
# carry the accent line or a shaded card
check("theme: T.Card gives a shaded card with an accent line", L.eval("select(2, AuctionIQ.Theme.Card(CreateFrame('Frame'), 0, 0, 10, 10, true)) ~= nil"))
check("theme: T.Primary fills a button", L.eval("type(AuctionIQ.Theme.Primary(AuctionIQ.Theme.Button(CreateFrame('Frame'), 'x2', 10, 10)).aiqFill) == 'table'"))
# a light theme colour (Priest white, Rogue yellow, Monk jade) gets a dark label on its fill, not white on white
check("theme: white label on a dark accent", L.eval("AuctionIQ.Theme.OnAccent({ 0.25, 0.78, 0.92 })[1] == 1"))
check("theme: dark label on Priest white", L.eval("AuctionIQ.Theme.OnAccent({ 1, 1, 1 })[1] < 0.2"))
check("theme: dark label on Rogue yellow", L.eval("AuctionIQ.Theme.OnAccent({ 1, 0.96, 0.41 })[1] < 0.2"))
check("theme: white label on Hunter green", L.eval("AuctionIQ.Theme.OnAccent({ 0.67, 0.83, 0.45 })[1] == 1"))
run("""local T = AuctionIQ.Theme
STUB.saveAccent = T.accent; T.accent = { 1, 1, 1 }
STUB.prim = T.Primary(T.Button(CreateFrame('Frame'), 'Craft', 100, 20))
T.accent = STUB.saveAccent""")
check("theme: a Primary button on Priest white has a dark label", L.eval("STUB.prim.text.color[1] < 0.2"))
# built on a dark accent, then the theme turns Priest white (ElvUI's colour arriving after the window): it repaints
run("""local T = AuctionIQ.Theme
STUB.prim2 = T.Primary(T.Button(CreateFrame('Frame'), 'Scan', 100, 20))
STUB.saveThemeHex = T.ThemeHex; T.ThemeHex = function() return 'ffffff', 'toxiui' end
T.Use(T.palette)""")
check("theme: a filled button repaints its label when the accent turns white", L.eval("STUB.prim2.text.color[1] < 0.2"))
run("AuctionIQ.Theme.ThemeHex = STUB.saveThemeHex; AuctionIQ.Theme.Use(AuctionIQ.Theme.palette)")
check("theme: and back to white on the blue accent", L.eval("STUB.prim2.text.color[1] == 1"))
# the Craft button fills like a cast bar while a batch crafts, and counts the batch
run("""local T = AuctionIQ.Theme
STUB.cb = T.Primary(T.Button(CreateFrame('Frame'), 'CRAFT 2', 102, 28)); STUB.cb.label = 'Craft 2'
STUB.cbDone = false
T.CraftProgress(STUB.cb, 2, function() STUB.cbDone = true end)
STUB.castStart = STUB.gametime
UnitCastingInfo = function() return 'Craft', '', 0, STUB.castStart * 1000, (STUB.castStart + 2) * 1000 end
STUB.cbFire = nil""")
check("craft progress: the label counts the batch", L.eval("STUB.cb.text:GetText() == 'Crafting 1 / 2'"))
run("STUB.Fire('UNIT_SPELLCAST_START', 'player', 'Cast-1', 5); STUB.gametime = STUB.gametime + 1; AuctionIQ.Theme.CraftTick()")
check("craft progress: half a cast of two fills a quarter", L.eval("STUB.cb.aiqShade.shown and STUB.cb.aiqShade.w == 75"))
run("STUB.Fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 5)")
check("craft progress: the second craft counts on", L.eval("STUB.cb.text:GetText() == 'Crafting 2 / 2' and not STUB.cbDone"))
run("STUB.castStart = STUB.gametime; STUB.Fire('UNIT_SPELLCAST_START', 'player', 'Cast-2', 5); STUB.Fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-2', 5)")
check("craft progress: done after the batch, label back", L.eval("STUB.cbDone and STUB.cb.text:GetText() == 'CRAFT 2' and not STUB.cb.aiqShade.shown and not AuctionIQ.Theme.Crafting(STUB.cb)"))
run("UnitCastingInfo = nil")

# Accounting statements
St = AuctionIQ.Statements
inc = St.Income(0, L.eval("time()") + 1)
check("statements: net sales = auction sales less the 5% cut, plus other sales", abs(inc.net - (inc.auction * 0.95 + inc.other)) < 1)
check("statements: net income = gross profit - deposits - expenses + other income",
      abs(inc.netIncome - (inc.net - inc.cogsTotal - inc.deposits - inc.expenseTotal + inc.income)) < 1)
bal = St.Balance()
check("statements: assets = gold + inventory, and inventory is never above market less the cut",
      abs(bal.assets - (bal.gold + bal.inventory)) < 1 and bal.inventory <= bal.market * 0.95 + 1)
v = St.Value(L.eval("{ id = 1, unit = 1000 }"), L.eval("{ crafted = {}, index = {} }"), 0)
check("statements: an item with no cost is carried at net realizable value", v.how == "gathered" and abs(v.book - v.nrv) < 1e-6)
cf = St.Cash(0, L.eval("time()") + 1)
check("statements: unclassified = change in gold less what the ledger classifies",
      cf.change is None or abs(cf.unclassified - (cf.change - cf.classified)) < 1)
run("AuctionIQ.UI.Page('ledger', 'statement')")
srows = list(LUI.Rows("statement", L.eval("{}"))[0].values())
check("statements: the Income Statement keeps its own order, ending on Net income",
      len(srows) > 8 and "Net income" in plain(srows[-1].cells[1]) and "REVENUE" in plain(srows[0].cells[1]))
check("statements: a line opens its transactions", any(r.go is not None and r.go[2] == "sales" for r in srows))
check("statements: the period steps from This week", St.SetPeriod("week") == "week" and St.Step(1) == "lastweek" and St.SetPeriod("week") == "week")
brows = [plain(r.cells[1]) for r in LUI.Rows("balance", L.eval("{}"))[0].values()]
check("statements: the Balance Sheet carries the market value as a memo", any("Memo: inventory at market value" in x for x in brows) and any("Net worth" in x for x in brows))
check("Balance Sheet: inventory split by how fast it becomes gold adds up to inventory",
      abs(bal.liquid.week + bal.liquid.slow + bal.liquid.dead - bal.inventory) < 1)
check("Balance Sheet: speed buckets from your own sales", St.Speed(5, 30) == "week" and St.Speed(20, 30) == "slow" and St.Speed(50, 30) == "dead" and St.Speed(3, 0) == "dead")
check("Balance Sheet: free gold is gold less what the queue still has to buy", abs(bal.freeGold - (bal.gold - bal.committed)) < 1
      and any("Free gold" in x for x in brows) and any("Sells within a week" in x for x in brows))
br = St.Bridge(0, L.eval("time()") + 1)
check("Balance Sheet: the net worth bridge adds up, opening to closing",
      br is None or abs(br.opening + br.netIncome + br.unclassified + br.prices - br.closing) < 1)
crows = [plain(r.cells[1]) for r in LUI.Rows("cashflow", L.eval("{}"))[0].values()]
check("statements: the biggest item is named when it carries a quarter or more of inventory", (bal.top is None) or (bal.top.worth / max(bal.inventory, 1) < 0.25) or any("Largest:" in x for x in brows))
check("statements: Cash Flow runs opening gold to closing gold, with unclassified movement", crows[0] == "Opening gold" and crows[-1] == "Closing gold" and any("Unclassified gold movement" in x for x in crows))
# reconcile: opening, the classified lines and the unclassified rest add up to closing; each line
# opens its transactions on the statement's own period
rc = L.eval("""(function()
  local St, now = AuctionIQ.Statements, STUB.now
  St.SetPeriod("lastweek")
  local from, to = St.Range(nil, now)
  local c = St.Cash(from, to)
  local rows = AuctionIQ.LedgerUI.Rows("cashflow", { now = now })
  local buy
  for _, r in ipairs(rows) do if r.go and r.go[2] == "purchases" then buy = r end end
  local out = { ok = c.opening and c.closing and math.abs(c.opening + c.classified + c.unclassified - c.closing) < 1,
    change = c.change, from = from, to = to, win = buy and buy.window }
  St.SetPeriod("week")
  return out
end)()""")
check("Cash Flow: opening gold plus classified plus unclassified is closing gold, and the change is shown",
      rc.ok and any("Change in gold" in x for x in crows))
check("Cash Flow: a closed period's line opens its transactions on that period, through its last second",
      rc.win is not None and rc.win["from"] == rc["from"] and rc.win.to == rc.to + 1)
ck = L.eval("""(function()
  AuctionIQ.Statements.SetPeriod("lastweek")
  AuctionIQ.UI.Page("ledger", "cashflow")
  for _, r in ipairs(AuctionIQ.UI.Pages().ledger.rows) do
    local g = rawget(r.hit, "go")
    if type(g) == "table" and g[2] == "purchases" then r.hit.scripts.OnClick(r.hit); break end
  end
  local w = AuctionIQ.LedgerUI.Window()
  local out = { view = AuctionIQ.LedgerUI.View(), label = w and w.label }
  AuctionIQ.Statements.SetPeriod("week"); AuctionIQ.LedgerUI.Set({ window = false })
  return out
end)()""")
check("Cash Flow: clicking Purchases opens the purchases of that period", ck.view == "purchases" and ck.label == "Last week")

run("AuctionIQ.UI.Page('ledger', 'statement')")
check("Statements: the three statements, Product P&L, Inventory and Performance", [plain(b.text.t) for b in L.eval("AuctionIQ.UI.Pages().ledger.nav").values() if b.shown] == ["Income Statement", "Balance Sheet", "Cash Flow", "Product P&L", "Inventory", "Performance"])
run("AuctionIQ.UI.Page('ledger', 'holdings')")
run("AuctionIQ.UI.Page('ledger', 'inventory')")
check("Inventory: one view under Statements, what you hold against what it cost", LUI.Group() == "Statements" and LUI.View() == "inventory")
ir = list(LUI.Rows("inventory", L.eval("{}"))[0].values())
check("Inventory: hovering Held shows where it is", len(ir) > 0 and plain(ir[0].cellTip(2)[1][1]) == "Where it is")
run("Enum.CraftingOrderReagentSource = { Any = 0, Customer = 1, Crafter = 2, None = 3 }")
fo = AuctionIQ.Orders.FromOrder(L.eval("""{ orderID = 5, spellID = 10, tipAmount = 100, reagents = {
  { source = 0, reagentInfo = { reagent = { itemID = 201 }, dataSlotIndex = 1, quantity = 2 } },
  { source = 2, reagentInfo = { reagent = { itemID = 202 }, dataSlotIndex = 2, quantity = 3 } } } }"""))
check("orders: only reagents the customer gives come off your cost, not ones the crafter must bring",
      fo.providedSlots[1] == 2 and fo.providedSlots[2] is None and len(list(fo.provided.values())) == 1)
# Reports > Performance: the headline, eight weeks of profit and what drove the change
PF = AuctionIQ.Performance
run("AuctionIQ.UI.Page('ledger', 'overview')")
check("Performance: a page under Statements, beside the nav", LUI.Group() == "Statements" and L.eval("AuctionIQ.UI.Pages().perf:IsShown()") is True
      and L.eval("AuctionIQ.UI.Pages().ledger.body:IsShown()") is False)
pr = PF.Refresh(L.eval("STUB.now"))
wk = list(pr.weekly.values())
check("Performance: eight weekly bars, only the current week partial", len(wk) == 8 and wk[-1].partial and not any(w.partial for w in wk[:-1]))
cmp = pr.compare
tot = sum(x.change for x in cmp.list.values())
check("Performance: the contributors add up to the change in net income", abs(tot - cmp.change) < 1)
for p_ in ["week", "lastweek", "30"]:
    c_ = PF.Compare(None, p_, L.eval("STUB.now"))
    check(f"Performance ({p_}): every item's price, volume and cost add up to its change",
          all(abs(x.price + x.volume + x.cost - x.change) < 1 for x in c_.list.values() if x.kind == "item"))
w = PF.Windows("week", L.eval("STUB.now"))
check("Performance: this week so far is compared with the same point last week", (w["to"] - w["from"]) == (w.pto - w.pfrom) and w.pto <= w["from"])
a_, b_, c3 = PF.Headline(cmp)
check("Performance: the headline says the period, the change and what drove it", "so far" in plain(a_) and "against the same point last week" in plain(b_) and len(plain(c3)) > 10)
c30 = PF.Compare(None, "30", L.eval("STUB.now"))
big = next((x for x in c30.list.values() if x.kind == "item"), None)
if big is not None:
    PF.Open(big, c30)
    dr = list(LUI.Rows("drivers", L.eval("{ focus = AuctionIQ.LedgerUI.Focus() }"))[0].values())
    check("Performance: a driver bar opens that item's Profit drivers on the same windows", LUI.View() == "drivers" and LUI.Group() == "Statements"
          and len(dr) == 1 and dr[0].id == big.id and abs(dr[0].sort[4] - big.change) < 1)
else:
    check("Performance: the stub sold something in the last 60 days", False)
# a contributor that isn't an item opens its transaction list on the same period and character
lw = PF.Compare(None, "lastweek", L.eval("STUB.now"))
run("AuctionIQ.LedgerUI.Set({ char = 'Me' })")
PF.Open(L.eval("{ kind = 'expense', view = 'expense' }"), lw)
win = L.eval("AuctionIQ.LedgerUI.Window()")
inside = L.eval("""(function()
  local w, n, out = AuctionIQ.LedgerUI.Window(), 0, 0
  for _, r in ipairs(AuctionIQ.Ledger.ByTime('Sales')) do
    n = n + 1
    if r.time < w.from or r.time >= w.to then out = out + 1 end
  end
  local rows = AuctionIQ.LedgerUI.Rows('sales', { window = w })
  local all = AuctionIQ.LedgerUI.Rows('sales', {})
  return { n = n, out = out, kept = #rows, all = #all }
end)()""")
check("Performance: a contributor's transaction list opens on the same period and keeps the character",
      LUI.View() == "expense" and win is not None and win["from"] == lw.w["from"] and win.to == lw.w.to and plain(win.label) == plain(lw.w.label)
      and LUI.Char() == "Me")
check("Performance: a handed-over period keeps only the records inside it", inside.out > 0 and inside.kept < inside.all and inside.kept <= inside.n - inside.out)
run("AuctionIQ.UI.Refresh()")
pb = L.eval("AuctionIQ.UI.Pages().ledger.timeButton.text:GetText()")
check("Performance: the time frame button names the handed-over period", plain(pb) == plain(lw.w.label))
run("AuctionIQ.LedgerUI.Set({ days = 30 })")
check("Performance: picking a time frame drops the handed-over period", L.eval("AuctionIQ.LedgerUI.Window()") is None)
run("AuctionIQ.LedgerUI.Set({ char = false })")
cap = PF.Capital(None, L.eval("STUB.now"))
check("Performance: capital tied up is the slow stock's share of all stock", cap.total > 0 and 0 <= cap.slow <= cap.total and abs(cap.share - cap.slow / cap.total) < 1e-9)
fl = list(PF.Forecasts(L.eval("STUB.now")).values())
check("Performance: only batches a week old (or sold out) are checked, each in or out of range", all(f.inRange in (True, False) for f in fl))
check("Performance: the forecast line says how many were checked", plain(PF.ForecastText(PF.Forecasts(L.eval("STUB.now")))).startswith("Forecasts: "))
PF.ToggleScatter()
pr2 = PF.Refresh(L.eval("STUB.now"))
check("Performance: the forecast chart takes chart 2's place, one dot per checked batch",
      L.eval("AuctionIQ.UI.Pages().perf.sTitle").shown is not False and len([d for d in L.eval("AuctionIQ.UI.Pages().perf.dots").values() if d.shown]) == len(fl))
_before = len(audit_all)
audit("performance forecast chart")
# only this page's problems: other windows the earlier tests left open are audited on their own
audit_all[_before:] = [a for a in audit_all[_before:] if "This week so far" in a or "Forecast" in a]
PF.ToggleScatter()
# the profit waterfall: the change split by cause, stepping from the period before to this one
PF.ToggleCauses()
pr3 = PF.Refresh(L.eval("STUB.now"))
wf = pr3.waterfall
steps = list(wf.steps.values())
check("Performance by cause: six steps from the profit before to the profit now, adding up exactly",
      len(steps) == 6 and abs(wf.start - pr3.compare.prior) < 1e-6 and abs(steps[-1].to - pr3.compare.profit) < 1e-6
      and abs(sum(st.change for st in steps) - pr3.compare.change) < 1e-6
      and [st.label for st in steps] == ["Volume", "Sale price", "Input cost", "Fees and deposits", "Other income", "Unexplained"])
check("Performance by cause: the chart says so and each step is drawn",
      plain(L.eval("AuctionIQ.UI.Pages().perf.dTitle:GetText()")) == "Why profit changed"
      and len([h for h in L.eval("AuctionIQ.UI.Pages().perf.drivers").values() if h.shown is not False]) == 6)
_before = len(audit_all)
audit("performance waterfall")
audit_all[_before:] = [a for a in audit_all[_before:] if "This week so far" in a or "Why profit" in a]
PF.ToggleCauses()
PF.Refresh(L.eval("STUB.now"))
PF.OpenWeek(wk[-2])
check("Performance: a week's bar opens that week's Income Statement", LUI.View() == "statement" and AuctionIQ.Statements.Period() == "custom"
      and abs(AuctionIQ.Statements.Income(wk[-2]["from"], wk[-2].to - 1).netIncome - wk[-2].profit) < 1)
AuctionIQ.Statements.SetPeriod("week")
run("AuctionIQ.UI.Page('ledger', 'overview')")
lt = ir[0].cellTip(7)
check("Inventory: Last sold sits before Days of stock, with the sales rate on hover",
      [c[1] for c in L.eval("AuctionIQ.LedgerUI.ViewDef('inventory').cols").values()][-2:] == ["Last sold", "Days of stock"]
      and plain(lt[1][1]) == "Last sold" and any(plain(x[1]) == "Sold in 30 days" for x in lt.values() if x[1]))
for a in sorted(set(audit_all)):
    print("LAYOUT " + a)
check("layout: nothing spills out of its panel or gets cut off", len(set(audit_all)) == 0)

px = L.eval("""(function()
  local W = AuctionIQ.Window
  local oldP, oldE = GetPhysicalScreenSize, UIParent.GetEffectiveScale
  GetPhysicalScreenSize = function() return 2560, 1440 end
  UIParent.GetEffectiveScale = function() return 0.71 end
  local k1 = W.PixelScale() * 0.71 * 1440 / 768          -- pixels per unit: the nearest whole number
  UIParent.GetEffectiveScale = function() return 768 / 1440 end
  local k2 = W.PixelScale()                              -- ElvUI pixel-perfect: no change
  local f = { pt = { "TOPLEFT", UIParent, "BOTTOMLEFT", 100, 500 } }
  function f:GetLeft() return self.pt[4] + 0.3 end
  function f:GetTop() return self.pt[5] - 0.4 end
  function f:GetEffectiveScale() return 768 / 1440 end
  function f:GetPoint() return unpack(self.pt) end
  function f:SetPoint(p, r, rp, x, y) self.pt = { p, r, rp, x, y } end
  W.Snap(f)
  local l, t = f:GetLeft(), f:GetTop()
  GetPhysicalScreenSize, UIParent.GetEffectiveScale = oldP, oldE
  return { k1 = k1, k2 = k2, l = l, t = t }
end)()""")
check("pixel-perfect: a window's unit is a whole number of screen pixels; on ElvUI's pixel scale nothing changes",
      abs(px.k1 - 1) < 1e-9 and abs(px.k2 - 1) < 1e-9)
check("pixel-perfect: a window's corner is nudged onto a whole pixel", abs(px.l - round(px.l)) < 1e-9 and abs(px.t - round(px.t)) < 1e-9)
frac = [f"{k} {v}" for k, v in L.eval("STUB.frac").items()]
check("pixel-perfect: every offset and size on a whole unit" + (": " + "; ".join(frac) if frac else ""), not frac)
rr = L.eval("(function() local r = AuctionIQ.Ledger.Records('Sales')[1]; return r and { r[1] == r.time, r[8] == r.amount, rawget(r, 'time') == nil } end)()")
check("ledger records: one small array per row, read by name as before", rr is not None and all(rr.values()))
# a click on a recipe reuses the worked-out rows; a bag change works them out again
cr = L.eval("""(function()
  local S = AuctionIQ.ScanUI
  S.SetMode("recipes"); S.Open(); S.ROW_AGE = 60
  local n, f = 0, AuctionIQ.Scan.Live
  AuctionIQ.Scan.Live = function(...) n = n + 1; return f(...) end
  STUB.Fire("BAG_UPDATE_DELAYED"); S.Refresh(); local first = n
  S.Select(10); S.Select(11); local clicks = n - first
  STUB.Fire("BAG_UPDATE_DELAYED"); S.Refresh(); local after = n - first
  AuctionIQ.Scan.Live = f; S.ROW_AGE = -1
  return { first = first, clicks = clicks, after = after }
end)()""")
check("craft list: a click reuses each row; bags changing work them out again", cr.first > 0 and cr.clicks == 0 and cr.after == cr.first)
# a slot that takes many different items (an ink's pigments) stays quick and still finds the cheapest
fr = L.eval("""(function()
  local old = AuctionIQ.Scan.ReagentPrice
  AuctionIQ.Scan.ReagentPrice = function(id) return 100 + (id % 10) * 7 + math.floor(id / 10) * 3 end
  local qual, per = {}, {}
  for i = 1, 3 do
    local items, p = {}, {}
    for k = 1, 8 do items[k] = i * 100 + k; p[k] = (k % 4) * 0.5 end
    qual[i] = { qty = 10, items = items }; per[i] = p
  end
  local model = { recipeID = 1, qual = qual, perUnit = per }
  local t0 = os.clock()
  local states = AuctionIQ.Advisor.Frontier(model)
  local dt = os.clock() - t0
  AuctionIQ.Scan.ReagentPrice = old
  local cheapest = math.huge
  for _, st in ipairs(states or {}) do if st.c < cheapest then cheapest = st.c end end
  return { n = states and #states or 0, dt = dt, cheapest = cheapest }
end)()""")
check("advisor: a slot of many different items (inks) is worked out in well under a second", fr.n > 0 and fr.dt < 0.5)
# after the scan, a click on a recipe reads its result: no second read of the recipe
kn = L.eval("""(function()
  local A, Adv = AuctionIQ.AdvisorUI, AuctionIQ.Advisor
  A.KNOWN_AGE = 600; A.InvalidateKnown(); A.ShowOrder(nil)
  local n, f = 0, Adv.Measure
  Adv.Measure = function(...) n = n + 1; return f(...) end
  local model = f(10, { professionID = AuctionIQ.OpenProfessionID() })
  A.Remember(10, model, Adv.Evaluate(model))
  A.Compute(10); A.Compute(10)
  local reused = n
  STUB.Fire("PLAYER_EQUIPMENT_CHANGED"); A.Compute(10)
  local after = n
  Adv.Measure = f; A.KNOWN_AGE = -1
  return { reused = reused, after = after, cur = tostring(A.Compute and 1) }
end)()""")
check("advisor: a recipe the scan worked out opens without working it out again; a gear change does", kn.reused == 0 and kn.after == 1)
run("STUB.printed = {}; STUB.oldPrint = AuctionIQ.Print; AuctionIQ.Print = function(t) table.insert(STUB.printed, t) end; SlashCmdList.AUCTIONIQ('mem'); AuctionIQ.Print = STUB.oldPrint")
mp = [str(t) for t in L.globals().STUB.printed.values()]
check("/aiq mem: memory after clearing garbage, then what's held", mp[0].startswith("memory ") and any("recipe models" in x for x in mp))
run("AuctionIQ.PerfReset(); STUB.Fire('BAG_UPDATE_DELAYED'); STUB.Fire('BAG_UPDATE_DELAYED')")
pl = [str(x) for x in L.eval("AuctionIQ.PerfLines()").values()]
check("/aiq perf: memory, then each event's calls and time", pl[0].startswith("AuctionIQ over the last") and any(x.startswith("  BAG_UPDATE_DELAYED: ") for x in pl))
# Concentration preflight: a batch is held to what starts without counting on an Ingenuity refund
run("STUB.oldChildP = C_TradeSkillUI.GetChildProfessionInfo; C_TradeSkillUI.GetChildProfessionInfo = function() return { professionID = 2906 } end")
pf1 = L.eval("AuctionIQ.Queue.Preflight({ concentration = 300, shop = {} }, 1)")
pf2 = L.eval("{ AuctionIQ.Queue.Preflight({ concentration = 300, shop = {} }, 2) }")
check("preflight: one Concentration craft with 400 on hand starts", pf1 is True)
check("preflight: two at 300 each with 400 on hand is held to one, and says why",
      pf2[1] is False and pf2[3] == 1 and "600 Concentration for 2 crafts and have 400" in pf2[2] and "make 1 now" in pf2[2])
check("preflight: a plain craft doesn't look at Concentration", L.eval("AuctionIQ.Queue.Preflight({ shop = {} }, 5)") is True)
run("C_TradeSkillUI.GetChildProfessionInfo = STUB.oldChildP")
check("preflight: when the game can't say how much Concentration there is, it doesn't block", L.eval("AuctionIQ.Queue.Preflight({ concentration = 300, shop = {} }, 2)") is True)
# Demand: your own sales on the days you had an item listed, blended with the region's figure (at most
# your cap) while your record is thin. Records are stubbed here: { time, _, _, _, id, quantity } by position.
run("""STUB.dm = { recs = { Sales = {}, Expired = {}, Cancelled = {} } }
STUB.dm.oldRecords, STUB.dm.oldAvail, STUB.dm.oldExp = AuctionIQ.Ledger.Records, AuctionIQ.Ledger.Available, AuctionIQ.db.exposure
STUB.dm.oldCap = AuctionIQ.db.settings.scan.dailyCap
AuctionIQ.db.settings.scan.dailyCap = 10
AuctionIQ.Ledger.Available = function() return true end
AuctionIQ.Ledger.Records = function(kind) return STUB.dm.recs[kind] or AuctionIQ.Ledger.NONE end
AuctionIQ.db.exposure = {}
STUB.prices["i:880001"] = { formula_value = 10000, sold = 340 } -- popular across the region
STUB.prices["i:880002"] = { formula_value = 10000, sold = 4 }
-- records change identity, as TSM's do when their text changes
function STUB.dmSet(kind, rows) STUB.dm.recs[kind] = rows end
function STUB.dmDay(k) return (math.floor(STUB.now / 86400) - k) * 86400 + 3600 end""")
E = lambda i: L.eval(f"AuctionIQ.Demand.Estimate({i})")
e1, e2 = E(880001), E(880002)
check("demand: never listed, the region's figure stands in, counted at your cap, and says so",
      e1.source == "region" and e1.units == 10 and e1.capped and e2.units == 4 and not e2.capped
      and "counted as 10 (your cap)" in AuctionIQ.Demand.Text(e1) and "haven't listed it" in AuctionIQ.Demand.Text(e1))
check("demand: no region figure and no record is no sales rate, not a guess", E(880003).source == "none" and E(880003).units == 0)
# 20 days listed (recorded), 2 sold a day on 10 of them: your record carries it, the cap doesn't
run("""local sales = {}
for k = 0, 19 do AuctionIQ.Demand.Mark(880001, STUB.dmDay(k)) end
for k = 0, 9 do sales[#sales + 1] = { STUB.dmDay(k), nil, nil, nil, 880001, 2 } end
STUB.dmSet('Sales', sales)""")
e = E(880001)
check("demand: 20 listed days, 20 sold: your own pace with a little of the capped region (20 + 5 x 10) / 25 = 2.8",
      e.source == "own" and e.listed == 20 and e.sold == 20 and abs(e.units - 70 / 25) < 1e-9 and "your 20 sold over 20 days listed" in AuctionIQ.Demand.Text(e))
# days you weren't listed don't count as no demand: older sales outside the listed days change nothing
before = E(880001).units
run("AuctionIQ.Demand.Mark(880001, STUB.dmDay(45))") # outside the 30-day window
check("demand: a listed day outside the window doesn't count", abs(E(880001).units - before) < 1e-12)
# availability: when stock was up and when it ran out, from readings of your auctions
av = L.eval("""(function()
  local Av, H = AuctionIQ.Availability, 3600
  AuctionIQ.db.avail = nil
  local t = 1800000000
  Av.Observe("Me-Realm", { [770001] = 5 }, t)
  Av.Observe("Me-Realm", { [770001] = 5 }, t + H)           -- same count, inside the heartbeat: no new reading
  Av.Observe("Me-Realm", { [770001] = 2 }, t + 2 * H)
  Av.Observe("Me-Realm", {}, t + 4 * H)                     -- gone from the list: ran out
  Av.Observe("Me-Realm", { [770001] = 3 }, t + 40 * H)      -- posted again after a long gap
  local r = Av.Readings(770001)["Me-Realm"]
  local s = Av.Summary(770001, t, t + 41 * H)
  return { n = #r, last = r[#r][2], zero = r[3][2] == 0 and r[3][1] == t + 4 * H, up = s.up / H, outs = #s.outs,
    after = s.outs[1] and (s.outs[1][1] - t) / H, before = s.outs[1] and (s.outs[1][2] - t) / H, unobs = s.unobserved / H }
end)()""")
check("availability: a reading only when the count changes, and 0 when the item leaves your auctions", av.n == 4 and av.zero and av.last == 3)
check("availability: up 4 hours, then ran out between the 2nd and 4th hour, and the next post is up again",
      abs(av.up - 5) < 1e-9 and av.outs == 1 and av.after == 2 and av.before == 4 and av.unobs == 0)
av2 = L.eval("""(function()
  local Av, H = AuctionIQ.Availability, 3600
  AuctionIQ.db.avail = nil
  local t = 1800000000
  Av.Observe("Me-Realm", { [770002] = 4 }, t)
  Av.Observe("Me-Realm", { [770002] = 4 }, t + 30 * H)      -- a heartbeat after a day: the gap was unobserved
  Av.Observe("Me-Realm", { [770002] = 4 }, t + 37 * H)      -- a heartbeat 7 hours on: observed
  local s = Av.Summary(770002, t, t + 37 * H)
  AuctionIQ.db.avail = nil
  return { up = s.up / H, unobs = s.unobserved / H, outs = #s.outs }
end)()""")
check("availability: readings far apart leave the gap unobserved, not assumed up", av2.up == 7 and av2.unobs == 30 and av2.outs == 0)
# run-outs: a listed day your stock ran out at noon counts as half a day of exposure
run("""AuctionIQ.db.avail = nil
local d0 = math.floor(STUB.now / 86400) * 86400
AuctionIQ.Availability.Observe("Me-Realm", { [880001] = 2 }, d0 + 11 * 3600)
AuctionIQ.Availability.Observe("Me-Realm", {}, d0 + 13 * 3600)""")
e = E(880001)
check("demand: a day you ran out at noon is half a day listed: (20 + 5 x 10) / (19.5 + 5)",
      e.outs == 1 and abs(e.exposure - 19.5) < 1e-9 and e.listed == 20 and abs(e.units - 70 / 24.5) < 1e-9
      and "running out on 1 of them" in AuctionIQ.Demand.Text(e))
check("demand: an 80% range around the estimate, from the same evidence",
      e.low < e.units < e.high and e.range == 0.8 and "likely" in AuctionIQ.Demand.Text(e) and "(80%)" in AuctionIQ.Demand.Text(e))
run("""local d0 = math.floor(STUB.now / 86400) * 86400
AuctionIQ.Availability.Observe("Me-Realm", { [880001] = 5 }, d0 + 15 * 3600)""")
check("demand: posted again the same day, the day isn't cut short", E(880001).outs == 0 and abs(E(880001).exposure - 20) < 1e-9)
run("AuctionIQ.db.avail = nil; AuctionIQ.Demand.Clear()")
check("demand: a thin record says so", "few days to go on" in AuctionIQ.Demand.Text(E(880002)) or E(880002).listed == 0)
# production vs sales: made, sold and stock left week by week, and the chart for the item card
fl = L.eval("""(function()
  local old = { batches = AuctionIQ.db.batches, held = AuctionIQ.Par.Held, listed = AuctionIQ.Auction.Listed }
  local day = function(k) return STUB.dmDay(k) end
  AuctionIQ.db.batches = {}
  for k = 0, 7 do table.insert(AuctionIQ.db.batches, { at = day(k * 7), id = 880005, qty = 10 }) end
  local sales = {}
  for k = 0, 7 do sales[#sales + 1] = { day(k * 7 + 1), nil, nil, nil, 880005, 4 } end
  STUB.dmSet('Sales', sales)
  AuctionIQ.Par.Held = function(id) return id == 880005 and 40 or 0 end
  AuctionIQ.Auction.Listed = function(id) return id == 880005 and 8 or 0 end
  local f = AuctionIQ.Flow.Weekly(880005)
  local c = AuctionIQ.Flow.Chart(880005)
  local det = AuctionIQ.Window.SidePanel(AuctionIQ.UI.Pages().ledger.body, 260, 420, { rows = 7, srows = 6 })
  AuctionIQ.Window.DrawSidePanel(det, { title = "Flask", rows = {}, chart = c }, "")
  local bars = 0
  for _, b in ipairs(det.chartBars) do if b.shown ~= false then bars = bars + 1 end end
  local none = AuctionIQ.Flow.Chart(880099)
  AuctionIQ.db.batches, AuctionIQ.Par.Held, AuctionIQ.Auction.Listed = old.batches, old.held, old.listed
  STUB.dmSet('Sales', {})
  return { made = f.made, sold = f.sold, now = f.stockNow, last = f.weeks[8].stock, first = f.weeks[1].stock, verdict = f.verdict,
    text = f.text, kind = c and c.kind, nbars = c and #c.bars, drawn = det.chartShown, bars = bars, none = none == nil }
end)()""")
check("production vs sales: 80 made and 32 sold over 8 weeks, stock worked back from today's 48",
      fl.made == 80 and fl.sold == 32 and fl.now == 48 and fl.last == 48 and fl.first < fl.last)
check("production vs sales: says when you're making faster than it sells", fl.verdict == "faster" and "making faster than it sells" in fl.text)
check("production vs sales: the item card draws made and sold bars with the stock line", fl.kind == "bars" and fl.nbars == 8 and fl.drawn and fl.bars == 16)
check("production vs sales: nothing made or sold, no chart", fl.none)
gi = L.eval("{ AuctionIQ.Prob.GammaInv(0.5, 100, 1), AuctionIQ.Prob.GammaInv(0.1, 100, 1), AuctionIQ.Prob.GammaInv(0.9, 100, 1), AuctionIQ.Prob.GammaInv(0.5, 0, 1) }")
check("Gamma quantiles: median, 10% and 90% of Gamma(100, 1) within a percent", abs(gi[1] - 99.67) < 1 and abs(gi[2] - 87.4) < 1 and abs(gi[3] - 112.8) < 1 and gi[4] == 0)
# restock by timing: days to the next session, demand over it, and the batch that pays most by then
rs = L.eval("""(function()
  local R, E = AuctionIQ.Restock, AuctionIQ.Expect
  local old = AuctionIQ.db.batches
  local out = {}
  local po = R.Demand({ units = 2 }, 1)
  out.poisson = { po.mean, po.tail[1] }
  local nb = R.Demand({ units = 2, shape = 20, rate = 10 }, 2)
  out.nb = { nb.mean, nb.low, nb.high }
  AuctionIQ.db.batches = {}
  local now = STUB.now
  for k = 0, 5 do
    table.insert(AuctionIQ.db.batches, { at = now - k * 2 * 86400 - 3600, id = 1, qty = 1 })
    table.insert(AuctionIQ.db.batches, { at = now - k * 2 * 86400 - 1800, id = 1, qty = 1 }) -- same session
  end
  local saved = AuctionIQ.db.avail; AuctionIQ.db.avail = nil
  out.learned = { R.Days(now) }
  E.Set("session", 3); out.set = { R.Days(now) }; E.Set("session", 0)
  AuctionIQ.db.batches = { { at = now - 3600, id = 1, qty = 1 } }
  out.default = { R.Days(now) }
  AuctionIQ.db.batches, AuctionIQ.db.avail = old, saved
  local e = { units = 2, shape = 200, rate = 100, source = "own", listed = 30, sold = 60, exposure = 30, window = 30, weight = 1, low = 1.8, high = 2.2, range = 0.8 }
  local inp = { item = 880007, made = 1, mc = 0, maxExtra = 1, res = 0, saved = 0, price = 1000000, deposit = 0, unit = 950000,
    reagents = { { n = 1, unit = 400000, finishing = true } }, daily = 2, evidence = { demand = e },
    have = function() return 0 end }
  local a = R.Plan(inp, { held = 0, days = 2, demand = e, decline = 0 })
  local full = R.Plan(inp, { held = 20, days = 2, demand = e, decline = 0 })
  E.Set("carry", 0.2)
  local dear = R.Plan(inp, { held = 0, days = 2, demand = e, decline = 0 })
  E.Set("carry", nil)
  out.plan = { a.n, a.profit, a.left, a.text, a.ratio, a.demand.low, a.demand.high }
  out.full = { full.n, full.text }
  out.dear = dear.n
  local q = AuctionIQ.Decide.Quantity(inp, { held = 0, canMake = 50, noExplore = true })
  out.qn = q.timing and q.timing.n
  return out
end)()""")
check("restock: a Poisson at 2 a day has a mean of 2 over a day", abs(rs.poisson[1] - 2) < 1e-3 and abs(rs.poisson[2] - (1 - math.exp(-2))) < 1e-9)
check("restock: a Gamma(20, 10) rate over 2 days averages 4 units, with an 80% range around it", abs(rs.nb[1] - 4) < 1e-3 and rs.nb[2] < 4 < rs.nb[3])
check("restock: learns the usual gap between sessions (every 2 days; crafts half an hour apart are one session)",
      rs.learned[2] == "learned" and abs(rs.learned[1] - 2) < 1e-6 and rs.learned[3] == 5)
check("restock: the days you set win; too few sessions use the default", tuple(rs.set.values())[:2] == (3, "set") and rs.default[2] == "default" and rs.default[1] == 2)
check("restock: makes more than the 4 expected to sell, since a leftover costs little next to the margin",
      5 <= rs.plan[1] <= 10 and rs.plan[2] > 0 and rs.plan[3] > 0 and rs.plan[5] < 0.05 and "before your next session in about 2 days" in rs.plan[4])
check("restock: holding 20 already, make none until then", rs.full[1] == 0 and "your 20 should last" in rs.full[2])
check("restock: when leftovers cost more (gold tied up 20% a day), make fewer", rs.dear < rs.plan[1])
check("restock: the quantity suggestion is the batch for your next session", rs.qn == rs.plan[1])
# the sell side: what posting is likely to bring in before it expires, against cheaper stock
sl = L.eval("""(function()
  local Dp = AuctionIQ.Depth
  Dp.Remember(880008, { { price = 9000, qty = 3 }, { price = 9500, qty = 2 }, { price = 12000, qty = 10 }, { price = 8000, qty = 4, mine = true } })
  local e = { units = 4, shape = 400, rate = 100, source = "own", listed = 30 }
  local out = {}
  out.ahead = { Dp.Ahead(880008, 10000) }
  out.bottom = Dp.Ahead(880008, 8500)
  local cheap = Dp.Sell(880008, 5, 8500, { hours = 24, demand = e })
  local above = Dp.Sell(880008, 5, 10000, { hours = 24, demand = e })
  local wall = Dp.Sell(880008, 5, 13000, { hours = 24, demand = e })
  local none = Dp.Sell(880008, 5, 10000, { hours = 24, demand = { units = 0 } })
  out.cheap = { cheap.sold, cheap.proceeds, cheap.gross, cheap.text }
  out.above = { above.sold, above.text }
  out.wall = { wall.sold, wall.lost, wall.proceeds, wall.gross }
  out.none = { none.sold == nil, none.text }
  Dp.Forget(880008)
  return out
end)()""")
check("sell side: 5 listed below 10g (your own listings left out), none below 8.5g", sl.ahead[1] == 5 and sl.ahead[2] == "ah" and sl.bottom == 0)
check("sell side: at the bottom of the book, about 4 of 5 sell in a day at 4 a day",
      3.5 < sl.cheap[1] < 4.5 and sl.cheap[2] < sl.cheap[3] and "nothing is listed below your price" in sl.cheap[4] and "sell in 1 day" in sl.cheap[4])
check("sell side: behind 5 cheaper units, few of yours sell in time", sl.above[0 + 1] < 0.5 and "5 are listed below your price (your AH search" in sl.above[2])
check("sell side: behind a wall of 15, almost nothing sells and the proceeds are next to nothing", sl.wall[1] < 0.01 and sl.wall[3] < 0.01 * sl.wall[4])
pl = L.eval("""(function()
  AuctionIQ.Depth.Remember(880008, { { price = 9000, qty = 3 } })
  local old = AuctionIQ.Demand.Estimate
  AuctionIQ.Demand.Estimate = function() return { units = 4, shape = 400, rate = 100, source = "own", listed = 30 } end
  local ls = AuctionIQ.TradingUI.PostLines({ id = 880008, price = 8500, post = 5, up = 0, cap = 5, here = 5 }, { action = "post", qty = 5, reason = "test" })
  AuctionIQ.Demand.Estimate = old
  AuctionIQ.Depth.Forget(880008)
  local t = {}
  for _, l in ipairs(ls) do t[#t + 1] = tostring(l[1]) .. " " .. tostring(l[2] or "") end
  return table.concat(t, " | ")
end)()""")
check("sell side: Ready to post's detail shows what's likely in by expiry and what it rests on",
      "Likely in time" in pl and "Likely proceeds" in pl and "nothing is listed below your price" in pl and "Sales rate" in pl)
check("sell side: and the same measures as Capital allocation: gold up front, when it's back, the slow case",
      "Gold needed up front" in pl and "Gold back in" in pl and "If it sells slowly" in pl)
check("sell side: no sales rate, it says so rather than guess", sl.none[1] and "unknown" in sl.none[2])
# forecast calibration: price, volume, yield and cost measured apart, by horizon and evidence
cb = L.eval("""(function()
  local Cb, Fc, now = AuctionIQ.Calibration, AuctionIQ.Forecast, STUB.now
  local oldE, oldD = Fc.Explain, Fc.Decisions
  local d1 = { crafts = 2, first = now - 5 * 86400, netEach = 100, daily = 2, itemsEach = 1.5, costEach = 50, paid = 110, plan = { strength = "strong" } }
  local d2 = { crafts = 3, first = now - 10 * 86400, netEach = 100, daily = 1, itemsEach = 2, costEach = 40, paid = 0, plan = { strength = "weak" } }
  local d3 = { crafts = 1, first = now - 3600, netEach = 100, daily = 1, itemsEach = 1 }
  local act = { [d1] = { sold = 3, revenue = 330, made = 3 }, [d2] = { sold = 2, revenue = 140, made = 6 }, [d3] = { sold = 1, revenue = 100, made = 1 } }
  Fc.Explain = function(d) return act[d] end
  Fc.Decisions = function() return { d1, d2, d3 } end
  local sum = Cb.Summary(now)
  local p, v, y, c = sum.price, sum.volume, sum.yield, sum.cost
  local rows, foot = AuctionIQ.LedgerUI.ViewDef("calibration").rows()
  local empty
  Fc.Decisions = function() return {} end
  local _, foot0 = AuctionIQ.LedgerUI.ViewDef("calibration").rows()
  Fc.Explain, Fc.Decisions = oldE, oldD
  return { pn = p.all.n, pbias = p.all.bias, ptyp = p.all.typical, pcov = p.all.coverage,
    ph = p.horizon["3 to 7 days"] and p.horizon["3 to 7 days"].n, pw = p.horizon["a week or more"] and p.horizon["a week or more"].n,
    ps = p.strength.strong and p.strength.strong.n, pweak = p.strength.weak and p.strength.weak.n,
    vcov = v.all.coverage, vbias = v.all.bias, yn = y.all.n, ybias = y.all.bias, ycov = y.all.coverage == nil,
    cn = c.all.n, ccov = c.all.coverage, btext = Cb.BiasText(p.all.bias), ctext = Cb.CoverageText(p.all),
    rows = #rows, foot = foot, foot0 = foot0 }
end)()""")
check("calibration: a batch under a day old isn't checked; the price is measured on its own, with bias and typical error",
      cb.pn == 2 and abs(cb.pbias + 0.1) < 1e-9 and abs(cb.ptyp - 0.2) < 1e-9 and abs(cb.pcov - 0.5) < 1e-9 and cb.btext == "runs 10% high")
check("calibration: grouped by horizon and by how strong the evidence was", cb.ph == 1 and cb.pw == 1 and cb.ps == 1 and cb.pweak == 1)
check("calibration: sales volume against what was really made, its 80% band from a Poisson",
      abs(cb.vcov - 0.5) < 1e-9 and abs(cb.vbias - (0 + (2 / 6 - 1)) / 2) < 1e-9)
check("calibration: yield has bias and error but no range; reagent cost is only checked where it was paid",
      cb.yn == 2 and abs(cb.ybias) < 1e-9 and cb.ycov and cb.cn == 1 and cb.ccov == 1 and "1 of 2 inside (50%)" == cb.ctext)
check("calibration: the Performance view shows each forecast's rows, or says how to start",
      cb.rows >= 8 and "measured apart" in plain(cb.foot) and "queue a batch" in plain(cb.foot0))
# a sale, an expiry or a cancel is a listed day too
run("""STUB.dmSet('Expired', { { STUB.dmDay(1), nil, nil, nil, 880002, 1 } }); STUB.dmSet('Cancelled', { { STUB.dmDay(2), nil, nil, nil, 880002, 1 } })""")
e = E(880002)
check("demand: expiry and cancel days are listed days with no sale: (0 + 5 x 4) / (2 + 5)",
      e.source == "blend" and e.listed == 2 and e.sold == 0 and abs(e.units - 20 / 7) < 1e-9)
# properties over seeded random records: more sales never lower it; it stays between your rate and the prior
bad = L.eval("""(function()
  local u, bad = AuctionIQ.Decide.RNG(19), 0
  for run = 1, 200 do
    AuctionIQ.db.exposure = {}
    local listed, sales = 1 + math.floor(u() * 29), {}
    for k = 0, listed - 1 do AuctionIQ.Demand.Mark(880002, STUB.dmDay(k)) end
    local sold = 0
    for k = 0, listed - 1 do local q = math.floor(u() * 6); if q > 0 then sold = sold + q; sales[#sales + 1] = { STUB.dmDay(k), nil, nil, nil, 880002, q } end end
    STUB.dmSet('Sales', sales); STUB.dmSet('Expired', {}); STUB.dmSet('Cancelled', {})
    local e = AuctionIQ.Demand.Estimate(880002)
    local own, prior = sold / listed, 4
    if e.units < math.min(own, prior) - 1e-9 or e.units > math.max(own, prior) + 1e-9 then bad = bad + 1 end
    local more = {}; for i, s in ipairs(sales) do more[i] = s end
    more[#more + 1] = { STUB.dmDay(0), nil, nil, nil, 880002, 3 }
    STUB.dmSet('Sales', more)
    if AuctionIQ.Demand.Estimate(880002).units < e.units - 1e-12 then bad = bad + 1 end
  end
  return bad end)()""")
check("demand (200 seeded records): between your rate and the capped region figure, and more sales never lower it", bad == 0)
# recording listed days: once a day, in order, and only KEEP days are saved
run("""AuctionIQ.db.exposure = {}
for k = 100, 0, -1 do AuctionIQ.Demand.Mark(880004, STUB.dmDay(k)) end
AuctionIQ.Demand.Mark(880004, STUB.dmDay(0)); AuctionIQ.Demand.Mark(880004, STUB.dmDay(50))
STUB.dmGone = AuctionIQ.Demand.Prune()""")
days = list(L.eval("AuctionIQ.db.exposure[880004]").values())
check("demand: listed days are saved once each, in order, and pruned to the last 60",
      len(days) == 60 and days == sorted(days) and len(set(days)) == 60)
run("AuctionIQ.db.exposure = {}; AuctionIQ.Auction.RecordOwned({ { id = 880005, qty = 2 } })")
check("demand: your live auctions mark today as a listed day", len(list(L.eval("AuctionIQ.db.exposure[880005] or {}").values())) == 1)
run("AuctionIQ.db.exposure = {}")
b0 = L.eval("(function() AuctionIQ.Demand.Warm(); return AuctionIQ.Demand.builds end)()")
run("AuctionIQ.Demand.Mark(880007)")
e7 = E(880007)
check("demand: a new listed day updates the index in place, without walking the sales again",
      e7.listed == 1 and L.eval("AuctionIQ.Demand.builds") == b0)
check("demand: the scan's daily units are the estimate's", AuctionIQ.Scan.DailyUnits(880001) == E(880001).units and AuctionIQ.Scan.DailyUnits(None) == 0)
ev = D.EvidenceText(D.Evidence(880001))
check("demand: the evidence line says where the sales a day come from", ev.volume.startswith("Sales: ") and "region" in ev.volume)
run("""AuctionIQ.Ledger.Records, AuctionIQ.Ledger.Available, AuctionIQ.db.exposure = STUB.dm.oldRecords, STUB.dm.oldAvail, STUB.dm.oldExp
AuctionIQ.db.settings.scan.dailyCap = STUB.dm.oldCap; AuctionIQ.Demand.Clear()""")
# Cleanup: browse-only scans of items nothing uses aren't saved; searched, crafted and listed ones are
run("""STUB.oldScans = AuctionIQ.db.scans
AuctionIQ.db.scans = { [990001] = { at = time(), min = 5, market = 5, qty = 3, full = false },
  [990002] = { at = time(), min = 5, market = 5, qty = 3, full = true },
  [990003] = { at = time(), min = 5, market = 5, qty = 3, full = false } }
AuctionIQ.db.postAdvice = AuctionIQ.db.postAdvice or {}
table.insert(AuctionIQ.db.postAdvice, { id = 990003, action = 'post' })
AuctionIQ.Me().professions[999] = { name = 'Midnight Tailoring', parent = 'Tailoring' }
STUB.noProfs = AuctionIQ.Cleanup.Professions()
GetProfessions = function() return 1, 2, nil, nil, 3 end
GetProfessionInfo = function(i) return ({ "Alchemy", "Enchanting", "Cooking" })[i] end
STUB.cleanup = AuctionIQ.Cleanup.Run()
GetProfessions, GetProfessionInfo = nil, nil""")
sc = L.eval("AuctionIQ.db.scans")
check("cleanup: a browse-only scan nothing uses goes; a full search and an item with post advice stay",
      sc[990001] is None and sc[990002] is not None and sc[990003] is not None and L.eval("STUB.cleanup.scans") >= 1)
check("cleanup: saved data for a profession the character dropped goes (Tailoring), the ones it has stay",
      L.eval("AuctionIQ.Me().professions[999]") is None and L.eval("AuctionIQ.Me().professions[2906]") is not None
      and list(L.eval("STUB.cleanup.professions").values()) == ["Midnight Tailoring"])
check("cleanup: when the game can't list your professions, nothing is dropped", len(L.eval("STUB.noProfs")) == 0)
run("table.remove(AuctionIQ.db.postAdvice); AuctionIQ.db.scans = STUB.oldScans")

# Clean up (temporary data): lets go of the session caches and rebuilds the same answers; never touches
# what you keep. Prune history: TSM's rule (you choose the age, 365 to start, it asks first).
run("""STUB.ser = function(v, seen)
  if type(v) ~= 'table' then return tostring(v) end
  local keys = {}
  for k in pairs(v) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  local out = {}
  for _, k in ipairs(keys) do out[#out + 1] = tostring(k) .. '=' .. STUB.ser(v[k]) end
  return '{' .. table.concat(out, ',') .. '}'
end
local db = AuctionIQ.db
STUB.keepBefore = STUB.ser({ db.queue, db.settings, db.batches, db.decisions, db.batchForecasts, db.groups, db.ledger, db.competition, db.characters, db.par, db.alerts })
local L = AuctionIQ.Ledger
STUB.salesBefore = #L.Records('Sales')
STUB.byTimeBefore = #L.ByTime('Sales')
STUB.sumBefore = L.Summary(0).sales
STUB.recBefore = AuctionIQ.Prices.Get and true
STUB.tmpDone, STUB.tmpRebuilt = nil, false
STUB.tmp = AuctionIQ.Cleanup.Temporary(function(r) STUB.tmpDone = r end, function() STUB.tmpRebuilt = true end)
STUB.tmpSync = STUB.tmp.after == nil
for _ = 1, 500 do STUB.RunTimers() end
STUB.keepAfter = STUB.ser({ db.queue, db.settings, db.batches, db.decisions, db.batchForecasts, db.groups, db.ledger, db.competition, db.characters, db.par, db.alerts })
STUB.salesAfter = #L.Records('Sales')
STUB.byTimeAfter = #L.ByTime('Sales')
STUB.sumAfter = L.Summary(0).sales""")
check("clean up: it lets go of the session caches, measures memory after the collector has run over frames, then rebuilds",
      L.eval("STUB.tmp.caches") >= 10 and L.eval("STUB.tmp.before") > 0 and L.eval("STUB.tmpSync")
      and L.eval("STUB.tmpDone.after") > 0 and L.eval("STUB.tmpRebuilt"))
check("clean up: queue, settings, groups, crafting records, decisions and history are exactly as they were",
      L.eval("STUB.keepBefore") == L.eval("STUB.keepAfter"))
check("clean up: TSM's records and their time order rebuild to the same thing, and so do the totals",
      L.eval("STUB.salesBefore") == L.eval("STUB.salesAfter") and L.eval("STUB.salesAfter") > 0
      and L.eval("STUB.byTimeBefore") == L.eval("STUB.byTimeAfter") and L.eval("STUB.sumBefore") == L.eval("STUB.sumAfter"))
run("""STUB.cl = {}
local oldPrint = AuctionIQ.Print
AuctionIQ.Print = function(m) STUB.cl.msg = m end
AuctionIQ.Cleanup.Report()
for _ = 1, 500 do STUB.RunTimers() end
AuctionIQ.Print = oldPrint""")
cmsg = L.eval("STUB.cl.msg")
check("clean up: the chat line says what it let go of, the memory, and that what you keep is untouched",
      "caches" in cmsg and "MB" in cmsg and "untouched" in cmsg)

run("""STUB.oldLedger, STUB.oldComp = AuctionIQ.db.ledger, AuctionIQ.db.competition
local DAY = 86400
local now = 400 * DAY + 3600
STUB.pnow = now
AuctionIQ.db.ledger = { days = {}, worth = {}, exclude = {}, net = true }
for d = 0, 399 do AuctionIQ.db.ledger.days[d] = { sales = 100, buys = 0, income = 0, expense = 0, sold = 1, items = {} } end
for d = 380, 399 do AuctionIQ.db.ledger.worth[d] = { gold = 1, inventory = 1 } end
AuctionIQ.db.ledger.worth[10] = { gold = 1, inventory = 1 }
AuctionIQ.db.competition = { [1] = { seen = 1, beaten = 0, by = {}, at = now - 2 * DAY }, [2] = { seen = 3, beaten = 1, by = { X = 1 }, at = now - 500 * DAY } }
STUB.preview = AuctionIQ.Ledger.PruneHistory(365, false, now)
STUB.daysAfterPreview = 0; for _ in pairs(AuctionIQ.db.ledger.days) do STUB.daysAfterPreview = STUB.daysAfterPreview + 1 end
STUB.ptext = AuctionIQ.Cleanup.PruneText(365, now)
STUB.shown = {}
StaticPopupDialogs = {}
StaticPopup_Show = function(name) table.insert(STUB.shown, name) end
AuctionIQ.Cleanup.AskPrune()
STUB.askDays = STUB.shown[1]
STUB.daysDefault = AuctionIQ.Cleanup.PRUNE_DAYS
local oldPrint = AuctionIQ.Print
AuctionIQ.Print = function() end
STUB.pruned = AuctionIQ.Cleanup.Prune(365, now)
STUB.daysLeft = 0; STUB.oldest = math.huge
for d in pairs(AuctionIQ.db.ledger.days) do STUB.daysLeft = STUB.daysLeft + 1; STUB.oldest = math.min(STUB.oldest, d) end
-- the archive rebuilding from TSM's records doesn't bring pruned days back
AuctionIQ.Ledger.ArchiveCommit({ [5] = { sales = 9, buys = 0, income = 0, expense = 0, sold = 1, items = {} }, [399] = { sales = 7, buys = 0, income = 0, expense = 0, sold = 1, items = {} } })
STUB.back5, STUB.kept399 = AuctionIQ.db.ledger.days[5], AuctionIQ.db.ledger.days[399].sales
STUB.again = AuctionIQ.Ledger.PruneHistory(365, false, now)
AuctionIQ.Print = oldPrint
StaticPopupDialogs, StaticPopup_Show = nil, nil""")
pv = L.eval("STUB.preview")
check("prune: TSM's default of 365 days, and it asks how many first",
      L.eval("STUB.daysDefault") == 365 and L.eval("STUB.askDays") == "AUCTIONIQ_PRUNE_DAYS")
check("prune: the preview counts what would go (35 day totals, 1 net worth day, 1 competition note) and removes nothing",
      pv.days == 35 and pv.worth == 1 and pv.rivals == 1 and L.eval("STUB.daysAfterPreview") == 400)
check("prune: the question says what goes, that crafting records stay, and that it can't be undone",
      "35 days of sales totals" in L.eval("STUB.ptext") and "Crafting records stay" in L.eval("STUB.ptext") and "can't be undone" in L.eval("STUB.ptext"))
check("prune: once confirmed, history older than 365 days goes and the last 365 stay",
      L.eval("STUB.daysLeft") == 365 and L.eval("STUB.oldest") == 35 and L.eval("AuctionIQ.db.competition[2]") is None
      and L.eval("AuctionIQ.db.competition[1]") is not None and L.eval("AuctionIQ.db.ledger.worth[10]") is None)
check("prune: the archive doesn't bring pruned days back from TSM's records, and newer days still update",
      L.eval("STUB.back5") is None and L.eval("STUB.kept399") == 7 and L.eval("STUB.again.days") == 0)
run("AuctionIQ.db.ledger, AuctionIQ.db.competition = STUB.oldLedger, STUB.oldComp")
# Price sources renamed (chmat, chvalue, chpost to aiqbuy, aiqvalue, aiqpost): your TSM source under the
# new name wins, one under the old name still works, else AuctionIQ's own formula; old names still read.
ps = L.eval("""(function()
  local P, api = AuctionIQ.Prices, TSM_API
  local oldValid, oldGet = api.IsCustomPriceValid, api.GetCustomPriceValue
  local defined = {}
  api.IsCustomPriceValid = function(s) if defined[s] then return true end return oldValid(s) end
  api.GetCustomPriceValue = function(s, item) if defined[s] then return defined[s] end return oldGet(s, item) end
  local function get(kind) P.ClearCache(); return P.Get(kind, "i:201") end
  local out = {}
  out.formula = get("aiqbuy")
  defined.chmat = 111
  out.old = get("aiqbuy")
  defined.aiqbuy = 222
  out.new = get("aiqbuy")
  out.alias = get("chmat")
  out.formulaName = AuctionIQ.Formula.Value("chmat", 201)
  api.IsCustomPriceValid, api.GetCustomPriceValue = oldValid, oldGet
  P.ClearCache()
  return out
end)()""")
check("price sources: with no TSM source of yours, aiqbuy is AuctionIQ's own formula", ps.formula == 100000)
check("price sources: a TSM source under the old name (chmat) still counts", ps.old == 111)
check("price sources: one under the new name (aiqbuy) wins over the old one", ps.new == 222)
check("price sources: the old name still reads as the new one, in code and in your formulas",
      ps.alias == 222 and ps.formulaName == 222)
exec(open(ROOT / "tests" / "acceptance.py").read())
exec(open(ROOT / "tests" / "professions.py").read())
# Packaging: every Lua file in the addon's folders is in its TOC (a file left out never loads, and an
# old one left in an install folder is ignored), and every TOC line names a file that exists.
# Forever loads AuctionIQ_Camelot.toc, a subset of the same files plus the new screens.
_camelot = [l.strip().replace("\\", "/") for l in (ROOT / "AuctionIQ_Camelot.toc").read_text().splitlines() if l.strip().endswith(".lua")]
_listed = set(files) | set(_camelot)
_on_disk = {str(p.relative_to(ROOT)) for d in ("Accounting", "Core", "Crafting", "Dashboard", "Data", "Screens") for p in (ROOT / d).rglob("*.lua")}
check("toc: every Lua file in the addon's folders is listed in AuctionIQ.toc or AuctionIQ_Camelot.toc", _on_disk <= _listed)
check("toc: every file AuctionIQ.toc lists exists", all((ROOT / f).is_file() for f in files))
for _d in sorted((ROOT / "Professions").glob("AuctionIQ_*")) + [ROOT / "Companion" / "AuctionIQ_History"]:
    _toc = [l.strip() for l in (_d / (_d.name + ".toc")).read_text().splitlines() if l.strip().endswith(".lua")]
    _disk = {p.name for p in _d.glob("*.lua")}
    check(f"toc: {_d.name} lists exactly its Lua files", set(_toc) == _disk)

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
