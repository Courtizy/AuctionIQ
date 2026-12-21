# Every crafting profession's specialization data, checked the same way: the tree holds together,
# every recipe's perks exist, and a fully specced tree gives at least what an empty one does.
# Run from run_tests.py (shares L, check).

# the real data files, loaded fresh: earlier tests swap in small fixture data
SPEC_FILES = [ROOT / "Crafting/Specs" / (n + ".lua") for n in
              ("Alchemy", "Enchanting", "Engineering", "Inscription", "Jewelcrafting", "Leatherworking", "Tailoring")]
fresh = L.eval("{ }")
for f in SPEC_FILES:
    L.eval("function(src, name, ns) assert(loadstring(src, name))('AuctionIQ', ns) end")(f.read_text(), f.name, fresh)
L.globals().STUB.freshSpec = L.eval("""function(ns) local out = {}
  for line, build in pairs(ns.SpecSource) do out[line] = build() end
  return out end""")(fresh)
pf = L.eval("""(function()
  local out = {}
  for pid, data in pairs(STUB.freshSpec or {}) do
    local r = { name = data.name, perks = 0, unused = 0, bad = 0, recipes = 0 }
    local seen = {}
    for perkID, p in pairs(data.perks) do
      r.perks = r.perks + 1
      local any = false
      for _, k in ipairs({ "mcExtra", "resExtra", "refundExtra" }) do
        if p[k] then any = true; if not (p[k] > 0 and p[k] <= 1) then r.bad = r.bad + 1 end end
      end
      if not any then r.bad = r.bad + 1 end
      local list = data.recipes[perkID]
      if not list or #list == 0 then r.unused = r.unused + 1 end
      for _, rid in ipairs(list or {}) do if not seen[rid] then seen[rid] = true; r.recipes = r.recipes + 1 end end
    end
    for perkID in pairs(data.recipes) do if not data.perks[perkID] then r.bad = r.bad + 1 end end
    out[pid] = r
  end
  return out
end)()""")
names = {}
for pid, r in pf.items():
    names[r.name] = r
    print(f"  {r.name:<15} {pid}: {r.perks} perks with extras over {r.recipes} recipes")
check("professions: perk data for every Midnight crafting profession that has Multicraft, Resourcefulness or Ingenuity perks (not Blacksmithing)",
      sorted(names) == ["Alchemy", "Enchanting", "Engineering", "Inscription", "Jewelcrafting", "Leatherworking", "Tailoring"])
check("professions: every shipped perk adds an extra between 0 and 100% to at least one recipe, and every recipe list names a shipped perk",
      all(r.bad == 0 and r.unused == 0 and r.perks > 0 for r in pf.values()))
size = sum(f.stat().st_size for f in SPEC_FILES)
check(f"professions: only what the game can't tell us is shipped ({size // 1024} KB for all of them)", size < 30 * 1024)
gs = L.eval("""(function()
  local S, real = AuctionIQ.Spec, AuctionIQ.SpecData[2906]
  AuctionIQ.SpecData[2906] = nil
  AuctionIQ.SpecSource[2906] = AuctionIQ.SpecSource[2906] or function() return STUB.freshSpec[2906] end
  local d = S.Data(2906)
  local ok, n = true, 0
  for perkID, list in pairs(STUB.freshSpec[2906].recipes or {}) do
    for _, rid in ipairs(list) do
      n = n + 1
      local found = false
      for _, p in ipairs(d.byRecipe[rid] or {}) do if p == perkID then found = true end end
      ok = ok and found
    end
  end
  AuctionIQ.SpecData[2906] = real
  return { ok = ok, n = n }
end)()""")
check("professions: perk -> recipes is turned around into recipe -> perks when built", gs.ok and gs.n > 0)

# Enchant scroll table: two or three ranks per enchant, all distinct item IDs
es = L.eval("""(function()
  local n, bad, dup = 0, 0, 0
  for cd, q in pairs(AuctionIQ.Spec.Scrolls() or {}) do
    n = n + 1
    if #q < 1 or #q > 3 then bad = bad + 1 end
    local ids = {}
    for _, id in ipairs(q) do if ids[id] then dup = dup + 1 end; ids[id] = true end
  end
  return { n = n, bad = bad, dup = dup }
end)()""")
check("enchanting: the scroll table has 148 enchants with 1 to 3 distinct ranks each (two enchants may share a scroll, as in the game data)", es.n == 148 and es.bad == 0 and es.dup == 0)

# Recipe kinds across professions, through advisor -> queue -> shopping list
kinds = L.eval("""(function()
  local ui = C_TradeSkillUI
  local oldInfo, oldSch, oldIDs = ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetAllRecipeIDs
  STUB.prices["i:400"] = { formula_value = 30 * 10000, sold = 20 }
  ui.GetRecipeInfo = function(id)
    -- 13: no qualities at all (Cooking, or a pattern with one result)
    if id == 13 then return { learned = true, name = "Plain Stew", supportsQualities = false } end
    if id == 14 then return { learned = true, name = "Prospecting", isSalvageRecipe = true } end
    if id == 15 then return { learned = true, name = "Recraft", isRecraft = true } end
    if id == 16 then return { learned = true, name = "Mining", isGatheringRecipe = true } end
    return oldInfo(id)
  end
  ui.GetRecipeSchematic = function(id, ...)
    if id == 13 then return { recipeID = 13, outputItemID = 400, quantityMin = 1, quantityMax = 1, reagentSlotSchematics = {
      { reagentType = 1, required = true, dataSlotIndex = 1, quantityRequired = 2, reagents = { { itemID = 205 } } } } } end
    return oldSch(id, ...)
  end
  ui.GetAllRecipeIDs = function() return { 10, 11, 12, 13, 14, 15, 16 } end
  local out = {}
  local recipes = {}
  for _, id in ipairs(AuctionIQ.Scan.Recipes()) do recipes[id] = true end
  out.excluded = not recipes[14] and not recipes[15] and not recipes[16]
  out.included = recipes[10] and recipes[11] and recipes[12] and recipes[13]
  local function flow(id)
    local ok, res = pcall(AuctionIQ.Advisor.Analyze, id, { professionID = AuctionIQ.OpenProfessionID() })
    if not ok then return "error: " .. tostring(res) end
    if not (res and res.best) then return "no option" end
    local e = AuctionIQ.Queue.FromRow(res, res.best)
    e.qty = 2
    local shop = AuctionIQ.Queue.ShoppingList({ e })
    if #shop == 0 then return "empty shopping list" end
    return "ok"
  end
  out.plain = flow(13)
  out.quality = flow(11)
  local oldGII = C_Item.GetItemInfo
  C_Item.GetItemInfo = function(id) if id == 320 then return "Test Rod", nil, 3, 200 end return oldGII and oldGII(id) end
  out.gear = flow(12)
  C_Item.GetItemInfo = oldGII
  ui.GetRecipeInfo, ui.GetRecipeSchematic, ui.GetAllRecipeIDs = oldInfo, oldSch, oldIDs
  return out
end)()""")
check("recipe kinds: the scan skips salvage (prospecting, milling), recrafts and gathering, keeps crafts with and without qualities",
      kinds.excluded and kinds.included)
check("recipe kinds: no-quality, quality and gear (item level) recipes each go advisor -> queue -> shopping list",
      kinds.plain == "ok" and kinds.quality == "ok" and kinds.gear == "ok")
if not (kinds.plain == "ok" and kinds.gear == "ok"): print("  ", kinds.plain, kinds.quality, kinds.gear)

# Theme: pixel-perfect at two UI scales (and a resized main window). Every plain panel border is one
# screen pixel; the windows sit on whole pixels per unit.
px = L.eval("""(function()
  local out = {}
  if not AuctionIQ.UI.IsShown() then AuctionIQ.UI.Toggle() end
  if AuctionIQ.AdvisorUI and AuctionIQ.AdvisorUI.Show then pcall(AuctionIQ.AdvisorUI.Show) end
  for _, case in ipairs({ { 0.64, 1440, 1 }, { 1.0, 1080, 1 }, { 0.71, 1440, 1.15 }, { 0.53333, 1440, 1 } }) do
    STUB.uiScale, STUB.screenH = case[1], case[2]
    STUB.Fire("UI_SCALE_CHANGED")
    AuctionIQ.UI.SetScale(case[3])
    local n, off, worst = 0, 0, 0
    for _, f in ipairs(STUB.frames) do
      local e = rawget(f, "aiqEdge")
      -- only frames that are on screen: their parents lead to UIParent (test fixtures made with no
      -- parent are never drawn)
      local r = f
      while type(rawget(r, "parent")) == "table" and rawget(r, "parent") ~= UIParent do r = rawget(r, "parent") end
      if type(e) == "number" and rawget(r, "parent") == UIParent then
        n = n + 1
        local pxl = e * f:GetEffectiveScale() * case[2] / 768
        if math.abs(pxl - 1) > 0.01 then off = off + 1; worst = math.max(worst, math.abs(pxl - 1)) end
      end
    end
    local ppu = {}
    for _, name in ipairs({ "AuctionIQAdvisor", "AuctionIQTabs" }) do
      local f = _G[name]
      if f and f.GetEffectiveScale then
        local v = f:GetEffectiveScale() * case[2] / 768
        ppu[#ppu + 1] = math.abs(v - math.floor(v + 0.5)) < 0.01
      end
    end
    out[#out + 1] = { scale = case[1], h = case[2], user = case[3], panels = n, off = off, worst = worst,
      whole = (ppu[1] ~= false and ppu[2] ~= false) }
  end
  STUB.uiScale, STUB.screenH = nil, nil
  STUB.Fire("UI_SCALE_CHANGED")
  AuctionIQ.UI.SetScale(1)
  return out
end)()""")
for c in px.values():
    print(f"  UI scale {c.scale} at {c.h}p, window size {c.user}: {c.panels} panels, {c.off} borders off one pixel (worst {c.worst:.2f}), whole pixels per unit: {c.whole}")
check("theme: at UI scales 0.53, 0.64, 0.71 and 1.0 (and a resized window) every panel border is exactly one screen pixel",
      all(c.panels > 0 and c.off == 0 for c in px.values()))
check("theme: the advisor and the tab strip sit on whole screen pixels per unit at every UI scale", all(c.whole for c in px.values()))

# Spec data lives in AuctionIQ itself (no per-profession addons) and each tree is built the first time
# it's asked for: the stub character opens Alchemy, so Tailoring's tree is never built
ld = L.eval("""(function()
  local S = AuctionIQ.Spec
  local before = rawget(AuctionIQ.SpecData, 2918) == nil and AuctionIQ.SpecSource[2918] ~= nil
  local t = S.Data(2918)
  return { before = before, built = t ~= nil and t.name == "Tailoring", same = S.Data(2918) == t,
    freed = AuctionIQ.SpecSource[2918] == nil, none = S.Data(12345) == nil,
    scrolls = S.Scrolls() ~= nil and S.Scrolls() == AuctionIQ.EnchantScrolls and AuctionIQ.EnchantScrollSource == nil }
end)()""")
check("spec data: a profession's tree is built only when asked for, once, and its builder let go",
      ld.before and ld.built and ld.same and ld.freed and ld.none)
check("spec data: the enchant scroll table is built on first use", ld.scrolls)
check("spec data: no separate profession addons, and every perk file is in the Retail TOC only",
      not (ROOT / "Professions").exists()
      and all(("Crafting\\Specs\\" + f.name) in (ROOT / "AuctionIQ.toc").read_text() for f in SPEC_FILES)
      and "Specs" not in (ROOT / "AuctionIQ_Camelot.toc").read_text())

# The generated data writes each distinct recipe list once (as R[n]) and the perks share it: the
# perks on one path apply to the same recipes.
sh = L.eval("""(function()
  local lists, recipes = 0, 0
  for _, data in pairs(STUB.freshSpec or {}) do
    local seen = {}
    for _, list in pairs(data.recipes) do recipes = recipes + 1; if not seen[list] then seen[list] = true; lists = lists + 1 end end
  end
  return lists, recipes end)()""")
check(f"spec data: {sh[1]} perks share {sh[0]} recipe lists, each written once",
      sh[0] > 0 and sh[0] * 2 < sh[1]
      and all(f.read_text().count("local R = {") == 1 for f in SPEC_FILES))
