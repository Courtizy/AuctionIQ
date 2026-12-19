-- Crafting orders and recrafts. For an order: the commission and any patron rewards against what
-- your own reagents cost, which qualities meet the customer's minimum, and the cheapest way to get
-- there (with or without Concentration). For a recraft: what lifting the item's quality costs
-- against what the better item sells for.
local _, AuctionIQ = ...

local O = {}
AuctionIQ.Orders = O

local function price(id) return id and AuctionIQ.Prices.Get("aiqvalue", "i:" .. id) end

--- Advisor options for a crafting order (as the game hands it to the order view).
function O.FromOrder(order)
	if not order then return nil end
	local provided, slots = {}, {}
	-- only what the customer gives comes off your cost: an order's list can also name reagents the
	-- crafter must bring (source Crafter), which you still pay for
	-- (the game lists what the customer gives; only a source of Crafter means you bring it)
	local SRC = Enum and Enum.CraftingOrderReagentSource
	local crafter = SRC and SRC.Crafter
	for _, r in ipairs(order.reagents or {}) do
		local info = r.reagentInfo or r
		local slot = info.dataSlotIndex or r.dataSlotIndex or r.slotIndex
		local given = crafter == nil or r.source ~= crafter
		if info and info.reagent and slot and given then
			table.insert(provided, { reagent = { itemID = info.reagent.itemID }, itemID = info.reagent.itemID, dataSlotIndex = slot, quantity = info.quantity or 1 })
			slots[slot] = (slots[slot] or 0) + (info.quantity or 1) -- units the customer gives in this slot
		end
	end
	local rewards = 0
	for _, rw in ipairs(order.npcOrderRewards or {}) do
		local id = rw.itemLink and C_Item.GetItemInfoInstant and C_Item.GetItemInfoInstant(rw.itemLink)
		local p = id and price(id)
		if p then rewards = rewards + p * AuctionIQ.AH_CUT * (rw.count or 1) end
	end
	return {
		orderID = order.orderID, recipeID = order.spellID, minQuality = order.minQuality,
		commission = (order.tipAmount or 0) - (order.consortiumCut or 0), rewards = rewards,
		provided = provided, providedSlots = slots, customer = order.customerName, orderType = order.orderType,
	}
end

--- Advisor result for an order: rows below the customer's minimum quality are marked short.
function O.Analyze(order)
	local o = O.FromOrder(order)
	if not o or not o.recipeID then return nil, "No order selected." end
	return AuctionIQ.Advisor.Analyze(o.recipeID, { order = o, professionID = AuctionIQ.OpenProfessionID() })
end

--- The recraft the profession window is set up for: { guid, quality } or nil.
function O.RecraftContext()
	local form = ProfessionsFrame and ProfessionsFrame.CraftingPage and ProfessionsFrame.CraftingPage.SchematicForm
	local tx = form and form.GetTransaction and form:GetTransaction()
	if not tx or not tx.IsRecraft or not tx:IsRecraft() then return nil end
	local guid = tx.GetRecraftAllocation and tx:GetRecraftAllocation()
	if not guid then return nil end
	local link = C_Item.GetItemLinkByGUID and C_Item.GetItemLinkByGUID(guid)
	local q = link and C_TradeSkillUI.GetItemCraftedQualityByItemInfo and C_TradeSkillUI.GetItemCraftedQualityByItemInfo(link)
	return { guid = guid, quality = q, link = link }
end

-- Follow the order the player opens in the Crafting Orders tab.
local hooked
function O.Hook()
	if hooked then return end
	local view = ProfessionsFrame and ProfessionsFrame.OrdersPage and ProfessionsFrame.OrdersPage.OrderView
	if not view or not hooksecurefunc then return end
	hooksecurefunc(view, "SetOrder", function(_, order) O.current = order; AuctionIQ.AdvisorUI.ShowOrder(order) end)
	if view.HookScript then view:HookScript("OnHide", function() O.current = nil; AuctionIQ.AdvisorUI.Show() end) end
	hooked = true
end

AuctionIQ.On("TRADE_SKILL_SHOW", function() O.Hook() end)

--- Open an order the way the game does: the profession's Crafting Orders tab, showing that order.
--- Falls back to the recipe when the order view isn't there. Returns true when the order opened.
--- Tick (or untick) Use Concentration on the order's page, as clicking its toggle would.
--- Returns true when the page took it.
function O.UseConcentration(on)
	local pf = ProfessionsFrame
	local view = pf and pf.OrdersPage and pf.OrdersPage.OrderView
	local form = view and view.OrderDetails and view.OrderDetails.SchematicForm
	if not form then return false end
	local choices = form.Details and form.Details.CraftingChoicesContainer
	local button = (choices and choices.ConcentrateContainer and choices.ConcentrateContainer.ConcentrateToggleButton)
		or (form.Concentrate and form.Concentrate.ConcentrateToggleButton)
	if button and button.GetChecked and button.Click and button.IsShown and button:IsShown() then
		if button.IsEnabled and not button:IsEnabled() then return false end -- not enough, or already top rank
		if (button:GetChecked() and true or false) ~= on then button:Click() end
		return (button:GetChecked() and true or false) == on
	end
	local tx = form.GetTransaction and form:GetTransaction() or form.transaction
	if tx and tx.SetApplyConcentration then tx:SetApplyConcentration(on); return true end
	return false
end

--- Show an order on the Crafting Orders tab. conc ticks Use Concentration once the page is up,
--- when the advisor's craft for it uses Concentration.
function O.Open(order, recipeID, conc)
	local pf = ProfessionsFrame
	local page = pf and pf.OrdersPage
	if order and page and page.ViewOrder then
		if pf.craftingOrdersTabID and pf.SetTab and pf.GetTab and pf:GetTab() ~= pf.craftingOrdersTabID then
			pf:SetTab(pf.craftingOrdersTabID)
		end
		local ok = pcall(page.ViewOrder, page, order)
		if ok then
			if conc then
				-- the page fills in its reagents a moment later, and that can reset the toggle
				local function tick() O.UseConcentration(true) end
				if C_Timer then C_Timer.After(0.2, tick); C_Timer.After(0.8, tick) else tick() end
			end
			return true
		end
	end
	if recipeID and C_TradeSkillUI and C_TradeSkillUI.OpenRecipe then C_TradeSkillUI.OpenRecipe(recipeID) end
	return false
end

-- Fetching the orders -------------------------------------------------------------------------
-- The game only keeps the list it last showed (GetCrafterOrders), so asking it once gets whatever
-- the Crafting Orders tab happened to show. Instead ask for each kind of order in turn (patron,
-- personal, public, guild), waiting for the game to allow the next request and retrying when it
-- says slow down, and keep every order seen. Order IDs are compared as text: they can be large
-- numbers that don't compare equal once copied.

--- Whether two order IDs are the same order.
function O.Same(a, b) return a ~= nil and b ~= nil and tostring(a) == tostring(b) end

O.cache = {}      -- [id as text] = order, from the last fetch
O.fetching = false
local canRequest = true
AuctionIQ.On("CRAFTINGORDERS_CAN_REQUEST", function() canRequest = true end)

O.seen = {}       -- [id as text] = when the game last listed it
O.STALE = 10 * 60 -- an order not seen in the game's list for this long isn't treated as available

-- Orders turned in: the game goes on answering the finished order as your claimed (crafted) one
-- for a while after it says yes, which put it back on the list until the next fetch came in. Such
-- a copy is left out for GONE_SECS after the game confirms, or until a fetch comes back.
O.gone = {}       -- [id as text] = when it was turned in
O.GONE_SECS = 120
local function remember(orders, into, claimed)
	local now = time()
	into = into or O.cache
	for _, o in ipairs(orders or {}) do
		local k = o.orderID and tostring(o.orderID)
		local g = k and O.gone[k]
		if g and now - g >= O.GONE_SECS then O.gone[k], g = nil, nil end
		local stale = g and (claimed or o.isFulfillable)
		if k and not stale then into[k] = o; O.seen[k] = now end
	end
end

--- Drop an order from the list (it was fulfilled, or the game says it's gone). gone: it was turned
--- in, so the game's lists still showing it for a while don't bring it back.
function O.Forget(id, gone)
	if id == nil then return end
	local k = tostring(id)
	O.cache[k], O.seen[k] = nil, nil
	if gone then O.gone[k] = time() end
end

--- Every order known: the last fetch, what the game lists now, and your claimed order.
function O.All()
	local co = C_CraftingOrders
	if co and co.GetCrafterOrders then remember(co.GetCrafterOrders()) end
	local claimed = co and co.GetClaimedOrder and co.GetClaimedOrder()
	if claimed then remember({ claimed }, nil, true) end
	local out = {}
	for _, o in pairs(O.cache) do table.insert(out, o) end
	table.sort(out, function(a, b) return tostring(a.orderID) < tostring(b.orderID) end)
	return out
end

--- The live order for an ID (claimed, else listed by the game recently), or nil. A remembered
--- order the game hasn't listed for a while is only an old sighting, so it isn't returned.
function O.Live(id)
	local co = C_CraftingOrders
	local claimed = co and co.GetClaimedOrder and co.GetClaimedOrder()
	if claimed and O.Same(claimed.orderID, id) then return claimed end
	O.All()
	local k = tostring(id)
	if O.seen[k] and time() - O.seen[k] <= O.STALE then return O.cache[k] end
	return nil
end

local function profession()
	local info = C_TradeSkillUI and C_TradeSkillUI.GetChildProfessionInfo and C_TradeSkillUI.GetChildProfessionInfo()
	return info and info.profession
end

local function request(orderType, prof, done, tries)
	local co = C_CraftingOrders
	local waited = 0
	local function send()
		if not canRequest and waited < 8 then
			waited = waited + 0.25
			return C_Timer.After(0.25, send)
		end
		canRequest = false
		local E = Enum and Enum.CraftingOrderResult or {}
		local cb = function(result)
			if result == nil or result == (E.Ok or 0) then
				remember(co.GetCrafterOrders and co.GetCrafterOrders(), O.incoming)
				return done(true)
			end
			if (result == E.ThrottleViolation or result == E.Timeout) and (tries or 0) < 3 then
				return C_Timer.After(1, function() request(orderType, prof, done, (tries or 0) + 1) end)
			end
			done(false)
		end
		local S = Enum and Enum.CraftingOrderSortType or {}
		local ok = pcall(co.RequestCrafterOrders, {
			orderType = orderType, searchFavorites = false, initialNonPublicSearch = false,
			primarySort = { sortType = S.ItemName or 0, reversed = false },
			secondarySort = { sortType = S.MaxTip or 0, reversed = false },
			forCrafter = true, offset = 0, profession = prof,
			callback = C_FunctionContainers and C_FunctionContainers.CreateCallback and C_FunctionContainers.CreateCallback(cb) or cb,
		})
		if not ok then done(false) end
	end
	send()
end

--- Ask the game for every kind of order for the open profession, one after another; onDone(n, why)
--- once they're in. The list keeps what earlier fetches found until a fetch replaces it.
function O.Fetch(onDone)
	local co = C_CraftingOrders
	local prof = profession()
	if not (co and co.RequestCrafterOrders and prof) then
		if onDone then onDone(#O.All(), "open the profession window first") end
		return false
	end
	if O.fetching then return false end
	O.fetching = true
	local T = Enum and Enum.CraftingOrderType or {}
	local types = { T.Npc or 3, T.Personal or 2, T.Public or 0, T.Guild or 1 }
	-- the list on screen keeps the orders it has while the new ones come in, and swaps to the new
	-- set once every kind is in (as CraftSim's does), rather than emptying and filling again
	local fresh, got, all, i = {}, false, true, 0
	O.incoming = fresh
	local function step()
		i = i + 1
		if not types[i] then
			O.fetching = false
			O.incoming = nil
			if got then
				local co2 = C_CraftingOrders
				local claimed = co2 and co2.GetClaimedOrder and co2.GetClaimedOrder()
				if claimed then remember({ claimed }, fresh, true) end
				O.cache = fresh
				-- the game's own answer after the turn-in: what it lists now is current
				if all then O.gone = {} end
				-- every kind came back: what isn't listed now is gone, so the queue can catch up
				if all and AuctionIQ.Queue and AuctionIQ.Queue.Reconcile then AuctionIQ.Queue.Reconcile(fresh, prof) end
			end
			local n = #O.All()
			if onDone then onDone(n, not got and "the game didn't answer; open the Crafting Orders tab and try again" or nil) end
			return
		end
		request(types[i], prof, function(ok) got = got or ok; all = all and ok; step() end)
	end
	step()
	return true
end

-- Order and first-craft lists (the Orders tab) ------------------------------------------------

local knowledge = {}
--- Does an item give profession knowledge (a knowledge point)? Read from its tooltip, cached.
function O.IsKnowledge(id)
	if not id then return false end
	if knowledge[id] ~= nil then return knowledge[id] end
	local name = C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(id)
	local yes = name and name:find("Knowledge") and true or false
	local tip = not yes and C_TooltipInfo and C_TooltipInfo.GetItemByID and C_TooltipInfo.GetItemByID(id)
	for _, l in ipairs(tip and tip.lines or {}) do
		if l.leftText and l.leftText:find("Knowledge") then yes = true; break end
	end
	if name or tip then knowledge[id] = yes end
	return yes
end

local TYPES = { [0] = "Public", [1] = "Guild", [2] = "Personal", [3] = "Patron" }

--- An order's rewards: { { id, count, value (after cut, nil if it can't be sold), knowledge } },
--- their sellable total, and whether any gives a knowledge point.
function O.Rewards(order)
	local out, total, kp = {}, 0, false
	for _, rw in ipairs(order and order.npcOrderRewards or {}) do
		local id = rw.itemLink and C_Item.GetItemInfoInstant and C_Item.GetItemInfoInstant(rw.itemLink)
		if id then
			local n = rw.count or 1
			local p = not AuctionIQ.Unsellable(id) and price(id)
			local k = O.IsKnowledge(id)
			kp = kp or k
			table.insert(out, { id = id, count = n, value = p and p * AuctionIQ.AH_CUT * n or nil, knowledge = k })
			total = total + (p and p * AuctionIQ.AH_CUT * n or 0)
		end
	end
	return out, total, kp
end

--- The reagents you supply for an order's craft, with how many you hold, most expensive first.
function O.CostLines(result, r)
	local out = AuctionIQ.Advisor.CostLines(result, r.picks, r.finishing)
	for _, l in ipairs(out) do
		l.have = (C_Item and C_Item.GetItemCount and l.id and C_Item.GetItemCount(l.id, true, false, true, true)) or 0
	end
	table.sort(out, function(a, b) return (a.total or 0) > (b.total or 0) end)
	return out
end

--- Every order the game has listed for the open profession, worked out like the advisor does:
--- { order, orderID, recipeID, name, item, from, kind, minQuality, commission, rewards, rewardValue,
---   kp, cost, profit, quality, concentration, row, result, ok (some craft meets the minimum) }.
--- Best profit first; orders you can't fill go last.
-- Working an order out is the advisor's full search plus a bag count per reagent, so O.List keeps
-- each order's row and only works it out again when something it depends on changes: your bags,
-- Concentration or skill (O.Invalidate), the order itself, or after a minute (prices drift).
-- Claim, Craft and Turn in redraw the list several times a click; without this each redraw
-- re-ran the search for every order.
local rows, gen = {}, 0
O.MAX_AGE = 60
function O.Invalidate() gen = gen + 1 end
for _, ev in ipairs({ "BAG_UPDATE_DELAYED", "CURRENCY_DISPLAY_UPDATE", "SKILL_LINES_CHANGED", "TRAIT_CONFIG_UPDATED", "PLAYERBANKSLOTS_CHANGED", "NEW_RECIPE_LEARNED" }) do
	AuctionIQ.On(ev, O.Invalidate)
end

local function signature(order)
	return table.concat({ tostring(order.spellID), tostring(order.minQuality), tostring(order.tipAmount),
		tostring(order.consortiumCut), tostring(#(order.reagents or {})), tostring(#(order.npcOrderRewards or {})), tostring(order.customerName), tostring(order.orderType) }, ":")
end

-- Bags, Concentration and currencies change all through a claim and craft, and each change marks
-- every order to work out again: done in one redraw, a dozen orders froze the game for 200 ms. Now
-- an order shown before keeps its last numbers on screen while it's worked out, LIST_MS a frame, and
-- the list is drawn once more when all are in (O.OnList). A new order is worked out at once.
O.LIST_MS = 4
local listDone, listBehind = {}, false
local function stamp() return debugprofilestop and debugprofilestop() or nil end

--- Call fn when orders kept on screen with old numbers have all been worked out again. One per key.
function O.OnList(key, fn) listDone[key] = fn end

--- Whether some orders still show their last numbers while they're worked out again.
function O.ListBehind() return listBehind end

local catchUp
local function scheduleCatchUp()
	if catchUp or not (C_Timer and C_Timer.After) then return end
	catchUp = true
	C_Timer.After(0, function()
		catchUp = nil
		AuctionIQ.Measure("orders: work out (background)", O.List)
		if listBehind then scheduleCatchUp() return end
		for _, fn in pairs(listDone) do pcall(fn) end
	end)
end

function O.List(sync)
	local out = {}
	local now = time()
	local fresh = {}
	local t0 = not sync and C_Timer and stamp()
	local worked, behind = 0, false
	for _, order in ipairs(O.All()) do
		local k, sig = tostring(order.orderID), signature(order)
		local c = rows[k]
		if not (c and c.gen == gen and c.sig == sig and now - c.at < O.MAX_AGE) then
			if t0 and c and c.entry and c.sig == sig and worked > 0 and stamp() - t0 > O.LIST_MS then
				behind = true -- the same order: its last numbers stand until the next frame
			elseif t0 and not (c and c.sig == sig) and worked > 0 and stamp() - t0 > O.LIST_MS then
				-- a new order past the budget (opening Work orders, a fresh fetch): its name and
				-- customer now, its numbers on a later frame
				behind = true
				c = { gen = -1, sig = sig, at = now, entry = O.StandIn(order) }
			else
				c = { gen = gen, sig = sig, at = now, entry = O.Row(order) }
				worked = worked + 1
			end
		end
		c.entry.order = order -- the latest copy the game gave (claimed, fulfillable)
		fresh[k] = c
		table.insert(out, c.entry)
	end
	rows = fresh
	listBehind = behind
	if behind then scheduleCatchUp() end
	table.sort(out, function(a, b)
		if a.ok ~= b.ok then return a.ok end
		if (a.have or false) ~= (b.have or false) then return a.have or false end
		if a.kp ~= b.kp then return a.kp end
		return (a.profit or -math.huge) > (b.profit or -math.huge)
	end)
	return out
end

--- An order not worked out yet: what the game says about it, without the advisor's search.
--- pending = true; ok = false until O.List works it out on a later frame.
function O.StandIn(order)
	local line, expansion
	if AuctionIQ.Scan and AuctionIQ.Scan.Expansion then line, expansion = AuctionIQ.Scan.Expansion(order.spellID) end
	local current = AuctionIQ.Scan and AuctionIQ.Scan.CurrentLine and AuctionIQ.Scan.CurrentLine()
	local info = C_TradeSkillUI and C_TradeSkillUI.GetRecipeInfo and C_TradeSkillUI.GetRecipeInfo(order.spellID)
	return { order = order, orderID = order.orderID, recipeID = order.spellID, item = order.itemID, pending = true,
		name = (info and info.name) or (order.itemID and C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(order.itemID)) or "?",
		from = order.customerName or TYPES[order.orderType] or "?", kind = TYPES[order.orderType] or "?",
		minQuality = order.minQuality, commission = (order.tipAmount or 0) - (order.consortiumCut or 0),
		ok = false, learned = not (info and info.learned == false),
		line = line, expansion = expansion, current = not line or not current or line == current,
		customer = order.orderType == 3 and "NPC" or order.customerName or TYPES[order.orderType] or "?" }
end

--- One order worked out for the list (uncached; O.List keeps these).
function O.Row(order)
	local out = {}
	local current = AuctionIQ.Scan and AuctionIQ.Scan.CurrentLine and AuctionIQ.Scan.CurrentLine()
	local ui = C_TradeSkillUI
	local child = ui and ui.GetChildProfessionInfo and ui.GetChildProfessionInfo()
	local cid = child and ui.GetConcentrationCurrencyID and ui.GetConcentrationCurrencyID(child.professionID)
	local cinfo = cid and cid ~= 0 and C_CurrencyInfo and C_CurrencyInfo.GetCurrencyInfo(cid)
	local concNow = cinfo and cinfo.quantity
	do
		local line, expansion
		if AuctionIQ.Scan and AuctionIQ.Scan.Expansion then line, expansion = AuctionIQ.Scan.Expansion(order.spellID) end
		local ok, result = pcall(O.Analyze, order)
		result = ok and result or nil
		local r = result and (result.best or result.bestConc)
		local rewards, value, kp = O.Rewards(order)
		-- whether your bags, banks and warband bank hold the reagents (and Concentration) for one craft
		local have, missing, reagentsHave, reagentsNeed, lowName
		if r then
			local n, lines = AuctionIQ.Advisor.MaxCraftable(result, r, concNow)
			have = n >= 1
			missing = {}
			local low
			for _, l in ipairs(lines) do
				if l.have < l.need then table.insert(missing, l) end
				-- each reagent the craft takes: whether you hold enough of it
				-- the reagent you're furthest short on (or closest to running short of): its units
				local ratio = l.need > 0 and l.have / l.need or math.huge
				if not low or ratio < low then low, reagentsHave, reagentsNeed, lowName = ratio, l.have, l.need, l.name end
			end
		end
		local info = C_TradeSkillUI and C_TradeSkillUI.GetRecipeInfo and C_TradeSkillUI.GetRecipeInfo(order.spellID)
		-- a recipe this character hasn't learned can't be crafted, whatever the numbers say
		local learned = not (info and info.learned == false)
		if not learned then r = nil end
		table.insert(out, { order = order, orderID = order.orderID, recipeID = order.spellID, item = order.itemID,
			name = (info and info.name) or (order.itemID and C_Item.GetItemNameByID and C_Item.GetItemNameByID(order.itemID)) or "?",
			from = order.customerName or TYPES[order.orderType] or "?", kind = TYPES[order.orderType] or "?",
			minQuality = order.minQuality, commission = (order.tipAmount or 0) - (order.consortiumCut or 0),
			rewards = rewards, rewardValue = value, kp = kp, row = r, result = result, ok = r ~= nil, learned = learned,
			tiers = result and result.model and result.model.maxQ,
			cost = r and r.cost, profit = r and r.profit, quality = r and r.quality, concentration = r and r.concentration,
			line = line, expansion = expansion, current = not line or not current or line == current,
			have = have, missing = missing, reagentsHave = reagentsHave, reagentsNeed = reagentsNeed,
			reagentsPct = reagentsNeed and reagentsNeed > 0 and reagentsHave / reagentsNeed or nil, reagentsLow = lowName,
			customer = order.orderType == 3 and "NPC" or order.customerName or TYPES[order.orderType] or "?",
			costLines = r and result and O.CostLines(result, r) or nil,
			-- no row because a reagent you'd supply has no price, not because the quality is out of reach
			unpriced = not r and result and result.model and result.model.unpriced or nil })
	end
	return out[1]
end

--- Print, for each listed order, what the advisor makes of it: the rank it needs, the ranks it
--- found with and without Concentration, and any error. For working out "can't reach". The same
--- lines are kept in the saved variables (AuctionIQDB.debug.orders, written at /reload or logout),
--- so they can be read from the WTF folder rather than copied out of chat.
function O.Debug()
	local orders = O.All()
	local lines = {}
	local function say(text) lines[#lines + 1] = text; AuctionIQ.Print(text) end
	say(string.format("%d orders known (%s)", #orders, O.fetching and "fetching" or "not fetching"))
	for _, order in ipairs(orders) do
		local ok, result, why = pcall(O.Analyze, order)
		local info = C_TradeSkillUI.GetRecipeInfo and C_TradeSkillUI.GetRecipeInfo(order.spellID)
		local head = string.format("%s (recipe %s) needs rank %s:", info and info.name or "?", tostring(order.spellID), tostring(order.minQuality))
		-- how the recipe names its qualities: an enchant's scrolls, its quality IDs and its top rank
		local scrolls = info and AuctionIQ.Advisor.ScrollOutputs and AuctionIQ.Advisor.ScrollOutputs(order.spellID, info) or {}
		local qids = info and type(info.qualityIDs) == "table" and table.concat(info.qualityIDs, ",") or "none"
		say(string.format("  enchant %s, maxQuality %s, qualityIDs %s, scrolls %d, orderType %s, item %s, expires %s",
			tostring(info and info.isEnchantingRecipe), tostring(info and info.maxQuality), qids, #scrolls,
			tostring(order.orderType), tostring(order.itemID), tostring(order.expirationTime)))
		-- what the order lists, and who brings it (source 1 customer, 2 crafter)
		local given = {}
		for _, r in ipairs(order.reagents or {}) do
			local i = r.reagentInfo or r
			given[#given + 1] = string.format("%s:%sx%s@%s", tostring(r.source), tostring(i.reagent and i.reagent.itemID), tostring(i.quantity), tostring(i.dataSlotIndex or r.slotIndex))
		end
		say(string.format("  reagentState %s, listed: %s", tostring(order.reagentState), #given > 0 and table.concat(given, " ") or "none"))
		-- the recipe's slots: data slot, units, first item, to match against what the order lists
		local sch = C_TradeSkillUI.GetRecipeSchematic and C_TradeSkillUI.GetRecipeSchematic(order.spellID, false)
		local slots = {}
		for _, sl in ipairs(sch and sch.reagentSlotSchematics or {}) do
			local first = sl.reagents and sl.reagents[1]
			slots[#slots + 1] = string.format("%s:%sx%s", tostring(sl.dataSlotIndex), tostring(first and (first.itemID or first.reagent and first.reagent.itemID)), tostring(sl.quantityRequired))
		end
		say("  recipe slots: " .. (#slots > 0 and table.concat(slots, " ") or "none"))
		if not ok then
			say(head .. " error " .. tostring(result))
		elseif not result then
			say(head .. " no result" .. (why and (": " .. tostring(why)) or ""))
		else
			local m = result.model or {}
			local parts = {}
			for _, r in ipairs(result.rows or {}) do
				parts[#parts + 1] = string.format("r%s%s %s%s", tostring(r.quality), r.concentration and ("c" .. math.floor(r.concentration)) or "",
					r.profit and AuctionIQ.FormatMoney(math.floor(r.profit)) or "nil", r.short and " short" or "")
			end
			say(string.format("%s skill %s/%s, ranks %s, %d rows: %s%s", head, tostring(m.skill0), tostring(m.difficulty), tostring(m.maxQ),
				#(result.rows or {}), table.concat(parts, "; "), m.unpriced and ("; no price for item " .. tostring(m.unpriced)) or ""))
		end
	end
	if AuctionIQ.db then
		AuctionIQ.db.debug = AuctionIQ.db.debug or {}
		AuctionIQ.db.debug.orders = { at = time(), profession = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID() or nil, lines = lines }
		AuctionIQ.Print("saved: a /reload writes it to the saved variables, for a bug report")
	end
end

--- Learned recipes of the open profession that still give their first-craft knowledge point, at
--- their cheapest craft: { recipeID, name, item, quality, cost, value (what the item sells for,
--- after the cut), net (value less cost: negative is what the point costs you), row, result }.
--- Cheapest point first.
-- The First crafts list works each recipe out in the background, a few milliseconds a frame, and
-- keeps the result for a minute per profession: opening the list, scrolling it or sorting it never
-- runs the whole analysis again. A recipe made since is dropped from the kept list as it's read.
O.FIRST_MS = 4 -- per frame
O.FIRST_KEEP = 60 -- seconds the worked-out list is kept
local first = { list = nil, prof = nil, at = 0, job = nil, done = {} }

local function firstEligible(info)
	return info and info.learned and info.firstCraft and not info.isRecraft and not info.isSalvageRecipe
		and not info.isGatheringRecipe and not info.isDummyRecipe
end

local function firstEntry(id, info, prof)
	local ok, result = pcall(AuctionIQ.Advisor.Analyze, id, { professionID = prof })
	local best
	for _, r in ipairs(ok and result and result.rows or {}) do
		if r.cost and not r.short and not r.concentration and (not best or r.cost < best.cost) then best = r end
	end
	return { recipeID = id, name = info.name or "?", item = best and best.item, quality = best and best.quality,
		tiers = result and result.model and result.model.maxQ, cost = best and best.cost, value = best and best.value,
		net = best and best.cost and ((best.value or 0) - best.cost), row = best, result = ok and result or nil }
end

local function firstSort(out)
	table.sort(out, function(a, b) return (a.net or -math.huge) > (b.net or -math.huge) end)
	return out
end

local function clock() return GetTime and GetTime() or time() end

-- One frame's worth: work out recipes until the budget is spent; the next frame carries on.
local function firstStep(job)
	if first.job ~= job then return end
	local ui, t0 = C_TradeSkillUI, debugprofilestop and debugprofilestop()
	while job.i <= #job.ids do
		local id = job.ids[job.i]
		job.i = job.i + 1
		local info = ui.GetRecipeInfo(id)
		if firstEligible(info) then table.insert(job.out, firstEntry(id, info, job.prof)) end
		if t0 and debugprofilestop() - t0 >= O.FIRST_MS then break end
	end
	if job.i > #job.ids then
		first.list, first.prof, first.at, first.job = firstSort(job.out), job.prof, clock(), nil
		for _, fn in pairs(first.done) do pcall(fn) end
	else
		C_Timer.After(0, function() AuctionIQ.Measure("first crafts: work out (one frame)", firstStep, job) end)
	end
end

--- Call fn when the First crafts list has been worked out (to draw it). One per key.
function O.OnFirstCrafts(key, fn) first.done[key] = fn end

--- Work the list out again on the next read (a recipe learned, prices changed).
function O.FirstCraftsStale() first.at = 0 end

--- Where the background work is: working (true while it runs), done and total recipes.
function O.FirstCraftsProgress()
	local j = first.job
	if not j then return false, 0, 0 end
	return true, j.i - 1, #j.ids
end

--- The open profession's recipes that still give their first-craft point, each at its cheapest
--- reagents, best value first. Returns at once with what is worked out (the kept list, or the
--- recipes done so far) and works the rest out in the background; sync works it all out now.
function O.FirstCrafts(sync)
	local ui = C_TradeSkillUI
	if not ui or not ui.GetAllRecipeIDs then return {} end
	local prof = AuctionIQ.OpenProfessionID()
	if sync or not C_Timer then
		local out = {}
		for _, id in ipairs(ui.GetAllRecipeIDs() or {}) do
			local info = ui.GetRecipeInfo(id)
			if firstEligible(info) then table.insert(out, firstEntry(id, info, prof)) end
		end
		first.list, first.prof, first.at = firstSort(out), prof, clock()
		return out
	end
	local kept = first.list and first.prof == prof
	if not (kept and clock() - first.at < O.FIRST_KEEP) and not (first.job and first.job.prof == prof) then
		local job = { ids = ui.GetAllRecipeIDs() or {}, i = 1, out = {}, prof = prof }
		first.job = job
		C_Timer.After(0, function() AuctionIQ.Measure("first crafts: work out (one frame)", firstStep, job) end)
	end
	-- the kept list while the new one is worked out; the first time, what's done so far
	local src = kept and first.list or (first.job and first.job.prof == prof and firstSort({ unpack(first.job.out) })) or {}
	local out = {}
	for _, d in ipairs(src) do
		if firstEligible(ui.GetRecipeInfo(d.recipeID)) then out[#out + 1] = d end
	end
	return out
end

--- How many orders the last fetch found, for the Craft list's strip. Works none of them out.
function O.Count()
	local n = 0
	for _ in pairs(O.cache) do n = n + 1 end
	return n
end

--- How many first crafts the open profession has left, once that list is worked out; nil until then.
function O.FirstCount()
	local prof = AuctionIQ.OpenProfessionID and AuctionIQ.OpenProfessionID()
	if first.list and first.prof == prof then return #first.list end
	return nil
end
