-- Specialization trees: reads the ranks you have, works out what each node gives a recipe (from the
-- node data in Crafting/Specs/<Profession>.lua, built from Blizzard's game tables), and the stats your ranks give each recipe.
local _, AuctionIQ = ...

local S = {}
AuctionIQ.Spec = S

local STAT_KEYS = { skill = "skill", multicraft = "multicraft", resourcefulness = "resourcefulness",
	ingenuity = "ingenuity", craftingspeed = "craftingspeed" }
-- perk bonuses are given in percent
local EXTRA_KEYS = { additionalitemscraftedwithmulticraft = "mcExtra", reagentssavedfromresourcefulness = "resExtra",
	ingenuityrefundincrease = "refundExtra", reduceconcentrationcost = "concReduce" }

-- Each profession's tree is in Crafting/Specs/<Profession>.lua (and Enchanting's scrolls in
-- Crafting/Specs/EnchantScrolls.lua), written as a function that builds the tables. A tree is built
-- the first time it's asked for, so a character only pays for the professions it opens.
AuctionIQ.SpecData = AuctionIQ.SpecData or {}

--- The profession's tree data, built on first use. nil for a profession with no specializations.
function S.Data(professionID)
	local data = AuctionIQ.SpecData[professionID]
	if data then return data end
	local src = AuctionIQ.SpecSource and AuctionIQ.SpecSource[professionID]
	if not src then return nil end
	data = AuctionIQ.Measure("spec.build", src)
	AuctionIQ.SpecData[professionID] = data
	AuctionIQ.SpecSource[professionID] = nil -- let the builder (and its constants) be collected
	return data
end

--- Each enchant's scroll item per quality, keyed by craftingDataID, built on first use.
function S.Scrolls()
	local t = AuctionIQ.EnchantScrolls
	if t then return t end
	local src = AuctionIQ.EnchantScrollSource
	if not src then return nil end
	t = AuctionIQ.Measure("spec.scrolls", src)
	AuctionIQ.EnchantScrolls, AuctionIQ.EnchantScrollSource = t, nil
	return t
end

local function nodeName(configID, nodeID)
	local ok, info = pcall(C_Traits.GetNodeInfo, configID, nodeID)
	if not ok or not info then return nil end
	local entry = info.entryIDs and info.entryIDs[1] and C_Traits.GetEntryInfo(configID, info.entryIDs[1])
	local def = entry and entry.definitionID and C_Traits.GetDefinitionInfo(entry.definitionID)
	return def and (def.overrideName or def.name), info
end

--- Reads the open profession's tree into a plain table we can save:
--- { unspent, nodes = { [nodeID] = { name, rank, max, available, perks = { [perkID] = threshold } } } }
--- rank is -1 for a node not yet unlocked, 0 for unlocked with no points, up to max.
function S.Read(professionID)
	local data = S.Data(professionID)
	if not data or not C_ProfSpecs or not C_Traits then return nil end
	local configID = C_ProfSpecs.GetConfigIDForSkillLine(professionID)
	if not configID or configID == 0 then return nil end
	local tree = { at = time(), nodes = {}, unspent = 0 }
	local cur = C_ProfSpecs.GetCurrencyInfoForSkillLine and C_ProfSpecs.GetCurrencyInfoForSkillLine(professionID)
	tree.unspent = cur and cur.numAvailable or 0
	tree.currency = cur and cur.currencyName
	for perkID, n in pairs(data.nodes) do
		if n.base then
			local name, info = nodeName(configID, perkID)
			local node = tree.nodes[perkID] or { perks = {} }
			tree.nodes[perkID] = node
			node.name = name or ("Node " .. perkID)
			node.max = n.maxRank
			node.rank = info and info.activeRank and (info.activeRank - 1) or -1
			node.available = info and (info.activeRank or 0) > 0 or (info and info.meetsEdgeRequirements) or false
		end
	end
	for perkID, n in pairs(data.nodes) do
		if not n.base and tree.nodes[n.nodeID] then
			local ok, threshold = pcall(C_ProfSpecs.GetUnlockRankForPerk, perkID)
			tree.nodes[n.nodeID].perks[perkID] = ok and threshold or n.unlock or 0
		end
	end
	return tree
end

--- What the tree gives one recipe at these ranks: skill and stat ratings plus perk extras.
function S.RecipeStats(professionID, tree, ranks, recipeID)
	local data = S.Data(professionID)
	local out = AuctionIQ.Stats.New()
	if not data or not tree then return out end
	for _, perkID in ipairs(data.recipes[recipeID] or {}) do
		local n = data.nodes[perkID]
		local node = n and tree.nodes[n.nodeID]
		local rank = node and (ranks[n.nodeID] or node.rank) or -1
		local times
		if n and n.base then
			times = math.max(0, rank)
		elseif node then
			times = (rank >= 0 and rank >= (node.perks[perkID] or 0)) and 1 or 0
		end
		if times and times > 0 then
			for stat, amount in pairs(n.stats or {}) do
				if STAT_KEYS[stat] then
					out[stat] = out[stat] + amount * times
				elseif EXTRA_KEYS[stat] then
					local k = EXTRA_KEYS[stat]
					out[k] = out[k] + amount / 100 * times
				end
			end
		end
	end
	return out
end

-- What the tree gives each recipe at the tree's own ranks, worked out once per tree: a tree is read
-- fresh whenever its ranks can have changed (S.Tree re-reads after a rank or currency event, or after
-- a few seconds), and is never changed after S.Read builds it, so its identity is the cache key.
-- A recipe scan asks for every recipe, and the Advisor for each one again when you open it.
local current = setmetatable({}, { __mode = "k" })
local NO_RANKS = {}

--- RecipeStats at the tree's current ranks, cached by tree. Shared: read it, don't change it.
function S.CurrentStats(professionID, tree, recipeID)
	-- no tree, or no data for its profession: nothing to keep
	if not (tree and S.Data(professionID)) then return S.RecipeStats(professionID, tree, NO_RANKS, recipeID) end
	local byRecipe = current[tree]
	if not byRecipe or byRecipe.prof ~= professionID then
		byRecipe = { prof = professionID }
		current[tree] = byRecipe
	end
	local s = byRecipe[recipeID]
	if not s then
		s = S.RecipeStats(professionID, tree, NO_RANKS, recipeID)
		byRecipe[recipeID] = s
	end
	return s
end

--- Saves the tree with the character's profession, so its stats are known later and for alts.
function S.Record(professionID)
	local tree = S.Read(professionID)
	if not tree then return nil end
	local p = AuctionIQ.Me().professions[professionID]
	if p then p.spec = tree end
	return tree
end

local cache = {}
AuctionIQ.On("TRAIT_NODE_CHANGED", function() wipe(cache) end)
AuctionIQ.On("TRAIT_TREE_CURRENCY_INFO_UPDATED", function() wipe(cache) end)
AuctionIQ.On("TRADE_SKILL_CLOSE", function() wipe(cache) end)

--- The tree for this character's profession: freshly read when the window is open (kept for a few
--- seconds, since a recipe scan asks for it once per recipe), else the saved one.
function S.Tree(professionID)
	local c = cache[professionID]
	if c and GetTime() - c.at < 10 then return c.tree end
	local tree = S.Read(professionID)
	if tree then
		cache[professionID] = { tree = tree, at = GetTime() }
		local p = AuctionIQ.Me().professions[professionID]
		if p then p.spec = tree end
		return tree
	end
	local p = AuctionIQ.Me().professions[professionID]
	return p and p.spec
end
