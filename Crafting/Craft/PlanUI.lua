-- Operations, Craft, Weekly knowledge: the weekly knowledge checklist for every character and profession,
-- what's coming up, best crafts and Concentration, and buttons for the crafting windows (the
-- advisor stays docked to the profession window). It sits right of the Craft nav, 724 wide.
local _, AuctionIQ = ...

local PUI = {}
AuctionIQ.PlanUI = PUI
local page
local ROWS, TASKS = 14, 4

function PUI.Build(p, fs, panel)
	local T = AuctionIQ.Theme
	page = p
	-- the page grows with the window: Coming up takes the extra width, the crafts the extra height
	local PW = math.max(724, math.floor(p:GetWidth() or 724))
	local extra = math.max(0, (AuctionIQ.UI.Height and AuctionIQ.UI.Height() or 600) - 600)
	local kp = panel(p, 0, 0, 476, 330)
	local h = fs(kp, 10, -8, 456, "LEFT", "GameFontNormal")
	h:SetText("Knowledge this week" .. T.Color("muted", "  tick what's done; clears at the reset"))
	p.heads = {}
	for j, c in ipairs({ { "Character", 10, 86 }, { "Profession", 98, 110 }, { "Gained", 210, 48 }, { "Unspent", 260, 50 } }) do
		local f = fs(kp, c[2], -30, c[3], j <= 2 and "LEFT" or "RIGHT", "GameFontNormalSmall"); f:SetText(c[1])
	end
	p.taskHeads = {}
	for t = 1, TASKS do p.taskHeads[t] = fs(kp, 314 + (t - 1) * 40, -30, 40, "CENTER", "GameFontNormalSmall") end
	p.rows = {}
	for i = 1, ROWS do
		local y = -48 - (i - 1) * 19
		local r = { cells = {}, ticks = {} }
		r.cells[1] = fs(kp, 10, y, 86); r.cells[2] = fs(kp, 98, y, 110)
		r.cells[3] = fs(kp, 210, y, 48, "RIGHT"); r.cells[4] = fs(kp, 260, y, 50, "RIGHT")
		for t = 1, TASKS do
			local b = T.Button(kp, "", 36, 16)
			b:SetPoint("TOPLEFT", 316 + (t - 1) * 40, y + 2)
			b:SetScript("OnClick", function(self) if self.k then AuctionIQ.Planner.Tick(self.k[1], self.k[2], self.k[3]); AuctionIQ.UI.Refresh() end end)
			r.ticks[t] = b
		end
		p.rows[i] = r
	end
	local UW = PW - 484
	local up = panel(p, 484, 0, UW, 330)
	local uh = fs(up, 10, -8, UW - 20, "LEFT", "GameFontNormal"); uh:SetText("Coming up" .. T.Color("muted", "  next 14 days"))
	p.upcoming = fs(up, 10, -30, UW - 20, "LEFT")
	p.upcoming:SetJustifyV("TOP")
	if p.upcoming.SetMaxLines then p.upcoming:SetMaxLines(16) end
	local tm = panel(p, 0, -340, PW, 144 + extra)
	local scroll = CreateFrame("ScrollFrame", nil, tm)
	scroll:SetPoint("TOPLEFT", 10, -8)
	scroll:SetPoint("BOTTOMRIGHT", -10, 6)
	scroll:EnableMouseWheel(true)
	scroll:SetScript("OnMouseWheel", function(self, delta)
		self:SetVerticalScroll(math.max(0, math.min(self:GetVerticalScrollRange(), self:GetVerticalScroll() - delta * 30)))
	end)
	local child = CreateFrame("Frame", nil, scroll)
	child:SetSize(PW - 20, 10)
	scroll:SetScrollChild(child)
	p.crafts = child:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	p.crafts:SetPoint("TOPLEFT")
	p.crafts:SetWidth(PW - 20)
	p.crafts:SetJustifyH("LEFT")
	p.crafts:SetSpacing(3)
	-- the crafting windows
	local x = 0
	for _, b in ipairs({ { "Scan recipes", function() AuctionIQ.ScanUI.Toggle() end, "Rank every recipe of the open profession" },
		{ "Queue and shopping", function() AuctionIQ.QueueUI.Toggle() end, "The craft queue and what to buy for it" },
		{ "Results", function() AuctionIQ.LogUI.Open() end, "What your crafts really gave, in Performance" },
		{ "Advisor on/off", function() AuctionIQ.AdvisorUI.ToggleSetting() end, "The advisor docked to the profession window" } }) do
		local w = b[1]:len() * 7 + 24
		local btn = T.Button(p, b[1], w, 20)
		btn:SetPoint("TOPLEFT", x, -494 - extra)
		btn:SetScript("OnClick", b[2])
		btn:SetScript("OnEnter", function(self) AuctionIQ.Window.Tooltip(self, { { b[3] } }) end)
		btn:SetScript("OnLeave", function() GameTooltip:Hide() end)
		x = x + w + 6
	end
end

function PUI.Refresh()
	local p = page
	if not p then return {} end
	local T, Pl = AuctionIQ.Theme, AuctionIQ.Planner
	pcall(Pl.RecordKP)
	local tasks = Pl.Store().tasks
	for t = 1, TASKS do p.taskHeads[t]:SetText(tasks[t] and tasks[t]:sub(1, 6) or "") end
	local rows = Pl.Knowledge()
	for i, r in ipairs(p.rows) do
		local d = rows[i]
		r.cells[1]:SetText(d and d.char or ""); r.cells[2]:SetText(d and d.prof or "")
		r.cells[3]:SetText(d and (d.gained > 0 and T.Color("ok", "+" .. d.gained) or "0") or "")
		r.cells[4]:SetText(d and (d.unspent > 0 and T.Color("accent", d.unspent) or "0") or "")
		for t, b in ipairs(r.ticks) do
			local task = d and d.tasks[t]
			if task then
				b.k = { d.key, d.prof, task.name }
				if b.text then b.text:SetText(task.done and T.Color("ok", "done") or T.Color("muted", "-")) end
				b:Show()
			else
				b.k = nil; b:Hide()
			end
		end
	end
	local lines = {}
	for _, e in ipairs(Pl.Upcoming()) do
		table.insert(lines, T.Color("accent", e.date:sub(6)) .. "  " .. e.name .. (e.hint and T.Color("muted", "\n      " .. e.hint) or ""))
	end
	p.upcoming:SetText(#lines > 0 and table.concat(lines, "\n") or T.Color("muted", "Nothing in the game calendar. Add your own: /aiq event 2026-12-01 Season 2 starts"))
	p.crafts:SetText(AuctionIQ.UI.CraftingText())
	p.crafts:GetParent():SetHeight(p.crafts:GetStringHeight() + 10)
	return rows
end

-- Operations, Craft: the weekly knowledge checklist beside the nav (Core/Views.lua puts it in the
-- nav, after Compare crafts)
AuctionIQ.LedgerUI.Register("operations", {
	professions = { label = "Weekly knowledge", page = "plan", noTime = true, cols = {} },
}, {})
