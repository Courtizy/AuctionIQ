-- Specialization trees. The game tells us the tree itself (its paths, ranks, perks and the rank each
-- perk unlocks at) and the stats your ranks give a recipe, including its Concentration cost. What
-- it doesn't say is which perks add Multicraft items, Resourcefulness savings or Ingenuity refund
-- to which recipe: only that is shipped, in Crafting/Specs/<Profession>.lua (built from Blizzard's
-- game tables by tools/build_specs.py), with Enchanting's scroll items in Crafting/Specs/EnchantScrolls.lua.
local _, AuctionIQ = ...
local pairs, ipairs, type = pairs, ipairs, type

local S = {}
AuctionIQ.Spec = S

-- what each extra adds per perk (or per rank of a path), as a fraction
S.EXTRAS = { "mcExtra", "resExtra", "refundExtra" }

-- Each data file is a function that builds its tables; it runs the first time it's asked for, so a
-- character only builds the professions it crafts with.
AuctionIQ.SpecData = AuctionIQ.SpecData or {}

--- The profession's perk data, built on first use: { name, perks = { [perkID] = { base, mcExtra,
--- resExtra, refundExtra } }, byRecipe = { [recipeID] = { perkID, ... } } }. nil when there is none.
function S.Data(professionID)
	local data = AuctionIQ.SpecData[professionID]
	if data then return data end
	local src = AuctionIQ.SpecSource and AuctionIQ.SpecSource[professionID]
	if not src then return nil end
	local raw = AuctionIQ.Measure("spec.build", src)
	-- shipped as perk -> recipes (the short way to write it); asked for as recipe -> perks
	local byRecipe = {}
	for perkID, recipes in pairs(raw.recipes or {}) do
		for i = 1, #recipes do
			local list = byRecipe[recipes[i]]
			if not list then list = {}; byRecipe[recipes[i]] = list end
			list[#list + 1] = perkID
		end
	end
	data = { name = raw.name, perks = raw.perks or {}, byRecipe = byRecipe }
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

local function readPath(tree, configID, pathID, depth)
	if depth > 10 or tree.nodes[pathID] then return end
	local name, info = nodeName(configID, pathID)
	local node = { perks = {} }
	tree.nodes[pathID] = node
	node.name = name or ("Node " .. pathID)
	-- the first rank of a path unlocks it; the ranks you spend after that are what it shows
	node.rank = info and info.activeRank and (info.activeRank - 1) or -1
	node.max = info and info.maxRanks and math.max(0, info.maxRanks - 1) or nil
	node.available = info and ((info.activeRank or 0) > 0 or info.meetsEdgeRequirements) or false
	local okP, perks = pcall(C_ProfSpecs.GetPerksForPath, pathID)
	if okP and type(perks) == "table" then
		for _, p in ipairs(perks) do
			local okU, at = pcall(C_ProfSpecs.GetUnlockRankForPerk, p.perkID)
			node.perks[p.perkID] = okU and at or 0
		end
	end
	local okC, children = pcall(C_ProfSpecs.GetChildrenForPath, pathID)
	if okC and type(children) == "table" then
		for _, child in ipairs(children) do readPath(tree, configID, child, depth + 1) end
	end
end

--- Reads the profession's tree from the game into a plain table we can save:
--- { unspent, nodes = { [pathID] = { name, rank, max, available, perks = { [perkID] = threshold } } } }
--- rank is -1 for a path not yet unlocked, 0 for unlocked with no points, up to max.
function S.Read(professionID)
	local ps = C_ProfSpecs
	if not (ps and ps.GetConfigIDForSkillLine and ps.GetSpecTabIDsForSkillLine and ps.GetChildrenForPath and C_Traits) then return nil end
	local configID = ps.GetConfigIDForSkillLine(professionID)
	if not configID or configID == 0 then return nil end
	local okT, tabs = pcall(ps.GetSpecTabIDsForSkillLine, professionID)
	if not okT or type(tabs) ~= "table" or #tabs == 0 then return nil end
	local tree = { at = time(), nodes = {}, unspent = 0 }
	local cur = ps.GetCurrencyInfoForSkillLine and ps.GetCurrencyInfoForSkillLine(professionID)
	tree.unspent = cur and cur.numAvailable or 0
	tree.currency = cur and cur.currencyName
	for _, tabID in ipairs(tabs) do
		local root = ps.GetRootPathForTab and ps.GetRootPathForTab(tabID)
		if not root and ps.GetTabInfo then
			local info = ps.GetTabInfo(tabID)
			root = info and info.rootNodeID
		end
		if root then readPath(tree, configID, root, 0) end
	end
	return tree
end

-- perkID -> the path it hangs off, per tree (trees are never changed after S.Read builds them)
local perkPaths = setmetatable({}, { __mode = "k" })
local function pathOf(tree, perkID)
	local idx = perkPaths[tree]
	if not idx then
		idx = {}
		for nodeID, node in pairs(tree.nodes or {}) do
			for p in pairs(node.perks or {}) do idx[p] = nodeID end
		end
		perkPaths[tree] = idx
	end
	return idx[perkID]
end

--- The extras the tree gives one recipe: Multicraft items, Resourcefulness savings and Ingenuity
--- refund (fractions). Skill, stat ratings and Concentration cost come from the game itself.
function S.RecipeStats(professionID, tree, recipeID)
	local data = S.Data(professionID)
	local out = AuctionIQ.Stats.New()
	local perks = data and tree and data.byRecipe[recipeID]
	if not perks then return out end
	for i = 1, #perks do
		local perkID = perks[i]
		local p = data.perks[perkID]
		local times = 0
		if p and p.base then
			local node = tree.nodes[perkID]
			times = node and math.max(0, node.rank or -1) or 0
		elseif p then
			local node = tree.nodes[pathOf(tree, perkID) or 0]
			local rank = node and node.rank or -1
			times = (rank >= 0 and rank >= (node.perks[perkID] or 0)) and 1 or 0
		end
		if times > 0 then
			for _, k in ipairs(S.EXTRAS) do
				if p[k] then out[k] = out[k] + p[k] * times end
			end
		end
	end
	return out
end

-- What the tree gives each recipe, worked out once per tree: a tree is read fresh whenever its ranks
-- can have changed (S.Tree re-reads after a rank or currency event, or after a few seconds), so its
-- identity is the cache key. A recipe scan asks for every recipe, and the Advisor again when you open one.
local current = setmetatable({}, { __mode = "k" })

--- RecipeStats at the tree's current ranks, cached by tree. Shared: read it, don't change it.
function S.CurrentStats(professionID, tree, recipeID)
	if not (tree and S.Data(professionID)) then return S.RecipeStats(professionID, tree, recipeID) end
	local byRecipe = current[tree]
	if not byRecipe or byRecipe.prof ~= professionID then
		byRecipe = { prof = professionID }
		current[tree] = byRecipe
	end
	local s = byRecipe[recipeID]
	if not s then
		s = S.RecipeStats(professionID, tree, recipeID)
		byRecipe[recipeID] = s
	end
	return s
end

--- How much the tree cuts a recipe's Concentration cost, from what the game charges against the
--- game's own curve at the same skill (Data/ConcentrationCurves.lua). nil when either is missing.
function S.ConcReduce(craftingDataID, difficulty, skill, gameCost)
	if not (gameCost and gameCost > 0) then return nil end
	local St = AuctionIQ.Stats
	local plain = St and St.ConcentrationCost and St.ConcentrationCost(craftingDataID, difficulty, skill, 0)
	if not (plain and plain > 0) then return nil end
	local r = 1 - gameCost / plain
	-- perks come in whole percents; the costs are whole points, so round off the rounding
	r = math.floor(r * 100 + 0.5) / 100
	return math.max(0, math.min(0.95, r))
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
	local tree = AuctionIQ.Measure("spec.read", S.Read, professionID)
	if tree then
		cache[professionID] = { tree = tree, at = GetTime() }
		local p = AuctionIQ.Me().professions[professionID]
		if p then p.spec = tree end
		return tree
	end
	local p = AuctionIQ.Me().professions[professionID]
	return p and p.spec
end
