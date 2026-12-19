-- Profit tags on the game's own recipe list: each recipe row in the profession window gets a short
-- tag at its right, the best pick's profit from the newest scan (green or red, with the
-- Concentration mark when Concentrating pays more). The list keeps the game's order; the AuctionIQ
-- list beside it is the one sorted by gold a day.
--
-- The tags sit on Blizzard's row frames (the same frames ElvUI skins: rows of
-- ProfessionsFrame.CraftingPage.RecipeList.ScrollBox, recipe rows carry SkillUps, category rows a
-- CollapseButton), redrawn after the list's ScrollBox:Update. Only reads the game's frames, so it
-- can't break crafting; if Blizzard changes the frames, the tags just don't show. Retail only.
local _, AuctionIQ = ...

local LT = {}
AuctionIQ.ListTags = LT

local type, pcall, rawget, floor, abs = type, pcall, rawget, math.floor, math.abs
local wipe = wipe
local hooked

-- recipeID -> saved scan row of the open profession, rebuilt only when the scan changes
local index, indexScan, indexAt, indexN = {}, nil, nil, nil
local function rows()
	local s = AuctionIQ.Scan.Results(AuctionIQ.OpenProfessionID())
	local list = s and s.rows
	if s ~= indexScan or (s and (s.at ~= indexAt or #list ~= indexN)) then
		wipe(index)
		for i = 1, list and #list or 0 do
			local r = list[i]
			if r.recipeID then index[r.recipeID] = r end
		end
		indexScan, indexAt, indexN = s, s and s.at, list and #list
	end
	return index
end

--- "+412g", "-23g", "+85s": a profit short enough for the row.
function LT.Gold(c)
	local a = abs(c)
	local s = a >= 10000 and (floor(a / 10000 + 0.5) .. "g") or (floor(a / 100 + 0.5) .. "s")
	return (c < 0 and "-" or "+") .. s
end

--- The tag for a recipe: its text, or nil when the scan has no price for it. Uses the list's worked
--- out row (today's prices) when there is one, else the scan's own numbers.
function LT.Text(recipeID)
	local saved = recipeID and rows()[recipeID]
	if not saved then return nil end
	local r = AuctionIQ.ScanUI and AuctionIQ.ScanUI.WorkedRow and AuctionIQ.ScanUI.WorkedRow(saved) or saved
	local conc = r.concProfit ~= nil and (r.profit == nil or r.concProfit > r.profit)
	local p = conc and r.concProfit or r.profit
	if not p then return nil end
	local T = AuctionIQ.Theme
	return T.Color(p >= 0 and "ok" or "bad", LT.Gold(p)) .. (conc and (" " .. AuctionIQ.Window.ConcIcon(11)) or "")
end

local function recipeOf(frame)
	if not (frame.SkillUps and not frame.CollapseButton and frame.GetElementData) then return nil end
	local ok, node = pcall(frame.GetElementData, frame)
	local data = ok and type(node) == "table" and type(node.GetData) == "function" and node:GetData()
	local info = type(data) == "table" and data.recipeInfo
	return type(info) == "table" and info.recipeID or nil
end

-- The recipe's name stops short of the tag instead of running under it (the game cuts it with
-- "..."). Only its width changes, and only when it would reach the tag: its anchors, and the icons
-- the game hangs after it, stay as the game set them. The width it had is put back when the row is
-- reused for a shorter name or loses its tag, unless the game has sized it again since.
local function fitLabel(frame, tag, shown)
	local label = rawget(frame, "Label")
	if type(label) ~= "table" or type(label.SetWidth) ~= "function" or type(label.GetLeft) ~= "function" then return end
	local was, set = rawget(frame, "aiqWas"), rawget(frame, "aiqSet")
	local w = label:GetWidth()
	if was and w ~= set then was = nil end -- the game sized it again
	local ll, tl = label:GetLeft(), shown and tag:GetLeft()
	local room = type(ll) == "number" and type(tl) == "number" and (tl - ll - 4) or nil
	local want = was or w
	if room and type(want) == "number" and want > room then
		room = math.max(20, math.floor(room))
		label:SetWidth(room)
		frame.aiqWas, frame.aiqSet = want, room
	elseif was then
		label:SetWidth(was)
		frame.aiqWas, frame.aiqSet = nil, nil
	end
end

local function tagRow(frame)
	local id = recipeOf(frame)
	local tag = rawget(frame, "aiqTag") -- our own field on the row frame
	if not id then
		if tag then tag:Hide() end
		return
	end
	if not tag then
		-- once per row frame: the list reuses its frames as it scrolls
		tag = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
		tag:SetPoint("RIGHT", frame, "RIGHT", -6, 0)
		frame.aiqTag = tag
	end
	local text = AuctionIQ.db.settings.listTags ~= false and LT.Text(id) or nil
	if text then
		if tag.aiqText ~= text then tag:SetText(text); tag.aiqText = text end
		tag:Show()
	else
		-- no tag: an empty one, so the name it holds back runs to the row's end again
		if tag.aiqText ~= "" then tag:SetText(""); tag.aiqText = "" end
		tag:Hide()
	end
	fitLabel(frame, tag, text ~= nil)
end

local function box()
	local pf = ProfessionsFrame
	local page = type(pf) == "table" and pf.CraftingPage
	local list = type(page) == "table" and page.RecipeList
	local sb = type(list) == "table" and list.ScrollBox
	return type(sb) == "table" and sb or nil
end

local counted = 0
local function visit(f) tagRow(f); counted = counted + 1 end

--- Redraw the tags on the rows showing. Returns how many rows it looked at.
function LT.Refresh()
	local sb = box()
	if not (sb and sb.ForEachFrame and sb.IsVisible and sb:IsVisible()) then return 0 end
	counted = 0
	sb:ForEachFrame(visit)
	return counted
end

--- Hook the game's recipe list once it exists (the profession window loads on demand).
function LT.Hook()
	if hooked then return end
	local sb = box()
	if not (sb and type(sb.Update) == "function" and sb.ForEachFrame) then return end
	hooked = true
	hooksecurefunc(sb, "Update", function() AuctionIQ.Measure("profession: list tags", LT.Refresh) end)
end

AuctionIQ.On("TRADE_SKILL_SHOW", function() LT.Hook(); LT.Refresh() end)
