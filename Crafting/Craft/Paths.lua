-- Recipe groups: each profession's main groups ("Potions", "Flasks & Phials"...), from the game's
-- own Midnight recipe categories. Groups, Views and the Ledger sort recipes into them.
local _, AuctionIQ = ...

local P = {}
AuctionIQ.Paths = P

-- Main groups, per profession, from the game's own Midnight recipe categories
-- (checked against Blizzard's TradeSkillCategory table). Matched against a recipe's categories,
-- then its name; the first match wins, so "Armor Kits" comes before "Armor".
local MAIN = {
	[2906] = { -- Alchemy
		{ "Potions", { "potion", "tonic", "draught", "serum", "tincture" } },
		{ "Flasks & Phials", { "flask", "phial" } },
		{ "Elixirs", { "elixir" } },
		{ "Transmutations", { "transmut" } },
		{ "Oils", { "oil" } },
		{ "House Decor", { "decor", "house", "furnish", "housing" } },
	},
	[2907] = { -- Blacksmithing
		{ "Weapons", { "weapon" } },
		{ "Armor", { "armor", "plate" } },
		{ "Profession Gear", { "profession" } },
		{ "Smelting & Stone", { "smelt", "stonework" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2909] = { -- Enchanting
		{ "Enchants", { "enchant" } },
		{ "Illusions", { "glamour", "illusion" } },
		{ "Rods & Wands", { "rod", "wand" } },
		{ "Shattering", { "shatter" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2910] = { -- Engineering
		{ "Equipment", { "equipment" } },
		{ "Tools & Accessories", { "tools and", "accessor" } },
		{ "Bits & Parts", { "bits", "parts", "cogwheel" } },
		{ "Bots", { "bots" } },
		{ "Guns", { "gun" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2913] = { -- Inscription
		{ "Treatises", { "treatise" } },
		{ "Profession Gear", { "profession equipment" } },
		{ "Weapons & Trinkets", { "weapon", "trinket" } },
		{ "Contracts & Missives", { "contract", "stats", "rune" } },
		{ "Mysteries", { "myster" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2914] = { -- Jewelcrafting
		{ "Gems", { "peridot", "lapis", "amethyst", "garnet", "diamond" } },
		{ "Jewelry", { "ring", "locket" } },
		{ "Profession Gear", { "couture" } },
		{ "Prospecting & Crushing", { "prospect", "crush" } },
		{ "Reagents", { "reagent" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2915] = { -- Leatherworking
		{ "Armor Kits", { "armor kit" } },
		{ "Armor", { "armor" } },
		{ "Profession Gear", { "profession" } },
		{ "Reagents", { "reagent" } },
		{ "House Decor", { "decor", "house" } },
	},
	[2918] = { -- Tailoring
		{ "Garments", { "garment" } },
		{ "Profession Gear", { "profession" } },
		{ "Bags", { "bag" } },
		{ "Cloth & Spellthread", { "woven", "spellthread" } },
		{ "Wardrobe", { "wardrobe" } },
		{ "House Decor", { "decor", "house" } },
	},
}

--- The main group for a category or recipe name ("Potions", "Flasks & Phials"...), or nil.
--- The finishing-reagent appendices ("Appendix I - Terms") are left to Other.
function P.MainGroup(text, prof)
	text = string.lower(text or "")
	if text:find("appendix", 1, true) then return nil end
	for _, g in ipairs(MAIN[prof or AuctionIQ.OpenProfessionID() or 2906] or MAIN[2906]) do
		for _, k in ipairs(g[2]) do if text:find(k, 1, true) then return g[1] end end
	end
end
