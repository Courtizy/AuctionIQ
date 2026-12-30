-- Decision math shared by the advisor, the scan, Scenarios, the queue and the Dashboard. Each
-- function answers one question with the numbers AuctionIQ already has:
--   BreakEven     how low can the sale price go before this craft stops paying (per item)
--   ConcGain      what spending Concentration adds over the best plain craft, and per point
--   Evidence      where a sale estimate comes from: source, age and how many of your own sales
--   ConcForecast  how many Concentration crafts the points cover now, and the refund upside
--   Batch         what could happen to a batch over a week (Monte Carlo, on demand)
--   PostAdvice    post now, post fewer or wait, for stock you hold, inside your TSM limits
--   Suggest       how many to make, the gold at risk and the stock left after a week, in three
--                 labelled scenarios (slow, expected, fast), worked out directly, not simulated
-- A craft's money is split the same way everywhere ("parts"): revenue (items after the cut, net of
-- expected deposits and gold tied up, Multicraft's extras included), reagents consumed, what
-- Resourcefulness gives back, deposits (which don't move with the price) and a fixed cost (the item a
-- recraft uses up). Profit = revenue - consumed + returned - fixed.
local _, AuctionIQ = ...

local D = {}
AuctionIQ.Decide = D
D.FEW = 5 -- fewer days of your own posts than this and the region's numbers carry the estimate

-- Parts and scenarios ----------------------------------------------------------------------------

--- Items a craft makes on average, Multicraft's extras included.
function D.Items(made, p)
	p = p or {}
	return math.max(0.01, (made or 1) + (p.mc or 0) * (p.extraItems or 0))
end

--- Parts of a live advisor row (one craft). nil for an order (it pays a fixed commission).
function D.RowParts(result, r)
	if not r or not r.unit or not r.cost or (result and result.order) then return nil end
	local items = D.Items(result and result.made, r.parts)
	return { revenue = r.unit * items, consumed = r.cost, returned = r.parts and r.parts.resGold or 0,
		deposits = (r.ev and r.ev.deposits or 0) * items, fixed = r.oldValue or 0, items = items, price = r.price }
end

--- Parts of a saved scan row's accounts (Scan.Accounts). Older scans without the breakdown count
--- everything as revenue less reagents.
function D.AccountParts(row, acc)
	local a = acc or row.accounts
	if a and a.sales and a.cost then
		local revenue = a.sales + (a.mcGold or 0)
		local units = (a.unit and a.unit > 0) and revenue / a.unit or 0
		-- scans before the sale price was saved: today's market price for the item, else the price
		-- worked back from what an item kept after the cut
		local price, from = a.price, "scan"
		if not price then
			price = row and row.item and AuctionIQ.Prices and AuctionIQ.Prices.Get and AuctionIQ.Prices.Get("aiqvalue", "i:" .. row.item)
			from = price and "market" or nil
			if not price and a.unit and a.unit > 0 then price, from = a.unit / (AuctionIQ.AH_CUT or 0.95), "kept" end
		end
		-- reagents at today's prices (yours at their opportunity cost), the same the Scan tab shows
		local consumed = a.cost
		if a.reagents and a.reagents[1] and AuctionIQ.ReagentBook then
			local ok, _, total = pcall(AuctionIQ.ReagentBook, a)
			if ok and total then consumed = total end
		end
		return { revenue = revenue, consumed = consumed, returned = a.resGold or 0, deposits = (a.deposit or 0) * units,
			fixed = 0, items = units, price = price, priceFrom = from }
	end
	return { revenue = (row.profit or 0) + (row.cost or 0), consumed = row.cost or 0, returned = 0, deposits = 0, fixed = 0 }
end

--- Profit with reagents up r and the selling price down p (fractions). Reagents Resourcefulness
--- gives back are worth more too; deposits stay what they are.
function D.Reprice(parts, r, p)
	local revenue = parts.revenue - p * (parts.revenue + parts.deposits)
	return revenue - parts.consumed * (1 + r) + parts.returned * (1 + r) - (parts.fixed or 0)
end

--- The downside scenario you set in Scenarios: { reagents, price } (fractions).
function D.Scenario()
	local s = AuctionIQ.db and AuctionIQ.db.scenario
	return { reagents = s and s.reagents or 0.10, price = s and s.price or 0.10 }
end

-- Break-even ---------------------------------------------------------------------------------------

--- The sale price (per item, before the cut) at which a craft makes nothing, for this exact recipe
--- mix: the cut, expected yield (Multicraft), Resourcefulness, expected deposits and gold tied up all
--- included, since revenue moves in step with the price. Returns { price, estimate, factor, cushion }
--- where factor = price / estimate and cushion = how far the estimate can fall (0.12 = 12%).
--- nil without a price, or when no sale price covers it.
function D.BreakEvenParts(parts, estimate)
	if not parts or not estimate or estimate <= 0 then return nil end
	local scale = parts.revenue + parts.deposits -- revenue at the estimate, before deposits
	if scale <= 0 then return nil end
	local factor = (parts.deposits + parts.consumed - parts.returned + (parts.fixed or 0)) / scale
	if factor < 0 then factor = 0 end
	return { price = factor * estimate, estimate = estimate, factor = factor, cushion = 1 - factor }
end

--- What this craft's reagents cost you: what you paid for those you hold (today's buy price when
--- the ledger doesn't know), and today's buy price for the rest. Returns the cost and how much of it
--- is what you paid; nil when the reagents can't be listed.
function D.SpentCost(result, r)
	if not (AuctionIQ.Queue and AuctionIQ.Queue.FromRow and AuctionIQ.Scan and AuctionIQ.Scan.ReagentPrice) then return nil end
	local ok, e = pcall(AuctionIQ.Queue.FromRow, result, r)
	if not (ok and e and e.shop and e.shop[1]) then return nil end
	local P = AuctionIQ.Prices
	local total, paidPart = 0, 0
	for _, sh in ipairs(e.shop) do
		local n = sh.n or 0
		local unit = AuctionIQ.Scan.ReagentPrice(sh.itemID, result.recipeID)
		if not unit then return nil end
		local own = math.min(n, P.Held and P.Held(sh.itemID) or 0)
		local pe = own > 0 and P.PaidEach and P.PaidEach(sh.itemID)
		if pe then paidPart = paidPart + own * pe else own = 0 end
		total = total + (own > 0 and own * pe or 0) + (n - own) * unit
	end
	return total, paidPart
end

--- Break-even: the sale price per item that gets back what the reagents cost at today's prices
--- (the same basis as Profit), after the cut, Multicraft, Resourcefulness and deposits.
--- atPaid: the same with what you paid for the reagents you hold, when the ledger knows and it
--- differs; paid: how much of that cost was what you paid.
function D.BreakEven(result, r)
	local parts = D.RowParts(result, r)
	if not parts then return nil end
	local be = D.BreakEvenParts(parts, r.price)
	if not be then return nil end
	local spent, paid = D.SpentCost(result, r)
	if spent and paid and paid > 0 then
		local p2 = {}
		for k, v in pairs(parts) do p2[k] = v end
		p2.consumed = spent
		local own = D.BreakEvenParts(p2, r.price)
		if own and math.abs(own.price - be.price) >= 1 then be.atPaid, be.paid = own.price, paid end
	end
	return be
end

--- Profit a craft at sale price x (per item, before the cut): a straight line through the break-even.
function D.ProfitAt(parts, estimate, x)
	if not parts or not estimate or estimate <= 0 then return nil end
	return D.Reprice(parts, 0, 1 - x / estimate)
end

-- Concentration over the plain craft --------------------------------------------------------------

--- What a Concentration craft adds over the best plain craft you could make instead (or over not
--- crafting, when no plain craft pays): { plain, gain, perPoint (gain per expected point), total
--- (CraftSim's whole profit per point), avg }. plainProfit is the plain craft's profit, if any.
function D.ConcGain(c, plainProfit)
	if not c or not c.profit then return nil end
	local avg = c.avgConcentration or c.concentration
	if not avg or avg <= 0 then return nil end
	local plain = math.max(0, plainProfit or 0)
	local gain = c.profit - plain
	return { plain = plain, gain = gain, perPoint = gain / avg, total = c.profit / avg, avg = avg }
end

-- Evidence behind a sale estimate -----------------------------------------------------------------

local function raw(name, id) return AuctionIQ.Prices.Raw and AuctionIQ.Prices.Raw(name, id) end

--- Which TSM number aiqvalue mostly comes from, following its formula: min(listing now, post price).
--- "listing" (realm's lowest listing), "market" (realm market value, the 80% floor), "region" (a region
--- average), or nil without TSM. Only a label: a custom aiqvalue source may differ.
function D.PriceBasis(id)
	if not id or not AuctionIQ.Prices.Available() then return nil end
	local minb, mkt, rmkt, rsale = raw("dbminbuyout", id), raw("dbmarket", id), raw("dbregionmarketavg", id), raw("dbregionsaleavg", id)
	local first = minb or mkt or rmkt
	local floor = (mkt or rmkt) and 0.8 * (mkt or rmkt)
	local now, nowKind = first, minb and "listing" or mkt and "market" or rmkt and "region"
	if floor and (not now or floor > now) then now, nowKind = floor, mkt and "market" or "region" end
	local base = rsale or rmkt
	local post = base and mkt and math.max(base, math.min(mkt, 4 * base)) or base
	local postKind = post and (mkt and post == mkt and "market" or "region")
	if post and (not now or post < now) then return postKind end
	return nowKind
end

D.BASIS = { listing = "your realm's lowest listing", market = "your realm's market value", region = "the region average" }

--- What a sale estimate for an item rests on: { basis, scan = { age } (your own AH scan of it),
--- sales = { n, last } (your sales, 30 days), posts = { sold, expired } (your posts, 30 days),
--- regionRate, regionPerDay, shade = { n, why }, fallback } where fallback names what stands in for
--- missing history ("region sale rate", "no sale rate").
function D.Evidence(id, now)
	now = now or time()
	local e = { basis = D.PriceBasis(id) }
	local scan = AuctionIQ.Scans and AuctionIQ.Scans.Get(id)
	if scan then e.scan = { age = scan.age } end
	if AuctionIQ.Ledger and AuctionIQ.Ledger.Available() then
		local v = AuctionIQ.Prices.Values(id, now)
		if v.realized then e.sales = { n = v.n, last = v.lastSale } end
		local sold, expired, detail = AuctionIQ.Ledger.SellThrough(id)
		e.posts = { sold = sold or 0, expired = expired or 0, detail = detail }
	end
	e.regionRate = AuctionIQ.Expect and AuctionIQ.Expect.RegionRate(id)
	e.regionPerDay = AuctionIQ.Advisor and AuctionIQ.Advisor.SoldPerDay(id)
	e.demand = AuctionIQ.Demand and AuctionIQ.Demand.Estimate(id, now)
	if AuctionIQ.Forecast then
		local f, why = AuctionIQ.Forecast.Shade(id, now)
		if f then e.shade = { factor = f, why = why } end
	end
	-- your own evidence in days with a sale or an expiry (Ledger.SellThrough), rounded
	local own = e.posts and math.floor(e.posts.sold + e.posts.expired + 0.5) or 0
	e.ownPosts = own
	if own < D.FEW then e.fallback = e.regionRate and "region sale rate" or nil end
	return e
end


--- The evidence as short phrases: { price, rate, volume } for one line or a hover.
function D.EvidenceText(e)
	local out = {}
	local age = function(s) return AuctionIQ.Scans and AuctionIQ.Scans.Age(s) or "?" end
	out.price = "Price: TSM, " .. (D.BASIS[e.basis] or "no TSM price")
		.. (e.scan and (", your AH scan " .. age(e.scan.age) .. " old") or " (TSM doesn't tell addons how old its data is)")
	if e.ownPosts >= D.FEW then
		out.rate = string.format("Sell rate: your record on %d days in 30", e.ownPosts)
	elseif e.fallback then
		out.rate = e.ownPosts > 0 and string.format("Sell rate: your record on only %d day%s, so mostly the %s", e.ownPosts, e.ownPosts == 1 and "" or "s", e.fallback)
			or ("Sell rate: none of your posts in 30 days, so the " .. e.fallback)
	else
		out.rate = e.ownPosts > 0 and string.format("Sell rate: your record on only %d day%s and no region rate", e.ownPosts, e.ownPosts == 1 and "" or "s")
			or "Sell rate: none known, so proceeds are the price after the cut"
	end
	out.basis = e.ownPosts >= D.FEW and string.format("your record on %d days", e.ownPosts)
		or e.fallback and (e.ownPosts > 0 and string.format("your record on only %d day%s, mostly the %s", e.ownPosts, e.ownPosts == 1 and "" or "s", e.fallback) or ("the " .. e.fallback .. ", none of your posts"))
		or "no sale rate yet"
	if e.sales then
		out.sales = string.format("Your sales: %d in 30 days", e.sales.n)
	else
		out.sales = "Your sales: none in 30 days"
	end
	out.volume = "Sales: " .. (e.demand and AuctionIQ.Demand.Text(e.demand) or "no sales rate")
	if e.shade then out.shade = "Your record: " .. e.shade.why end
	return out
end

-- Concentration forecast (exact) -------------------------------------------------------------------

--- How many crafts at `cost` points each the budget covers. Each craft needs its full cost before it
--- starts; an Ingenuity proc (chance ing) then gives back refund points. Worked out exactly over the
--- number of procs, not simulated. Returns { now = crafts covered without any refund, chance = {
--- [k] = chance of at least now + k crafts }, expected }. limit caps the crafts considered.
function D.ConcForecast(budget, cost, ing, refund, limit)
	budget, cost = budget or 0, cost or 0
	local out = { now = 0, chance = {}, expected = 0 }
	if cost <= 0 then return out end
	out.now = math.floor(budget / cost + 1e-9)
	ing, refund = math.max(0, math.min(1, ing or 0)), math.max(0, refund or 0)
	limit = limit or 500
	if ing <= 0 or refund <= 0 then out.expected = out.now; return out end
	-- alive[k]: chance of having made n crafts with k refunds so far and still being able to go on
	local alive, total = { [0] = 1 }, 0
	for n = 0, limit - 1 do
		local nxt, any = {}, false
		local reach = 0
		for k, p in pairs(alive) do
			if budget - n * cost + k * refund >= cost - 1e-9 then
				reach = reach + p -- craft n + 1 happens
				nxt[k] = (nxt[k] or 0) + p * (1 - ing)
				nxt[k + 1] = (nxt[k + 1] or 0) + p * ing
				any = true
			end
		end
		total = total + reach
		if n + 1 > out.now and reach > 1e-4 then out.chance[n + 1 - out.now] = reach end
		if not any or reach < 1e-4 then break end
		alive = nxt
	end
	out.expected = total
	return out
end

--- "Max 8 now · 60% chance of a 9th" for a Concentration row and the points you have.
function D.ConcForecastFor(r, budget)
	if not r or not r.concentration or not budget then return nil end
	local s = r.stats or {}
	local ing = r.ingenuity or 0
	local refund = r.concentration * ((AuctionIQ.Stats.REFUND or 0.5) + (s.refundExtra or 0))
	return D.ConcForecast(budget, r.concentration, ing, refund)
end

local function ordinal(n)
	local s = (n % 100 >= 11 and n % 100 <= 13) and "th" or ({ "st", "nd", "rd" })[n % 10] or "th"
	return n .. s
end
D.Ordinal = ordinal

function D.ConcForecastText(f)
	if not f then return nil end
	local t = string.format("Max %d now", f.now)
	local p = f.chance[1]
	if p and p >= 0.005 then t = t .. string.format(", %d%% chance of a %s with Ingenuity refunds", math.floor(p * 100 + 0.5), ordinal(f.now + 1)) end
	return t
end

-- Batch outcomes (Monte Carlo) ---------------------------------------------------------------------
-- The question: what could happen to this batch in a week? Each run draws every craft's yield
-- (Multicraft procs and how many extra), Resourcefulness procs, one price shock shared by the whole
-- batch, and the week's sales. Cash recovered is only what sells; what's left is stock, valued apart.

D.SIZES = { 10, 30, 100 }
D.RUNS = 1000
D.HORIZON = 7

-- a small seeded generator, so a batch gives the same answer each time it's drawn
local function rng(seed)
	local s = (math.floor(seed or 1) % 2147483646) + 1
	return function()
		s = (s * 16807) % 2147483647
		return s / 2147483647
	end
end
D.RNG = rng

local function normal(u)
	local a, b = u(), u()
	return math.sqrt(-2 * math.log(math.max(a, 1e-12))) * math.cos(2 * math.pi * b)
end

local function poisson(u, mean)
	if mean <= 0 then return 0 end
	if mean > 40 then return math.max(0, math.floor(mean + math.sqrt(mean) * normal(u) + 0.5)) end
	local l, k, p = math.exp(-mean), 0, 1
	repeat k = k + 1; p = p * u() until p <= l
	return k - 1
end

local function quantile(sorted, q)
	if #sorted == 0 then return nil end
	local i = math.max(1, math.min(#sorted, math.floor(q * (#sorted - 1) + 1.5)))
	return sorted[i]
end

--- The inputs for one craft, from an advisor row: what it makes, its procs, its cost to buy for n
--- crafts (walking the AH listings you've seen) and the week's demand. Labels say where each comes
--- from, so the result shows which inputs are yours and which are the region's or assumptions.
function D.BatchInputs(result, r)
	if not result or not r or not r.unit or result.order then return nil end
	local St = AuctionIQ.Stats
	local s = r.stats or St.New()
	local made = result.made or 1
	local mc, res = St.Chance(s, "multicraft"), St.Chance(s, "resourcefulness")
	local maxExtra = (St.MC_CONSTANT[made] or St.MC_CONSTANT.default) * made * (1 + (s.mcExtra or 0))
	local lines = AuctionIQ.Advisor.CostLines(result, r.picks, r.finishing)
	local deposit = r.ev and r.ev.deposits or 0
	local item = r.item
	local daily = item and AuctionIQ.Scan and AuctionIQ.Scan.DailyUnits(item) or 0
	local ev = D.Evidence(item)
	return { item = item, made = made, mc = mc, maxExtra = math.max(1, maxExtra), res = res, saved = r.parts and r.parts.saved or 0,
		price = r.price, deposit = deposit, unit = r.unit, reagents = lines, daily = daily,
		have = function(id) return id and C_Item and C_Item.GetItemCount and C_Item.GetItemCount(id, true, false, true, true) or 0 end,
		evidence = ev, seed = (result.recipeID or 1) * 7 + r.quality * 131 + (r.concentration and 1 or 0) }
end

--- What buying the reagents for n crafts costs: walking the listings you've seen for what you don't
--- own. Returns material (everything at what buying it costs), cash (only what you'd buy).
function D.BatchCost(inp, n)
	local material, cash = 0, 0
	for _, c in ipairs(inp.reagents) do
		local need = c.n * n
		local unit = c.unit or 0
		local d = (not c.finishing) and AuctionIQ.Depth and AuctionIQ.Depth.Cost(c.id, need)
		local all = d and d.cost or unit * need
		material = material + all
		local buy = math.max(0, need - (c.id and inp.have and inp.have(c.id) or 0))
		if buy > 0 then
			local db = (not c.finishing) and AuctionIQ.Depth and AuctionIQ.Depth.Cost(c.id, buy)
			cash = cash + (db and db.cost or unit * buy)
		end
	end
	return material, cash
end

--- Batch outcomes for each size: { n, spend, cash (up front), recover (chance cash from sales
--- covers spend in the horizon), net = { p10, p50, p90 }, cashBack = { p10, p50, p90 }, left (median
--- items unsold), leftValue (their estimated value), items (median made) }. opts: sizes, runs, days,
--- price (the price spread: in 1 run of 10 it falls at least this much; default the Scenarios price).
function D.Batch(inp, opts)
	opts = opts or {}
	if not inp then return nil end
	local sizes, runs, days = opts.sizes or D.SIZES, opts.runs or D.RUNS, opts.days or D.HORIZON
	local fall = opts.price or D.Scenario().price
	local sd = fall / 1.2816 -- the 10th percentile of the price shock is -fall
	local out = {}
	for _, n in ipairs(sizes) do
		local u = rng(inp.seed + n)
		local spend, upfront = D.BatchCost(inp, n)
		local nets, backs, lefts, made = {}, {}, {}, {}
		local covered = 0
		local baseWhole = math.floor(inp.made)
		local baseFrac = inp.made - baseWhole
		for k = 1, runs do
			local items, saved = 0, 0
			for _ = 1, n do
				local base = baseWhole + ((baseFrac > 0 and u() < baseFrac) and 1 or 0)
				items = items + base
				if inp.mc > 0 and u() < inp.mc then items = items + 1 + u() * (inp.maxExtra - 1) end
				if inp.res > 0 and u() < inp.res then saved = saved + inp.saved end
			end
			items = math.floor(items + 0.5)
			local shock = math.max(0.05, 1 + sd * normal(u))
			local sold = math.min(items, poisson(u, inp.daily * days))
			local cash = sold * math.max(0, (inp.price or 0) * shock * AuctionIQ.AH_CUT - (inp.deposit or 0))
			local cost = spend - saved
			if cash >= cost then covered = covered + 1 end
			nets[k], backs[k], lefts[k], made[k] = cash - cost, cash, items - sold, items
		end
		table.sort(nets); table.sort(backs); table.sort(lefts); table.sort(made)
		local left = quantile(lefts, 0.5)
		out[#out + 1] = { n = n, spend = spend, cash = upfront, recover = covered / runs,
			net = { p10 = quantile(nets, 0.1), p50 = quantile(nets, 0.5), p90 = quantile(nets, 0.9) },
			cashBack = { p10 = quantile(backs, 0.1), p50 = quantile(backs, 0.5), p90 = quantile(backs, 0.9) },
			left = left, leftValue = left * (inp.unit or 0), items = quantile(made, 0.5) }
	end
	return out
end

-- How many to make (scenarios, exact) ------------------------------------------------------------
-- Three labelled scenarios for a week, no probabilities yet: slow (half the sale rate, the price
-- down by the Scenarios fall), expected, and fast (half as fast again). The suggested batch is the
-- biggest that still pays for its reagents in the slow scenario's price (unsold stock valued at that
-- price) and leaves at most D.LEAN_DAYS days of sales on hand after a week (the queue's Lean plan
-- uses the same), counting what you hold.

D.SCENARIOS = { { key = "slow", label = "Slow", pace = 0.5, fall = true }, { key = "expected", label = "Expected", pace = 1 },
	{ key = "fast", label = "Fast", pace = 1.5 } }
D.SUGGEST_MAX = 200 -- crafts considered

--- Items one craft makes on average for batch inputs: the base, plus Multicraft's average extras.
function D.ItemsPerCraft(inp)
	return (inp.made or 1) + (inp.mc or 0) * (1 + ((inp.maxExtra or 1) - 1) / 2)
end

--- One scenario for n crafts: { key, label, items, sold, left, cash (gold back in the week), cost
--- (reagents less what Resourcefulness saves), net (cash - cost), stockValue (left at this price),
--- atRisk (cost not back in the week), heldLeft (of what you already held, still unsold) }.
function D.Scenarios(inp, n, opts)
	opts = opts or {}
	local days = opts.days or D.HORIZON
	local fall = opts.fall or D.Scenario().price
	local held = opts.held or 0
	local spend = D.BatchCost(inp, n)
	local cost = spend - n * (inp.res or 0) * (inp.saved or 0)
	local items = n * D.ItemsPerCraft(inp)
	local out = {}
	for _, sc in ipairs(D.SCENARIOS) do
		local price = (inp.price or 0) * (sc.fall and (1 - fall) or 1)
		local each = math.max(0, price * AuctionIQ.AH_CUT - (inp.deposit or 0))
		local demand = (inp.daily or 0) * sc.pace * days
		-- what you hold sells first; the new batch gets what's left of the week's demand
		local sold = math.max(0, math.min(items, demand - held))
		local cash = sold * each
		out[#out + 1] = { key = sc.key, label = sc.label, items = items, sold = sold, left = items - sold, cash = cash, cost = cost,
			net = cash - cost, each = each, stockValue = (items - sold) * each, atRisk = math.max(0, cost - cash),
			heldLeft = math.max(0, held - demand) }
		out[sc.key] = out[#out]
	end
	return out
end

--- Batch inputs from a saved scan row (Operations, Professions, Compare crafts): what one craft
--- makes on average (Multicraft included) and its reagents net of Resourcefulness as one cost. nil for
--- an older scan without the breakdown or a sale price.
function D.ScanInputs(row, conc)
	local a = row and (conc and row.concAccounts or row.accounts)
	local item = row and (conc and row.concItem or row.item)
	if not (item and a) then return nil end
	local parts = D.AccountParts({ item = item, profit = row.profit, cost = row.cost }, a)
	if not (parts.price and parts.price > 0 and parts.items and parts.items > 0) then return nil end
	return { item = item, conc = conc or nil, made = parts.items, mc = 0, maxExtra = 1, res = 0, saved = 0, price = parts.price,
		deposit = a.deposit or 0, unit = a.unit, daily = AuctionIQ.Scan and AuctionIQ.Scan.DailyUnits(item) or 0,
		reagents = { { n = 1, unit = parts.consumed - parts.returned, finishing = true } },
		have = function(id) return id and C_Item and C_Item.GetItemCount and C_Item.GetItemCount(id, true, false, true, true) or 0 end }
end

--- How many to make: { n (0 = don't), why, scenarios (for n, or for 1 craft when n is 0), limit
--- ("price", "stock", "conc" or "max"), gain (what Concentration adds a craft, if it's a Concentration
--- craft) } or nil without a sale rate. opts: held (items you already have), concCrafts (how many the
--- Concentration you have covers), gain (D.ConcGain for the row), fall, days.
function D.Suggest(inp, opts)
	opts = opts or {}
	if not inp or not inp.price or inp.price <= 0 then return nil end
	local days = opts.days or D.HORIZON
	local held = opts.held or (inp.item and inp.have and inp.have(inp.item)) or 0
	local o = { held = held, fall = opts.fall, days = days }
	local week = (inp.daily or 0) * days
	local gain = opts.gain and opts.gain.gain or nil
	if week <= 0 then
		return { n = 0, why = "No sale rate for this item yet, so there's no batch size to suggest.", limit = "rate",
			scenarios = D.Scenarios(inp, 1, o), gain = gain, held = held }
	end
	local keep = (inp.daily or 0) * D.LEAN_DAYS
	local cap = D.SUGGEST_MAX
	if opts.concCrafts then cap = math.min(cap, opts.concCrafts) end
	local best, limit = 0, cap == D.SUGGEST_MAX and "max" or "conc"
	for n = 1, cap do
		local sc = D.Scenarios(inp, n, o)
		local slow, exp = sc.slow, sc.expected
		-- pays for itself at the slow price, counting unsold stock at that price
		if slow.cash + slow.stockValue < slow.cost then limit = "price"; break end
		-- at most a few days of sales left over after the week
		if exp.left + exp.heldLeft > keep + 1e-9 then limit = "stock"; break end
		best = n
	end
	local out = { n = best, limit = limit, gain = gain, held = held, scenarios = D.Scenarios(inp, math.max(1, best), o) }
	local fallPct = math.floor(((opts.fall or D.Scenario().price) * 100) + 0.5)
	if best == 0 then
		out.why = limit == "price" and string.format("Don't craft: at %d%% under the estimate it doesn't pay for its reagents.", fallPct)
			or limit == "stock" and string.format("Don't craft: you hold %d, more than a week and %d days of sales.", held, D.LEAN_DAYS)
			or "Don't craft: no Concentration for it."
	elseif limit == "price" then
		out.why = string.format("More than %d stops paying for itself if the price falls %d%% (reagents get dearer as you buy more).", best, fallPct)
	elseif limit == "stock" then
		out.why = string.format("More than %d leaves over %d days of sales unsold after a week%s.", best, D.LEAN_DAYS,
			held > 0 and string.format(" (you hold %d)", held) or "")
	elseif limit == "conc" then
		out.why = string.format("Your Concentration covers %d crafts.", best)
	else
		out.why = string.format("Pays and sells within the week even at %d crafts.", best)
	end
	return out
end

--- The suggestion in one line: "Make 14: 1,200g at risk if it sells slowly. Left after a week: 6 slow,
--- 2 expected, 0 fast." Concentration's extra per craft is added for a Concentration craft.
function D.SuggestText(s)
	if not s then return nil end
	local M = AuctionIQ.FormatMoney
	if s.n == 0 then return s.why end
	local sc = s.scenarios
	local function whole(x) return math.floor(x + 0.5) end
	local t = string.format("Make %d: %s at risk if it sells slowly.", s.n, M(sc.slow.atRisk))
	if s.gain then t = t .. string.format(" Concentration adds %s a craft.", M(s.gain)) end
	return t .. string.format(" Left after a week: %d slow, %d expected, %d fast.", whole(sc.slow.left), whole(sc.expected.left), whole(sc.fast.left))
end

-- How many: what you can make, what you can afford, and what the evidence suggests ----------------
-- Three numbers kept apart, so an attractive margin never reads as "make as many as you can":
--   canMake    crafts the reagents (and Concentration) you hold cover now (the advisor's Max)
--   canAfford  crafts your gold buys the missing reagents for, walking the listings you've seen
--   suggested  Suggest's batch: pays at the downside price and leaves at most LEAN_DAYS of stock
-- The suggestion is only as specific as the evidence: with a thin sales record (the region's figure,
-- or few listed days of your own) it offers a small trial instead of a precise batch. It is never
-- an instruction: Explore shows what 5, 10, 20 or your own number would do in the same scenarios.

D.EXPLORE = { 5, 10, 20 }
D.STRONG_DAYS = 10 -- listed days of your own before a suggestion is called well founded
D.TRIAL_DAYS = 2   -- a trial batch: about this many days of sales

--- How sure the sales evidence is: "strong" (mostly your own sales over enough listed days),
--- "some" (your sales blended with the region's figure), "weak" (the region's figure alone, or
--- no rate), and why in words.
function D.Strength(demand)
	if not demand or demand.source == "none" then return "weak", "no sales rate for it yet" end
	if demand.source == "region" then return "weak", "only the region's figure: you haven't listed it lately" end
	if demand.source == "own" and (demand.listed or 0) >= D.STRONG_DAYS then
		return "strong", string.format("your own sales over %d listed days", demand.listed)
	end
	return "some", string.format("%d listed days of your own, blended with the region's figure", demand.listed or 0)
end

--- The most crafts whose missing reagents cost no more than gold (binary search; cost only grows
--- with n). nil when gold is unknown.
function D.Affordable(inp, gold, limit)
	if not (inp and gold) then return nil end
	limit = limit or 999
	local function cash(n) local _, c = D.BatchCost(inp, n); return c end
	if cash(1) > gold then return 0 end
	if cash(limit) <= gold then return limit end
	local lo, hi = 1, limit -- cash(lo) <= gold < cash(hi)
	while hi - lo > 1 do
		local mid = math.floor((lo + hi) / 2)
		if cash(mid) <= gold then lo = mid else hi = mid end
	end
	return lo
end

--- The quantity decision for a craft. inp: BatchInputs. opts: canMake, gold (copper), held (items
--- of the product you hold), concCrafts, gain, suggest (a Suggest result already worked out),
--- custom (a quantity of your own to compare). Returns { canMake, canAfford, suggested, strength,
--- why (strength's reason), demand, held, cover (days your stock lasts), action ("make" | "trial" |
--- "hold" | "skip" | "unknown"), n (the suggestion, 0 when none), binding ("sales", "stock",
--- "price", "afford", "reagents", "conc", "trial"), text, assumptions = { ... }, changes (what
--- would change the conclusion), explore = { { n, slow, expected, fast } } }.
function D.Quantity(inp, opts)
	opts = opts or {}
	if not inp then return nil end
	local demand = inp.evidence and inp.evidence.demand
	local held = opts.held or (inp.item and inp.have and inp.have(inp.item)) or 0
	local daily = inp.daily or 0
	local out = { canMake = opts.canMake, held = held, demand = demand, daily = daily, n = 0 }
	out.strength, out.why = D.Strength(demand)
	out.cover = daily > 0 and held / daily or nil
	out.canAfford = D.Affordable(inp, opts.gold)
	local sug = opts.suggest or D.Suggest(inp, { held = held, concCrafts = opts.concCrafts, gain = opts.gain })
	out.suggested = sug and sug.n or 0
	local perCraft = D.ItemsPerCraft(inp)
	local M = AuctionIQ.FormatMoney or tostring
	local rateText = demand and AuctionIQ.Demand and AuctionIQ.Demand.Text(demand) or "no sales rate"
	out.assumptions = {
		string.format("Sales: %s", rateText),
		string.format("Price: %s an item before the cut; the slow case has it %d%% lower", M(inp.price or 0), math.floor(D.Scenario().price * 100 + 0.5)),
		string.format("Stock left after a week: at most %d days of sales", D.LEAN_DAYS),
	}
	if not sug then
		out.action, out.binding = "unknown", nil
		out.text = "No sale price for it yet: scan the AH, then look again."
		out.changes = "a price for the item"
	elseif sug.n == 0 and sug.limit == "stock" then
		out.action, out.binding = "hold", "stock"
		out.text = string.format("Hold off: your %d cover about %s at %s a day.", held, D.DaysText(out.cover or 0), D.RateText(daily))
		out.changes = string.format("selling faster than %s a day, or your stock running under %d", D.RateText(daily), math.ceil(daily * D.LEAN_DAYS))
	elseif sug.n == 0 and (sug.limit == "price" or sug.limit == "conc") then
		out.action, out.binding = "skip", sug.limit
		out.text = sug.why
		out.changes = "a higher sale price, or cheaper reagents"
	elseif sug.n == 0 then
		-- no sale rate: nothing to size a batch from, so a small trial is the way to learn one
		out.action, out.binding = "trial", "trial"
		out.n = math.max(1, math.ceil(1 / math.max(perCraft, 0.01)))
		out.text = string.format("No sales rate yet: try %d to learn how it sells.", out.n)
		out.changes = "a week of your own sales of it"
	else
		local n, binding = sug.n, sug.limit == "price" and "price" or sug.limit == "conc" and "conc" or "sales"
		if out.strength == "weak" then
			-- a precise batch would claim more than the evidence knows: a trial of a couple of days' sales
			local trial = math.max(1, math.ceil(daily * D.TRIAL_DAYS / math.max(perCraft, 0.01)))
			if trial < n then n, binding = trial, "trial" end
		end
		if out.canAfford and out.canAfford < n then n, binding = out.canAfford, "afford" end
		out.n, out.binding = n, binding
		out.action = binding == "trial" and "trial" or "make"
		if n == 0 then
			out.action = "skip"
			out.text = "You can't afford the reagents for one."
		elseif binding == "trial" then
			out.text = string.format("Try %d: the sales evidence is thin (%s), so start small and see how it sells.", n, out.why)
		elseif binding == "afford" then
			out.text = string.format("Make %d: your gold buys the reagents for %d of the %d the sales support.", n, n, sug.n)
		else
			out.text = string.format("Make %d: %s", n, sug.why)
		end
		out.changes = binding == "afford" and "more gold, or cheaper reagents"
			or string.format("selling slower than about %s a day, or the price falling more than %d%%", D.RateText(daily / 2), math.floor(D.Scenario().price * 100 + 0.5))
	end
	-- restock by timing: the batch for your next session, an option beside the week's suggestion
	if AuctionIQ.Restock and out.action ~= "unknown" then
		local ok, t = pcall(AuctionIQ.Restock.Plan, inp, { held = held, demand = demand, cap = opts.concCrafts })
		out.timing = ok and t or nil
	end
	if opts.noExplore then return out end
	-- explore: the same scenarios for a few sizes and your own
	local sizes, seen = {}, {}
	for _, k in ipairs(D.EXPLORE) do sizes[#sizes + 1] = k; seen[k] = true end
	if opts.custom and opts.custom > 0 and not seen[opts.custom] then sizes[#sizes + 1] = opts.custom end
	table.sort(sizes)
	out.explore = {}
	for _, k in ipairs(sizes) do
		local sc = D.Scenarios(inp, k, { held = held })
		out.explore[#out.explore + 1] = { n = k, slow = sc.slow, expected = sc.expected, fast = sc.fast, custom = k == opts.custom or nil }
	end
	return out
end

--- Short labels: "Make 8", "Try 3", "Hold off", "Skip", "-".
function D.QuantityLabel(q)
	if not q then return "-" end
	if q.action == "make" then return "Make " .. q.n end
	if q.action == "trial" then return "Try " .. q.n end
	if q.action == "hold" then return "Hold off" end
	if q.action == "skip" then return "Skip" end
	return "-"
end

--- What to keep of a quantity decision with the batch you queue, so results can be judged against
--- what you chose and the suggestion told apart from it: { suggested (crafts; 0 for hold or skip),
--- action, strength, canMake, canAfford, held }, or nil without a decision.
function D.PlanRecord(q)
	if not q or q.action == "unknown" then return nil end
	return { suggested = q.n or 0, action = q.action, strength = q.strength, canMake = q.canMake,
		canAfford = q.canAfford and math.min(q.canAfford, 999) or nil, held = q.held }
end

-- Posting advice -------------------------------------------------------------------------------
-- For stock you hold in a posting group: post now, post fewer, or wait, with the price, quantity and
-- reason. It never goes past your TSM operation (its cap, keep, min and max): the most it suggests
-- is what posting would put up, and fewer when that much would sit on the AH. "Enough" on the AH is
-- D.POST_DAYS days of the item's sales. Each piece of advice is saved, once an item a day, with what
-- it assumed, so later it can be compared with what you posted and what sold.

D.POST_DAYS = 2      -- days of sales worth having up at once
D.PEAK_SHARE = 0.4   -- a selling window this share of your sales or more is worth waiting for
D.PEAK_AHEAD = 6     -- hours: wait for a window that starts within this many hours, not further

--- Advice for one Ready to post row (TradingUI.PostPlan): { action = "post" | "fewer" | "wait", qty,
--- price, reason, daily, enough (items worth having up), basis }. opts: daily (sales a day; else the
--- item's), times (Ledger.SaleTimes entry), hour (now, 0 to 23).
function D.PostAdvice(r, opts)
	opts = opts or {}
	if not r then return nil end
	local M = AuctionIQ.FormatMoney
	local daily = opts.daily
	if daily == nil then daily = AuctionIQ.Scan and AuctionIQ.Scan.DailyUnits(r.id) or 0 end
	local out = { price = r.price, daily = daily, qty = 0, up = r.up, cap = r.cap }
	if r.verdict == "full" then
		out.action, out.reason = "wait", string.format("%d up already, your rules' cap", r.up)
		return out
	end
	if r.verdict == "skip" then
		out.action, out.reason = "wait", r.why or "your rules don't post it now"
		return out
	end
	if r.check then
		out.action = "check"
		out.reason = "there's no AH scan of it and you've never sold one, so the price is a guess"
		return out
	end
	if r.verdict == "hold" then
		out.action = "wait"
		out.reason = string.format("the AH's lowest (%s) is under your min (%s): your rules won't post below it", M(r.ah or 0), M(r.min or 0))
		return out
	end
	-- a selling window that hasn't opened yet
	local t = opts.times
	if t and t.sold >= 3 and t.share >= D.PEAK_SHARE and opts.hour then
		local ahead = (t.bestHour - opts.hour) % 24
		if ahead > 0 and ahead <= D.PEAK_AHEAD and ahead > 3 then
			out.action = "wait"
			out.reason = string.format("%d%% of your sales come from %02d:00, in %d hours", math.floor(t.share * 100 + 0.5), t.bestHour, ahead)
			return out
		end
	end
	if not daily or daily <= 0 then
		out.action, out.qty = "post", r.post
		out.reason = "no sale rate yet, so your rules decide how many"
		out.basis = "none"
		return out
	end
	local enough = math.max(1, math.ceil(daily * D.POST_DAYS))
	out.enough = enough
	local want = enough - (r.up or 0)
	if want <= 0 then
		out.action = "wait"
		out.reason = string.format("%d up already covers about %s of sales (%s a day)", r.up, D.DaysText(r.up / daily), D.RateText(daily))
	elseif want < r.post then
		out.action, out.qty = "fewer", want
		out.reason = string.format("selling about %s a day: %d up is %d days' worth; your rules allow %d", D.RateText(daily), enough, D.POST_DAYS, r.post)
	else
		out.action, out.qty = "post", r.post
		out.reason = string.format("selling about %s a day; %d up lasts about %s", D.RateText(daily), (r.up or 0) + r.post, D.DaysText(((r.up or 0) + r.post) / daily))
	end
	return out
end

function D.RateText(x) return x % 1 == 0 and tostring(x) or string.format("%.1f", x) end
function D.DaysText(d)
	if d < 1 then return "under a day" end
	local n = math.floor(d + 0.5)
	return n == 1 and "a day" or (n .. " days")
end

--- Short label for the advice: "Post 4", "Post 2 (fewer)", "Wait".
function D.PostLabel(a)
	if not a then return "" end
	if a.action == "post" then return "Post " .. a.qty end
	if a.action == "fewer" then return "Post " .. a.qty .. " (fewer)" end
	if a.action == "check" then return "Check live price" end
	return "Wait"
end

local function adviceLog()
	AuctionIQ.db.postAdvice = AuctionIQ.db.postAdvice or {}
	return AuctionIQ.db.postAdvice
end
D.AdviceLog = adviceLog
D.ADVICE_KEEP = 500

--- Save the advice for an item, at most once a day each (the day's first). Returns the saved entry.
function D.SaveAdvice(id, a, now)
	if not (id and a) then return nil end
	now = now or time()
	local day = math.floor(now / 86400)
	local list = adviceLog()
	-- today's entries by item, built once per day and log (a table of items asks for each)
	local idx = D.adviceIndex
	if not idx or idx.list ~= list or idx.day ~= day then
		idx = { list = list, day = day, by = {} }
		for i = #list, math.max(1, #list - 200), -1 do
			local e = list[i]
			if e.day == day and not idx.by[e.id] then idx.by[e.id] = e end
		end
		D.adviceIndex = idx
	end
	if idx.by[id] then return idx.by[id] end
	local e = { at = now, day = day, id = id, action = a.action, qty = a.qty, price = a.price, daily = a.daily, up = a.up,
		cap = a.cap, enough = a.enough, reason = a.reason }
	list[#list + 1] = e
	idx.by[id] = e
	-- trim the oldest in one move, not one table.remove (a full shift) per entry
	if #list > D.ADVICE_KEEP + 100 then
		local cut = #list - D.ADVICE_KEEP
		for i = 1, D.ADVICE_KEEP do list[i] = list[i + cut] end
		for i = #list, D.ADVICE_KEEP + 1, -1 do list[i] = nil end
	end
	return e
end

-- Concentration over a queue (exact) -------------------------------------------------------------

--- For a run of Concentration crafts in order, each { cost, ing, refund }: the chance each one can
--- start (it needs its full cost; a refund lands only after the craft that earns it). Worked out
--- exactly over the refunds that have landed. Returns reach[k] for k = 1..#crafts.
function D.ConcSequence(budget, crafts)
	local states = { [0] = 1 } -- refunded points so far (rounded to a tenth) -> chance, among runs still going
	local key = function(x) return math.floor(x * 10 + 0.5) end
	local spent, reach = 0, {}
	for k, c in ipairs(crafts) do
		local nxt, p = {}, 0
		for r10, pr in pairs(states) do
			if budget - spent + r10 / 10 >= c.cost - 1e-9 then
				p = p + pr
				local ing = math.max(0, math.min(1, c.ing or 0))
				nxt[r10] = (nxt[r10] or 0) + pr * (1 - ing)
				if ing > 0 then
					local k2 = r10 + key(c.refund or 0)
					nxt[k2] = (nxt[k2] or 0) + pr * ing
				end
			end
		end
		reach[k] = p
		if p < 1e-6 then for j = k + 1, #crafts do reach[j] = 0 end break end
		states, spent = nxt, spent + c.cost
	end
	return reach
end

-- Restock plans ----------------------------------------------------------------------------------
-- Compare plans (lists of queue entries) by what they cost up front, the gold that comes back in a
-- week, and the stock left. Each item's sales are drawn from its daily volume; prices move with one
-- market shock shared by every item plus each item's own, so related items don't all move apart.

D.SHARED = 0.6 -- how much of a price move is the market's (shared) rather than the item's own

--- What one queued craft makes and sells for, from the best saved scan that makes its item:
--- { item, items (per craft, Multicraft included), price, deposit, unit, daily } or nil.
function D.EntryModel(e)
	if not (e and e.item and AuctionIQ.Queue and AuctionIQ.Queue.ScanRowFor) then return nil end
	local _, _, row = AuctionIQ.Queue.ScanRowFor(e.item)
	local acc = row and ((e.concentration and row.concAccounts) or row.accounts)
	local price = acc and acc.price or AuctionIQ.Prices.Get("aiqvalue", "i:" .. e.item)
	if not price then return nil end
	local items = acc and ((acc.made or 1) + (acc.extraItems or 0)) or (row and row.made) or 1
	return { item = e.item, items = items, price = price, deposit = acc and acc.deposit or 0,
		unit = acc and acc.unit or price * AuctionIQ.AH_CUT, daily = AuctionIQ.Scan and AuctionIQ.Scan.DailyUnits(e.item) or 0 }
end

--- Outcomes of a plan: { cash (to buy what you don't have, walking the listings), crafts, back = {
--- p10, p50, p90 } (gold from sales in `days`), left (median value of unsold stock), recover (chance
--- the week's sales cover the reagents' cost), unpriced (entries left out: no scan or price) }.
function D.Plan(entries, opts)
	opts = opts or {}
	local runs, days = opts.runs or 500, opts.days or D.HORIZON
	local fall = opts.price or D.Scenario().price
	local sd = fall / 1.2816
	local shop, cash = AuctionIQ.Queue.ShoppingList(entries)
	local spend = 0
	for _, s in ipairs(shop) do spend = spend + (s.unit or 0) * s.need end
	local byItem, unpriced, crafts = {}, 0, 0
	for _, e in ipairs(entries) do
		local m = D.EntryModel(e)
		if m then
			local x = byItem[m.item] or { m = m, items = 0 }
			x.items = x.items + m.items * e.qty
			byItem[m.item] = x
			crafts = crafts + e.qty
		else
			unpriced = unpriced + 1
		end
	end
	local u = rng(opts.seed or 11)
	local backs, lefts, covered = {}, {}, 0
	for k = 1, runs do
		local market = normal(u)
		local back, left = 0, 0
		for _, x in pairs(byItem) do
			local z = D.SHARED * market + math.sqrt(1 - D.SHARED ^ 2) * normal(u)
			local shock = math.max(0.05, 1 + sd * z)
			local made = math.floor(x.items + u()) -- whole items, fractions drawn
			local sold = math.min(made, poisson(u, x.m.daily * days))
			back = back + sold * math.max(0, x.m.price * shock * AuctionIQ.AH_CUT - x.m.deposit)
			left = left + (made - sold) * x.m.unit
		end
		if back >= spend then covered = covered + 1 end
		backs[k], lefts[k] = back, left
	end
	table.sort(backs); table.sort(lefts)
	return { cash = cash, spend = spend, crafts = crafts, unpriced = unpriced, recover = covered / runs,
		back = { p10 = quantile(backs, 0.1), p50 = quantile(backs, 0.5), p90 = quantile(backs, 0.9) }, left = quantile(lefts, 0.5) or 0 }
end

--- The plans worth comparing for the queue: as queued, and lean (each item up to `leanDays` days of
--- its sales, less what you hold). { { label, entries } }.
D.LEAN_DAYS = 3
function D.Plans(queue)
	queue = queue or (AuctionIQ.Queue and AuctionIQ.Queue.Active and AuctionIQ.Queue.Active()) or AuctionIQ.db.queue
	local lean, made = {}, {}
	for _, e in ipairs(queue) do
		local m = D.EntryModel(e)
		local copy = {}
		for k, v in pairs(e) do copy[k] = v end
		if m and m.items > 0 then
			local held = C_Item and C_Item.GetItemCount and C_Item.GetItemCount(e.item, true, false, true, true) or 0
			local want = math.max(0, m.daily * D.LEAN_DAYS - held - (made[e.item] or 0))
			copy.qty = math.min(e.qty, math.ceil(want / m.items))
			made[e.item] = (made[e.item] or 0) + copy.qty * m.items
		end
		if copy.qty > 0 then lean[#lean + 1] = copy end
	end
	return { { label = "As queued", entries = queue }, { label = string.format("Lean (%d days of sales)", D.LEAN_DAYS), entries = lean } }
end

-- Checking the batch forecasts -------------------------------------------------------------------
-- Each batch you queue saves what the simulation said about it; a week later the sales say what
-- happened. Over many batches that shows whether the simulation runs optimistic.

local function forecasts()
	AuctionIQ.db.batchForecasts = AuctionIQ.db.batchForecasts or {}
	return AuctionIQ.db.batchForecasts
end
D.Forecasts = forecasts

--- Save a batch forecast: one size's outcome from D.Batch, for an item. Keeps the last 200.
function D.SaveForecast(item, recipeID, s, now)
	if not (item and s and s.cashBack) then return nil end
	local list = forecasts()
	local f = { at = now or time(), item = item, recipe = recipeID, n = s.n, p10 = s.cashBack.p10, p50 = s.cashBack.p50,
		p90 = s.cashBack.p90, recover = s.recover, spend = s.spend }
	list[#list + 1] = f
	while #list > 200 do table.remove(list, 1) end
	return f
end

--- How the saved forecasts held up, for those a full horizon old: what the item really brought in
--- over the days after each (your sales after the cut) against the forecast range. { checked, inside
--- (within the middle 80%), under (below the median), over } or nil before any can be checked.
function D.Calibration(now)
	now = now or time()
	if not (AuctionIQ.Ledger and AuctionIQ.Ledger.Available()) then return nil end
	local sales = AuctionIQ.Ledger.Records("Sales")
	local out = { checked = 0, inside = 0, under = 0, over = 0 }
	-- each item's sales once, so every forecast walks only its own item's sales
	local byItem, want = {}, {}
	for _, f in ipairs(forecasts()) do if f.item then want[f.item] = true end end
	local fid = AuctionIQ.Ledger.F and AuctionIQ.Ledger.F.id
	for _, s in ipairs(sales) do
		local id = fid and s[fid] or s.id
		if id and want[id] then
			local l = byItem[id]
			if not l then l = {}; byItem[id] = l end
			l[#l + 1] = s
		end
	end
	-- each sale counts once: toward the newest forecast for its item whose window it falls in, so
	-- two overlapping batches of one item never both claim the same sale
	local span = D.HORIZON * 86400
	local fsByItem, got = {}, {}
	for _, f in ipairs(forecasts()) do
		if f.item then fsByItem[f.item] = fsByItem[f.item] or {}; table.insert(fsByItem[f.item], f) end
	end
	for id, fs in pairs(fsByItem) do
		table.sort(fs, function(a, b) return a.at < b.at end)
		for _, s in ipairs(byItem[id] or {}) do
			local t = s.time
			for k = #fs, 1, -1 do
				local f = fs[k]
				if f.at <= t and t < f.at + span then got[f] = (got[f] or 0) + AuctionIQ.Ledger.Net(s); break end
			end
		end
	end
	for _, f in ipairs(forecasts()) do
		local to = f.at + span
		if to <= now then
			local got = got[f] or 0
			out.checked = out.checked + 1
			if got >= (f.p10 or 0) and got <= (f.p90 or math.huge) then out.inside = out.inside + 1 end
			if got < (f.p50 or 0) then out.under = out.under + 1 else out.over = out.over + 1 end
		end
	end
	return out.checked > 0 and out or nil
end

-- Alternatives -----------------------------------------------------------------------------------
-- What you could do about one craft, side by side on one basis: gold gained against keeping what
-- you hold (or doing nothing, when you hold none of its reagents), at today's prices after the AH
-- cut, deposits and the wait to sell, for one craft's worth of items. On that basis keeping your
-- reagents and selling them are worth the same: selling only turns them into gold now. So crafting
-- is judged against them by what it adds, and buying the item to relist by what one craft's worth
-- of flips would bring. When an input is too old to trust, refreshing it is the outcome.
D.SCAN_STALE = 12 * 3600 -- a profession scan older than this: rescan before acting on it

--- acc: a scan row's accounts (Scan.Accounts). opts: { bc = Scan.BuyOrCraft, at = when the row was
--- scanned, item (to look up a price the scan didn't keep), now }. Returns { options = { { key, label, gain, note } } best first, best, runnerUp,
--- verdict (craft, sell, flip, keep or refresh), even (the top two are within CRAFT_OR_SELL_EVEN),
--- stale = { reasons }, cs (CraftOrSell), items, basis } or nil without the craft's accounts.
function D.Alternatives(acc, opts)
	if not acc then return nil end
	opts = opts or {}
	local now = opts.now or time()
	local items = (acc.made or 1) + (acc.extraItems or 0)
	local cs = AuctionIQ.CraftOrSell and AuctionIQ.CraftOrSell(acc) or nil
	local held = cs and cs.sell or 0
	local options = {}
	local craftGain = cs and cs.gain or acc.profit
	if craftGain then
		options[#options + 1] = { key = "craft", label = "Craft and sell it", gain = craftGain,
			note = cs and "against keeping or selling the reagents you hold" or "you hold none of its reagents: they're all bought" }
	end
	if held > 0 then
		options[#options + 1] = { key = "sell", label = "Sell your reagents", gain = 0,
			note = "worth the same as keeping them at today's prices; it turns them into gold now" }
	end
	local bc = opts.bc
	if bc and bc.flip then
		options[#options + 1] = { key = "flip", label = string.format("Buy %s and relist", items >= 1.05 and string.format("%.0f", items) or "one"),
			gain = bc.flip * items, note = "the cheapest listing may be only a few: check the AH before buying out" }
	end
	options[#options + 1] = { key = "keep", label = held > 0 and "Keep your reagents" or "Do nothing", gain = 0,
		note = held > 0 and "nothing changes; they stay worth what they'd sell for" or "nothing spent, nothing earned" }
	-- best first; at a tie, the order above (craft, sell, flip, keep) stands
	for i, o in ipairs(options) do o.order = i end
	table.sort(options, function(a, b) if a.gain ~= b.gain then return a.gain > b.gain end return a.order < b.order end)
	local best, second = options[1], options[2]
	-- within 5% of the gold at stake, the top two are about even
	local scale = math.max(held, acc.cost or 0, 1)
	local even = second and (best.gain - second.gain) <= (AuctionIQ.CRAFT_OR_SELL_EVEN or 0.05) * scale or false
	local stale = {}
	if opts.at and now - opts.at > D.SCAN_STALE then
		stale[#stale + 1] = "the profession scan is " .. (AuctionIQ.Scans and AuctionIQ.Scans.Age and AuctionIQ.Scans.Age(now - opts.at) or "old") .. " old: rescan it"
	end
	-- no sale value in the scan, and none now either (an older scan may not have kept it)
	local priced = (acc.sales or 0) > 0 or (opts.item and AuctionIQ.Prices.Get("aiqvalue", "i:" .. opts.item))
	if not priced then stale[#stale + 1] = "there's no price for the item: scan the AH or check TSM" end
	local verdict = #stale > 0 and "refresh" or best.key
	return { options = options, best = best, runnerUp = second, verdict = verdict, even = even, stale = stale, cs = cs,
		items = items, basis = "gold against keeping what you hold, at today's prices after the AH cut" }
end

--- The alternatives' one-sentence verdict, and its colour (ok, bad, fg or accent).
function D.AlternativesText(a)
	local M = AuctionIQ.FormatMoney
	if not a then return nil end
	if a.verdict == "refresh" then
		return "Refresh first: " .. table.concat(a.stale, "; ") .. ".", "accent"
	end
	local b, s, cs = a.best, a.runnerUp, a.cs
	if b.key == "flip" then
		return "Buy and relist: earns " .. M(b.gain - (s and s.gain or 0)) .. " more than " .. ((s and s.label or "doing nothing"):lower()) .. ".", "ok"
	end
	if cs then
		if cs.verdict == "even" then return "About even: craft it, or sell the reagents for about the same.", "fg" end
		if cs.gain >= 0 then return "Craft it: earns " .. M(cs.gain) .. " more than selling your reagents.", "ok" end
		return "Sell the reagents: they earn " .. M(-cs.gain) .. " more than crafting.", "bad"
	end
	local craft
	for _, o in ipairs(a.options) do if o.key == "craft" then craft = o end end
	if craft and craft.gain >= 0 then return "Craft it: " .. M(craft.gain) .. " a craft.", "ok" end
	return "Don't craft it: each craft loses " .. M(-(craft and craft.gain or 0)) .. " at today's prices.", "bad"
end

--- The alternatives as tooltip rows, best first: { { label, value } }.
function D.AlternativesLines(a)
	if not a then return {} end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local out = { { "Your options", "" }, { T.Color("muted", "Each is " .. a.basis .. ", for one craft's worth.") } }
	for i, o in ipairs(a.options) do
		local v = o.gain == 0 and T.Color("muted", "0") or T.Color(o.gain > 0 and "ok" or "bad", (o.gain > 0 and "+" or "") .. M(o.gain))
		out[#out + 1] = { (i == 1 and a.verdict ~= "refresh" and T.Color("accent", "> ") or "   ") .. o.label, v }
		out[#out + 1] = { T.Color("muted", "      " .. o.note) }
	end
	for _, s in ipairs(a.stale) do out[#out + 1] = { T.Color("accent", "Refresh first: " .. s) } end
	return out
end
