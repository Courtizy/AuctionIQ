-- Specialization trees: reads the ranks you have, works out what each node gives a recipe (from the
-- node data in Professions/AuctionIQ_<Profession>/Spec.lua, built from Blizzard's game tables), and the stats your ranks give each recipe.
local _, AuctionIQ = ...

local S = {}
AuctionIQ.Spec = S

local STAT_KEYS = { skill = "skill", multicraft = "multicraft", resourcefulness = "resourcefulness",
	ingenuity = "ingenuity", craftingspeed = "craftingspeed" }
-- perk bonuses are given in percent
local EXTRA_KEYS = { additionalitemscraftedwithmulticraft = "mcExtra", reagentssavedfromresourcefulness = "resExtra",
	ingenuityrefundincrease = "refundExtra", reduceconcentrationcost = "concReduce" }

function S.Data(professionID) return AuctionIQ.SpecData and AuctionIQ.SpecData[professionID] end

-- Each profession's tree (and Enchanting's scrolls) is its own addon, AuctionIQ_<Profession>, loaded
-- on demand: only the professions this character has are loaded.
S.ADDONS = { [171] = "Alchemy", [164] = "Blacksmithing", [333] = "Enchanting", [202] = "Engineering",
	[773] = "Inscription", [755] = "Jewelcrafting", [165] = "Leatherworking", [197] = "Tailoring" }
S.loaded = {}

--- Load the data addons for this character's professions. Returns the names loaded now.
function S.LoadData()
	local load = (C_AddOns and C_AddOns.LoadAddOn) or LoadAddOn
	if not (load and GetProfessions and GetProfessionInfo) then return {} end
	local out = {}
	local slots = { GetProfessions() }
	for k = 1, select("#", GetProfessions()) do
		local i = slots[k]
		local line = i and select(7, GetProfessionInfo(i))
		local name = line and S.ADDONS[line]
		if name and not S.loaded[name] then
			local ok, loaded = pcall(load, "AuctionIQ_" .. name)
			if ok and loaded then S.loaded[name] = true; out[#out + 1] = name end
		end
	end
	return out
end
AuctionIQ.On("PLAYER_LOGIN", function() S.LoadData() end)
AuctionIQ.On("SKILL_LINES_CHANGED", function() S.LoadData() end)
AuctionIQ.On("TRADE_SKILL_SHOW", function() S.LoadData() end)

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
	-- no tree, or its profession's data not loaded yet: nothing to keep (the answer would change)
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
