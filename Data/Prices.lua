-- AuctionIQ prices. One adapter so other price addons can plug in later; version 1 reads TSM.
--
-- aiqbuy   what a reagent costs to buy today: the cheapest listing, floored at 80% of market
-- aiqvalue what a crafted item sells for: the lower of that and the price TSM would post it at
-- aiqpost what AuctionIQ would post it at
-- A custom source of that name in TSM wins; else one under the old name (chmat, chvalue, chpost,
-- from before the rename); else the same formulas go to TSM directly, so everyone gets the same numbers.
local _, AuctionIQ = ...

local NOW = "max(first(dbminbuyout,dbmarket,dbregionmarketavg),80%first(dbmarket,dbregionmarketavg))"
local POST = "max(first(dbregionsaleavg,dbregionmarketavg),min(dbmarket,400%first(dbregionsaleavg,dbregionmarketavg)))"
local FORMULA = {
	aiqbuy = NOW,
	aiqpost = POST,
	avgsell = "avgsell",
	aiqvalue = "min(" .. NOW .. "," .. POST .. ")",
	crafting = "crafting",
	matprice = "matprice", -- TSM's material cost, as set in TSM's Crafting settings
	-- Oribos Exchange (Undermine Exchange's addon), through TSM, when it's installed
	oerealm = "oerealm",
	oeregion = "oeregion",
	-- TSM's own sources, for the Markets view and the price comparison
	dbmarket = "dbmarket",
	dbminbuyout = "dbminbuyout",
	dbhistorical = "dbhistorical",
	dbregionmarketavg = "dbregionmarketavg",
	vendorbuy = "vendorbuy", -- what a merchant sells it for (Stabilized Derivate and other vendor reagents)
}

--- The old names, from before AuctionIQ's sources were renamed: still read everywhere, and still
--- tried as a TSM custom source when there's none under the new name.
local LEGACY = { chmat = "aiqbuy", chvalue = "aiqvalue", chpost = "aiqpost" }
local OLD = {}
for old, new in pairs(LEGACY) do OLD[new] = old end

local Prices = { FORMULA = FORMULA, LEGACY = LEGACY }
AuctionIQ.Prices = Prices

local CACHE_SECONDS = 60
local cache, cacheTime = {}, {}
local customOK = {}

function Prices.Available()
	return type(TSM_API) == "table" and TSM_API.GetCustomPriceValue ~= nil
end

function Prices.ItemString(item)
	if not Prices.Available() or not item then return nil end
	return TSM_API.ToItemString(item)
end

local function custom(name)
	if customOK[name] == nil then customOK[name] = TSM_API.IsCustomPriceValid(name) and true or false end
	return customOK[name]
end

local function query(kind, itemString)
	if kind ~= "crafting" then
		-- your own TSM source under the new name, else under the old one
		for _, name in ipairs({ kind, OLD[kind] }) do
			if custom(name) then
				local v = TSM_API.GetCustomPriceValue(name, itemString)
				if v then return v end
				break
			end
		end
	end
	return (TSM_API.GetCustomPriceValue(FORMULA[kind], itemString))
end

--- Price in copper, or nil when TSM has none. kind: "aiqbuy", "aiqvalue" or "crafting".
function Prices.Get(kind, item)
	kind = LEGACY[kind] or kind
	local itemString = Prices.ItemString(item)
	if not itemString or not FORMULA[kind] then return nil end
	local key = kind .. "|" .. itemString
	local now = GetTime()
	if cacheTime[key] and now - cacheTime[key] < CACHE_SECONDS then
		return cache[key] or nil
	end
	local ok, v = pcall(query, kind, itemString)
	v = ok and v or nil
	cache[key], cacheTime[key] = v or false, now
	return v
end

--- Profit in copper for crafting `item` and selling it: its expected value (after the cut, lost
--- deposits and carrying, see Expect.lua) less the cost. nil if unknown.
function Prices.CraftProfit(item, quantity)
	local value, cost = Prices.Get("aiqvalue", item), Prices.Get("crafting", item)
	if not value or not cost then return nil end
	local id = tonumber(tostring(Prices.ItemString(item) or ""):match("^i:(%d+)"))
	local ev = id and AuctionIQ.Expect and AuctionIQ.Expect.Value(id, value) or value * AuctionIQ.AH_CUT
	return (ev - cost) * (quantity or 1)
end

--- What the AH showed for an item at its last scan (see Scans.lua), or nil.
function Prices.Market(id)
	return id and AuctionIQ.Scans and AuctionIQ.Scans.Get(id) or nil
end

--- Oribos Exchange's numbers for an item: { market (realm), region, days }, or nil.
function Prices.Oribos(id)
	if type(OEMarketInfo) ~= "function" or not id then return nil end
	local t = {}
	local ok, r = pcall(OEMarketInfo, type(id) == "number" and ("item:" .. id) or id, t)
	if not ok then return nil end
	r = type(r) == "table" and r or t
	if not (r.market or r.region) then return nil end
	return { market = r.market, region = r.region, days = r.days }
end

--- Market numbers for an item from whatever there is: your AH scans first (avgDays 7),
--- else TSM's realm data and Oribos Exchange. Same shape as Prices.Market; from TSM/OE, avg7 is
--- TSM's 60-day historical price and change7 is today's market against it (avgDays says which).
function Prices.MarketAny(id)
	local m = Prices.Market(id)
	if m then m.avgDays = 7; return m end
	if not id then return nil end
	local key = "i:" .. id
	local oe = Prices.Oribos(id)
	local market = Prices.Get("dbmarket", key) or (oe and oe.market) or Prices.Get("dbregionmarketavg", key) or (oe and oe.region)
	if not market then return nil end
	local hist = Prices.Get("dbhistorical", key)
	local fromTSM = Prices.Get("dbmarket", key) ~= nil or Prices.Get("dbregionmarketavg", key) ~= nil
	return { market = market, min = Prices.Get("dbminbuyout", key), avg7 = hist, avgDays = hist and 60 or nil,
		change7 = hist and hist > 0 and (market / hist - 1) or nil, region = (oe and oe.region) or Prices.Get("dbregionmarketavg", key),
		source = fromTSM and "tsm" or "oribos" }
end

--- One TSM price source for an item (dbmarket, crafting ...), or nil without TSM. Cached like Get.
function Prices.Raw(name, id, level)
	if not Prices.Available() or not id then return nil end
	local item = level and ("i:" .. id .. "::i" .. level) or ("i:" .. id)
	local key = "raw|" .. name .. "|" .. item
	local now = GetTime()
	if cacheTime[key] and now - cacheTime[key] < CACHE_SECONDS then return cache[key] or nil end
	local ok, v = pcall(TSM_API.GetCustomPriceValue, name, item)
	v = ok and v or nil
	cache[key], cacheTime[key] = v or false, now
	return v
end

--- How reagents are costed for crafting decisions (Settings, /aiq basis):
---   replacement  what buying it costs today: aiqbuy (the default)
---   tsm          TSM's material cost (matprice), however you set it up in TSM
---   paid         what you paid on average over your last 30 days of buying it (TSM's purchase
---                records), else replacement
---   held         (default) the units you hold at their opportunity cost, what they'd sell for after
---                the cut, and only what you'd buy at today's price
Prices.BASES = { "held", "replacement", "tsm", "paid" }
Prices.BASIS_NAMES = { held = "What you hold at sale value, the rest at today's price", replacement = "Replacement cost (aiqbuy)",
	tsm = "TSM material cost (matprice)", paid = "Estimated paid cost" }
function Prices.CostBasis(v)
	local st = AuctionIQ.db and AuctionIQ.db.settings
	if v and st and Prices.BASIS_NAMES[v] then st.costBasis = v; Prices.ClearCache() end
	local b = st and st.costBasis
	return Prices.BASIS_NAMES[b or ""] and b or "held"
end

local paidCache, paidAt
local function paidEach(id)
	if not (AuctionIQ.Ledger and AuctionIQ.Ledger.Available()) then return nil end
	local now = GetTime()
	if not paidCache or now - paidAt > CACHE_SECONDS then paidCache, paidAt = AuctionIQ.Ledger.Paid(), now end
	local e = paidCache[id]
	return e and e.each or nil
end

--- What you paid for one, on average over your last 30 days of buying it (nil if you never bought it).
function Prices.PaidEach(id) return id and paidEach(id) or nil end

--- How many of an item you hold for crafting: bags, bank, reagent bank and warband bank.
function Prices.Held(id)
	if not (id and C_Item and C_Item.GetItemCount) then return 0 end
	return C_Item.GetItemCount(id, true, false, true, true) or 0
end

--- What one you hold would bring if you sold it instead of crafting with it: the sale price after
--- the AH cut, less the deposits lost to expiries and the cost of waiting for a slow seller
--- (Expect.Value), so a reagent that barely moves isn't valued as if it sold at once. nil with no
--- sale price. Second value: Expect's breakdown { gross, deposits, carry, days }.
function Prices.SellValue(id)
	local v = id and Prices.Get("aiqvalue", "i:" .. id)
	if not v then return nil end
	if AuctionIQ.Expect and AuctionIQ.Expect.Value then
		local ok, net, how = pcall(AuctionIQ.Expect.Value, id, v)
		if ok and net then return math.max(0, net), how end
	end
	return v * AuctionIQ.AH_CUT, { gross = v * AuctionIQ.AH_CUT }
end

--- What one of a reagent costs on a costing basis (default: the one in Settings): copper and the
--- basis it really came from (paid falls back to replacement for what you never bought).
function Prices.ReagentCost(id, basis)
	if not id then return nil end
	basis = basis or Prices.CostBasis()
	if basis == "tsm" then
		local v = Prices.Get("matprice", "i:" .. id)
		if v then return v, "tsm" end
	elseif basis == "paid" then
		local v = paidEach(id)
		if v then return v, "paid" end
	end
	local buy, vendor = Prices.Get("aiqbuy", "i:" .. id), Prices.Vendor(id)
	-- a merchant sells it: never pay the AH more, and a vendor-only reagent (no AH price at all)
	-- still has a cost, so the recipes that use it (transmutes, Wondrous Synergist) can be priced
	if vendor and (not buy or vendor < buy) then return vendor, "replacement" end -- still today's cost to buy one
	return buy, "replacement"
end

-- Reagents a merchant sells that TSM has no vendorbuy price for, at the merchant's price, until a
-- visit to the merchant records the real one (Prices.RecordMerchant).
Prices.VENDOR = {
	[242651] = 500, -- Stabilized Derivate (5s): transmutes, Wondrous Synergist, Box of Rocks
}

--- What a merchant sells one for, or nil when no merchant does: TSM's vendorbuy, else what a
--- merchant you visited charged, else the known price above.
function Prices.Vendor(id)
	if not id then return nil end
	local v = Prices.Get("vendorbuy", "i:" .. id)
	if v and v > 0 then return v end
	local seen = AuctionIQ.db and AuctionIQ.db.vendorPrices
	return seen and seen[id] or Prices.VENDOR[id]
end

--- Record what the open merchant charges in gold for each item (not items bought with currencies
--- or other items), per single item, so vendor reagents TSM doesn't price still have a cost.
function Prices.RecordMerchant()
	if not (AuctionIQ.db and GetMerchantNumItems and GetMerchantItemID) then return 0 end
	local seen = AuctionIQ.db.vendorPrices or {}
	AuctionIQ.db.vendorPrices = seen
	local n = 0
	for i = 1, GetMerchantNumItems() or 0 do
		local id = GetMerchantItemID(i)
		local price, qty, extended
		if C_MerchantFrame and C_MerchantFrame.GetItemInfo then
			local info = C_MerchantFrame.GetItemInfo(i)
			if info then price, qty, extended = info.price, info.stackCount, info.hasExtendedCost end
		elseif GetMerchantItemInfo then
			local _
			_, _, price, qty, _, _, _, extended = GetMerchantItemInfo(i)
		end
		if id and price and price > 0 and not extended then
			seen[id] = price / math.max(1, qty or 1)
			n = n + 1
		end
	end
	if n > 0 then Prices.ClearCache() end
	return n
end
AuctionIQ.On("MERCHANT_SHOW", function() pcall(Prices.RecordMerchant) end)

function Prices.ClearCache()
	cache, cacheTime, customOK, paidCache = {}, {}, {}, nil
end

--- Short codes used as column headings and labels, and what each means (shown on hover).
AuctionIQ.GLOSSARY = {
	MV = "Market Value: TSM's market value on your realm, from AH scans.",
	RV = "Region Value: TSM's average market value across the whole region.",
	EV = "Estimated Value: what one is worth to you if you list it, after the AH cut, deposits lost to expiries and gold tied up while it waits.",
	RZ = "Realized Value: what you really sold it for, on average after the cut, over your last 30 days of sales.",
}

--- The four values that explain an item's price, each with where it comes from:
---   mv        Market Value: TSM's market value on this realm (dbmarket). Observed, from AH scans.
---   rv        Region Value: TSM's average market value across the region (dbregionmarketavg).
---   ev        Estimated Value: what one is worth to you if you list it at aiqvalue, after the cut,
---             deposits lost to expiries and gold tied up while it waits (Expect.lua). An estimate.
---   realized  Realized Value: what you really sold it for, on average after the cut, over the last
---             30 days of your sales (n of them, last at lastSale). nil when you haven't sold one.
function Prices.Values(id, now)
	if not id then return {} end
	now = now or time()
	local out = { mv = Prices.Raw("dbmarket", id), rv = Prices.Raw("dbregionmarketavg", id) }
	local sale = Prices.Get("aiqvalue", "i:" .. id)
	if sale and AuctionIQ.Expect then out.ev = AuctionIQ.Expect.Value(id, sale) end
	if AuctionIQ.Ledger and AuctionIQ.Ledger.Available() then
		local e = Prices.RecentSales(now)[id]
		if e and e.n > 0 then out.realized, out.n, out.lastSale = e.gold / e.n, e.n, e.last end
	end
	return out
end

-- Every item's last 30 days of sales, added up in one pass over the ledger and kept until the
-- ledger's records change or a minute passes, so a table of items doesn't walk the sales per row.
local recent = { at = 0 }
--- { [itemID] = { gold (after the cut), n (units), last (time) } } over the 30 days before now.
function Prices.RecentSales(now, sync)
	now = now or time()
	local records = AuctionIQ.Ledger.Records("Sales")
	-- the same records within ten minutes: the 30-day window has barely moved
	if recent.records == records and math.abs(now - recent.at) < 600 then return recent.by end
	-- in a click (Prices.Values for a tooltip or the advisor), don't walk every sale now: hand back
	-- what we have (or nothing yet) and add them up over the next frames
	if not sync and C_Timer and Prices.background then
		Prices.RecentSalesSoon(now, records)
		return recent.by or {}
	end
	local by, from = {}, now - 30 * 86400
	local F, net = AuctionIQ.Ledger.F, AuctionIQ.Ledger.Net
	local fid, fq, ft = F.id, F.quantity, F.time
	for _, s in ipairs(records) do
		-- by position: this walks every sale, and the lookup by name costs a call per field
		local id, q, t = s[fid], s[fq], s[ft]
		if id and q > 0 and t >= from and t <= now then
			local e = by[id]
			if not e then e = { gold = 0, n = 0 }; by[id] = e end
			e.gold, e.n = e.gold + net(s), e.n + q
			if not e.last or t > e.last then e.last = t end
		end
	end
	recent.records, recent.at, recent.by = records, now, by
	return by
end

--- Add up the 30-day sales a few thousand records a frame, then keep them as RecentSales does.
Prices.background = true
local building
function Prices.RecentSalesSoon(now, records)
	if building and building.records == records then return end
	local b = { records = records, now = now, i = 0, by = {} }
	building = b
	local from = now - 30 * 86400
	local F, net = AuctionIQ.Ledger.F, AuctionIQ.Ledger.Net
	local fid, fq, ft = F.id, F.quantity, F.time
	local function step()
		if building ~= b then return end
		local stop = math.min(#records, b.i + 5000)
		for k = b.i + 1, stop do
			local s = records[k]
			local id, q, t = s[fid], s[fq], s[ft]
			if id and q > 0 and t >= from and t <= now then
				local e = b.by[id]
				if not e then e = { gold = 0, n = 0 }; b.by[id] = e end
				e.gold, e.n = e.gold + net(s), e.n + q
				if not e.last or t > e.last then e.last = t end
			end
		end
		b.i = stop
		if stop < #records then return C_Timer.After(0, step) end
		building = nil
		recent.records, recent.at, recent.by = records, now, b.by
	end
	C_Timer.After(0, step)
end

--- Tooltip lines for Prices.Values: { label, money, labelColor, valueColor }.
function Prices.ValueLines(id, now)
	local v, m, T = Prices.Values(id, now), AuctionIQ.FormatMoney, AuctionIQ.Theme
	local lines = {}
	if v.mv then table.insert(lines, { "  MV  Market Value", m(v.mv), "muted" }) end
	if v.rv then table.insert(lines, { "  RV  Region Value", m(v.rv), "muted" }) end
	if v.ev then table.insert(lines, { "  EV  Estimated Value", m(v.ev), "muted", "accent" }) end
	if v.realized then
		local ago = v.lastSale and math.floor(((now or time()) - v.lastSale) / 86400) or 0
		table.insert(lines, { string.format("  RZ  Realized, %d sold, last %s", v.n, ago == 0 and "today" or (ago .. "d ago")), m(v.realized), "muted", "ok" })
	end
	if #lines > 0 then table.insert(lines, 1, { "Values", "" }) end
	return lines
end


-- add up the 30-day sales soon after login, so the first click or hover doesn't wait for them
AuctionIQ.On("PLAYER_LOGIN", function()
	if C_Timer then C_Timer.After(15, function() if AuctionIQ.Ledger and AuctionIQ.Ledger.Available() then Prices.RecentSales() end end) end
end)
