-- Recipe scan window, three lists under one bar:
--   Recipes      every learned recipe: the best pick's profit (Concentration marked) and how many
--                you can make, ranked by profit
--   Work orders  every order the game has listed, with what it really pays and 1KP when it gives knowledge
--   First crafts recipes that still give their first-craft knowledge point, and what each point costs
-- Click a column header to sort by it (again to flip). Click a recipe to select it and open it: the
-- strip under the list shows both crafts the scan found for it, each with its own Queue button, so
-- what you queue is the craft you were looking at. Orders and first crafts: click to open,
-- shift-click to queue that row.
local _, AuctionIQ = ...

local SUI = {}
AuctionIQ.ScanUI = SUI
local frame, status, detail
local N, W, H = 21, 836, 18
local DETAIL = 0 -- the selected recipe now sits in the side panel, right of the list
local SIDE = 270 -- the Recipes views' side panel (the Craft page's Next Move panel)
-- The layout, on a 6 px gutter: the table card from x 6, the side panel 6 to its right and 6 from the
-- window's edge, both from y -48 to 6 above the bottom. TWR is the table's width inside its card.
local GUT = 6
local CARD_H = N * H + 28
local TWR = W - SIDE - 3 * GUT - 10 -- the Work orders and First crafts tables' width beside it
-- The Craft list (Recipes) is the narrow window beside the profession window: a strip with
-- Concentration and the other two lists, the list, the selected recipe's card under it, and a
-- footer with the status and Scan. Work orders and First crafts keep the wide window above.
local NW, NR = 430, 12 -- its width and rows
local TWN = NW - 2 * GUT - 10 -- its table's width inside the card
local STRIP_Y, STRIP_H = -32, 24
local LY = STRIP_Y - STRIP_H - GUT -- the list card's top
local NCARD_H = NR * H + 28
local PANEL_H = 172 -- the card under the list
local ORDER_EXTRA = 30 -- the Work orders card: its tiles take a second row (24 tall, 6 apart)
local CY = LY - NCARD_H - GUT -- its top
local FOOT_Y = CY - PANEL_H - GUT
local NH = -FOOT_Y + 28
local WH = 48 + CARD_H + GUT + DETAIL -- the wide window's height
local cardN, sbWide, sbNarrow -- the narrow card and the two lists' scroll bars
local offset, data = 0, {}
local scrollBar
local mode = "recipes"
--- How many rows the list showing has.
-- Craft list and Work orders are the narrow window (list over a card); First crafts the wide one
local function isNarrow() return mode ~= "first" end
local listRows = NR -- the narrow list's rows: all 12 for the Craft list, as many as there are orders (4 to 12)
local function shownRows() return isNarrow() and listRows or N end
function SUI.ListRows() return shownRows() end
--- Size the window, only when that changes, and place the docked windows again around it.
local function resize(w, h)
	if not (frame and frame.SetSize) then return end
	if frame.GetWidth and frame:GetWidth() == w and frame:GetHeight() == h then return end
	frame:SetSize(w, h)
	if frame.IsShown and frame:IsShown() and AuctionIQ.Window.Arrange then AuctionIQ.Window.Arrange() end
end
local selected -- recipeID of the selected recipe
local qty -- how many the card queues: nil until you step it, then the suggestion (SUI.Suggest) is used
local tables, heads = {}, {}

-- { label, x, width, sort key, justify }. craft is the Recipes list.
local COLS = {
	-- the Recipes list: only what picks a craft. Profit is the best pick's, with or without
	-- Concentration (marked), in full gold, silver and copper, and Make is how many you can make now.
	-- The selected row's numbers are on the card under it. Every column ends by x 400, clear of the
	-- scroll bar at the narrow table's right edge (TWN + 4)
	craft = { { "Recipe", 12, 186, "name" }, { "Profit", 202, 144, "bestProfit" }, { "Make", 350, 50, "bestCan" } },
	-- Work orders, the same narrow shape: Claim, the order, whether you hold its reagents and its
	-- profit; who it's for, what it pays and the Concentration it takes are on the card under it
	orders = { { "Recipe", 64, 152, "name" }, { "Reagents", 220, 78, "reagentsPct" }, { "Profit", 302, 98, "profit" } },
	first = { { "Recipe", 12, 290, "name" }, { "Proceeds", 306, 120, "value" }, { "Point costs", 430, 104, "net" } },
}
function SUI.Columns(m) return COLS[m] end
local SORT = { craft = { key = "bestProfit" }, orders = { key = "default" }, first = { key = "net" } }
local NAMES = { concentration = "Concentration needed", name = "name", profit = "profit per craft", pct = "margin", concProfit = "profit with Concentration",
	perPoint = "gold per Concentration point", soldPerDay = "sold a day", perDay = "gold a day",
	from = "who it's from", commission = "commission", rewardValue = "rewards", cost = "reagents", quality = "quality",
	value = "what it sells for", net = "cheapest point first", default = "fillable, knowledge, then profit",
	canMake = "how many you can make now", bestProfit = "profit a craft (all it makes, not each), with Concentration when it earns more and you have enough",
	bestCan = "how many of the best pick you can make now",
	reagentsPct = "whether you have the reagents",
	concentration = "Concentration points" }

-- The list on screen: recipes (the craft columns), orders or first.
local function listKey() return mode == "recipes" and "craft" or mode end

--- Sort rows by key (numbers biggest first, names A-Z; asc flips it). Missing values go last.
local function sortRows(list, key, asc)
	if key == "default" then return list end
	table.sort(list, function(a, b)
		local x, y = a[key], b[key]
		if x == nil or y == nil then
			if x == nil and y == nil then return (a.name or "") < (b.name or "") end
			return y == nil
		end
		if type(x) == "string" then
			x, y = x:lower(), tostring(y):lower()
			if asc then return x > y end
			return x < y
		end
		if asc then return x < y end
		return x > y
	end)
	return list
end
SUI.SortRows = sortRows

local function money(c)
	if not c then return AuctionIQ.Theme.Color("muted", "-") end
	return AuctionIQ.Theme.Color(c >= 0 and "ok" or "bad", AuctionIQ.FormatMoney(c))
end

--- The queue entry for one of a scanned recipe's two crafts, exactly as the scan found it: the
--- plain craft, or (conc) the Concentration craft, with the reagents the scan picked. A scan saved
--- before reagent slots were kept is worked out again, and queued only if it still finds the same
--- craft at the same quality. Returns the entry, or nil and why.
function SUI.ScanEntry(r, conc)
	if not r or r.header then return nil, "pick a recipe first" end
	if conc and not r.concProfit then return nil, "this recipe has no Concentration craft" end
	if not conc and not r.profit then return nil, "this recipe has no plain craft with a price" end
	local e = AuctionIQ.Queue.FromScan(AuctionIQ.CharacterKey(), AuctionIQ.Me(), r, conc)
	if e then return e end
	local ok, result = pcall(AuctionIQ.Advisor.Analyze, r.recipeID, { professionID = AuctionIQ.OpenProfessionID() })
	if not (ok and result) then return nil, "open the profession to queue it" end
	local pick = conc and result.bestConc or (not conc and result.best)
	if not pick or pick.quality ~= (conc and r.concQuality or r.quality) then
		return nil, "the best craft has changed since the scan. Scan again, then queue it"
	end
	return AuctionIQ.Queue.FromRow(result, pick)
end

--- The card's Craft button: crafts the picked craft now, as many as the card says, up to what
--- you can make. It casts straight away; nothing is added to the queue.
function SUI.CraftAction(r, conc, n, can, queueOff)
	local k = math.max(1, math.min(n or 1, (can and can > 0) and can or 1))
	-- queueOff: the Queue button's reason it can't, which is this one's too (no second ScanEntry)
	local off = queueOff or can == 0 and ("You don't have the reagents" .. (conc and " or Concentration" or "") .. " for one.") or nil
	return { label = string.format("Craft %d", k), off = off,
		tip = "Crafts it now, " .. k .. (k == 1 and " time" or " times") .. ", with the reagents the scan picked"
			.. (conc and " and Concentration" or "") .. ". Nothing is added to the queue.",
		run = function()
			local entry, err = SUI.ScanEntry(r, conc)
			if not entry then AuctionIQ.Print("can't craft that: " .. tostring(err)); return false end
			entry.direct, entry.qty = true, k
			local ok, w = AuctionIQ.Queue.Craft(entry, k)
			if not ok then AuctionIQ.Print("can't craft " .. (r.name or "that") .. ": " .. tostring(w)) end
			return ok
		end }
end

local function queueRow(r)
	if mode == "recipes" then return SUI.QueueSelected(false, 1, r) end
	if not r.row or not r.result then
		return false
	elseif mode == "orders" then
		AuctionIQ.Queue.Add(r.result, r.row, 1, { orderID = r.orderID, customer = r.from, special = r.kp })
	else
		AuctionIQ.Queue.Add(r.result, r.row, 1, { firstCraft = true })
	end
	AuctionIQ.Print("queued 1 x " .. (r.name or "?"))
	return true
end

-- The selected recipe's scan row, if it's still in the list.
local function selectedRow()
	if not selected then return nil end
	for _, d in ipairs(data) do if not d.header and d.recipeID == selected then return d end end
end
SUI.SelectedRow = selectedRow

--- Queue n of the selected recipe's plain craft, or (conc) its Concentration craft. r picks a row
--- other than the selected one. Returns true, or false and why (also printed).
function SUI.QueueSelected(conc, n, r)
	r = r or selectedRow()
	n = math.max(1, math.floor(n or qty or SUI.Suggest(r)))
	local e, why = SUI.ScanEntry(r, conc)
	if not e then
		AuctionIQ.Print("can't queue that: " .. why)
		return false, why
	end
	AuctionIQ.Queue.AddEntry(e, n)
	AuctionIQ.Print(string.format("queued %d x %s (Q%d%s)", n, r.name or "?", e.quality or 0,
		e.concentration and (", Concentration " .. e.concentration .. " points") or ", no Concentration"))
	return true
end

--- Select a recipe in the Recipes list (as a click does); the quantity goes back to the suggestion.
function SUI.Select(recipeID)
	if recipeID ~= selected then qty = nil end
	-- the Details view follows the picked recipe; a click on the list means it isn't showing
	selected = recipeID
	return SUI.Refresh()
end
function SUI.Selected() return selected end
function SUI.SetQty(n) qty = math.max(1, math.min(999, math.floor(n or 1))); return SUI.Refresh() end
function SUI.Qty()
	-- the card's amount when it's showing this recipe (it suggests for the craft it queues)
	local lp = SUI.lastPanel
	return qty or (lp and lp.n and lp.recipeID == selected and lp.n) or SUI.Suggest(selectedRow())
end

local function click(i)
	local r = data[i + offset]
	if not r then return end
	if mode ~= "recipes" then
		SUI.selRow = SUI.RowKey(r)
		if IsShiftKeyDown and IsShiftKeyDown() then queueRow(r)
		elseif mode == "orders" then AuctionIQ.Orders.Open(r.order, r.recipeID)
		elseif C_TradeSkillUI.OpenRecipe then C_TradeSkillUI.OpenRecipe(r.recipeID) end
		SUI.Refresh()
		return
	end
	if r.header then return end
	-- a click selects the recipe and opens it; queueing is the strip's buttons, so it's always the craft shown there
	if C_TradeSkillUI.OpenRecipe and C_Timer then
		-- opening the recipe makes the advisor work it out and redraw this window next frame: draw
		-- once then, not now and again then (each redraw builds the side card)
		if r.recipeID ~= selected then qty = nil end
		selected = r.recipeID
		C_TradeSkillUI.OpenRecipe(r.recipeID)
		C_Timer.After(0, function() if SUI.drawnSel ~= selected then SUI.Refresh() end end)
		return
	end
	SUI.Select(r.recipeID)
	if C_TradeSkillUI.OpenRecipe then C_TradeSkillUI.OpenRecipe(r.recipeID) end
end
SUI.Click = click

--- A work order's or first craft's key, to keep it selected across redraws.
function SUI.RowKey(d) return d and (d.orderID and ("o" .. d.orderID) or ("r" .. tostring(d.recipeID))) or nil end

local function kpTag(yes) return yes and AuctionIQ.Theme.Color("accent", " 1KP") or "" end

--- Hover lines for a work order or first craft row (also used by the tests).
function SUI.OrderLines(d)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local lines = { { T.Color("accent", d.name or "?") .. kpTag(d.kp or not d.orderID) } }
	if d.orderID then
		table.insert(lines, { d.kind .. " order", d.from })
		if d.expansion then table.insert(lines, { "Expansion", d.expansion .. (d.current and "" or T.Color("muted", "  (older)")) }) end
		if d.minQuality then table.insert(lines, { "Asks for at least", AuctionIQ.Window.QualityIcon(d.minQuality, 14, d.tiers) }) end
		local B = AuctionIQ.Window.Book
		table.insert(lines, B.Head("Revenue"))
		table.insert(lines, B.Line("Commission, after the consortium's cut", d.commission or 0))
		for _, rw in ipairs(d.rewards) do
			local name = (C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(rw.id)) or ("item " .. rw.id)
			local label = rw.count .. " x " .. name .. (rw.knowledge and T.Color("accent", "  knowledge") or "")
			table.insert(lines, rw.value and B.Line(label, rw.value) or B.Text(label, T.Color("muted", "can't be sold"), "muted"))
		end
		if d.ok and d.have then
			table.insert(lines, { "Reagents", T.Color("ok", "you have them all") })
		elseif d.ok then
			table.insert(lines, { T.Color("bad", "Missing reagents") })
			for _, l in ipairs(d.missing or {}) do
				table.insert(lines, { "  " .. (l.name or "?") .. (l.rank and (" " .. AuctionIQ.Window.QualityIcon(l.rank, 12, l.tiers)) or ""),
					string.format("have %d, need %d", l.have, l.need) })
			end
			if not (d.missing and d.missing[1]) then table.insert(lines, { "  Concentration", T.Color("bad", "not enough right now") }) end
		end
		if d.ok then
			-- commission and rewards less your reagents, then what procs save on average
			local pays = (d.commission or 0) + (d.rewardValue or 0)
			table.insert(lines, B.Head("Costs"))
			table.insert(lines, B.Line("Your reagents", -(d.cost or 0), true))
			local procs = (d.profit or 0) - (pays - (d.cost or 0))
			if math.abs(procs) >= 100 then table.insert(lines, B.Line("Resourcefulness, on average", procs)) end
			table.insert(lines, B.Total("Profit", d.profit))
			if d.concentration then table.insert(lines, { T.Color("muted", "Needs " .. d.concentration .. " Concentration to reach the quality asked.") }) end
		elseif d.learned == false then
			table.insert(lines, { T.Color("bad", "You haven't learned this recipe.") })
		elseif d.unpriced then
			local n = (C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(d.unpriced)) or ("item " .. d.unpriced)
			table.insert(lines, { T.Color("bad", "No price for " .. n .. ": TSM has no value for it, so the cost can't be worked out.") })
		else
			table.insert(lines, { T.Color("bad", "No craft reaches the quality this order asks for.") })
		end
		table.insert(lines, { T.Color("muted", "Profit counts only rewards that sell. Click to open, shift-click to queue.") })
	else
		table.insert(lines, { "First craft gives", T.Color("accent", "1 knowledge point") })
		table.insert(lines, { "Cheapest reagents", M(d.cost or 0) })
		table.insert(lines, { "The item sells for, after the cut", d.value and M(d.value) or T.Color("muted", "no price") })
		if d.net then table.insert(lines, { d.net >= 0 and "Profit on top of the point" or "The point costs you", money(d.net >= 0 and d.net or -d.net) }) end
		table.insert(lines, { T.Color("muted", "Click to open, shift-click to queue. Queue all adds every one.") })
	end
	return lines
end

--- The Work orders Reagents cell: "Have" (green) when you hold every reagent you supply, "Need" (red)
--- when any is short, "Have" too when the customer supplies them all.
function SUI.ReagentsCell(d)
	local T = AuctionIQ.Theme
	if not d.reagentsNeed then return T.Color("muted", "-") end
	if d.reagentsNeed <= 0 or d.reagentsHave >= d.reagentsNeed then return T.Color("ok", "Have") end
	return T.Color("bad", "Need")
end

--- Which statement each Work orders column shows on hover: Reagents the reagents you supply with
--- what you hold of each, Profit the statement with its rewards itemised. The others: the row's hover.
SUI.ORDER_HOVER = { [2] = 5, [3] = 4 }

--- A work order's statements: rewards (3), profit (4) or crafting costs (5), laid out like a
--- statement (AuctionIQ.Window.Book). nil for the rest.
function SUI.OrderCellLines(d, col)
	local T, M, B = AuctionIQ.Theme, AuctionIQ.FormatMoney, AuctionIQ.Window.Book
	if col == 3 then
		local lines = { B.Head("Rewards") }
		for _, rw in ipairs(d.rewards) do
			local name = (C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(rw.id)) or ("item " .. rw.id)
			local label = AuctionIQ.Window.ItemIcon(rw.id, 14) .. rw.count .. " x " .. name .. (rw.knowledge and T.Color("accent", "  knowledge") or "")
			table.insert(lines, rw.value and B.Line(label, rw.value) or B.Text(label, T.Color("muted", "can't be sold"), "muted"))
		end
		if not d.rewards[1] then table.insert(lines, B.Note("No rewards beyond the commission.")) end
		table.insert(lines, B.Total("Total", d.rewardValue or 0))
		table.insert(lines, B.Note("Sellable rewards at what they bring after the AH cut."))
		return lines
	elseif col == 4 and d.ok then
		local pays = (d.commission or 0) + (d.rewardValue or 0)
		local procs = (d.profit or 0) - (pays - (d.cost or 0))
		local lines = { B.Head("Revenue"), B.Line("Commission, after the consortium's cut", d.commission or 0) }
		for _, rw in ipairs(d.rewards or {}) do
			local name = (C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(rw.id)) or ("item " .. rw.id)
			local label = AuctionIQ.Window.ItemIcon(rw.id, 14) .. rw.count .. " x " .. name .. (rw.knowledge and T.Color("accent", "  knowledge") or "")
			table.insert(lines, rw.value and B.Line(label, rw.value) or B.Text(label, T.Color("muted", "can't be sold"), "muted"))
		end
		table.insert(lines, B.Head("Costs"))
		table.insert(lines, B.Line("Reagents you supply", -(d.cost or 0), true))
		if math.abs(procs) >= 100 then table.insert(lines, B.Line("Resourcefulness, on average", procs)) end
		table.insert(lines, B.Total("Profit", d.profit))
		for _, l in ipairs(AuctionIQ.Advisor.CraftOrSellLines(d.result, d.row)) do table.insert(lines, l) end
		if d.concentration then table.insert(lines, B.Note("Needs " .. math.floor(d.concentration + 0.5) .. " Concentration to reach the quality asked.")) end
		return lines
	elseif col == 5 and d.ok then
		local lines = { B.Head("Crafting costs") }
		for _, l in ipairs(d.costLines or {}) do
			local label = AuctionIQ.Window.ItemIcon(l.id, 14) .. l.n .. " x " .. (l.name or "?") .. (l.rank and (" " .. AuctionIQ.Window.QualityIcon(l.rank, 12, l.tiers)) or "")
				.. T.Color(l.have >= l.n and "ok" or "bad", string.format("  (have %d)", l.have))
			table.insert(lines, l.total and B.Line(label, -l.total, true) or B.Text(label, T.Color("bad", "no price"), "bad"))
			for _, t in ipairs(AuctionIQ.Advisor.HeldText(l)) do table.insert(lines, t) end
		end
		if not (d.costLines and d.costLines[1]) then table.insert(lines, B.Note("The customer provides every reagent.")) end
		table.insert(lines, B.Total("Total", -(d.cost or 0)))
		table.insert(lines, B.Note("Only what you supply: the customer's reagents aren't counted."))
		return lines
	end
	return nil
end

local function itemName(id)
	if id == "concentration" then return "Concentration" end
	return id and ((C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(id)) or ("item " .. id)) or nil
end

--- The reagents one craft needs that you hold too few of, by name ("A, B"), any rank counting.
--- acc: the craft's accounts. nil when you hold enough of all of them.
function SUI.ShortNames(acc, recipeID)
	local out = {}
	for _, g in ipairs(AuctionIQ.Scan.Needs(acc, recipeID) or {}) do
		if g.have < g.need then out[#out + 1] = itemName(g.itemID) end
	end
	return #out > 0 and table.concat(out, ", ") or nil
end

--- Have and need for one craft, per reagent and rank, as CraftSim's reagent hover lists them: each
--- reagent with what you hold of all its ranks against what the craft takes, and under it each rank
--- (the scan's mix in the need). conc: the Concentration craft's reagents.
function SUI.NeedLines(r, conc)
	local T, Wn = AuctionIQ.Theme, AuctionIQ.Window
	local acc = conc and r.concAccounts or r.accounts
	local needs = AuctionIQ.Scan.Needs(acc, r.recipeID)
	local lines = { { T.Color("accent", r.name or "?"), T.Color("muted", conc and "With Concentration" or "Without Concentration") } }
	if not needs then
		lines[#lines + 1] = { T.Color("muted", "Scan the profession to see its reagents.") }
		return lines
	end
	lines[#lines + 1] = { T.Color("muted", "Reagents for one craft"), T.Color("muted", "have / need") }
	local mixed
	for _, g in ipairs(needs) do
		local enough = g.have >= g.need
		lines[#lines + 1] = { Wn.ItemIcon(g.itemID, 14) .. " " .. (itemName(g.itemID) or "?"),
			T.Color(enough and "ok" or "bad", string.format("%d / %d", g.have, g.need)) }
		if #g.ranks > 1 then
			for _, x in ipairs(g.ranks) do
				local txt = x.need > 0 and string.format("%d / %d", x.have, x.need) or tostring(x.have)
				lines[#lines + 1] = { "      " .. Wn.QualityIcon(x.rank, 13, x.tiers) .. T.Color("muted", " rank " .. (x.rank or "?")),
					T.Color(x.need > 0 and (x.have >= x.need and "ok" or "gold") or "muted", txt) }
			end
		end
		if enough and g.exact < 1 then mixed = true end
	end
	local can = conc and r.canMakeConc or r.canMake
	if can then lines[#lines + 1] = { "Max you can make now", tostring(can) } end
	local short = SUI.ShortNames(acc, r.recipeID)
	if short then lines[#lines + 1] = { T.Color("bad", "Short of " .. short) } end
	if mixed then
		lines[#lines + 1] = { T.Color("muted", "Ranks count together: a reagent you hold at another rank than the scan picked fills in, which can change the quality.") }
	end
	return lines
end

--- A Recipes cell's own hover, in Book lines: the reagents column shows each reagent at what it
--- costs you (the opportunity cost of yours), the profit columns the craft's statement and craft or
--- sell. nil for the other cells (the recipe's general hover).
function SUI.RecipeCellLines(r, col)
	if not r or r.header then return nil end
	-- Make (3): the reagents for one craft of the best pick, have against need
	if col == 3 then return SUI.NeedLines(r, r.bestConc) end
	-- Profit (2): the best pick's statement, plain or with Concentration
	if col ~= 2 then return nil end
	local acc, title
	if r.bestConc then acc, title = r.concAccounts, "With Concentration" else acc, title = r.accounts, "Without Concentration" end
	if not acc then return nil end
	local T = AuctionIQ.Theme
	local lines = { { T.Color("accent", r.name or "?"), T.Color("muted", title) } }
	for _, l in ipairs((AuctionIQ.CraftBook(acc))) do lines[#lines + 1] = l end
	return lines
end

local function hover(owner, i, col)
	local r = data[i + offset]
	if not r then return end
	if mode == "orders" then
		local part = SUI.ORDER_HOVER[col]
		AuctionIQ.Window.Tooltip(owner, part and SUI.OrderCellLines(r, part) or SUI.OrderLines(r)); return
	end
	if mode ~= "recipes" then AuctionIQ.Window.Tooltip(owner, SUI.OrderLines(r)); return end
	local T = AuctionIQ.Theme
	local cell = SUI.RecipeCellLines(r, col)
	if cell then AuctionIQ.Window.Tooltip(owner, cell); return end
	if r.header then
		AuctionIQ.Window.Tooltip(owner, { { T.Color("accent", r.expansion) }, { T.Color("muted", r.current
			and "Recipes from the current expansion." or "Older expansion recipes: usually fewer buyers, so check Sold/day. Click to hide them.") } })
		return
	end
	local lines = { { T.Color("accent", r.name or "?") } }
	if r.expansion then table.insert(lines, { "Expansion", r.expansion .. (r.current and "" or T.Color("muted", "  (older)")) }) end
	if r.quality then table.insert(lines, { "Best without Concentration", AuctionIQ.Window.QualityIcon(r.quality, 14, r.tiers) .. " " .. AuctionIQ.FormatMoney(r.profit) }) end
	if r.cost then table.insert(lines, { "Reagents", AuctionIQ.FormatMoney(r.cost) }) end
	if r.perPoint then
		table.insert(lines, { "Best with Concentration", AuctionIQ.Window.QualityIcon(r.concQuality, 14, r.tiers) .. " " .. AuctionIQ.FormatMoney(r.concProfit) })
		local gain = r.concProfit and (r.concProfit - math.max(0, r.profit or 0))
		if gain then table.insert(lines, { "  More than the plain craft", AuctionIQ.FormatMoney(gain) .. " per craft" }) end
		if r.gainPerPoint then table.insert(lines, { string.format("  Extra per expected point (%d points)", r.concentration or 0), AuctionIQ.FormatMoney(r.gainPerPoint) }) end
		table.insert(lines, { T.Color("muted", "  Whole profit per point (as CraftSim)"), AuctionIQ.FormatMoney(r.perPoint) })
	end
	local short = itemName
	if r.canMake then
		local missing = r.canMake == 0 and SUI.ShortNames(r.accounts, r.recipeID)
		table.insert(lines, { "Max you can make now", r.canMake .. (missing and T.Color("muted", "  short of " .. missing)
			or (r.shortItem and T.Color("muted", "  until " .. short(r.shortItem) .. " runs out") or "")) })
	end
	if r.canMakeConc then
		table.insert(lines, { "  with Concentration", r.canMakeConc .. (r.shortConc and T.Color("muted", "  until " .. short(r.shortConc) .. " runs out") or "") })
	end
	table.insert(lines, { T.Color("muted", "Counts use the scan's best reagents and finishing reagents, any rank of each, from bags, banks and the warband bank. Hover Make for each reagent.") })
	table.insert(lines, { "Sold per day, region", r.soldPerDay and string.format("%.1f", r.soldPerDay) or "-" })
	local dm = r.item and AuctionIQ.Demand and AuctionIQ.Demand.Estimate(r.item)
	if dm then table.insert(lines, { "Sales a day (" .. AuctionIQ.Demand.SOURCE[dm.source] .. ")", AuctionIQ.Demand.Rate(dm.units) }) end
	table.insert(lines, { "Gold a day", AuctionIQ.FormatMoney(r.perDay) })
	if dm then table.insert(lines, { T.Color("muted", AuctionIQ.Demand.Text(dm)) }) end
	local bc = r.bc
	if bc and bc.buy then
		table.insert(lines, { T.Color("accent", "Buy or craft, per item") })
		table.insert(lines, { "  Cheapest listing", AuctionIQ.FormatMoney(bc.buy) })
		if bc.craft then table.insert(lines, { "  Crafting it", AuctionIQ.FormatMoney(bc.craft) }) end
		if bc.resell then table.insert(lines, { "  Resells for, after cut", AuctionIQ.FormatMoney(bc.resell) }) end
		if bc.save and bc.save > 0 then
			table.insert(lines, { "  Buying saves", T.Color("ok", AuctionIQ.FormatMoney(bc.save)) })
		end
		if bc.flip and bc.flip > 0 then
			table.insert(lines, { "  Buy and relist for", T.Color("ok", "+" .. AuctionIQ.FormatMoney(bc.flip)) })
		end
		table.insert(lines, { T.Color("muted", "The cheapest listing may be only a few items; check the AH before buying out.") })
	end
	if r.perPoint then table.insert(lines, { T.Color("muted", "Gold a day counts Concentration crafts up to what a day's refill (about 250) pays for.") }) end
	table.insert(lines, { T.Color("muted", "Click to select and open it. Queue it with the buttons under the list.") })
	AuctionIQ.Window.Tooltip(owner, lines)
end

local fetchNote -- why the last order fetch came back empty, if it did
--- Ask the game for every patron, personal, public and guild order, then redraw.
function SUI.FetchOrders()
	fetchNote = nil
	local started = AuctionIQ.Orders.Fetch(function(_, why)
		fetchNote = why
		if mode == "orders" then SUI.Refresh() end
	end)
	if mode == "orders" then SUI.Refresh() end
	return started
end
local function setMode(m)
	mode = (mode == m and m ~= "recipes") and "recipes" or m -- a lit list button toggles back to Recipes
	offset = 0
	if mode == "orders" then SUI.FetchOrders() end
	SUI.Refresh()
end
SUI.SetMode = function(m) mode = m; offset = 0; if m == "orders" then SUI.FetchOrders() end return SUI.Refresh() end
function SUI.Mode() return mode end
--- Sort by a column (as a header click does): a new column sorts it biggest first, the same one flips.
function SUI.SortBy(key)
	local s = SORT[listKey()]
	if s.key == key then s.asc = not s.asc else s.key, s.asc = key, false end
	offset = 0
	return SUI.Refresh()
end

-- A plain link-like button on the strip: its text, clickable, sized to it.
local function stripLink(parent, fn, tip)
	local Wd = AuctionIQ.Window
	local b = CreateFrame("Button", nil, parent)
	b:SetSize(90, STRIP_H - 4)
	b.text = Wd.OneLine(Wd.Text(b, 0, -4, 90, "RIGHT", "GameFontHighlightSmall"))
	b:SetScript("OnClick", fn)
	b:SetScript("OnEnter", function(self) Wd.Tooltip(self, tip) end)
	b:SetScript("OnLeave", function() GameTooltip:Hide() end)
	return b
end

-- The Craft list's card, under the list: the recipe's name, its two crafts side by side as tiles
-- (with and without Concentration, the better one outlined and tagged BEST), what sells a day and
-- how many you can make as two chips, one warning when there is one, and Queue and Details.
-- Built once; SUI.DrawCard fills it.
local CARD_PAD = 10
local function newCard(parent, width, height, onStep)
	local Wd, T = AuctionIQ.Window, AuctionIQ.Theme
	local c = CreateFrame("Frame", nil, parent)
	c:SetSize(width, height)
	c.width = width
	c.bg = T.BorderCard(c, 0, 0, width, height)
	-- as ElvUI lays out its own windows: the card is the window's grey with a black edge, and only
	-- the tiles and chips on it are the dark cards, so their edges show against it
	c.bg:SetColorTexture(0, 0, 0, 0)
	local top = c:CreateTexture(nil, "ARTWORK")
	top:SetPoint("TOPLEFT", 0, 0); top:SetSize(width, 2)
	T.AccentTexture(top)
	local IW = width - 2 * CARD_PAD
	c.title = Wd.OneLine(Wd.Text(c, CARD_PAD, -10, IW, "LEFT", "GameFontNormal"))
	T.TitleFont(c.title, 13, "bold")
	local function hit(x, y, w, h)
		local b = CreateFrame("Button", nil, c)
		b:SetPoint("TOPLEFT", x, y); b:SetSize(w, h)
		b:SetScript("OnEnter", function(self) if self.tip and self.tip[1] then Wd.Tooltip(self, self.tip) end end)
		b:SetScript("OnLeave", function() GameTooltip:Hide() end)
		return b
	end
	-- the tiles and chips are cards on the card: they sit on their own layer above it
	local body = CreateFrame("Frame", nil, c)
	body:SetPoint("TOPLEFT", 0, 0); body:SetSize(width, height)
	c.body = body
	-- up to three tiles side by side (two crafts, or an order's Pays, Reagents and Profit); one alone
	-- takes the whole width
	-- each tile one line: the Concentration it takes on the left, the profit on the right
	local TY, TH, GAP = -32, 24, 6
	c.tiles = {}
	for k = 1, 3 do
		local t = { k = k }
		t.card = T.BorderCard(body, 0, TY, 10, TH)
		t.edges = {}
		for e = 1, 4 do
			local tex = body:CreateTexture(nil, "ARTWORK")
			T.AccentTexture(tex) -- follows the theme colour when ElvUI or ToxiUI changes it
			tex:Hide()
			t.edges[e] = tex
		end
		t.wash = body:CreateTexture(nil, "BORDER")
		t.head = Wd.OneLine(Wd.Text(body, 0, 0, 100, "LEFT", "GameFontDisableSmall"))
		t.value = Wd.OneLine(Wd.Text(body, 0, 0, 100, "RIGHT", "GameFontHighlight"))
		T.TitleFont(t.value, 13, "bold")
		t.sub = Wd.OneLine(Wd.Text(body, 0, 0, 100, "LEFT", "GameFontDisableSmall"))
		t.tagBg = body:CreateTexture(nil, "ARTWORK", nil, 2) -- over the tile's edge it sits on
		T.AccentTexture(t.tagBg)
		t.tag = Wd.Text(body, 0, 0, 30, "CENTER", "GameFontNormalSmall")
		T.TitleFont(t.tag, 8, "bold")
		t.tag:SetText("BEST")
		t.hit = hit(0, TY, 10, TH)
		c.tiles[k] = t
	end
	c.TY, c.TH, c.GAP, c.IW, c.shift = TY, TH, GAP, IW, 0
	-- two chips under the tiles: the number, then what it is
	local CY0 = TY - TH - GAP
	local cw = math.floor((IW - 4) / 2)
	c.chips = {}
	for k = 1, 2 do
		local x = CARD_PAD + (k - 1) * (cw + 4)
		local ch = { card = T.BorderCard(body, x, CY0, k == 1 and cw or IW - cw - 4, 20), x = x, w = k == 1 and cw or IW - cw - 4 }
		ch.text = Wd.OneLine(Wd.Text(body, x + 7, CY0 - 4, (k == 1 and cw or IW - cw - 4) - 10, "LEFT", "GameFontHighlightSmall"))
		ch.hit = hit(x, CY0, k == 1 and cw or IW - cw - 4, 20)
		c.chips[k] = ch
	end
	-- the warning, on a dark gold strip
	local WY = CY0 - 20 - GAP
	c.warnBg = body:CreateTexture(nil, "BORDER")
	c.warnBg:SetPoint("TOPLEFT", CARD_PAD, WY); c.warnBg:SetSize(IW, 18)
	c.warnBg:SetColorTexture(0.22, 0.17, 0.06, 1)
	c.warn = Wd.OneLine(Wd.Text(body, CARD_PAD + 7, WY - 3, IW - 14, "LEFT", "GameFontNormalSmall"))
	c.warn:SetTextColor(0.95, 0.71, 0.23) -- amber whatever the theme colour, so it reads as a warning
	c.warnHit = hit(CARD_PAD, WY, IW, 18) -- its hover: the craft-or-sell sums behind it
	c.note = Wd.Text(c, CARD_PAD, -32, IW, "LEFT", "GameFontDisableSmall")
	-- Queue (with - and + beside it), and Details under it
	local function button(label, w, h, primary)
		local b = T.Button(c, label, w, h)
		if primary then T.Primary(b) end
		b:SetScript("OnClick", function(self) if self.run and not self.blocked then self.run(self) end end)
		local enter = b.GetScript and b:GetScript("OnEnter")
		b:SetScript("OnEnter", function(self)
			if type(enter) == "function" then enter(self) end
			if self.tipText or self.blocked then Wd.Tooltip(self, { { self.label or "" }, { T.Color("muted", self.blocked or self.tipText) } }) end
		end)
		return b
	end
	-- the bottom row: Craft (when the card has one) and Details side by side, else Details alone
	c.craft = button("Craft", math.floor((IW - 4) / 2), 22)
	c.craft:SetPoint("BOTTOMLEFT", CARD_PAD, 8)
	c.details = button("Details", IW, 22)
	c.details:SetPoint("BOTTOMRIGHT", -CARD_PAD, 8)
	c.queue = button("", IW - 56, 26, true)
	c.queue:SetPoint("BOTTOMLEFT", CARD_PAD, 34)
	c.steps = {}
	for k, d in ipairs({ -1, 1 }) do
		local b = T.Button(c, d < 0 and "-" or "+", 24, 26)
		b:SetPoint("BOTTOMLEFT", CARD_PAD + IW - (k == 1 and 52 or 24), 34)
		b:SetScript("OnClick", function() onStep(IsShiftKeyDown and IsShiftKeyDown() and d * 10 or d) end)
		local enter = b.GetScript and b:GetScript("OnEnter")
		b:SetScript("OnEnter", function(self)
			if type(enter) == "function" then enter(self) end
			Wd.Tooltip(self, { { d < 0 and "One fewer" or "One more" }, { T.Color("muted", "How many to queue. Shift-click for 10 at a time.") } })
		end)
		c.steps[k] = b
	end
	c:Hide()
	return c
end

local function setAction(b, a)
	b:SetShown(a ~= nil)
	if not a then return end
	b.label, b.run, b.tipText, b.blocked = a.label, a.run, a.tip, a.off
	b:SetText(a.label or "")
	if b.SetAlpha then b:SetAlpha(a.off and 0.5 or 1) end
end

--- Fill the card from d (SUI.RecipePanel's): title, item, tiles = { { head, value, sub, best, tip } },
--- chips = { { text, tip } }, warn, actions = { queue, details }; or, with no tiles, a note. Returns d.
function SUI.DrawCard(c, d)
	local Wd, T = AuctionIQ.Window, AuctionIQ.Theme
	local tc = d.item and Wd.ItemColor(d.item) or (d.item == nil and T.accent) or Wd.WHITE
	c.title:SetTextColor(tc[1], tc[2], tc[3])
	c.title:SetText((d.item and Wd.ItemIcon(d.item, 16) or "") .. (d.title or ""))
	local tiles = d.tiles or {}
	local n = #tiles
	local IW, TY, TH, GAP = c.IW, c.TY, c.TH, c.GAP
	local tw = n > 1 and math.floor((IW - (n - 1) * GAP) / n) or IW
	-- d.twoRows (an order's three): two tiles over one, everything under them moves down a row
	local twoRows = d.twoRows and n == 3
	local half = math.floor((IW - GAP) / 2)
	local shift = twoRows and (TH + GAP) or 0
	if c.shift ~= shift then
		c.shift = shift
		local CY0 = TY - TH - GAP - shift
		for _, ch in ipairs(c.chips) do
			ch.card:Place(ch.x, CY0, ch.w, 20)
			ch.text:ClearAllPoints(); ch.text:SetPoint("TOPLEFT", ch.x + 7, CY0 - 4)
			ch.hit:ClearAllPoints(); ch.hit:SetPoint("TOPLEFT", ch.x, CY0)
		end
		local WY = CY0 - 20 - GAP
		c.warnBg:ClearAllPoints(); c.warnBg:SetPoint("TOPLEFT", CARD_PAD, WY)
		c.warn:ClearAllPoints(); c.warn:SetPoint("TOPLEFT", CARD_PAD + 7, WY - 3)
		c.warnHit:ClearAllPoints(); c.warnHit:SetPoint("TOPLEFT", CARD_PAD, WY)
	end
	local p = T.Px(c)
	for k, t in ipairs(c.tiles) do
		local x = tiles[k]
		local on = x ~= nil
		local tx = CARD_PAD + (k - 1) * (tw + GAP)
		local w = (k == n and n > 1) and (IW - (n - 1) * (tw + GAP)) or tw
		local ty = TY
		if twoRows then
			-- the first two side by side, the last across the whole width under them
			tx = k == 3 and CARD_PAD or CARD_PAD + (k - 1) * (half + GAP)
			w = k == 3 and IW or k == 2 and (IW - half - GAP) or half
			ty = k == 3 and (TY - TH - GAP) or TY
		end
		t.x, t.y, t.w = tx, ty, w
		t.card:Visible(on)
		if on then t.card:Place(tx, ty, w, TH) end
		local best = on and x.best == true and n > 1
		for e, g in ipairs({ { 0, 0, w, p }, { 0, -(TH - p), w, p }, { 0, 0, p, TH }, { w - p, 0, p, TH } }) do
			local edge = t.edges[e]
			edge:ClearAllPoints(); edge:SetPoint("TOPLEFT", tx + g[1], ty + g[2]); edge:SetSize(g[3], g[4])
			edge:SetShown(best)
		end
		t.wash:ClearAllPoints(); t.wash:SetPoint("TOPLEFT", tx, ty); t.wash:SetSize(w, TH); t.wash:SetShown(best)
		if best then
			-- in today's theme colour, and BEST in the text colour that reads on it (as Primary buttons do)
			t.wash:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 0.08)
			local on = T.OnAccent(T.accent)
			t.tag:SetTextColor(on[1], on[2], on[3])
		end
		local dim = on and x.dim
		-- three tiles (an order) are narrow: tighter padding so the name still fits beside the amount
		local pad, mid = (n > 2 and not twoRows) and 5 or 8, (n > 2 and not twoRows) and 4 or 8
		t.value:ClearAllPoints(); t.value:SetPoint("TOPLEFT", tx + pad, ty - 5); t.value:SetWidth(w - 2 * pad)
		t.value:SetText(not on and "" or dim and x.raw and T.Color("muted", AuctionIQ.FormatMoney(x.raw)) or x.value)
		-- the name and note take what the amount leaves
		local lw = w - 2 * pad - math.ceil(t.value:GetStringWidth() or 0) - mid
		t.head:ClearAllPoints(); t.head:SetPoint("TOPLEFT", tx + pad, ty - 7); t.head:SetWidth(lw)
		t.head:SetText(on and x.head or "")
		t.sub:SetText("") -- the details are on the tile's hover
		if t.head.SetAlpha then t.head:SetAlpha(dim and 0.55 or 1); t.value:SetAlpha(dim and 0.55 or 1); t.sub:SetAlpha(dim and 0.55 or 1) end
		-- BEST as a tab on the tile's top edge, at its right corner, clear of the name and amount
		t.tagBg:ClearAllPoints(); t.tagBg:SetPoint("TOPLEFT", tx + w - 36, ty + 5); t.tagBg:SetSize(28, 10)
		t.tag:ClearAllPoints(); t.tag:SetPoint("TOPLEFT", tx + w - 37, ty + 5); t.tag:SetWidth(30)
		t.tagBg:SetShown(best); t.tag:SetShown(best)
		t.hit:ClearAllPoints(); t.hit:SetPoint("TOPLEFT", tx, ty); t.hit:SetSize(w, TH)
		t.hit.tip = on and x.tip or false
		t.hit:SetShown(on and x.tip ~= nil)
	end
	local chips = d.chips or {}
	for k, ch in ipairs(c.chips) do
		local x = chips[k]
		ch.card:Visible(x ~= nil)
		ch.text:SetText(x and x.text or "")
		ch.hit.tip = x and x.tip or false
		ch.hit:SetShown(x ~= nil and x.tip ~= nil)
	end
	-- a caution sign before the warning (the dialog alert icon: in every edition)
	c.warnHit.tip = d.warnTip or false
	c.warnHit:SetShown(d.warn ~= nil and d.warnTip ~= nil)
	c.warn:SetText(d.warn and ("|TInterface\\DialogFrame\\UI-Dialog-Icon-AlertNew:13:13:0:0|t " .. d.warn) or "")
	c.warnBg:SetShown(d.warn ~= nil)
	c.note:SetText(n == 0 and (d.note or "") or "")
	local acts = d.actions or {}
	setAction(c.queue, acts[1])
	setAction(c.details, acts[2])
	setAction(c.craft, acts[3])
	if c.details.SetWidth then c.details:SetWidth(acts[3] and (IW - math.floor((IW - 4) / 2) - 4) or IW) end
	for _, b in ipairs(c.steps) do b:SetShown(acts[1] ~= nil and not d.noSteps) end
	-- no stepper (an order): the main button takes the whole width
	if c.queue.SetWidth then c.queue:SetWidth(d.noSteps and IW or IW - 56) end
	c:Show()
	return d
end

local function build()
	local Wd, T = AuctionIQ.Window, AuctionIQ.Theme
	frame = Wd.New("AuctionIQScan", "Crafting", NW, NH)
	local x = -26
	local function barButton(label, width, fn)
		local b = T.Button(frame.bar, label, width, 18)
		b:SetPoint("RIGHT", x, 0)
		b:SetScript("OnClick", fn)
		x = x - width - 4
		return b
	end
	-- Work orders and First crafts: Queue all, the way back to the Craft list, Scan and Claim next on
	-- the title bar. The Craft list has its own strip and footer instead.
	SUI.allButton = barButton("Queue all", 72, function()
		local added
		if mode == "recipes" then added = SUI.Fill() ~= nil else added = SUI.QueueAll() > 0 end
		-- as a recipe's Queue button does: a popped-out Queue window comes up to show what was added
		if added and not AuctionIQ.Window.InTabs("queue") then AuctionIQ.QueueUI.Show() end
	end)
	SUI.allButton:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.AllLines()) end)
	SUI.allButton:SetScript("OnLeave", function() GameTooltip:Hide() end)
	SUI.firstButton = barButton("First crafts", 86, function() setMode("first") end)
	SUI.ordersButton = barButton("Work orders", 90, function() setMode("orders") end)
	SUI.listButton = barButton("Craft list", 70, function() setMode("recipes") end)
	SUI.scanButton = barButton("Scan", 50, function() SUI.Start() end)
	-- Work orders: one button that walks the orders: claim, craft, turn in, next order
	SUI.nextButton = barButton("Claim next", 100, function() SUI.Next() end)
	SUI.nextButton:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.NextLines()) end)
	SUI.nextButton:SetScript("OnLeave", function() GameTooltip:Hide() end)
	status = Wd.Text(frame, 12, -31, W - 24) -- the wide window: between the title bar and the table card
	-- the Craft list's strip: Concentration now / most, and the other two lists with their counts
	SUI.strip = T.BorderCard(frame, GUT, STRIP_Y, NW - 2 * GUT, STRIP_H)
	SUI.concText = Wd.OneLine(Wd.Text(frame, GUT + 8, STRIP_Y - 6, 160, "LEFT", "GameFontHighlightSmall"))
	SUI.stripFirst = stripLink(frame, function() setMode("first") end,
		{ { "First crafts" }, { T.Color("muted", "Recipes that still give their first-craft knowledge point, and what each point costs.") } })
	-- from the list's edge, not the window's: Details widens the window to the right
	SUI.stripFirst:SetPoint("TOPRIGHT", frame, "TOPLEFT", NW - GUT - 8, STRIP_Y - 2)
	SUI.stripDot = Wd.Text(frame, 0, 0, 12, "CENTER", "GameFontDisableSmall")
	SUI.stripDot:ClearAllPoints(); SUI.stripDot:SetPoint("RIGHT", SUI.stripFirst, "LEFT", 0, 0)
	SUI.stripDot:SetText("·")
	-- the other narrow list: Work orders from the Craft list, the Craft list from Work orders
	SUI.stripOrders = stripLink(frame, function() setMode(mode == "orders" and "recipes" or "orders") end,
		{ { "Work orders or Craft list" }, { T.Color("muted", "Switch between the recipes you can craft and every order the game lists, with what it really pays.") } })
	SUI.stripOrders:SetPoint("RIGHT", SUI.stripDot, "LEFT", 0, 0)
	-- the footer: the status, and Fill queue and Scan
	SUI.footFill = T.Button(frame, "Fill queue", 80, 20)
	-- held at the list's right edge, so opening Details (which widens the window) doesn't move it
	SUI.footFill:SetPoint("TOPRIGHT", frame, "TOPLEFT", NW - GUT, FOOT_Y - 2)
	SUI.footFill:SetScript("OnClick", function()
		if SUI.Fill() ~= nil and not AuctionIQ.Window.InTabs("queue") then AuctionIQ.QueueUI.Show() end
	end)
	SUI.footFill:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.AllLines()) end)
	SUI.footFill:SetScript("OnLeave", function() GameTooltip:Hide() end)
	SUI.footScan = T.Button(frame, "Scan", 50, 20)
	SUI.footScan:SetPoint("RIGHT", SUI.footFill, "LEFT", -4, 0)
	SUI.footScan:SetScript("OnClick", function() SUI.Start() end)
	SUI.footNext = T.Button(frame, "Claim next", 100, 20)
	SUI.footNext:SetPoint("TOPRIGHT", frame, "TOPLEFT", NW - GUT, FOOT_Y - 2)
	SUI.footNext:SetScript("OnClick", function() SUI.Next() end)
	SUI.footNext:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.NextLines()) end)
	SUI.footNext:SetScript("OnLeave", function() GameTooltip:Hide() end)
	SUI.footNext:Hide()
	SUI.footAll = T.Button(frame, "Queue all", 74, 20)
	SUI.footAll:SetPoint("RIGHT", SUI.footNext, "LEFT", -4, 0)
	SUI.footAll:SetScript("OnClick", function()
		if SUI.QueueAll() > 0 and not AuctionIQ.Window.InTabs("queue") then AuctionIQ.QueueUI.Show() end
	end)
	SUI.footAll:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.AllLines()) end)
	SUI.footAll:SetScript("OnLeave", function() GameTooltip:Hide() end)
	SUI.footAll:Hide()
	for m, cols in pairs(COLS) do
		local narrow = m ~= "first"
		local ty = narrow and LY - 6 or -54 -- the rows' top, 6 under the card's
		local blank = {}
		for j, c in ipairs(cols) do blank[j] = { "", c[2], c[3], c[5] } end
		tables[m] = Wd.Table(frame, blank, narrow and NR or N, ty, H, click, hover, narrow and TWN or TWR)
		if m == "orders" then
			-- a Claim button at the start of each order's row
			for i, r in ipairs(tables[m]) do
				local b = T.Button(frame, "Claim", 50, H - 2)
				b:SetPoint("TOPLEFT", 12, ty - i * H + 2)
				local lvl = r.button and r.button.GetFrameLevel and r.button:GetFrameLevel()
				if lvl and b.SetFrameLevel then b:SetFrameLevel(lvl + 2) end
				b:SetScript("OnClick", function()
					-- say what went wrong instead of failing silently (errors are often hidden)
					local ok, err = xpcall(SUI.Claim, debugstack and function(m) return tostring(m) .. "\n" .. debugstack(2, 3, 0) end or tostring, data[i + offset])
					if not ok then AuctionIQ.Print("that step hit an error: " .. tostring(err)) end
				end)
				b:SetScript("OnEnter", function(self) Wd.Tooltip(self, SUI.ClaimLines(data[i + offset])) end)
				b:SetScript("OnLeave", function() GameTooltip:Hide() end)
				b:Hide()
				r.claim = b
			end
		end
		heads[m] = {}
		for j, c in ipairs(cols) do
			local hb = CreateFrame("Button", nil, frame)
			hb:SetPoint("TOPLEFT", c[2], ty + 2)
			hb:SetSize(c[3], 16)
			hb.text = Wd.OneLine(Wd.Text(frame, c[2], ty, c[3], c[5] or (j == 1 and "LEFT" or "RIGHT"), "GameFontDisableSmall"))
			hb:SetScript("OnClick", function() SUI.SortBy(c[4]) end)
			hb:SetScript("OnEnter", function(self) local tip = { { "Sort by " .. (NAMES[c[4]] or c[1]) } }
				tip[#tip + 1] = { T.Color("muted", "Click again to flip it.") }
				Wd.Tooltip(self, tip) end)
			hb:SetScript("OnLeave", function() GameTooltip:Hide() end)
			hb.key, hb.label = c[4], c[1]
			heads[m][j] = hb
		end
		-- each row a hairline under it and the selected one an accent bar on its left
		for i, r in ipairs(tables[m]) do
			local ry = ty - i * H
			local line = frame:CreateTexture(nil, "BACKGROUND", nil, 3)
			line:SetPoint("TOPLEFT", 7, ry + 3 - H)
			line:SetSize((narrow and TWN or TWR) + 8, T.Px(frame))
			line:SetColorTexture(0, 0, 0, 0.6)
			r.line = line
			local mark = frame:CreateTexture(nil, "ARTWORK")
			mark:SetPoint("TOPLEFT", 7, ry + 3)
			mark:SetSize(2, H)
			T.AccentTexture(mark)
			mark:Hide()
			r.mark = mark
			-- the selected row's wash above the table's card (it draws in BACKGROUND 1)
			if r.bg.SetDrawLayer then r.bg:SetDrawLayer("BACKGROUND", 2) end
		end
	end
	-- the table on its own dark card, as the design draws it (moved to the list showing)
	SUI.tableCard = T.BorderCard(frame, GUT, LY, TWN + 10, NCARD_H)
	sbWide = Wd.ScrollBar(frame, TWR + 4, -70, N * H)
	-- no "1-12 of 13" under it: the narrow list has no room for it (the footer counts the recipes)
	sbNarrow = Wd.ScrollBar(frame, TWN + 4, LY - 22, NR * H, true)
	scrollBar = sbNarrow
	SUI.scrollBar = scrollBar
	-- Work orders and First crafts: the selected row in a side panel right of the list
	detail = Wd.SidePanel(frame, SIDE, CARD_H, { rows = 5, srows = 7, buttons = 4,
		onAction = function(self) self.run(self) end })
	detail:SetPoint("TOPLEFT", W - SIDE - GUT, -48)
	-- the Craft list: the selected recipe on a card under the list, Queue with a quantity stepper
	cardN = newCard(frame, NW - 2 * GUT, PANEL_H, function(d) SUI.SetQty(SUI.Qty() + d) end)
	cardN:SetPoint("TOPLEFT", GUT, CY)
	SUI.BuildDetails()
	frame:EnableMouseWheel(true)
	frame:SetScript("OnMouseWheel", function(_, d)
		local n = shownRows()
		offset = math.max(0, math.min(math.max(0, #data - n), offset - d * 3))
		SUI.Refresh()
		scrollBar:Set(offset, n, #data)
	end)
	T.Fonts(frame)
	Wd.Attach("scan", frame)
end

-- Details: one item, over the list -----------------------------------------------------------------
local details -- the Details view, over the table while it's on
local detailsOn = false
-- the view opens right of the list and its card, as tall as both, and the window widens for it
local DW, DH = TWR + 10, NCARD_H + GUT + PANEL_H
local GAP, PAD, ROW = 8, 12, 15 -- room between cards, inside them, and between a card's rows

-- A section card of the Details view: a heading, a verdict line and label / value rows.
local function section(parent, x, y, w, nRows, vw)
	vw = vw or 100
	local Wd, T = AuctionIQ.Window, AuctionIQ.Theme
	local sc = { x = x, y = y, w = w }
	sc.card = T.BorderCard(parent, x, y, w, 40)
	sc.head = Wd.OneLine(Wd.Text(parent, x + PAD, y - 9, w - 2 * PAD, "LEFT", "GameFontNormalSmall"))
	T.TitleFont(sc.head, 10, "bold")
	sc.verdict = Wd.OneLine(Wd.Text(parent, x + PAD, y - 24, w - 2 * PAD, "LEFT", "GameFontHighlightSmall"))
	sc.rows = {}
	for k = 1, nRows do
		local ry = y - 42 - (k - 1) * ROW
		-- label and value never share pixels: the value takes the right vw, the label the rest less 4
		local r = { label = Wd.OneLine(Wd.Text(parent, x + PAD, ry, w - 2 * PAD - vw - 4, "LEFT", "GameFontHighlightSmall")),
			value = Wd.OneLine(Wd.Text(parent, x + w - PAD - vw, ry, vw, "RIGHT", "GameFontHighlightSmall")) }
		r.label:SetTextColor(T.muted[1], T.muted[2], T.muted[3])
		r.hit = CreateFrame("Button", nil, parent)
		r.hit:SetPoint("TOPLEFT", x + 2, ry + 1)
		r.hit:SetSize(w - 4, ROW)
		r.hit:SetScript("OnEnter", function(self) if self.tip then Wd.Tooltip(self, self.tip) end end)
		r.hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
		sc.rows[k] = r
	end
	return sc
end

local function fillSection(sc, head, d)
	local T = AuctionIQ.Theme
	sc.head:SetText(T.Color("accent", head))
	sc.verdict:SetText(d and d.verdict or "")
	local n = 0
	for k, r in ipairs(sc.rows) do
		local x = d and d.rows and d.rows[k]
		r.label:SetText(x and x[1] or ""); r.value:SetText(x and x[2] or "")
		r.hit.tip = x and x.tip or nil
		r.hit:SetShown(x ~= nil and x.tip ~= nil)
		if x then n = k end
	end
	return n
end

--- Build the Details view: a back bar, the break-even chart, then Price check and Will it sell side
--- by side, then What drives the cost. Every block sits on the table card's grid, 6 px apart.
function SUI.BuildDetails()
	local Wd, T = AuctionIQ.Window, AuctionIQ.Theme
	details = CreateFrame("Frame", nil, frame)
	details:SetPoint("TOPLEFT", NW, LY)
	details:SetSize(DW, DH)
	details:SetFrameLevel((frame.GetFrameLevel and frame:GetFrameLevel() or 1) + 20)
	details:EnableMouse(true) -- the list under it takes no clicks
	details.bg = details:CreateTexture(nil, "BACKGROUND")
	details.bg:SetAllPoints()
	-- the window's grey under it, as ElvUI lays out its windows: only the sections are dark
	details.bg:SetColorTexture(0, 0, 0, 0)
	local back = T.Button(details, "< Back", 64, 18)
	back:SetPoint("TOPLEFT", 0, 0)
	back:SetScript("OnClick", function() SUI.SetDetails(false) end)
	details.title = Wd.OneLine(Wd.Text(details, 72, -3, DW - 72, "LEFT", "GameFontNormal"))
	details.title:SetTextColor(AuctionIQ.Theme.accent[1], AuctionIQ.Theme.accent[2], AuctionIQ.Theme.accent[3])
	-- the chart, full width
	local cy = -18 - GAP
	local CH_H = 168
	details.chartCard = T.BorderCard(details, 0, cy, DW, CH_H)
	details.chartHead = Wd.OneLine(Wd.Text(details, PAD, cy - 9, DW - 2 * PAD, "LEFT", "GameFontNormalSmall"))
	T.TitleFont(details.chartHead, 10, "bold")
	local chart = CreateFrame("Frame", nil, details)
	chart:SetPoint("TOPLEFT", 0, cy - 20)
	chart:SetSize(DW, CH_H - 20)
	-- the plot is ch - 62 tall; its axis labels end 36 px above the card's bottom, for two foot lines
	chart.cw, chart.ch = DW, CH_H - 26
	chart.dots, chart.labels = {}, {}
	for i = 1, 8 do chart.labels[i] = Wd.OneLine(Wd.Text(chart, 12, -16, 120)) end
	details.foot = { Wd.OneLine(Wd.Text(details, PAD, cy - CH_H + 32, DW - 2 * PAD)), Wd.OneLine(Wd.Text(details, PAD, cy - CH_H + 17, DW - 2 * PAD)) }
	details.chart = chart
	-- price check and will it sell, side by side
	local y2 = cy - CH_H - GAP
	local half = math.floor((DW - GAP) / 2)
	details.price = section(details, 0, y2, half, 4)
	details.sell = section(details, half + GAP, y2, DW - half - GAP, 4)
	-- what drives the cost, full width, to the bottom
	details.y3 = y2 - (42 + 4 * ROW + 8) - GAP
	details.cost = section(details, 0, details.y3, DW, 5, 170)
	T.Fonts(details)
	details:Hide()
end

--- Turn the Details view on or off for the selected recipe. Returns what it drew, for tests.
function SUI.SetDetails(on)
	detailsOn = on and true or false
	return SUI.Refresh()
end
function SUI.DetailsOn() return detailsOn end
function SUI.DetailsShown() return details ~= nil and details:IsShown() end

local function renderDetails()
	if not details then return nil end
	local A = AuctionIQ.AdvisorUI
	local cur = A and A.Current()
	local live = mode == "recipes" and detailsOn and cur and cur.recipeID == selected and not cur.order and not A.Classic()
	local d = live and A.Details(SUI.Qty(), selectedRow()) or nil
	details:SetShown(d ~= nil)
	if mode == "recipes" then resize(d and (NW + DW + GUT) or NW, NH) end
	if not d then return nil end
	local T = AuctionIQ.Theme
	details.title:SetText(T.Color("accent", d.title) .. T.Color("muted", "  details"))
	details.chartHead:SetText(T.Color("accent", "BREAK-EVEN") .. T.Color("muted", "   profit a craft against the sale price"))
	if d.chart then
		A.DrawChart(details.chart, d.chart)
		details.chart:Show()
	else
		details.chart:Hide()
	end
	-- each series' break-even, one line each under the chart
	local foot = d.chartLines or {}
	details.foot[1]:SetText(foot[1] or T.Color("muted", "No price to chart yet."))
	details.foot[2]:SetText(foot[2] or "")
	local np = fillSection(details.price, "PRICE CHECK", d.price)
	local ns = fillSection(details.sell, "WILL IT SELL?", d.sell)
	local hh = 42 + math.max(np, ns, 1) * ROW + 8
	details.price.card:Place(details.price.x, details.price.y, details.price.w, hh)
	details.sell.card:Place(details.sell.x, details.sell.y, details.sell.w, hh)
	local nc = fillSection(details.cost, "WHAT DRIVES THE COST", d.cost)
	details.cost.card:Place(details.cost.x, details.cost.y, details.cost.w, 42 + math.max(nc, 1) * ROW + 8)
	SUI.lastDetails = d
	return d
end

--- The narrow window for a list of n rows: the list's card, the card under it, the footer and the
--- window's height all follow it, so a few orders don't leave a column of empty rows.
function SUI.NarrowCard() return cardN end

function SUI.FitList(n)
	if not (frame and SUI.tableCard and cardN) then return end
	listRows = n
	local listH = n * H + 28
	SUI.tableCard:Place(GUT, LY, TWN + 10, listH)
	local cy = LY - listH - GUT
	cardN:ClearAllPoints(); cardN:SetPoint("TOPLEFT", GUT, cy)
	-- an order's card has its tiles in two rows: one row taller
	local ph = PANEL_H + (mode == "orders" and ORDER_EXTRA or 0)
	if cardN.GetHeight and cardN:GetHeight() ~= ph then cardN:SetHeight(ph); cardN.body:SetHeight(ph); cardN.bg:Place(0, 0, NW - 2 * GUT, ph) end
	local fy = cy - ph - GUT
	if status and status.ClearAllPoints then status:ClearAllPoints(); status:SetPoint("TOPLEFT", GUT + 4, fy - 6) end
	for _, b in ipairs({ SUI.footFill, SUI.footNext }) do
		b:ClearAllPoints(); b:SetPoint("TOPRIGHT", frame, "TOPLEFT", NW - GUT, fy - 2)
	end
	for i, r in ipairs(tables[listKey()] or {}) do
		if r.line then r.line:SetShown(i <= n) end
		if r.button then r.button:SetShown(i <= n) end
	end
	-- the Craft list's height with Details open is renderDetails' to set
	if not (mode == "recipes" and detailsOn) then resize(NW, -fy + 28) end
end

-- Show only the active list's table and headers, with an arrow on the sorted column.
local function showTable()
	local T = AuctionIQ.Theme
	for m, rows in pairs(tables) do
		local on = m == listKey()
		for _, r in ipairs(rows) do
			for _, c in ipairs(r.cells) do c:SetText("") end
			if r.button then r.button:SetShown(on) end
			if r.claim and not on then r.claim:Hide() end
			if not on then r.bg:Hide() end
		end
		for _, hb in ipairs(heads[m]) do
			hb:SetShown(on)
			local sorted = on and SORT[m].key == hb.key
			local label = m == "orders" and hb.key == "concentration" and AuctionIQ.Window.ConcIcon(14) or hb.label
			label = label:find("|T") and label or label:upper()
			hb.text:SetText(not on and "" or sorted and T.Color("accent", label .. (SORT[m].asc and " ^" or " v")) or label)
		end
	end
	local narrow = isNarrow()
	-- the Craft list and Work orders are the narrow window, First crafts the wide one
	-- (with Details open the Craft list is wider: renderDetails sizes it)
	if not narrow then resize(W, WH) end
	for _, b in ipairs({ SUI.allButton, SUI.firstButton, SUI.ordersButton, SUI.listButton, SUI.scanButton }) do
		if b and b.SetShown then b:SetShown(not narrow) end
	end
	if SUI.nextButton then SUI.nextButton:SetShown(false); SUI.UpdateNext() end
	-- the footer: Scan and Fill queue for the Craft list, Claim next (the next step) for Work orders
	if SUI.footNext then SUI.footNext:SetShown(mode == "orders"); SUI.footAll:SetShown(mode == "orders") end
	for m, b in pairs({ orders = SUI.ordersButton, first = SUI.firstButton }) do
		if b and b.SetAlpha then b:SetAlpha(mode == m and 1 or 0.65) end
	end
	for _, o in ipairs({ SUI.concText, SUI.stripOrders, SUI.stripDot, SUI.stripFirst }) do
		if o and o.SetShown then o:SetShown(narrow) end
	end
	for _, o in ipairs({ SUI.footFill, SUI.footScan }) do
		if o and o.SetShown then o:SetShown(mode == "recipes") end
	end
	if SUI.strip then SUI.strip:Visible(narrow) end
	if status and status.ClearAllPoints then
		status:ClearAllPoints()
		if narrow then status:SetWidth(NW - 2 * GUT - (mode == "orders" and 190 or 150))
		else status:SetPoint("TOPLEFT", 12, -31); status:SetWidth(W - 24) end
	end
	if cardN and not narrow then cardN:Hide() end
	if detail and narrow then detail:Hide() end
	-- one scroll bar for the list showing
	local other = narrow and sbWide or sbNarrow
	if other then other:Set(0, 1, 0) end
	scrollBar = narrow and sbNarrow or sbWide
	SUI.scrollBar = scrollBar
	if SUI.tableCard then
		if not narrow then SUI.tableCard:Place(GUT, -48, TWR + 10, CARD_H) end
	end
	-- the Craft list keeps all its rows; Work orders fits them once its orders are read (refreshLists)
	if narrow and mode == "recipes" then SUI.FitList(NR) end
	for m, rows in pairs(tables) do
		local on = m == listKey()
		for _, r in ipairs(rows) do
			if r.line then r.line:SetShown(on) end
			if r.mark then r.mark:Hide() end
		end
	end
	return tables[listKey()]
end

--- The bar's queue button, on hover: in Recipes, the restock plan Fill queue would add (a dry run);
--- in Work orders and First crafts, what Queue all adds.
function SUI.AllLines()
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	if mode == "orders" then
		return { { "Queue eligible orders" }, { T.Color("muted", "Queue the listed orders that pay, or give knowledge, with reagents you have.") } }
	elseif mode == "first" then
		local n, cost = 0, 0
		for _, d in ipairs(data) do n = n + 1; cost = cost + (d.cost or 0) end
		local out = { { "Queue every first craft" }, { T.Color("muted", "Once each at its cheapest, for the first-craft knowledge point.") } }
		if n > 0 then table.insert(out, { "  " .. n .. " knowledge points", M(cost) .. T.Color("muted", n > 0 and ("  " .. M(math.floor(cost / n + 0.5)) .. " a point") or "") }) end
		return out
	end
	local out = { { "Review restock plan" } }
	local prof = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID()
	local plan, why
	if prof then plan, why = AuctionIQ.Queue.FillPlan(prof, { dry = true }) end
	if not plan then
		table.insert(out, { T.Color("muted", why or "Open a profession to plan from its scan.") })
		return out
	end
	if not plan.entries[1] then
		table.insert(out, { T.Color("muted", "Nothing to add: no craft profits within what sells in a day, less what you own.") })
		return out
	end
	for i, x in ipairs(plan.entries) do
		if i > 10 then table.insert(out, { T.Color("muted", "  and " .. (#plan.entries - 10) .. " more") }); break end
		table.insert(out, { "  " .. (x.name or "?") .. " x" .. x.n .. (x.conc and (" " .. AuctionIQ.Window.ConcIcon(12)) or ""), T.Color(x.profit >= 0 and "ok" or "bad", M(x.profit)), "fg", "fg" })
	end
	table.insert(out, { string.format("%d Concentration crafts (%d of %d points), %d without", plan.conc, math.floor(plan.points + 0.5), plan.budget, plan.plain), M(plan.profit), "ok", "muted" })
	table.insert(out, { T.Color("muted", "Concentration crafts first, best gold per point; then crafts that profit without it. Each up to what sells in a day (/aiq cap), less what you own. Click to queue them.") })
	return out
end

--- Fill the queue from the open profession's scan (Queue.FillPlan).
function SUI.Fill()
	local prof = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID()
	local plan, why
	if prof then plan, why = AuctionIQ.Queue.FillPlan(prof) end
	if plan then
		AuctionIQ.Print(string.format("queued %d Concentration crafts (%d of %d points) and %d without, about %s profit.",
			plan.conc, math.floor(plan.points + 0.5), plan.budget, plan.plain, AuctionIQ.FormatMoney(plan.profit)))
	else
		AuctionIQ.Print(why or "open a profession to fill the queue from its scan.")
	end
	return plan
end

--- Queue every work order that pays or gives knowledge, or every first craft. Returns how many.
function SUI.QueueAll()
	local n = 0
	for _, d in ipairs(data) do
		if mode == "first" or (mode == "orders" and d.ok and d.have and ((d.profit or 0) >= 0 or d.kp)) then
			if queueRow(d) then n = n + 1 end
		end
	end
	if n == 0 then AuctionIQ.Print(mode == "first" and "no first crafts to queue" or "no work orders pay or give knowledge with reagents you have") end
	return n
end

-- The next order step, for the one-button walk through the queued orders.
local function nextOrder()
	local e, step = AuctionIQ.Queue.NextStep()
	if e and e.orderID then return e, step end
end

function SUI.UpdateNext()
	local _, step = nextOrder()
	local label = (step == "Turn in" and "Turn in next") or (step == "Craft" and "Craft next") or (step == "Shatter" and "Shatter next") or "Claim next"
	for _, b in pairs({ bar = SUI.nextButton, foot = SUI.footNext }) do
		if b.text then b.text:SetText(label) elseif b.SetText then b:SetText(label) end
	end
end

function SUI.NextLines()
	local T = AuctionIQ.Theme
	local e, step = nextOrder()
	local lines = { { "Next step" } }
	if e then
		table.insert(lines, { step .. ": " .. (e.name or "?"), e.customer or "" })
	else
		table.insert(lines, { T.Color("muted", "Nothing queued yet: the first click queues every order that pays or gives knowledge.") })
	end
	table.insert(lines, { T.Color("muted", "Each click does one step: claim the order, craft it with the advisor's reagents, turn it in, then the next order.") })
	return lines
end

local claimedID, claimedRow -- the order we asked the game to claim, to show it once the game says yes

--- One click, one step through the work orders. Queues the worthwhile orders first if none are.
function SUI.Next()
	if not nextOrder() then
		local before = AuctionIQ.Queue.Count()
		SUI.QueueAll()
		if AuctionIQ.Queue.Count() == before then
			AuctionIQ.Print("no work order to start: none pays or gives knowledge at a rank you can reach. Type /aiq orders to see why for each.")
			return
		end
	end
	local step, e = AuctionIQ.Queue.DoNext()
	if step == "Claim" then
		-- show the claimed order once the game says yes, as it does when you claim it yourself
		claimedID, claimedRow = e.orderID, { concentration = e.concentration }
	end
	if step then
		-- claimed / turned in are said when the game confirms them
		AuctionIQ.Print(string.format("%s: %s", step == "Turn in" and "turning in" or step == "Claim" and "claiming" or step == "Shatter" and "shattering a mote before" or "crafting", e.name or "?"))
	elseif e then
		AuctionIQ.Print(e)
	end
	SUI.UpdateNext()
end

-- Claiming an order from its row ---------------------------------------------------------------
-- Several game events land for one click (claim, craft, turn in): draw once for all of them,
-- on the next frame.
local redrawSoon
local function redraw()
	if not (frame and frame:IsShown() and mode == "orders") then return end
	if not C_Timer then return SUI.Refresh() end
	if redrawSoon then return end
	redrawSoon = true
	C_Timer.After(0, function()
		redrawSoon = false
		if frame and frame:IsShown() and mode == "orders" then SUI.Refresh() end
	end)
end

-- orders kept with their last numbers have been worked out again: draw them
AuctionIQ.Orders.OnList("scan", redraw)

local function claimedOrder()
	local co = C_CraftingOrders
	return co and co.GetClaimedOrder and co.GetClaimedOrder()
end

--- What an order row's button does next, as CraftSim's does: "claim", "craft" (it's yours: crafts
--- it with the advisor's reagents and Concentration), "turnin" (crafted), or "busy" (another order is
--- claimed: the game allows one at a time).
function SUI.ClaimState(d)
	if not (d and d.orderID) then return nil end
	-- asked the game and waiting for its answer: Claiming..., Crafting..., Turning in...
	local qe = AuctionIQ.Queue.ForOrder(d.orderID)
	if qe and AuctionIQ.Queue.Pending(qe) then return "pending" end
	local c = claimedOrder()
	if c and AuctionIQ.Orders.Same(c.orderID, d.orderID) then
		if c.isFulfillable then return "turnin" end
		return AuctionIQ.Queue.NeedsShatter(d.recipeID) and "shatter" or "craft"
	end
	return c and "busy" or "claim"
end

local LABELS = { claim = "Claim", busy = "Claim", shatter = "Shatter", craft = "Craft", turnin = "Turn in", pending = "Waiting..." }
--- The button's text; while the game is answering, what it's doing (Claiming..., Crafting..., Turning in...).
function SUI.ClaimLabel(state, d)
	if state == "pending" and d then
		local qe = AuctionIQ.Queue.ForOrder(d.orderID)
		local w = qe and AuctionIQ.Queue.Pending(qe)
		if w then return AuctionIQ.Queue.PENDING_LABEL[w] end
	end
	return LABELS[state]
end

function SUI.ClaimLines(d)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local state = SUI.ClaimState(d)
	if not state then return { { "Claim" } } end
	local lines = { { SUI.ClaimLabel(state, d) .. " " .. (d.name or "the order"), d.customer or d.from or "" } }
	if state == "pending" then
		table.insert(lines, { T.Color("muted", "Waiting for the game to confirm. If it says no, the order stays queued so you can try again.") })
	elseif state == "shatter" then
		local id = AuctionIQ.Queue.ShatterItem()
		local name = id and C_Item.GetItemNameByID and C_Item.GetItemNameByID(id)
		table.insert(lines, { T.Color("muted", "Casts Shatter on " .. (id and (AuctionIQ.Window.ItemIcon(id, 12) .. (name or "a mote")) .. " (your cheapest mote)" or "a mote")
			.. " for Shattering Essence: more Resourcefulness, Multicraft and Ingenuity on the craft. Then the button crafts.") })
		if not id then table.insert(lines, { T.Color("bad", "You have no mote to Shatter.") }) end
	elseif state == "craft" then
		table.insert(lines, { T.Color("muted", "Crafts it into the order with the advisor's reagents"
			.. (d.concentration and (" and " .. AuctionIQ.Window.ConcIcon(12) .. " " .. math.floor(d.concentration + 0.5) .. " Concentration") or "") .. ".") })
	elseif state == "turnin" then
		table.insert(lines, { T.Color("muted", "Turns the order in for " .. M(d.commission or 0) .. " and its rewards.") })
	elseif state == "busy" then
		table.insert(lines, { T.Color("bad", "You already have an order claimed. Turn it in or release it first.") })
	else
		table.insert(lines, { T.Color("muted", "Claims the order. The button then crafts it, then turns it in.") })
		if not d.ok then table.insert(lines, { T.Color("bad", "AuctionIQ couldn't work this one out: craft it from the order's page.") }) end
	end
	return lines
end

-- the order's queue entry, queueing it first if it isn't (so the queue's craft and turn-in do the work)
local function entryFor(d)
	local e = AuctionIQ.Queue.ForOrder(d.orderID)
	if not e and d.ok and d.row and d.result then
		e = AuctionIQ.Queue.Add(d.result, d.row, 1, { orderID = d.orderID, customer = d.from, special = d.kp })
	end
	return e
end

--- One click, one step for this order: claim it, craft it, turn it in. Must be called from a click.
function SUI.Claim(d)
	local state = SUI.ClaimState(d)
	if not state then return false end
	if state == "busy" then
		AuctionIQ.Print("you already have an order claimed: turn it in or release it before claiming another.")
		return false
	end
	if state == "pending" then
		AuctionIQ.Print("still waiting for the game to confirm the last step on " .. (d.name or "that order") .. ".")
		return false
	end
	if state == "claim" then
		local o = AuctionIQ.Orders.Live(d.orderID)
		if not o then
			AuctionIQ.Print("that order isn't listed any more: click Work orders to fetch them again.")
			return false
		end
		local qe = entryFor(d)
		claimedID, claimedRow = o.orderID, d
		if qe then
			-- the queue claims it, marks it Claiming..., and moves on when the game says yes
			local ok, why = AuctionIQ.Queue.Craft(qe)
			if not ok then claimedID, claimedRow = nil, nil; AuctionIQ.Print("can't claim " .. (d.name or "that order") .. ": " .. tostring(why)) end
			redraw()
			return ok
		end
		local ui = C_TradeSkillUI
		local info = ui and ui.GetChildProfessionInfo and ui.GetChildProfessionInfo()
		claimedID, claimedRow = o.orderID, d
		C_CraftingOrders.ClaimOrder(o.orderID, info and info.profession)
		return true
	end
	if state == "shatter" then
		-- Shatter needs no plan for the order: just the buff
		local ok, why = AuctionIQ.Queue.Shatter()
		if not ok then AuctionIQ.Print("can't Shatter: " .. tostring(why)) end
		return ok
	end
	local e = entryFor(d)
	if not e then
		-- nothing AuctionIQ can craft for it: leave it to the order's page
		AuctionIQ.Orders.Open(claimedOrder(), d.recipeID, d.concentration ~= nil)
		AuctionIQ.Print("AuctionIQ can't craft " .. (d.name or "that order") .. " for you: use the order's page.")
		return false
	end
	local ok, why = AuctionIQ.Queue.Craft(e)
	if not ok then AuctionIQ.Print("can't " .. LABELS[state]:lower() .. " " .. (d.name or "that order") .. " yet: " .. tostring(why)); redraw(); return false end
	-- "turned in" is said when the game confirms it, not here
	redraw()
	return true
end

AuctionIQ.On("CRAFTINGORDERS_CLAIM_ORDER_RESPONSE", function(_, result, orderID)
	if not claimedID or not AuctionIQ.Orders.Same(claimedID, orderID) then return end
	claimedID = nil
	local ok = Enum and Enum.CraftingOrderResult and Enum.CraftingOrderResult.Ok or 0
	if result ~= nil and result ~= ok then
		-- a queued order's refusal is told by the queue; only say it for one AuctionIQ couldn't queue
		if not AuctionIQ.Queue.ForOrder(orderID) then
			AuctionIQ.Print("the game didn't let you claim that order (" .. tostring(result) .. "). Someone may have taken it.")
		end
	else
		local o = AuctionIQ.Orders.Live(orderID)
		if o then AuctionIQ.Orders.Open(o, nil, claimedRow and claimedRow.concentration ~= nil) end
	end
	claimedRow = nil
	redraw()
end)
-- the button moves on (Craft, Turn in) as the game updates the claimed order
AuctionIQ.On("CRAFTINGORDERS_CLAIMED_ORDER_UPDATED", function() redraw() end)
-- released (Cancel Order) or timed out: back to Claim, and the other orders can be claimed again
AuctionIQ.On("CRAFTINGORDERS_RELEASE_ORDER_RESPONSE", function() redraw(); SUI.UpdateNext() end)
AuctionIQ.On("CRAFTINGORDERS_CLAIMED_ORDER_REMOVED", function() redraw(); SUI.UpdateNext() end)
-- and to Craft once Shatter's buff lands
local hadShatter
AuctionIQ.OnPlayer("UNIT_AURA", function(_, unit)
	if unit ~= "player" then return end
	local has = AuctionIQ.Queue.HasShatterBuff()
	if has ~= hadShatter then hadShatter = has; redraw() end
end)
AuctionIQ.On("CRAFTINGORDERS_FULFILL_ORDER_RESPONSE", function()
	redraw()
	-- the list changes once the game takes it: fetch again for the next order
	if C_Timer then C_Timer.After(1, SUI.FetchOrders) end
end)
AuctionIQ.OnPlayer("UNIT_SPELLCAST_SUCCEEDED", function(_, unit)
	if unit == "player" and C_Timer then C_Timer.After(0.8, redraw) end
end)

-- Work orders and first crafts.
-- First crafts are worked out in the background: draw once more when they are ready.
AuctionIQ.Orders.OnFirstCrafts("scan", function()
	if frame and frame:IsShown() and mode == "first" then SUI.Refresh() end
end)
local function refreshLists()
	local T = AuctionIQ.Theme
	local rows = showTable()
	local list, older = mode == "orders" and AuctionIQ.Orders.List() or AuctionIQ.Orders.FirstCrafts(), 0
	if mode == "orders" then
		-- only the expansion the profession window has open
		local keep = {}
		for _, d in ipairs(list) do
			if not d.current then older = older + 1 end
			if d.current then table.insert(keep, d) end
		end
		list = keep
	end
	data = sortRows(list, SORT[mode].key, SORT[mode].asc) -- mode is orders or first here
	if mode == "orders" then SUI.FitList(math.max(4, math.min(NR, #data))) end
	offset = math.max(0, math.min(offset, #data - shownRows()))
	scrollBar:Set(offset, shownRows(), #data)
	if mode == "orders" then
		local pays, kp = 0, 0
		for _, d in ipairs(data) do
			if d.ok and (d.profit or 0) >= 0 then pays = pays + 1 end
			if d.kp then kp = kp + 1 end
		end
		-- one short line in the footer
		local fetching = AuctionIQ.Orders.fetching and T.Color("accent", "  fetching...") or ""
		local olderNote = older > 0 and T.Color("muted", string.format("  +%d older", older)) or ""
		local total = 0
		for _, d in ipairs(data) do if d.ok and (d.profit or 0) > 0 then total = total + d.profit end end
		status:SetText(#data > 0 and string.format("%d orders, %s profit, %s KP", #data, T.Color("ok", AuctionIQ.FormatMoney(total)), T.Color("accent", kp)) .. olderNote .. fetching
			or fetching ~= "" and T.Color("accent", "Fetching orders...")
			or T.Color("muted", "No work orders" .. (fetchNote and (": " .. fetchNote) or " right now") .. "."))
	else
		local cost = 0
		for _, d in ipairs(data) do if d.net and d.net < 0 then cost = cost - d.net end end
		local working, done, total = AuctionIQ.Orders.FirstCraftsProgress()
		local note = working and T.Color("accent", string.format("  Working out recipes... %d of %d", done, total)) or ""
		status:SetText(#data > 0 and string.format("%d first crafts left (%s knowledge points), %s to make them all after selling what they make",
			#data, T.Color("accent", #data), AuctionIQ.FormatMoney(cost)) .. note
			or working and note
			or T.Color("muted", "No first crafts left in this profession, or open a profession to see them."))
	end
	local out = {}
	for i, r in ipairs(rows) do
		local d = data[i + offset]
		local sel = d ~= nil and SUI.selRow ~= nil and SUI.RowKey(d) == SUI.selRow
		r.bg:SetShown(sel)
		if r.mark then r.mark:SetShown(sel) end
		if r.claim then
			local state = d and mode == "orders" and not d.pending and SUI.ClaimState(d)
			r.claim:SetShown(state and true or false)
			if state then
				r.claim:SetText(SUI.ClaimLabel(state, d))
				if r.claim.SetAlpha then r.claim:SetAlpha((state == "busy" or state == "pending") and 0.45 or 1) end
			end
		end
		if d and mode == "orders" then
			r.cells[1]:SetText(AuctionIQ.Window.ItemIcon(d.item, 15) .. (d.current and "" or T.Color("muted", "[" .. (d.expansion or "older") .. "] ")) .. (d.name or "?")
				.. (d.minQuality and (" " .. AuctionIQ.Window.QualityIcon(d.minQuality, 14, d.tiers) .. "+") or "") .. kpTag(d.kp))
			-- Have when you hold every reagent you supply, Need when any is short (the hover lists them)
			r.cells[2]:SetText(SUI.ReagentsCell(d))
			r.cells[3]:SetText(d.ok and money(d.profit) or d.pending and T.Color("muted", "working out...")
				or T.Color("bad", d.learned == false and "not learned" or d.unpriced and "no price" or "can't reach"))
			-- already crafted: what's left is handing it in, not whether you can reach it
			if SUI.ClaimState(d) == "turnin" then
				r.cells[2]:SetText("")
				r.cells[3]:SetText(T.Color("ok", "crafted"))
			end
			table.insert(out, string.format("%s from=%s profit=%s kp=%s", d.name, d.from, d.profit and math.floor(d.profit) or "-", tostring(d.kp)))
		elseif d then
			r.cells[1]:SetText(AuctionIQ.Window.ItemIcon(d.item, 15) .. (d.name or "?") .. kpTag(true))
			r.cells[2]:SetText(d.value and AuctionIQ.FormatMoney(d.value) or T.Color("muted", "no price"))
			r.cells[3]:SetText(d.net and (d.net >= 0 and T.Color("ok", "free, +" .. AuctionIQ.FormatMoney(d.net)) or T.Color("bad", AuctionIQ.FormatMoney(-d.net))) or T.Color("muted", "-"))
			table.insert(out, string.format("%s net=%s", d.name, d.net and math.floor(d.net) or "-"))
		end
	end
	SUI.RenderPanel()
	return out
end

--- Redraw from the saved scan. Returns the row texts, for tests.
-- Side cards: each view's card answers the one question the view is for, about the selected row.
-- { kicker, title, sub, figures, rows, section, note, actions } for Window.DrawSidePanel.

-- The same from an order's or first craft's cost lines (Advisor.CostLines, with what you hold).
local function costLineRows(lines)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local rows = {}
	for k, l in ipairs(lines or {}) do
		if k > 4 and #lines > 5 then rows[#rows + 1] = { string.format("%d more", #lines - 4), "" }; break end
		local q = l.rank and l.tiers and l.tiers > 1 and (" " .. AuctionIQ.Window.QualityIcon(l.rank, 12, l.tiers)) or ""
		local tip = { { T.Color("accent", l.name or "?") .. q } }
		for _, t in ipairs(AuctionIQ.Advisor.HeldText(l)) do tip[#tip + 1] = t end
		if #tip == 1 then tip[#tip + 1] = { "Price each", l.unit and M(l.unit) or "-" } end
		rows[#rows + 1] = { ((l.own or 0) > 0 and T.Color("accent", "* ") or "") .. string.format("%gx %s%s", l.n or 0, l.name or "?", q),
			l.total and ("-" .. M(l.total)) or T.Color("bad", "no price"), tip = tip }
	end
	return rows
end

local function figure(label, v, tip, color)
	local T = AuctionIQ.Theme
	if v == nil then return { label, T.Color("muted", "-"), tip = tip } end
	return { label, color and T.Color(color, AuctionIQ.FormatMoney(v)) or money(v), tip = tip }
end

local HELD_NOTE = "* you hold some: they cost what they'd sell for, since selling them is what crafting gives up."

--- How many to queue by default: a week of what sells, in crafts, capped by what you can make now
--- (when that's known and above zero). At least 1.
SUI.SUGGEST_DAYS = 7
function SUI.Suggest(r, conc)
	if not r or r.header then return 1 end
	local units = r.dailyUnits or r.soldPerDay
	local n = units and units > 0 and math.ceil(units * SUI.SUGGEST_DAYS / math.max(1, r.made or 1)) or 1
	-- capped by what you can make of the craft being queued (conc given), else of the best pick
	local can
	if conc ~= nil then can = conc and r.canMakeConc or r.canMake else can = r.bestCan end
	if can == nil then can = r.bestConc and r.canMakeConc or r.canMake end
	if can and can > 0 then n = math.min(n, can) end
	return math.max(1, math.min(999, n))
end

--- Concentration now for the open profession (the refill since it was last seen counted), or nil.
function SUI.ConcentrationNow()
	local profID = AuctionIQ.OpenProfessionID() or SUI.prof
	local prof = profID and AuctionIQ.Me().professions[profID]
	return prof and AuctionIQ.ConcentrationNow(prof) or nil
end

-- The best pick of a row: the Concentration craft when it earns more a craft than the plain one.
local function usesConc(r)
	if r.bestConc ~= nil then return r.bestConc end
	return r.concProfit ~= nil and (r.profit == nil or r.concProfit > r.profit)
end

--- The one thing that should change the call, or nil: a scan too old to buy on, selling the
--- reagents you hold beating crafting, or a listing cheaper than making it. Only the first applies.
SUI.STALE_HOURS = 12
function SUI.Warning(r, conc)
	if not r then return nil end
	if conc == nil then conc = usesConc(r) end
	local M = AuctionIQ.FormatMoney
	local age = r.at and time() - r.at
	if age and age > SUI.STALE_HOURS * 3600 then
		return string.format("Scan is %d hours old: scan again before buying", math.floor(age / 3600))
	end
	local acc = conc and r.concAccounts or r.accounts
	local cs = acc and AuctionIQ.CraftOrSell(acc)
	if cs and cs.verdict == "sell" then return "Selling reagents +" .. M(math.abs(cs.gain)) .. " over crafting", AuctionIQ.CraftOrSellBook(acc) end
	local save = r.bc and r.bc.save
	if save and save > 0 then return "Buying on the AH " .. M(save) .. " under crafting" end
	return nil
end

--- The selected recipe's card: its name, the two crafts as tiles (the better one tagged BEST), what
--- sells a day and how many you are able to craft as chips, one warning when something should change
--- the call, and Queue with the suggested amount (or the stepper's).
function SUI.RecipePanel(r, n)
	if not r or r.header then return nil end
	local T, M, S = AuctionIQ.Theme, AuctionIQ.FormatMoney, AuctionIQ.ShortMoney
	-- the Concentration craft: the one the scan picks, or, when Concentration doesn't pay here, the
	-- best one anyway (alt), so both crafts always show
	local cProfit = r.concProfit or r.altConcProfit
	local pays = r.concProfit ~= nil
	local need = pays and r.concentration or r.altConcentration
	local have = SUI.ConcentrationNow()
	local short = cProfit ~= nil and need ~= nil and have ~= nil and have < need
	-- not enough Concentration now: the plain craft is the one to queue, when there is one
	local conc = usesConc(r) and not (short and r.profit)
	local can = r.bestCan
	if can == nil or (short and r.profit) then can = conc and r.canMakeConc or r.canMake end
	n = n or qty or SUI.Suggest(r, conc)
	local units = r.dailyUnits or r.soldPerDay
	-- each craft's statement once: its tile hovers it
	local cAcc = r.concAccounts or r.altConcAccounts
	local concBook = cAcc and AuctionIQ.CraftBook(cAcc, "With Concentration", true) or nil
	local plainBook = r.accounts and AuctionIQ.CraftBook(r.accounts, "Without Concentration", true) or nil
	local ci = AuctionIQ.Window.ConcIcon(12)
	local tiles = {}
	if cProfit then
		-- short: what it needs (the next line says what you have); else the average it costs
		local pts = short and need or pays and (r.avgConcentration or r.concentration) or r.altConcentration
		local diff = r.profit and (cProfit - r.profit)
		local sub
		if short then
			sub = string.format("you have %d", have)
		else
			sub = diff and (diff > 0 and ("+" .. S(diff) .. " more") or (S(-diff) .. " less")) or "Concentration only"
			-- what a point is worth: over the plain craft, or over not crafting when there's only this one
			if pays and r.gainPerPoint and (not diff or diff > 0) then
				sub = (diff and ("+" .. S(diff)) or sub) .. " · " .. S(r.gainPerPoint) .. " a point"
			end
		end
		-- greyed when you haven't the Concentration for it, or it doesn't pay
		-- what it takes / what you have now (just what it takes when that's unknown)
		local head = ci .. ((need and have) and string.format(" %d / %d", need, have) or pts and string.format(" %d", pts) or " Conc")
		tiles[#tiles + 1] = { head = head, value = money(cProfit),
			raw = cProfit, sub = sub, best = conc, dim = short or not pays, tip = concBook }
		-- the tile is one line now: what it adds (or what you have) heads its hover
		if concBook and sub then table.insert(concBook, 1, { T.Color(short and "muted" or "fg", sub) }) end
	end
	if r.profit then
		tiles[#tiles + 1] = { head = cProfit and "No Conc" or "Profit", value = money(r.profit), raw = r.profit,
			sub = not cProfit and "no Concentration craft for this one" or nil, best = not conc, tip = plainBook }
	end
	if not tiles[1] then
		-- nothing to price (a salvage or recycle recipe, or one the scan couldn't price): say so
		return { title = r.name or "?", item = r.item or false, tiles = tiles,
			note = T.Color("muted", "AuctionIQ has no price for this craft. Salvage and recycle recipes aren't priced.") }
	end
	local function num(v, muted) return T.Color((muted or not v) and "muted" or "fg", v or "-") end
	local chips = {
		{ text = num(units and AuctionIQ.Demand.Rate(units)) .. T.Color("muted", "  sell a day"),
			tip = r.item and AuctionIQ.Demand and AuctionIQ.Demand.Lines(AuctionIQ.Demand.Estimate(r.item)) or nil },
		{ text = num(can and tostring(can), can == 0) .. T.Color("muted", "  able to craft"), tip = SUI.NeedLines(r, conc) },
	}
	local function act(withConc)
		local ok, why = SUI.ScanEntry(r, withConc)
		local label = string.format("Queue %d", n)
		local tip = (withConc and "Adds the Concentration craft" or "Adds the plain craft")
			.. string.format(", with the reagents the scan picked. %d is a week of sales, capped by what you can make now; the arrows change it.", SUI.Suggest(r, withConc))
		local shortID = withConc and (r.shortConc or r.shortItem) or r.shortItem
		if can == 0 then
			-- none now: queue them all and buy the reagents (the Shopping list has them)
			label = string.format("Queue %d, buy reagents", n)
			tip = tip .. " You don't have the reagents for any now; the Shopping list has them."
		elseif can and can < n then
			label = string.format("Queue %d · Max %d", n, can)
			local nm = shortID and C_Item.GetItemNameByID and C_Item.GetItemNameByID(shortID)
			tip = tip .. " You have the reagents for " .. can .. " of the " .. n .. " now"
				.. (shortID and ("; " .. (nm or "a reagent") .. " runs short first") or "") .. ". The Shopping list has the rest."
		end
		return { label = label, tip = tip,
			off = not ok and (why:sub(1, 1):upper() .. why:sub(2) .. ".") or nil,
			run = function() return SUI.QueueSelected(withConc, n, r) end }
	end
	local warn, warnTip = SUI.Warning(r, conc)
	local queue = act(conc)
	return { title = r.name or "?", item = (conc and r.concItem) or r.item or false, n = n, recipeID = r.recipeID,
		tiles = tiles, chips = chips, warn = warn, warnTip = warnTip, act = act,
		actions = { queue, { label = "Details", tip = "Break-even, a price check, whether it will sell and what drives the cost.",
			run = function() return SUI.SetDetails(true) end }, SUI.CraftAction(r, conc, n, can) } }
end

--- Work orders: take this order?
function SUI.OrderPanel(d)
	if not d then return nil end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local pays = (d.commission or 0) + (d.rewardValue or 0)
	local state = SUI.ClaimState(d)
	local cs = d.ok and d.result and d.row and AuctionIQ.Advisor.CraftOrSell(d.result, d.row)
	local verdict = not d.ok and T.Color("bad", d.learned == false and "You haven't learned this recipe." or d.unpriced and "A reagent has no price." or "No craft reaches the quality asked.")
		or (d.profit or 0) >= 0 and T.Color("ok", "Take it: " .. M(d.profit) .. " profit" .. (d.kp and " and a knowledge point." or "."))
		or d.kp and T.Color("accent", "Costs " .. M(-d.profit) .. ", but gives a knowledge point.")
		or T.Color("bad", "Skip it: it costs you " .. M(-d.profit) .. ".")
	local rows = { { "From", (d.kind and (d.kind .. ", ") or "") .. (d.customer or d.from or "?") } }
	if d.minQuality then rows[#rows + 1] = { "Asks for at least", AuctionIQ.Window.QualityIcon(d.minQuality, 14, d.tiers) } end
	rows[#rows + 1] = { "Concentration", d.ok and tostring(math.floor((d.concentration or 0) + 0.5)) or T.Color("muted", "-") }
	rows[#rows + 1] = { "Reagents", not d.ok and T.Color("muted", "-") or d.have and T.Color("ok", "you have them all") or T.Color("bad", "some missing") }
	if cs and cs.gain < 0 then rows[#rows + 1] = { "Selling yours instead", T.Color("bad", "+" .. M(-cs.gain)) } end
	local actions = {}
	if state then
		actions[1] = { label = SUI.ClaimLabel(state, d) or "Claim", tip = "The next step for this order.",
			off = state == "busy" and "Another order is claimed: turn it in or release it first."
				or state == "pending" and "Waiting for the game to confirm the last step." or nil,
			run = function() return SUI.Claim(d) end }
	end
	actions[#actions + 1] = { label = "Open order", tip = "Show it in the game's order window.", run = function() AuctionIQ.Orders.Open(d.order, d.recipeID) end }
	return { kicker = "TAKE THIS ORDER?", title = (d.name or "?") .. kpTag(d.kp), item = d.item or false, sub = verdict,
		figures = { figure("PAYS", pays, SUI.OrderCellLines(d, 3)), figure("REAGENTS", d.ok and d.cost or nil, d.ok and SUI.OrderCellLines(d, 5) or nil),
			figure("PROFIT", d.ok and d.profit or nil, d.ok and SUI.OrderCellLines(d, 4) or nil, (d.profit or 0) >= 0 and "ok" or "bad") },
		rows = rows, section = { head = "REAGENTS YOU SUPPLY", rows = costLineRows(d.costLines) },
		note = T.Color("muted", (d.costLines and d.costLines[1]) and HELD_NOTE or "The customer provides every reagent."), actions = actions }
end

--- Work orders' card under the list, in the Craft card's shape: the order's name, what it pays,
--- what your reagents cost and the profit as tiles (each hovers its statement; Reagents lists the
--- ones you supply), who it's from and what it asks as chips, one warning, and Claim (or the
--- order's next step) with Open order under it.
function SUI.OrderCard(d)
	if not d then return nil end
	local T, Wd = AuctionIQ.Theme, AuctionIQ.Window
	local pays = (d.commission or 0) + (d.rewardValue or 0)
	local state = SUI.ClaimState(d)
	local supply = {}
	for _, row in ipairs(costLineRows(d.costLines)) do supply[#supply + 1] = row end
	local reagTip = d.ok and SUI.OrderCellLines(d, 5) or nil
	if reagTip then
		reagTip[#reagTip + 1] = { " " }
		reagTip[#reagTip + 1] = { T.Color("accent", "Reagents you supply") }
		if supply[1] then
			for _, row in ipairs(supply) do reagTip[#reagTip + 1] = { "  " .. row[1], row[2] } end
			reagTip[#reagTip + 1] = { T.Color("muted", HELD_NOTE) }
		else
			reagTip[#reagTip + 1] = { T.Color("muted", "The customer provides every reagent.") }
		end
	end
	local tiles = {
		{ head = "Pays", value = money(pays), raw = pays, tip = SUI.OrderCellLines(d, 3) },
		{ head = "Cost", value = d.ok and money(d.cost and -d.cost) or T.Color("muted", "-"), raw = d.cost, tip = reagTip },
		{ head = "Profit", value = d.ok and money(d.profit) or T.Color("muted", "-"), raw = d.profit, tip = d.ok and SUI.OrderCellLines(d, 4) or nil },
	}
	local from = (d.kind and (d.kind .. ", ") or "") .. (d.customer or d.from or "?")
	local asks = (d.minQuality and (Wd.QualityIcon(d.minQuality, 14, d.tiers) .. "+  ") or "")
		.. Wd.ConcIcon(12) .. " " .. (d.ok and tostring(math.floor((d.concentration or 0) + 0.5)) or "-")
	local chips = {
		{ text = T.Color("fg", from), tip = { { "From" }, { T.Color("muted", from) } } },
		{ text = asks .. T.Color("muted", "  asked"), tip = { { "What it asks" },
			{ T.Color("muted", (d.minQuality and "At least this quality, " or "") .. "and the Concentration the craft takes to reach it.") } } },
	}
	local warn = not d.ok and (d.learned == false and "You haven't learned this recipe" or d.unpriced and "A reagent has no price"
			or "No craft reaches the quality asked")
		or (d.profit or 0) < 0 and not d.kp and ("Costs you " .. AuctionIQ.FormatMoney(-d.profit))
		or d.have == false and "Some reagents you supply are missing"
		or nil
	local actions = {}
	if state then
		actions[1] = { label = SUI.ClaimLabel(state, d) or "Claim", tip = "The next step for this order.",
			off = state == "busy" and "Another order is claimed: turn it in or release it first."
				or state == "pending" and "Waiting for the game to confirm the last step." or nil,
			run = function() return SUI.Claim(d) end }
	end
	actions[#actions + 1] = { label = "Open order", tip = "Show it in the game's order window.", run = function() AuctionIQ.Orders.Open(d.order, d.recipeID) end }
	return { title = (d.name or "?") .. kpTag(d.kp), item = d.item or false, tiles = tiles, chips = chips, warn = warn,
		actions = actions, noSteps = true, twoRows = true }
end

--- First crafts: is the knowledge point worth what it costs?
function SUI.FirstPanel(d)
	if not d then return nil end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local net = d.net
	local verdict = not net and T.Color("muted", "No price for the item, so the point's cost is unknown.")
		or net >= 0 and T.Color("ok", "Free: selling it pays back the reagents, +" .. M(net) .. ".")
		or T.Color("accent", "The knowledge point costs " .. M(-net) .. ".")
	local lines = d.result and d.row and d.row.picks and AuctionIQ.Advisor.CostLines(d.result, d.row.picks, d.row.finishing) or {}
	return { kicker = "WORTH THE KNOWLEDGE?", title = (d.name or "?") .. kpTag(true), item = d.item or false, sub = verdict,
		figures = { figure("REAGENTS", d.cost), figure("SELLS FOR", d.value),
			net and { net >= 0 and "POINT IS FREE" or "POINT COSTS", T.Color(net >= 0 and "ok" or "bad", M(math.abs(net))) } or { "POINT COSTS", T.Color("muted", "-") } },
		rows = { { "Gives", T.Color("accent", "1 knowledge point") } },
		section = { head = "REAGENTS, AT WHAT THEY COST YOU", rows = costLineRows(lines) },
		note = T.Color("muted", HELD_NOTE),
		actions = { { label = "Queue it", tip = "Add this first craft to the queue.", run = function() return queueRow(d) end },
			{ label = "Open recipe", tip = "Show it in the profession window.", run = function() if C_TradeSkillUI.OpenRecipe then C_TradeSkillUI.OpenRecipe(d.recipeID) end end } } }
end

--- The advisor's card for a recipe, when it's the one worked out live (open in the profession
--- window, not as an order) and the old Advisor window is off. nil otherwise.
--- The card for a recipe open in the profession window that the scan hasn't priced: the slim card,
--- from the advisor's live result for it. nil when that recipe isn't the one worked out.
function SUI.LiveCard(recipeID, n)
	local A = AuctionIQ.AdvisorUI
	if not (A and A.Current and recipeID) then return nil end
	local cur = A.Current()
	if not cur or cur.recipeID ~= recipeID or cur.order then return nil end
	local ok, row = pcall(AuctionIQ.Scan.Summary, cur)
	return ok and row and SUI.RecipePanel(row, n) or nil
end

--- The Craft list's strip: Concentration now / most for the open profession, and how many work
--- orders and first crafts there are (each a link to that list). Sets text only when it changes.
local stripSaid = {}
local function say(fs, key, text)
	if stripSaid[key] ~= text then stripSaid[key] = text; fs:SetText(text) end
end
function SUI.DrawStrip()
	if not SUI.concText then return end
	local T, Wd = AuctionIQ.Theme, AuctionIQ.Window
	local profID = AuctionIQ.OpenProfessionID() or SUI.prof
	local prof = profID and AuctionIQ.Me().professions[profID]
	local now, most
	if prof then now, most = AuctionIQ.ConcentrationNow(prof) end
	say(SUI.concText, "conc", now and (Wd.ConcIcon(14) .. " " .. now .. T.Color("muted", " / " .. most)) or T.Color("muted", "No Concentration seen yet"))
	local O = AuctionIQ.Orders
	local no, nf = O and O.Count and O.Count() or 0, O and O.FirstCount and O.FirstCount()
	say(SUI.stripOrders.text, "orders", T.Color("accent", mode == "orders" and "Craft list" or no > 0 and ("Orders " .. no) or "Orders"))
	say(SUI.stripFirst.text, "first", T.Color("accent", nf and ("First crafts " .. nf) or "First crafts"))
	return SUI.concText:GetText(), SUI.stripOrders.text:GetText(), SUI.stripFirst.text:GetText()
end

-- The selected row's card, for the list showing.
local function renderDetail()
	if not detail then return end
	local T = AuctionIQ.Theme
	local d
	if mode == "recipes" then
		SUI.DrawStrip()
		local sr = selectedRow()
		d = sr and SUI.RecipePanel(sr) or SUI.LiveCard(selected, qty)
	else
		if mode == "orders" then SUI.DrawStrip() end
		for _, x in ipairs(data) do if SUI.RowKey(x) == SUI.selRow then d = x; break end end
		d = d and (mode == "orders" and SUI.OrderCard(d) or SUI.FirstPanel(d))
	end
	if not d and isNarrow() then
		d = { title = T.Color("muted", mode == "recipes" and "Pick a recipe" or "Pick an order"), item = false, tiles = {},
			note = T.Color("muted", "Click a row to see the numbers that answer it.") }
	end
	if not d then
		local ask = mode == "orders" and "TAKE THIS ORDER?" or mode == "first" and "WORTH THE KNOWLEDGE?"
			or "CRAFT IT?"
		d = { kicker = ask, title = T.Color("muted", mode == "recipes" and "Pick a recipe" or "Pick a row"), item = false,
			note = T.Color("muted", "Click a row to see the numbers that answer it.") }
	end
	local panel = isNarrow() and cardN or detail
	AuctionIQ.Measure("craft redraw: side card, draw", isNarrow() and SUI.DrawCard or AuctionIQ.Window.DrawSidePanel, panel, d)
	SUI.lastPanel = d
	SUI.lastDetail = panel
end
SUI.RenderPanel = function() renderDetail() end
SUI.RenderDetail = renderDetail

--- Redraw from the saved scan. Returns the row texts, for tests.
-- Worked-out recipe rows, kept between redraws (see SUI.Refresh). Weak keys: an old scan's rows go.
local rowCache, rowGen = { rows = setmetatable({}, { __mode = "k" }) }, 0
SUI.ROW_AGE = 60
function SUI.InvalidateRows() rowGen = rowGen + 1 end
for _, ev in ipairs({ "BAG_UPDATE_DELAYED", "CURRENCY_DISPLAY_UPDATE", "SKILL_LINES_CHANGED", "TRAIT_CONFIG_UPDATED", "PLAYERBANKSLOTS_CHANGED", "NEW_RECIPE_LEARNED" }) do
	AuctionIQ.On(ev, SUI.InvalidateRows)
end

-- One saved row worked out for the list: today's prices and what you can make.
-- This is the expensive part of a redraw (pricing every reagent of every recipe).
local function bestPick(r, concNow)
	-- the best pick: the Concentration craft when it earns more a craft than the plain one and you
	-- have the Concentration for it now (otherwise the list would show a profit you can't make)
	local useConc = r.concProfit ~= nil and (r.profit == nil or r.concProfit > r.profit)
		and not (r.profit and concNow and r.concentration and concNow < r.concentration)
	r.bestConc = useConc
	r.bestQ = useConc and r.concQuality or r.quality
	r.bestProfit = useConc and r.concProfit or r.profit
	r.bestCan = useConc and r.canMakeConc or r.canMake
	return useConc
end
SUI.BestPick = bestPick

local workRowNow
-- each row timed on its own, so /aiq perf's worst shows the slowest single row
local function workRow(saved, current, concNow)
	local t0 = debugprofilestop and debugprofilestop()
	local r = workRowNow(saved, current, concNow)
	if t0 and AuctionIQ.MeasureAdd then AuctionIQ.MeasureAdd("craft redraw: one row", debugprofilestop() - t0) end
	return r
end
function workRowNow(saved, current, concNow)
	if not saved.line then saved.line, saved.expansion = AuctionIQ.Scan.Expansion(saved.recipeID) end
	-- today's prices, the same the hovers use; the saved row keeps the scan's
	local r = AuctionIQ.Scan.Live(saved)
	r.current = not r.line or not current or r.line == current
	r.canMake, r.canMakeConc, r.shortItem, r.shortConc = AuctionIQ.Scan.Craftable(r, concNow)
	r.bc = AuctionIQ.Scan.BuyOrCraft(r)
	r.gainPerPoint = AuctionIQ.Scan.GainPerPoint(r)
	local useConc = bestPick(r, concNow)
	-- the Concentration craft with your own reagents, when the best mix needs a rank you don't hold
	-- (this expansion's recipes: each is worked out once until your bags or Concentration change)
	if r.concProfit and r.current and (r.canMakeConc or 0) == 0 then
		local held = SUI.HeldMax(r.recipeID, concNow)
		if held and held > 0 then
			r.canMakeConc = held
			if useConc then r.bestCan = held end
		end
	end
	return r
end

-- A row not worked out yet, shown while the rest are worked out over the next frames: the
-- numbers from the last time it was worked out, or else the scan's own, until today's arrive.
local function standIn(saved, current, concNow)
	if not saved.line then saved.line, saved.expansion = AuctionIQ.Scan.Expansion(saved.recipeID) end
	local r = setmetatable({ pendingLive = true }, { __index = saved })
	r.current = not r.line or not current or r.line == current
	bestPick(r, concNow)
	return r
end

SUI.ROW_BUDGET_MS = 4 -- a redraw works out rows for this long, then the rest over the next frames
SUI.background = true

-- Work out the rows a redraw left for later, a few milliseconds a frame, then draw once with all
-- of them. One job at a time; a newer invalidation just gives it more rows to do. It stops when
-- the window closes or leaves the recipe list.
local finishing
local function clock() return debugprofilestop and debugprofilestop() or 0 end
function SUI.FinishRows()
	if finishing or not C_Timer then return end
	finishing = true
	local function step()
		if not (frame and frame:IsShown() and mode == "recipes") then finishing = false; return end
		local t0 = clock()
		local cache, left, worked = rowCache, false, 0
		for _, saved in ipairs(cache.s and cache.s.rows or {}) do
			if not cache.rows[saved] then
				-- at least one row a frame, however small the budget
				if clock() - t0 > SUI.ROW_BUDGET_MS and worked > 0 then left = true; break end
				cache.rows[saved] = workRow(saved, cache.cur, cache.conc)
				worked = worked + 1
			end
		end
		AuctionIQ.MeasureAdd("craft redraw: rows (background)", clock() - t0)
		if left then C_Timer.After(0, step); return end
		finishing = false
		if cache == rowCache then SUI.Refresh() end
	end
	C_Timer.After(0, step)
end

function SUI.Refresh()
	return (AuctionIQ.Measure("craft window redraw", SUI.Draw))
end

function SUI.Draw()
	if not frame then return {} end
	SUI.drawnSel = selected
	if mode ~= "recipes" then renderDetails(); return refreshLists() end
	local rows = showTable()
	local T = AuctionIQ.Theme
	local profID = AuctionIQ.OpenProfessionID() or SUI.prof
	local s = AuctionIQ.Scan.Results(profID)
	data = {}
	local prof = profID and AuctionIQ.Me().professions[profID]
	local concNow = prof and AuctionIQ.ConcentrationNow(prof)
	local current = s and (s.currentLine or AuctionIQ.Scan.CurrentLine(s.rows))
	local t0 = debugprofilestop and debugprofilestop()
	local groups, count = {}, 0
	-- each row's numbers are kept until bags, Concentration, the scan or a minute changes them:
	-- a click on a recipe only moves the highlight, so it shouldn't work out every row again
	local now = time()
	local fresh = rowCache.gen == rowGen and rowCache.s == s and rowCache.conc == concNow and rowCache.cur == current
		and now - (rowCache.at or 0) < SUI.ROW_AGE
	if not fresh then
		-- keep the last numbers to show while the new ones are worked out (same scan only)
		local prev
		if rowCache.s == s then
			prev = {}
			for k, v in pairs(rowCache.prev or {}) do prev[k] = v end
			for k, v in pairs(rowCache.rows) do prev[k] = v end
		end
		rowCache = { gen = rowGen, s = s, conc = concNow, cur = current, at = now, rows = {}, prev = prev }
	end
	local stop = SUI.background and C_Timer and debugprofilestop and (debugprofilestop() + SUI.ROW_BUDGET_MS)
	local waiting = 0
	for _, saved in ipairs(s and s.rows or {}) do
		local r = rowCache.rows[saved]
		if not r then
			if stop and debugprofilestop() > stop then
				r = rowCache.prev and rowCache.prev[saved] or standIn(saved, current, concNow)
				waiting = waiting + 1
			else
				r = workRow(saved, current, concNow)
				rowCache.rows[saved] = r
			end
		end
		if r.current then
			-- only the expansion the profession window has open
			table.insert(groups, r)
			count = count + 1
		end
	end
	for _, r in ipairs(sortRows(groups, SORT.craft.key, SORT.craft.asc)) do table.insert(data, r) end
	if t0 then AuctionIQ.MeasureAdd("craft redraw: rows" .. (fresh and "" or " (worked out)"), debugprofilestop() - t0) end
	SUI.waiting = waiting
	if waiting > 0 then SUI.FinishRows() end
	offset = math.max(0, math.min(offset, #data - shownRows()))
	scrollBar:Set(offset, shownRows(), #data)
	if not AuctionIQ.Scan.IsRunning() then
		local age = s and time() - s.at
		local ago = age and (age < 3600 and string.format("%d min ago", math.floor(age / 60))
			or age < 86400 and string.format("%dh ago", math.floor(age / 3600)) or string.format("%d days ago, scan again", math.floor(age / 86400)))
		status:SetText(s and T.Color(age and age >= 86400 and "bad" or "muted", string.format("%d recipes, scanned %s.%s", count,
			ago or "", waiting > 0 and T.Color("muted", " Updating prices...") or ""))
			or T.Color("muted", "Open a profession and press Scan."))
	end
	local function n(k) return k and T.Color(k > 0 and "fg" or "muted", tostring(k)) or T.Color("muted", "-") end
	local out = {}
	for i, r in ipairs(rows) do
		local d = data[i + offset]
		local sel = d ~= nil and not d.header and d.recipeID == selected
		r.bg:SetShown(sel)
		if r.mark then r.mark:SetShown(sel) end
		if d and d.header then
			r.cells[1]:SetText(T.Color(d.current and "accent" or "muted", d.expansion) .. T.Color("muted", string.format(d.current and "  current, %d" or "  older, %d", d.n)))
			table.insert(out, "== " .. d.expansion)
		elseif d then
			local q = d.bestQ or d.quality
			-- a craft that loses money is dimmed, as the game's list tags it red
			local loses = d.bestProfit ~= nil and d.bestProfit < 0
			r.cells[1]:SetText(AuctionIQ.Window.ItemIcon(d.bestConc and (d.concItem or d.item) or (d.item or d.concItem), 15)
				.. AuctionIQ.Window.QualityIcon(q, 14, d.tiers) .. " " .. ((d.current and not loses) and (d.name or "?") or T.Color("muted", d.name or "?")))
			-- the best pick's profit in full, the Concentration mark when it uses it, how many now
			r.cells[2]:SetText(d.bestProfit and (money(d.bestProfit)
				.. (d.bestConc and (" " .. AuctionIQ.Window.ConcIcon(11)) or "")) or T.Color("muted", d.pendingLive and "pricing..." or "-"))
			r.cells[3]:SetText(n(d.bestCan))
			table.insert(out, string.format("%s profit=%d day=%d", d.name, math.floor(d.bestProfit or 0), math.floor(d.perDay or 0)))
		end
	end
	AuctionIQ.Measure("craft redraw: side card", renderDetail)
	AuctionIQ.Measure("craft redraw: details", renderDetails)
	return out
end

function SUI.Start()
	if not frame then build() end
	mode = "recipes"
	local ok = AuctionIQ.Scan.Run(function(done, total)
		status:SetText(AuctionIQ.Theme.Color("accent", string.format("Scanning %d / %d ...", done, total)))
	end, function(_, why, report)
		SUI.Refresh()
		if why then status:SetText(AuctionIQ.Theme.Color("muted", "Scan " .. why .. ". Scan again for this one."))
		elseif report then
			status:SetText(AuctionIQ.Theme.Color("bad", string.format("%d of %d recipes errored; %d kept their last numbers.", report.failed, report.total, report.kept)))
		end
	end)
	if not ok then status:SetText(AuctionIQ.Theme.Color("muted", "Open one of your professions (with TSM loaded) to scan it.")) end
end

function SUI.Toggle()
	if frame and frame:IsShown() then frame:Hide() else SUI.Open() end
end

--- The Scan tab: show the saved scan, or scan now if there isn't one for the open profession.
function SUI.Open()
	if not frame then build() end
	SUI.prof = AuctionIQ.OpenProfessionID() or SUI.prof
	frame:Show()
	if AuctionIQ.OpenProfessionID() and not AuctionIQ.Scan.Results(AuctionIQ.OpenProfessionID()) then SUI.Start() else SUI.Refresh() end
end

-- Switching expansion in the profession window (Midnight to Khaz Algar, say) switches the list to
-- that expansion's scan, scanning it if there's none yet.
local function expansionChanged()
	local id = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID()
	if not (id and frame and frame:IsShown()) or id == SUI.prof then return end
	selected, offset = nil, 0
	SUI.Open()
end
SUI.ExpansionChanged = expansionChanged
AuctionIQ.On("TRADE_SKILL_LIST_UPDATE", expansionChanged)
AuctionIQ.On("TRADE_SKILL_DATA_SOURCE_CHANGED", expansionChanged)

-- How many of the Concentration craft with your own reagents you can make (the scan doesn't price
-- that mix). Held-reagent Concentration crafts per recipe, worked out once and kept until your bags or
-- Concentration change: { [recipeID] = max }. false when there's none.
local heldCache, heldConc, heldPending, heldGen = {}, nil, {}, 0
local bagsAt = -1 -- GetTime() of the last bag change
local heldRedraw

-- Working out the craft with your own reagents is a full advisor analysis of the recipe, which can
-- take hundreds of milliseconds on a big recipe: done once per recipe, then kept.
local function heldMaxNow(recipeID, prof, concNow)
	local Adv = AuctionIQ.Advisor
	local ok, r = pcall(Adv.Analyze, recipeID, { professionID = prof })
	local okH, h = false, nil
	if ok and r then okH, h = pcall(Adv.HeldConcRow, r) end
	return okH and h and Adv.MaxCraftable(r, h, concNow) or nil
end

--- How many of a recipe's Concentration craft with your own reagents you can make now (as the game
--- fills the slots when you tick Concentrate): for the open recipe from its card, for the rest from
--- the advisor. The advisor's answer is worked out in the background (Scan.Later), a few
--- milliseconds a frame, so a redraw never waits on it: until it's in, nil, and the row is drawn
--- again once it is. nil when there's no such craft or no profession open.
function SUI.HeldMax(recipeID, concNow)
	local A = AuctionIQ.AdvisorUI
	local res = A and A.Current and A.Current()
	if res and res.recipeID == recipeID and res.rows and (res.drawnAt or 0) >= bagsAt then
		for _, x in ipairs(res.rows) do
			if x.fromBags then return x.max end
		end
	end
	if concNow ~= heldConc then heldCache, heldConc, heldPending, heldGen = {}, concNow, {}, heldGen + 1 end
	local hit = heldCache[recipeID]
	if hit ~= nil then return hit or nil end
	local Adv = AuctionIQ.Advisor
	local prof = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID()
	if not (prof and Adv and Adv.HeldConcRow and Adv.MaxCraftable) then return nil end
	local Sc = AuctionIQ.Scan
	if not (SUI.background and C_Timer and Sc and Sc.Later) then
		local max = heldMaxNow(recipeID, prof, concNow)
		heldCache[recipeID] = max or false
		return max
	end
	if heldPending[recipeID] then return nil end
	heldPending[recipeID] = true
	local gen, t0 = heldGen, debugprofilestop and debugprofilestop()
	Sc.Later(function() return heldMaxNow(recipeID, prof, concNow) end, function(ok, max)
		if t0 and AuctionIQ.MeasureAdd then AuctionIQ.MeasureAdd("craft redraw: own reagents (background, wall time)", debugprofilestop() - t0) end
		if gen ~= heldGen then return end -- bags or Concentration changed meanwhile: asked again
		heldPending[recipeID] = nil
		heldCache[recipeID] = ok and max or false
		if not (ok and max) then return end
		-- that recipe's row is worked out again; one redraw for every answer in the same quarter second
		for saved in pairs(rowCache.rows) do if saved.recipeID == recipeID then rowCache.rows[saved] = nil end end
		if not heldRedraw then
			heldRedraw = true
			C_Timer.After(0.25, function() heldRedraw = nil; if SUI.IsShown() then SUI.Refresh() end end)
		end
	end)
	return nil
end
AuctionIQ.On("BAG_UPDATE_DELAYED", function() heldCache, heldPending, heldGen = {}, {}, heldGen + 1; bagsAt = GetTime and GetTime() or 0 end)

function SUI.DetailsChart() return details and details.chart end

function SUI.IsShown() return frame ~= nil and frame:IsShown() end

--- A recipe picked in the profession window: select it in the list (scrolled into view) and show
--- its card. Comes to the front unless the Queue tab is showing, or force.
function SUI.ShowRecipe(recipeID, force)
	if not frame then build() end
	SUI.prof = AuctionIQ.OpenProfessionID() or SUI.prof
	if recipeID then
		if mode ~= "recipes" and force then mode = "recipes" end
		if mode == "recipes" then
			if recipeID ~= selected then qty = nil end
			selected = recipeID
		end
	end
	if force or not AuctionIQ.Window.Busy("scan") then frame:Show() end
	SUI.Refresh()
	-- scroll the picked recipe into view
	if mode == "recipes" and selected then
		for i, d in ipairs(data) do
			if not d.header and d.recipeID == selected then
				local n = shownRows()
				if i <= offset or i > offset + n then
					offset = math.max(0, math.min(math.max(0, #data - n), i - math.floor(n / 2)))
					SUI.Refresh()
				end
				break
			end
		end
	end
end

-- The recipe list keeps itself current while it's open: a craft, a bag change or Concentration
-- spent marks every row to work out again (InvalidateRows), and this draws the list once for each
-- burst, a moment later, so what you can make, what you hold and today's profit follow each craft
-- without scanning again. The rows are worked out a few milliseconds a frame (ROW_BUDGET_MS).
SUI.LIVE_DELAY = 0.3
local liveSoon
local function liveRedraw()
	if liveSoon or not (frame and frame:IsShown() and mode == "recipes") then return end
	if not (C_Timer and C_Timer.After) then return SUI.Refresh() end
	liveSoon = true
	C_Timer.After(SUI.LIVE_DELAY, function()
		liveSoon = nil
		if frame and frame:IsShown() and mode == "recipes" then SUI.Refresh() end
	end)
end
SUI.LiveRedraw = liveRedraw
for _, ev in ipairs({ "BAG_UPDATE_DELAYED", "CURRENCY_DISPLAY_UPDATE", "TRADE_SKILL_ITEM_CRAFTED_RESULT" }) do
	AuctionIQ.On(ev, liveRedraw)
end
