-- Crafting advisor panel: docked to the right of the profession window, or dragged off to stand on
-- its own. Shows every result quality for the selected recipe, marks CraftSim-style picks.
-- Click a row to select it; the bar under the rows queues the selected craft, as many as you set.
local _, AuctionIQ = ...

local AUI = {}
AuctionIQ.AdvisorUI = AUI
local panel, rows, notes, current
local ROWS = 8
local TOP = 86 -- the Next Move card under the title bar
local TABS = 22 -- the Notes / Break-even / Analyze batch tabs over the pane
local HEIGHT = 456 + TOP + TABS
-- Simulation: extra skill, and a knowledge point plan from the Paths window.
local sim = { skill = 0, plan = nil }
local order -- the crafting order on screen, if any
local live -- the result without simulation, to compare against
local gearPick -- top gear for the recipe on screen
local sel, selQty, selRecipe = nil, 1, nil -- the selected row (by quality and Concentration), how many, and for which recipe
local pane = "notes" -- what the area under the rows shows: notes, chart (break-even) or batch
local batchCache = {} -- batch analyses by row, so redrawing doesn't run them again
local PANE_H = 104
-- name, x, width. Hover breakdowns on cost (3), proceeds (4), profit (5) and max (7).
local COLS = { { "Quality", 0, 70 }, { "Conc.", 70, 50 }, { "Cost", 120, 86 }, { "Expected proceeds", 206, 106 },
	{ "Avg profit/craft", 312, 104 }, { "Extra/pt", 416, 70 }, { "Max", 486, 40 } }
local HOVER = { 3, 4, 5, 7 }
local WIDTH = 540

local function settings() return AuctionIQ.db.settings.advisor end

local function qualityIcon(q, tiers) return AuctionIQ.Window.QualityIcon(q, 18, tiers) end

local function ownProfession()
	local ui = C_TradeSkillUI
	return not ((ui.IsTradeSkillLinked and ui.IsTradeSkillLinked()) or (ui.IsTradeSkillGuild and ui.IsTradeSkillGuild())
		or (ui.IsNPCCrafting and ui.IsNPCCrafting()))
end

function AUI.Place()
	if panel then AuctionIQ.Window.Place(panel) end
end

local function build()
	local T = AuctionIQ.Theme
	T.Sync()
	panel = CreateFrame("Frame", "AuctionIQAdvisor", UIParent, "BackdropTemplate")
	T.Panel(panel, "bg", 0.95)
	panel:SetSize(WIDTH, HEIGHT)
	panel:SetFrameStrata("HIGH")
	panel:SetMovable(true)
	panel:SetClampedToScreen(true)
	panel:EnableMouse(true)
	panel:RegisterForDrag("LeftButton")
	panel:Hide()
	AuctionIQ.Window.CloseOnEscape(panel, "AuctionIQAdvisor")
	-- whole screen pixels per unit, like the main window, so its borders and text are crisp
	if AuctionIQ.Window.Pixel then AuctionIQ.Window.Pixel(panel) end

	local bar = CreateFrame("Frame", nil, panel, "BackdropTemplate")
	T.Panel(bar, "panel", 1)
	bar:SetPoint("TOPLEFT")
	bar:SetPoint("TOPRIGHT")
	bar:SetHeight(26)
	local rule = bar:CreateTexture(nil, "ARTWORK")
	T.AccentTexture(rule)
	rule:SetPoint("BOTTOMLEFT", 1, 0)
	rule:SetPoint("BOTTOMRIGHT", -1, 0)
	rule:SetHeight(2)
	local title = bar:CreateFontString(nil, "OVERLAY", "GameFontNormal")
	title:SetPoint("LEFT", 10, 0)
	T.BrandTitle(title, "Crafting Advisor")
	local close = T.Button(bar, "x", 18, 18)
	close:SetPoint("RIGHT", -4, 0)
	close:SetScript("OnClick", function() settings().hide = true; panel:Hide(); AuctionIQ.Print("advisor hidden. /aiq advisor brings it back.") end)
	local queue = T.Button(bar, "Queue", 56, 18)
	queue:SetPoint("RIGHT", close, "LEFT", -4, 0)
	queue:SetScript("OnClick", function() AuctionIQ.QueueUI.Toggle() end)
	panel.queue = queue

	-- A shaded card: black over the panel, with an accent line along the top for the main one
	local function card(top, h, accent)
		local t = panel:CreateTexture(nil, "BACKGROUND", nil, 1)
		t:SetPoint("TOPLEFT", 6, top)
		t:SetSize(WIDTH - 12, h)
		t:SetColorTexture(0, 0, 0, 0.45)
		if accent then
			local a = panel:CreateTexture(nil, "BORDER")
			a:SetPoint("TOPLEFT", 6, top)
			a:SetSize(WIDTH - 12, 2)
			T.AccentTexture(a)
			panel.accentBar = a
		end
		return t
	end

	-- Next Move: the selected craft and how many, then profit, break-even and the chance to
	-- recover the spend in a week, biggest first (the summary hierarchy from the style review)
	local nx = CreateFrame("Frame", nil, panel)
	nx:SetPoint("TOPLEFT", 6, -32)
	nx:SetSize(WIDTH - 12, TOP - 6)
	panel.next = nx
	panel.nextCard = card(-32, TOP - 6, true)
	nx.label = T.TitleFont(AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(nx, 10, -8, 120, "LEFT", "GameFontNormalSmall")), 9, "bold")
	nx.label:SetText(T.Color("accent", "NEXT MOVE"))
	nx.head = T.TitleFont(AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(nx, 10, -20, WIDTH - 32, "LEFT", "GameFontNormalLarge")), 16)
	nx.sub = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(nx, 10, -39, WIDTH - 32, "LEFT", "GameFontDisableSmall"))
	nx.stats = {}
	-- short labels; each figure's hover says what it means and how it was reached
	local hit = CreateFrame("Button", nil, nx)
	hit:SetPoint("TOPLEFT", 0, 0)
	hit:SetSize(WIDTH - 12, 50)
	hit:SetScript("OnEnter", function(self) AuctionIQ.Window.Tooltip(self, AUI.NextTip()) end)
	hit:SetScript("OnLeave", function() GameTooltip:Hide() end)
	for i, f in ipairs({ { "PROFIT", "profit" }, { "BREAK-EVEN", "breakEven" }, { "RECOVER IN A WEEK", "recover" } }) do
		local x = 10 + (i - 1) * 140
		local l = T.TitleFont(AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(nx, x, -54, 136, "LEFT", "GameFontDisableSmall")), 9, "bold")
		l:SetText(T.Color("muted", f[1]))
		local v = T.TitleFont(AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(nx, x, -64, 136, "LEFT", "GameFontHighlight")), 14)
		nx.stats[i] = v
		local h = CreateFrame("Button", nil, nx)
		h:SetPoint("TOPLEFT", x - 4, -50)
		h:SetSize(i == 3 and (WIDTH - 12 - x) or 140, 30) -- Recover takes in the bar beside it
		h:SetScript("OnEnter", function(self) AuctionIQ.Window.Tooltip(self, AUI.NextTip(f[2])) end)
		h:SetScript("OnLeave", function() GameTooltip:Hide() end)
	end
	nx.back = nx:CreateTexture(nil, "ARTWORK")
	nx.back:SetPoint("TOPLEFT", 10 + 2 * 140 + 64, -69)
	nx.barW = WIDTH - 12 - 10 - (10 + 2 * 140 + 64)
	nx.back:SetSize(nx.barW, 6)
	nx.back:SetColorTexture(0, 0, 0, 0.6)
	nx.fill = nx:CreateTexture(nil, "OVERLAY")
	nx.fill:SetPoint("TOPLEFT", nx.back, "TOPLEFT", 0, 0)
	nx.fill:SetSize(1, 6)
	T.Gradient(nx.fill)

	panel.recipe = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	panel.recipe:SetPoint("TOPLEFT", 12, -34 - TOP)
	panel.recipe:SetWidth(WIDTH - 24)
	panel.recipe:SetJustifyH("LEFT")
	AuctionIQ.Window.OneLine(panel.recipe)

	local y = -56 - TOP
	panel.tableCard = card(-30 - TOP, 26 + (ROWS + 1) * 20, false)
	for _, c in ipairs(COLS) do
		local h = panel:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
		h:SetPoint("TOPLEFT", 12 + c[2], y)
		h:SetWidth(c[3])
		h:SetJustifyH(c[2] == 0 and "LEFT" or "RIGHT")
		h:SetText(c[1])
		h:SetTextColor(T.muted[1], T.muted[2], T.muted[3])
	end
	rows = {}
	for i = 1, ROWS do
		local r = { cells = {} }
		r.bg = panel:CreateTexture(nil, "BACKGROUND")
		r.bg:SetPoint("TOPLEFT", 6, y - 4 - i * 20)
		r.bg:SetSize(WIDTH - 12, 20)
		r.bg:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 0.12)
		r.sel = panel:CreateTexture(nil, "BORDER")
		r.sel:SetPoint("TOPLEFT", 6, y - 4 - i * 20)
		r.sel:SetSize(3, 20)
		r.sel:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 1)
		r.sel:Hide()
		for j, c in ipairs(COLS) do
			local fs = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
			fs:SetPoint("TOPLEFT", 12 + c[2], y - i * 20)
			fs:SetWidth(c[3])
			fs:SetJustifyH(j == 1 and "LEFT" or "RIGHT")
			r.cells[j] = AuctionIQ.Window.OneLine(fs)
		end
		local click = CreateFrame("Button", nil, panel)
		click:SetPoint("TOPLEFT", 6, y - 4 - i * 20)
		click:SetSize(WIDTH - 12, 20)
		click:SetScript("OnClick", function() AUI.RowClick(i) end)
		-- One mouse frame per row: the column under the cursor picks the breakdown. (Separate hover
		-- frames per cell overlapped the next row's click frame, so only the first row's showed.)
		click:SetScript("OnEnter", function(self)
			self.col = nil
			self:SetScript("OnUpdate", function()
				local col = AUI.ColumnAt(self)
				if col ~= self.col then
					self.col = col
					if col then AUI.ShowBreakdown(self, i, col) else GameTooltip:Hide() end
				end
			end)
		end)
		click:SetScript("OnLeave", function(self) self:SetScript("OnUpdate", nil); self.col = nil; GameTooltip:Hide() end)
		rows[i] = r
	end
	-- The selected craft and the button that queues it
	local ay = y - (ROWS + 1) * 20 - 4
	local act = CreateFrame("Frame", nil, panel)
	act:SetPoint("TOPLEFT", 0, ay)
	act:SetSize(WIDTH, 22)
	panel.act = act
	act.label = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(act, 12, -4, 236))
	local function aButton(label, w, x, fn, tip)
		local b = T.Button(act, label, w, 18)
		b:SetPoint("TOPRIGHT", x, -1)
		b:SetScript("OnClick", fn)
		b:SetScript("OnEnter", function(self) AuctionIQ.Window.Tooltip(self, tip(self)) end)
		b:SetScript("OnLeave", function() GameTooltip:Hide() end)
		return b
	end
	act.queue = aButton("Queue", 128, -10, function(self) if not self.off then AUI.QueueSelected() end end, function(self)
		return { { self.text and self.text:GetText() or "Queue" }, { T.Color("muted", self.off or self.tip or "") } }
	end)
	T.Primary(act.queue)
	act.max = aButton("Max", 38, -142, function() AUI.SetQty(AUI.SelectedRow() and AUI.SelectedRow().max or 1) end,
		function() return { { "As many as you can make now" }, { T.Color("muted", "From bags, banks and the warband bank, and your Concentration.") } } end)
	act.plus = aButton("+", 20, -184, function() AUI.SetQty(selQty + (IsShiftKeyDown and IsShiftKeyDown() and 10 or 1)) end,
		function() return { { "One more" }, { T.Color("muted", "Shift-click for 10.") } } end)
	act.qty = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(act, WIDTH - 206 - 34, -4, 32, "CENTER", "GameFontHighlight"))
	act.minus = aButton("-", 20, -242, function() AUI.SetQty(selQty - (IsShiftKeyDown and IsShiftKeyDown() and 10 or 1)) end,
		function() return { { "One fewer" }, { T.Color("muted", "Shift-click for 10.") } } end)
	AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(act, WIDTH - 262 - 24, -4, 22, "RIGHT")):SetText("Qty")

	-- Tabs for the area under the rows: the notes, the break-even chart or a batch analysis
	local function paneTab(label, w, x, key, tip)
		local b = T.Tab(panel, label, w, 20)
		b:SetPoint("TOPLEFT", x, ay - 26)
		b:SetScript("OnClick", function() AUI.SetPane(key) end)
		b:SetScript("OnEnter", function(self) if not self.on then self.text:SetTextColor(T.fg[1], T.fg[2], T.fg[3]) end; AuctionIQ.Window.Tooltip(self, tip) end)
		return b
	end
	panel.notesBtn = paneTab("Notes", 60, 6, "notes", { { "Notes" },
		{ T.Color("muted", "Why this pick, what the prices come from, and anything to watch.") } })
	panel.chartBtn = paneTab("Break-even", 84, 70, "chart", { { "Break-even chart" },
		{ T.Color("muted", "Profit a craft against the sale price, for the plain and Concentration crafts.") } })
	panel.batchBtn = paneTab("Analyze batch", 104, 158, "batch", { { "Analyze batch" },
		{ T.Color("muted", "What could happen to 10, 30 or 100 of the selected craft over a week: the chance the sales pay back the reagents, the cash that comes back, and the stock left.") } })
	ay = ay - TABS
	panel.paneCard = card(ay - 24, PANE_H + 8, false)

	notes = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
	notes:SetPoint("TOPLEFT", 12, ay - 28)
	notes:SetWidth(WIDTH - 24)
	notes:SetJustifyH("LEFT")
	notes:SetSpacing(3)

	-- Break-even chart and batch bars share one frame over the notes
	local chart = CreateFrame("Frame", nil, panel)
	chart:SetPoint("TOPLEFT", 0, ay - 26)
	chart:SetSize(WIDTH, PANE_H)
	chart:Hide()
	panel.chart = chart
	chart.title = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(chart, 12, 0, WIDTH - 24))
	chart.foot = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(chart, 12, -(PANE_H - 14), WIDTH - 24))
	chart.labels = {}
	for i = 1, 8 do chart.labels[i] = AuctionIQ.Window.OneLine(AuctionIQ.Window.Text(chart, 12, -16, 120)) end
	chart.dots = {}

	-- Top gear: equip the better set
	panel.equip = T.Button(panel, "Equip", 54, 16)
	panel.equip:SetPoint("BOTTOMRIGHT", -10, 64)
	panel.equip:Hide()
	panel.equip:SetScript("OnClick", function()
		local g = gearPick
		if g and g.set then
			local ok, why = AuctionIQ.Gear.Equip(g.set)
			if not ok then AuctionIQ.Print("can't change gear " .. (why or "")) end
			C_Timer.After(1, function() AUI.Show() end)
		end
	end)

	-- Simulation bar
	local simBar = CreateFrame("Frame", nil, panel)
	simBar:SetPoint("BOTTOMLEFT", 6, 36)
	simBar:SetPoint("BOTTOMRIGHT", -6, 36)
	simBar:SetHeight(22)
	panel.simText = simBar:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
	panel.simText:SetPoint("LEFT", 6, 0)
	local function stepper(label, x, d)
		local b = T.Button(simBar, label, 30, 18)
		b:SetPoint("RIGHT", x, 0)
		b:SetScript("OnClick", function()
			sim.skill = math.max(0, sim.skill + (IsShiftKeyDown and IsShiftKeyDown() and d * 5 or d))
			AUI.Show()
		end)
		return b
	end
	stepper("+1", -4, 1)
	stepper("-1", -38, -1)
	local off = T.Button(simBar, "Off", 34, 18)
	off:SetPoint("RIGHT", -72, 0)
	off:SetScript("OnClick", function() sim.skill = 0; sim.plan = nil; AUI.Show() end)

	panel.status = panel:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
	panel.status:SetPoint("BOTTOMRIGHT", -10, 14)
	panel.status:SetJustifyH("RIGHT")
	T.Fonts(panel)
	AuctionIQ.Window.Attach("advisor", panel)
	AUI.Place()
end

local shown -- the result on screen, for the hover breakdowns

-- Concentration you have now for the open profession, if known.
local function concNow()
	local ui = C_TradeSkillUI
	local info = ui.GetChildProfessionInfo and ui.GetChildProfessionInfo()
	local id = info and ui.GetConcentrationCurrencyID and ui.GetConcentrationCurrencyID(info.professionID)
	local c = id and id ~= 0 and C_CurrencyInfo.GetCurrencyInfo(id)
	return c and c.quantity
end

local function money(c)
	if not c then return AuctionIQ.Theme.Color("muted", "no price") end
	return AuctionIQ.Theme.Color(c >= 0 and "ok" or "bad", AuctionIQ.FormatMoney(c))
end

--- Fill the panel from an Advisor result (or a reason it has none). Returns the lines it wrote, for tests.
function AUI.Render(result, reason)
	if not panel then build() end
	local T = AuctionIQ.Theme
	for _, r in ipairs(rows) do
		r.bg:Hide()
		r.sel:Hide()
		for _, fs in ipairs(r.cells) do fs:SetText("") end
	end
	shown = result
	-- when it was drawn: the Scan list trusts its "with your own reagents" count only if no bag
	-- change came after (a craft spends the reagents it counted)
	if type(result) == "table" then result.drawnAt = GetTime and GetTime() or 0 end
	if not result then
		panel.recipe:SetText(T.Color("muted", reason or "Select a recipe."))
		notes:SetText("")
		AUI.RenderAction()
		AUI.RenderPane()
		return {}
	end
	-- a new recipe (or order) selects its recommended craft, one of it
	local rkey = tostring(result.recipeID) .. (result.order and ":order" or "")
	if rkey ~= selRecipe then
		selRecipe, selQty = rkey, 1
		-- the pick that earns the most a craft, as the Craft list's Best column has it
		local b, c = result.best, result.bestConc
		local pick = (c and c.profit and (not b or not b.profit or c.profit > b.profit)) and c or b or c
		-- the Concentration craft with your own reagents: picked when it earns more, or when the
		-- cheaper mix it stands in for needs a rank you don't have
		for _, x in ipairs(result.rows) do
			if x.fromBags and x.profit and pick and (x.profit > (pick.profit or 0)
				or (x.quality == pick.quality and pick.concentration and AuctionIQ.Advisor.MaxCraftable(result, pick, concNow()) < 1)) then
				pick = x
			end
		end
		sel = pick and { quality = pick.quality, conc = pick.concentration ~= nil, bags = pick.fromBags or nil } or nil
	end
	local itemID = (result.best and result.best.item) or (result.bestConc and result.bestConc.item) or (result.model and result.model.output)
	local head = AuctionIQ.Window.ItemIcon(itemID, 18) .. T.Color("accent", result.name or "?") .. (result.made ~= 1 and T.Color("muted", string.format("  makes %.1f", result.made)) or "")
	if result.order then
		local o = result.order
		head = head .. T.Color("muted", "  order" .. (o.customer and (" for " .. o.customer) or "")
			.. (o.minQuality and o.minQuality > 1 and ("  min Q" .. o.minQuality) or "") .. "  pays ") .. AuctionIQ.FormatMoney((o.commission or 0) + (o.rewards or 0))
	elseif result.model and result.model.recraftFrom then
		head = head .. T.Color("muted", "  recraft from Q" .. result.model.recraftFrom)
	end
	if result.sim then head = head .. "  " .. T.Color("bad", "SIM") end
	panel.recipe:SetText(head)
	local out = {}
	for i, r in ipairs(result.rows) do
		if i > ROWS then break end
		local row = rows[i]
		local q = qualityIcon(r.quality, result.model and result.model.maxQ) .. (r.short and T.Color("bad", " low")
			or r.recommended and T.Color("accent", " best") or r.bestConcentration and (" " .. AuctionIQ.Window.ConcIcon(13)) or "")
		row.cells[1]:SetText(q)
		row.cells[2]:SetText(r.concentration and tostring(r.concentration) or T.Color("muted", "-"))
		local pct = r.profit and r.cost and r.cost > 0 and string.format(" %d%%", math.floor(r.profit / r.cost * 100 + 0.5)) or ""
		r.max = AuctionIQ.Advisor.MaxCraftable(result, r, concNow())
		row.cells[3]:SetText(AuctionIQ.FormatMoney(r.cost))
		r.post = AUI.PostCheck(result, r)
		row.cells[4]:SetText(r.value and (r.post and T.Color("bad", AuctionIQ.FormatMoney(r.value) .. " !") or AuctionIQ.FormatMoney(r.value))
			or AuctionIQ.Theme.Color("muted", "no price"))
		row.cells[5]:SetText(money(r.profit) .. (pct ~= "" and AuctionIQ.Theme.Color(r.profit >= 0 and "ok" or "bad", pct) or ""))
		-- per point: what the points add over the plain craft (the whole profit per point is in the hover)
		local gpp = r.gain and r.gain.perPoint or r.perPoint
		row.cells[6]:SetText(gpp and money(gpp) or "")
		row.cells[7]:SetText(r.max > 0 and tostring(r.max) or AuctionIQ.Theme.Color("muted", "0"))
		if r.recommended or r.bestConcentration then row.bg:Show() end
		if AUI.IsSelected(r) then row.sel:Show() end
		table.insert(out, string.format("Q%d %s cost=%s profit=%s pp=%s%s%s", r.quality, r.concentration and ("conc" .. r.concentration) or "plain",
			tostring(r.cost and math.floor(r.cost)), tostring(r.profit and math.floor(r.profit)), tostring(r.perPoint and math.floor(r.perPoint)),
			r.recommended and " BEST" or "", r.bestConcentration and " BESTCONC" or ""))
	end
	local lines = AUI.SummaryLines(result)
	for _, l in ipairs(AUI.FinishingLines(result)) do table.insert(lines, l) end
	local src = AUI.SourceLine(result)
	if src then table.insert(lines, src) end
	for _, l in ipairs(AUI.PostLines(result)) do table.insert(lines, l) end
	if #result.qual == 0 then table.insert(lines, T.Color("muted", "No reagent qualities to choose for this recipe.")) end
	local g = gearPick
	panel.equip:SetShown(g ~= nil and g.set ~= nil and not result.sim)
	if g and g.set then
		table.insert(lines, T.Color("accent", "Top gear: ") .. AuctionIQ.Gear.SwapText(g.set) .. "  " .. T.Color("ok", "+" .. AuctionIQ.FormatMoney(g.gain))
			.. T.Color("muted", g.mode == "conc" and " a point" or " a craft"))
	elseif g and g.current then
		table.insert(lines, T.Color("muted", "Top gear: you're wearing the best set for this."))
	end
	notes:SetText(table.concat(lines, "\n"))
	AUI.RenderAction()
	AUI.RenderPane()
	-- simulation bar
	local st = {}
	if sim.skill > 0 then table.insert(st, "+" .. sim.skill .. " skill") end
	if sim.plan then table.insert(st, "plan for " .. (sim.plan.label or "?") .. " (" .. (sim.plan.budget or 0) .. " points)") end
	panel.simText:SetText(T.Color("accent", "Simulate: ") .. (#st > 0 and table.concat(st, ", ") or T.Color("muted", "off")))
	if result.sim and live and live.best and result.best and live.best.profit and result.best.profit then
		local d = result.best.profit - live.best.profit
		panel.status:SetText("vs now: " .. T.Color(d >= 0 and "ok" or "bad", (d >= 0 and "+" or "") .. AuctionIQ.FormatMoney(d)) .. " a craft")
	else
		panel.status:SetText("")
	end
	return out
end

local function pctText(x) return string.format("%d%%", math.floor(x * 100 + 0.5)) end

--- The decision summary at the top of the notes: the craft to make and its profit, its break-even
--- sale price against the estimate, the downside scenario and what the sales estimate rests on, then
--- what Concentration adds over it and how many crafts your points cover. Units on every number.
function AUI.SummaryLines(result)
	local T, M, Dc = AuctionIQ.Theme, AuctionIQ.FormatMoney, AuctionIQ.Decide
	local mut = function(t) return T.Color("muted", t) end
	local lines = {}
	local b, c = result.best, result.bestConc
	if b then
		local roc = b.profit and b.cost and b.cost > 0 and b.profit / b.cost
		table.insert(lines, T.Color("accent", string.format("Craft Q%d: ", b.quality)) .. money(b.profit) .. " expected profit per craft"
			.. (roc and mut("  (return on cost " .. pctText(roc) .. ")") or ""))
		local be = b.breakEven
		if be then
			local cushion = be.cushion >= 0 and mut(string.format(": the price can fall %s before it loses", pctText(be.cushion)))
				or T.Color("bad", ": already below break-even")
			table.insert(lines, "  Break-even " .. M(be.price) .. mut(" per item, estimated sale price ") .. M(be.estimate) .. mut(" per item") .. cushion)
		end
		local parts = Dc and Dc.RowParts(result, b)
		if parts then
			local sc = Dc.Scenario()
			local down = Dc.Reprice(parts, sc.reagents, sc.price)
			local basis = Dc.EvidenceText(Dc.Evidence(b.item)).basis
			table.insert(lines, "  Downside " .. money(down) .. mut(string.format(" per craft if reagents rise %s and the price falls %s", pctText(sc.reagents), pctText(sc.price)))
				.. mut("; sell rate: " .. basis))
		end
		local cs = AuctionIQ.Advisor.CraftOrSell(result, b)
		if cs and cs.gain < 0 then
			table.insert(lines, T.Color("bad", "  Sell the reagents instead: ") .. M(cs.sell) .. mut(" for yours beats crafting by ") .. M(-cs.gain))
		end
		table.insert(lines, mut("  Use ") .. AuctionIQ.Advisor.PicksText(result, b.picks, b.finishing))
	elseif result.order then
		table.insert(lines, T.Color("bad", "No reagents reach the quality this order asks for without Concentration."))
	end
	if c then
		local g = c.gain
		local head = T.Color("accent", string.format("Concentration Q%d: ", c.quality))
		if g and b then
			head = head .. money(g.gain) .. " more per craft than the plain craft, " .. money(g.perPoint) .. " per expected point"
		else
			head = head .. money(c.profit) .. " per craft, " .. money(g and g.perPoint or c.perPoint) .. " per expected point"
		end
		table.insert(lines, head .. mut(string.format("  (%d points; %s a point in all)", c.concentration or 0, M(c.perPoint or 0))))
		local f = Dc and Dc.ConcForecastFor(c, concNow())
		if f then table.insert(lines, mut("  " .. Dc.ConcForecastText(f) .. ".")) end
		table.insert(lines, mut("  Use ") .. AuctionIQ.Advisor.PicksText(result, c.picks, c.finishing))
	end
	return lines
end

-- Break-even chart --------------------------------------------------------------------------------

--- The chart's lines: profit per craft for the plain and Concentration crafts as the sale price moves,
--- in steps of the estimated price (factor 1 = the estimate). { lo, hi, ymin, ymax, series = { { label,
--- color, be, estimate, points = { {f, profit} } } } }, or nil when nothing has a price.
function AUI.ChartData(result, steps)
	local Dc = AuctionIQ.Decide
	if not (Dc and result) or result.order then return nil end
	steps = steps or 48
	local series = {}
	local function add(r, label, color)
		local parts = r and Dc.RowParts(result, r)
		if parts and r.price and r.price > 0 then table.insert(series, { r = r, parts = parts, label = label, color = color, be = r.breakEven, estimate = r.price }) end
	end
	if result.best then add(result.best, string.format("Plain Q%d", result.best.quality), "accent") end
	if result.bestConc then add(result.bestConc, string.format("Concentration Q%d", result.bestConc.quality), "ok") end
	if #series == 0 then return nil end
	local lo, hi = 0.5, 1.3
	for _, s in ipairs(series) do if s.be and s.be.factor < lo + 0.1 then lo = math.max(0, s.be.factor - 0.1) end end
	local ymin, ymax = 0, 0
	for _, s in ipairs(series) do
		s.points = {}
		for k = 0, steps do
			local f = lo + (hi - lo) * k / steps
			local y = Dc.ProfitAt(s.parts, s.estimate, f * s.estimate)
			s.points[#s.points + 1] = { f, y }
			ymin, ymax = math.min(ymin, y), math.max(ymax, y)
		end
	end
	if ymax - ymin < 1 then ymax = ymin + 1 end
	return { lo = lo, hi = hi, ymin = ymin, ymax = ymax, series = series }
end

--- The chart's legend lines, for its foot and the tests.
function AUI.ChartLines(data)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local out = {}
	for _, s in ipairs(data and data.series or {}) do
		local be = s.be
		table.insert(out, T.Color(s.color, s.label) .. ": " .. (be and ("breaks even at " .. M(be.price) .. " per item, "
			.. (be.cushion >= 0 and (pctText(be.cushion) .. " under") or (pctText(-be.cushion) .. " over")) .. " the estimate of " .. M(s.estimate))
			or "no break-even price"))
	end
	return out
end

local function chartTexture(chart, i)
	local t = chart.dots[i]
	if not t then
		t = chart:CreateTexture(nil, "ARTWORK")
		chart.dots[i] = t
	end
	return t
end

local function drawChart(chart, data)
	local T = AuctionIQ.Theme
	-- chart.cw / chart.ch: another frame's size (the Craft window's Details view)
	local cw, chh = chart.cw, chart.ch
	if type(cw) ~= "number" then cw = WIDTH end
	if type(chh) ~= "number" then chh = PANE_H end
	local x0, y0, w, h = 70, 18, cw - 70 - 16, chh - 18 - 44
	local n = 0
	local function dot(px, py, sw, sh, color, a)
		n = n + 1
		local t = chartTexture(chart, n)
		local c = T[color] or T.fg or { 1, 1, 1 }
		t:SetColorTexture(c[1], c[2], c[3], a or 1)
		t:ClearAllPoints()
		t:SetPoint("TOPLEFT", chart, "TOPLEFT", math.floor(x0 + px + 0.5), -math.floor(y0 + py + 0.5)) -- whole pixels
		t:SetSize(sw, sh)
		t:Show()
	end
	local function X(f) return (f - data.lo) / (data.hi - data.lo) * w end
	local function Y(v) return (data.ymax - v) / (data.ymax - data.ymin) * h end
	dot(0, Y(0), w, 1, "muted", 0.6)                 -- zero profit
	dot(X(1), 0, 1, h, "muted", 0.6)                 -- the estimate
	for _, s in ipairs(data.series) do
		for _, p in ipairs(s.points) do dot(X(p[1]) - 1, Y(p[2]) - 1, 3, 3, s.color) end
		if s.be and s.be.factor >= data.lo and s.be.factor <= data.hi then dot(X(s.be.factor) - 3, Y(0) - 3, 7, 7, "bad") end
	end
	for i = n + 1, #chart.dots do chart.dots[i]:Hide() end
	local L, M = chart.labels, AuctionIQ.FormatMoney
	local function label(i, text, x, y, wd, just)
		local fs = L[i]
		fs:ClearAllPoints()
		fs:SetPoint("TOPLEFT", chart, "TOPLEFT", math.floor(x + 0.5), math.floor(y + 0.5))
		fs:SetWidth(math.floor(wd + 0.5))
		fs:SetJustifyH(just or "LEFT")
		fs:SetText(T.Color("muted", text))
		fs:Show()
	end
	label(1, M(data.ymax), 4, -y0, x0 - 8, "RIGHT")
	label(2, M(data.ymin), 4, -(y0 + h - 10), x0 - 8, "RIGHT")
	label(3, pctText(data.lo), x0, -(y0 + h + 2), 60)
	label(4, "estimate", x0 + X(1) - 30, -(y0 + h + 2), 60, "CENTER")
	label(5, pctText(data.hi), x0 + w - 60, -(y0 + h + 2), 60, "RIGHT")
	for i = 6, #L do L[i]:Hide() end
	-- hover, as the Dashboard's gold chart: a line at the nearest price step, a dot on each series
	-- and a tooltip with the price and what each craft makes there
	chart.plot = { x0 = x0, y0 = y0, w = w, h = h, data = data, X = X, Y = Y }
	if not rawget(chart, "hover") then
		local hv = CreateFrame("Frame", nil, chart)
		hv:SetAllPoints()
		hv:EnableMouse(true)
		chart.vline = chart:CreateTexture(nil, "OVERLAY")
		chart.vline:SetColorTexture(T.muted[1], T.muted[2], T.muted[3], 0.5)
		chart.vline:Hide()
		chart.marks = {}
		hv:SetScript("OnEnter", function(self)
			self:SetScript("OnUpdate", function(f)
				local left = f.GetLeft and f:GetLeft()
				if not left or not GetCursorPosition then return end
				AUI.ChartHover(chart, GetCursorPosition() / (f:GetEffectiveScale() or 1) - left)
			end)
		end)
		hv:SetScript("OnLeave", function(self)
			self:SetScript("OnUpdate", nil)
			chart.vline:Hide()
			for _, m in ipairs(chart.marks) do m:Hide() end
			chart.hoverIndex = nil
			GameTooltip:Hide()
		end)
		chart.hover = hv
	end
	chart.hoverIndex = nil
end

AUI.DrawChart = drawChart

--- The break-even chart's hover at x (pixels from the chart's left): the nearest price step, marked
--- on the chart, and the tooltip's lines: the price against the estimate and each craft's profit
--- there. Returns the lines, for tests.
function AUI.ChartHover(chart, x)
	local pl = chart and chart.plot
	local data = pl and pl.data
	local s1 = data and data.series[1]
	if not (s1 and s1.points[1]) then return nil end
	local best, bestD
	for i, p in ipairs(s1.points) do
		local d = math.abs(pl.x0 + pl.X(p[1]) - x)
		if not bestD or d < bestD then best, bestD = i, d end
	end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local f = s1.points[best][1]
	local lines = { { string.format("Sale price at %s of the estimate", pctText(f)), "" } }
	for k, s in ipairs(data.series) do
		local p = s.points[best]
		local y = p and p[2] or 0
		table.insert(lines, { T.Color(s.color, s.label) .. T.Color("muted", "  sells for " .. M(math.floor(f * s.estimate + 0.5)) .. " each"), "" })
		table.insert(lines, { "  Profit a craft", T.Color(y >= 0 and "ok" or "bad", (y < 0 and "-" or "") .. M(math.abs(math.floor(y + 0.5)))) })
		if s.be then table.insert(lines, { "  Breaks even at", M(s.be.price) .. " each", "muted", "fg" }) end
		if chart.vline and p then
			local m = chart.marks[k]
			if not m then m = chart:CreateTexture(nil, "OVERLAY"); chart.marks[k] = m end
			local c = T[s.color] or T.fg
			m:SetColorTexture(c[1], c[2], c[3], 1)
			m:ClearAllPoints()
			m:SetPoint("TOPLEFT", chart, "TOPLEFT", math.floor(pl.x0 + pl.X(f) + 0.5) - 3, -math.floor(pl.y0 + pl.Y(y) + 0.5) + 3)
			m:SetSize(7, 7)
			m:Show()
		end
	end
	if chart.vline and chart.hoverIndex ~= best then
		chart.hoverIndex = best
		chart.vline:ClearAllPoints()
		chart.vline:SetPoint("TOPLEFT", chart, "TOPLEFT", math.floor(pl.x0 + pl.X(f) + 0.5), -pl.y0)
		chart.vline:SetSize(1, math.floor(pl.h + 0.5))
		chart.vline:Show()
		AuctionIQ.Window.Tooltip(chart.hover or chart, lines)
	end
	return lines
end

-- Batch analysis ----------------------------------------------------------------------------------

-- The row the batch analysis is for: the selected one, made as you can make it now.
local function batchRow()
	local r = AUI.SelectedRow()
	if r and shown and shown.sim then
		for _, lr in ipairs(live and live.rows or {}) do
			if lr.quality == r.quality and (lr.concentration ~= nil) == (r.concentration ~= nil) then return live, lr end
		end
		return nil
	end
	return shown, r
end

--- The batch inputs and Suggest's batch for a craft, without the simulation (that runs only when
--- the batch pane asks for it): { inputs, suggest }, kept per craft.
local suggestCache = {}
function AUI.SuggestFor(result, r)
	if not (result and r and AuctionIQ.Decide) or result.order then return nil end
	local key = table.concat({ result.recipeID or 0, r.quality, r.concentration and "c" or "", math.floor(r.cost or 0), math.floor(r.price or 0) }, ":")
	local hit = suggestCache[key]
	if hit then return hit end
	local Dc = AuctionIQ.Decide
	local inp = Dc.BatchInputs(result, r)
	if not inp then return nil end
	local cf = r.concentration and Dc.ConcForecastFor(r, concNow())
	hit = { inputs = inp, suggest = Dc.Suggest(inp, { gain = r.concentration and r.gain or nil, concCrafts = cf and cf.now or nil }) }
	suggestCache[key] = hit
	return hit
end

--- Batch outcomes for the selected craft (run once per row and kept): result, row, inputs, outcomes.
function AUI.BatchFor(result, r)
	if not (result and r and AuctionIQ.Decide) or result.order then return nil end
	local key = table.concat({ result.recipeID or 0, r.quality, r.concentration and "c" or "", math.floor(r.cost or 0), math.floor(r.price or 0) }, ":")
	local hit = batchCache[key]
	if hit then return hit end
	local Dc = AuctionIQ.Decide
	local s = AUI.SuggestFor(result, r)
	if not s then return nil end
	local inp, sug = s.inputs, s.suggest
	-- how many to make, then the simulation for half that, that and double it (10, 30 and 100 without one)
	local sizes
	if sug and sug.n > 0 then
		sizes = {}
		local seen = {}
		for _, n in ipairs({ math.max(1, math.floor(sug.n / 2 + 0.5)), sug.n, sug.n * 2 }) do
			if not seen[n] then seen[n] = true; sizes[#sizes + 1] = n end
		end
	end
	local out = { inputs = inp, suggest = sug, sizes = Dc.Batch(inp, sizes and { sizes = sizes } or nil) }
	batchCache[key] = out
	return out
end

--- The quantity decision for the selected craft (Decide.Quantity): can make, can afford, the
--- suggestion and the sizes to explore, with selQty as your own. Kept per craft, gold and quantity.
local qtyCache = {}
function AUI.QuantityFor(result, r)
	local b = AUI.SuggestFor(result, r)
	if not b then return nil end
	local gold = GetMoney and GetMoney() or nil
	local held = b.inputs.have and b.inputs.item and b.inputs.have(b.inputs.item) or 0
	local key = table.concat({ result.recipeID or 0, r.quality, r.concentration and "c" or "", math.floor(r.cost or 0), math.floor(r.price or 0),
		tostring(gold), held, selQty, r.max or "" }, ":")
	local hit = qtyCache[key]
	if hit then return hit end
	hit = AuctionIQ.Decide.Quantity(b.inputs, { canMake = r.max, gold = gold, held = held, suggest = b.suggest, custom = selQty })
	qtyCache = { [key] = hit } -- one craft at a time: the card shows one
	return hit
end

--- The quantity hover, in the four layers: what's observed, the analysis (each size's week), the
--- suggestion with its assumptions and what would change it, and how to go your own way.
function AUI.QuantityTip(q)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local mut = function(t) return T.Color("muted", t) end
	local tip = { { "How many" } }
	if not q then tip[2] = { mut("Needs a sale price and the reagents' prices.") }; return tip end
	local function n(x) return x and tostring(x) or mut("?") end
	tip[#tip + 1] = { T.Color("accent", "What AuctionIQ sees") }
	tip[#tip + 1] = { "  You can make now", n(q.canMake) }
	tip[#tip + 1] = { "  Your gold buys reagents for", q.canAfford and (q.canAfford >= 999 and "999+" or tostring(q.canAfford)) or mut("?") }
	tip[#tip + 1] = { "  You hold", tostring(q.held) .. (q.cover and mut(string.format("  about %s of sales", AuctionIQ.Decide.DaysText(q.cover))) or "") }
	if q.demand then tip[#tip + 1] = { mut("  Sales: " .. AuctionIQ.Demand.Text(q.demand)) } end
	tip[#tip + 1] = { T.Color("accent", "Your week at each size") .. mut("  (modeled)") }
	tip[#tip + 1] = { mut("  crafts: net expected · left after a week, slow / expected"), "" }
	for _, e in ipairs(q.explore or {}) do
		tip[#tip + 1] = { string.format("  %d%s", e.n, e.custom and " (yours)" or ""),
			M(e.expected.net) .. mut(string.format("  ·  %d / %d left", math.floor(e.slow.left + 0.5), math.floor(e.expected.left + 0.5))) }
	end
	tip[#tip + 1] = { T.Color("accent", "Suggested") .. mut(string.format("  (evidence: %s)", q.strength)) }
	tip[#tip + 1] = { "  " .. q.text }
	for _, a in ipairs(q.assumptions or {}) do tip[#tip + 1] = { mut("  Assumes " .. a:sub(1, 1):lower() .. a:sub(2)) } end
	if q.changes then tip[#tip + 1] = { mut("  Would change with " .. q.changes .. ".") } end
	local t = q.timing
	if t then
		tip[#tip + 1] = { T.Color("accent", "By your next session") .. mut("  (optional)") }
		tip[#tip + 1] = { "  " .. t.text }
		if t.n > 0 then tip[#tip + 1] = { "  Expected profit by then", M(t.profit) } end
		tip[#tip + 1] = { mut(string.format("  A unit left over costs %s until then (gold tied up%s); one more is worth making while its chance of selling by then is over %d%%.",
			M(t.hold), (t.decline or 0) > 0 and ", and the price falling" or "", math.floor((t.ratio or 0) * 100 + 0.5))) }
	end
	tip[#tip + 1] = { mut("Set any number with the stepper and Queue it: the suggestion is optional.") }
	return tip
end

--- Lines for the batch pane: one per batch size, then where the inputs come from.
function AUI.BatchLines(b)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local out = {}
	if not b then return out end
	local st = AuctionIQ.Decide.SuggestText(b.suggest)
	if st then
		table.insert(out, st)
		if b.suggest.n > 0 then table.insert(out, b.suggest.why) end
	end
	for _, s in ipairs(b.sizes or {}) do
		table.insert(out, string.format("%d crafts: %s chance the week's sales pay back %s of reagents; median cash back %s, net %s; about %d left unsold (%s)",
			s.n, pctText(s.recover), M(s.spend), M(s.cashBack.p50 or 0), M(s.net.p50 or 0), math.floor((s.left or 0) + 0.5), M(s.leftValue or 0)))
	end
	local inp = b.inputs
	local ev = AuctionIQ.Decide.EvidenceText(inp.evidence)
	table.insert(out, string.format("Sales for %d days at %s. Price spread: falls %s or more in 1 run of 10 (Scenarios).",
		AuctionIQ.Decide.HORIZON, (ev.volume:gsub("^Sales: ", "")), pctText(AuctionIQ.Decide.Scenario().price)))
	table.insert(out, "Procs from your stats. Cash counts only what sells; unsold stock is valued apart. " .. ev.rate .. ".")
	return out
end

local function drawBatch(chart, b)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local sizes = b and b.sizes or {}
	local lo, hi = 0, 0
	for _, s in ipairs(sizes) do lo, hi = math.min(lo, s.net.p10 or 0), math.max(hi, s.net.p90 or 0) end
	if hi - lo < 1 then hi = lo + 1 end
	local x0, w = 200, WIDTH - 200 - 150
	local function X(v) return (v - lo) / (hi - lo) * w end
	local n = 0
	local function bar(px, py, sw, sh, color, a)
		n = n + 1
		local t = chartTexture(chart, n)
		local c = T[color] or { 1, 1, 1 }
		t:SetColorTexture(c[1], c[2], c[3], a or 1)
		t:ClearAllPoints()
		t:SetPoint("TOPLEFT", chart, "TOPLEFT", math.floor(x0 + px + 0.5), math.floor(py + 0.5)) -- whole pixels
		t:SetSize(math.max(1, math.floor(sw + 0.5)), math.floor(sh + 0.5))
		t:Show()
	end
	local L = chart.labels
	for i, s in ipairs(sizes) do
		local y = -16 - (i - 1) * 20
		bar(X(s.net.p10), y - 3, X(s.net.p90) - X(s.net.p10), 10, (s.net.p50 or 0) >= 0 and "ok" or "bad", 0.45)
		bar(X(s.net.p50) - 1, y - 1, 3, 14, "fg")
		local l = L[i * 2 - 1]
		l:ClearAllPoints(); l:SetPoint("TOPLEFT", chart, "TOPLEFT", 12, y); l:SetWidth(184); l:SetJustifyH("LEFT")
		local mark = b.suggest and b.suggest.n == s.n and T.Color("accent", "> ") or ""
		l:SetText(mark .. string.format("%d crafts  ", s.n) .. T.Color(s.recover >= 0.8 and "ok" or s.recover >= 0.5 and "fg" or "bad", pctText(s.recover)) .. T.Color("muted", " pay back"))
		l:Show()
		local r = L[i * 2]
		r:ClearAllPoints(); r:SetPoint("TOPLEFT", chart, "TOPLEFT", WIDTH - 146, y); r:SetWidth(134); r:SetJustifyH("RIGHT")
		r:SetText(money(s.net.p50) .. T.Color("muted", string.format(", %d left", math.floor((s.left or 0) + 0.5))))
		r:Show()
	end
	if #sizes > 0 then bar(X(0), -14, 1, #sizes * 20, "muted", 0.8) end -- where the batch breaks even
	for i = n + 1, #chart.dots do chart.dots[i]:Hide() end
	for i = #sizes * 2 + 1, #L do L[i]:Hide() end
end

--- Show the notes, the break-even chart ("chart") or the batch analysis ("batch") under the rows.
function AUI.SetPane(p)
	pane = (p == "chart" or p == "batch") and p or "notes"
	AUI.RenderPane()
	return pane
end

--- The panel frame, for the tests.
function AUI.Frame() return panel end
--- The pane's title as shown, for the tests.
function AUI.PaneTitle() return panel and panel.chart and panel.chart.title:GetText() or "" end

--- Draw the area under the rows for the pane that's on. Returns its text lines, for the tests.
function AUI.RenderPane()
	if not panel or not panel.chart then return {} end
	local chart, T = panel.chart, AuctionIQ.Theme
	local function setOn(b, on)
		if not b then return end
		T.SetTab(b, on)
	end
	setOn(panel.notesBtn, pane == "notes"); setOn(panel.chartBtn, pane == "chart"); setOn(panel.batchBtn, pane == "batch")
	local lines = {}
	if pane == "notes" or not shown then
		chart:Hide(); notes:Show()
		return lines
	end
	notes:Hide(); chart:Show()
	if pane == "chart" then
		local data = AUI.ChartData(shown)
		if not data then
			chart.title:SetText(T.Color("muted", shown.order and "An order pays a set commission: there's no sale price to break even on." or "No sale price for this recipe."))
			chart.foot:SetText("")
			drawBatch(chart, nil)
			return lines
		end
		chart.title:SetText(T.Color("accent", "Break-even") .. T.Color("muted", "  profit per craft (up) against the sale price, as a share of the estimate (across)"))
		lines = AUI.ChartLines(data)
		chart.foot:SetText(table.concat(lines, "   "))
		drawChart(chart, data)
	else
		local result, r = batchRow()
		local b = AUI.BatchFor(result, r)
		if not b then
			chart.title:SetText(T.Color("muted", (shown and shown.order) and "Orders pay a set commission: there's no batch to sell." or "Select a craft with a sale price to analyze a batch."))
			chart.foot:SetText("")
			drawBatch(chart, nil)
			return lines
		end
		local sg = b.suggest
		chart.title:SetText(sg and sg.n > 0 and (T.Color("accent", "Make " .. sg.n) .. T.Color("muted", string.format(": %s at risk if slow; %d / %d / %d left in a week (slow / expected / fast)",
			AuctionIQ.FormatMoney(sg.scenarios.slow.atRisk), math.floor(sg.scenarios.slow.left + 0.5), math.floor(sg.scenarios.expected.left + 0.5), math.floor(sg.scenarios.fast.left + 0.5))))
			or sg and T.Color("bad", sg.why) or (T.Color("accent", "Batch, " .. AuctionIQ.Decide.HORIZON .. " days") .. T.Color("muted", "  bars: net cash, middle 80% of runs")))
		lines = AUI.BatchLines(b)
		local inp = b.inputs
		chart.foot:SetText(T.Color("muted", string.format("Bars: net cash, middle 80%% of runs. Sales %s a day, price -%s in 1 of 10.",
			inp.daily % 1 == 0 and tostring(inp.daily) or string.format("%.1f", inp.daily), pctText(AuctionIQ.Decide.Scenario().price))))
		drawBatch(chart, b)
	end
	return lines
end

local function rankText(q, tiers)
	if not q then return "" end
	return " " .. AuctionIQ.Window.QualityIcon(q, 14, tiers)
end

--- One line on finishing reagents for the advisor's notes: use the one you have, buy one that pays
--- for itself, or that none is worth it. Each option's gain is per plain craft.
function AUI.FinishingLines(result)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local adv = AuctionIQ.Advisor.FinishingAdvice(result)
	if #adv == 0 or result.order then return {} end
	local name = AuctionIQ.Advisor.ItemName
	local use, buy = nil, nil
	for _, a in ipairs(adv) do
		if a.verdict == "use" and not use then use = a end
		if a.verdict == "buy" and not buy then buy = a end
	end
	local out = {}
	if use then
		table.insert(out, T.Color("accent", "Finishing: ") .. string.format("use your %s (have %d)", name(use.itemID), use.own)
			.. "  " .. T.Color("ok", "+" .. M(use.gain)) .. T.Color("muted", " a craft, " .. use.effect))
	end
	if buy and (not use or buy.boughtGain > use.gain) then
		table.insert(out, T.Color("accent", use and "Or buy: " or "Finishing: ") .. string.format("buy %s at %s", name(buy.itemID), M(buy.buy))
			.. "  " .. T.Color("ok", "+" .. M(buy.boughtGain)) .. T.Color("muted", " a craft, " .. buy.effect))
	end
	if #out == 0 then
		table.insert(out, T.Color("muted", "Finishing: none pays for itself here"
			.. (adv[1].own > 0 and string.format(" (best you have: %s)", name(adv[1].itemID)) or "") .. "."))
	end
	return out
end

--- The expected-value steps for one unit (Expect.Value's detail): cut, deposits, carrying.
function AUI.ExpectLines(d)
	local out = {}
	if not d or not d.gross then return out end
	local M, mut = AuctionIQ.FormatMoney, function(t) return AuctionIQ.Theme.Color("muted", t) end
	table.insert(out, { "After 5% auction cut", M(d.gross) })
	if d.p then
		local b = d.belief
		table.insert(out, { string.format("Sells %d%% of posts", math.floor(d.p * 100 + 0.5))
			.. mut(b and b.n > 0 and string.format("  your %d day%s of posts + region", math.floor(b.n + 0.5), math.floor(b.n + 0.5) == 1 and "" or "s") or "  region rate"), "" })
		if d.deposits >= 1 then table.insert(out, { "  Deposits lost to expiries", "-" .. M(d.deposits) }) end
		table.insert(out, { string.format("  Gold tied up %.1f days at %s%%/day", d.days, tostring(AuctionIQ.Expect.Setting("carry") * 100)), "-" .. M(d.carry) })
		table.insert(out, { "Expected each", M(d.gross - d.deposits - d.carry) })
	end
	return out
end

--- A reagent's buy-now cost for the units a craft needs, when AH listings have been seen and it
--- differs from the estimate: { { label, money } } (empty otherwise). c: an Advisor.CostLines entry.
function AUI.BuyNowLines(c)
	local out = {}
	if not (c and c.id and not c.finishing and AuctionIQ.Depth) then return out end
	local d = AuctionIQ.Depth.Cost(c.id, c.n)
	if not d or d.source == "aiqbuy" then return out end
	local from = d.source == "ah" and ("AH search " .. AuctionIQ.Scans.Age(d.age) .. (d.age and d.age >= 60 and " ago" or ""))
		or ("AH scan " .. AuctionIQ.Scans.Age(d.age) .. " old")
	local mut = function(t) return AuctionIQ.Theme.Color("muted", t) end
	-- priced from the listings already (as the shopping list does): say where from
	if c.listed then
		table.insert(out, { mut("   priced from your " .. from), "" })
		if (d.short or 0) > 0 then table.insert(out, { AuctionIQ.Theme.Color("bad", "   only " .. (c.n - d.short) .. " listed"), "" }) end
		return out
	end
	local unit = math.floor(d.unit + 0.5)
	if c.unit and math.abs(unit - c.unit) < 0.005 * c.unit then return out end
	table.insert(out, { mut("   buy now, " .. from), mut(AuctionIQ.FormatMoney(unit) .. " ea  " .. AuctionIQ.FormatMoney(d.cost)) })
	if (d.short or 0) > 0 then table.insert(out, { AuctionIQ.Theme.Color("bad", "   only " .. (c.n - d.short) .. " listed"), "" }) end
	return out
end

--- A row's bought reagents totalled on each costing basis (Prices.ReagentCost), the one in use
--- marked: { { label, money } }. Reagents you craft and finishing reagents count as they are in the row.
function AUI.BasisLines(result, r)
	local out = {}
	local P, M, T = AuctionIQ.Prices, AuctionIQ.FormatMoney, AuctionIQ.Theme
	if not (P and P.ReagentCost) then return out end
	local cur = P.CostBasis()
	local totals, missing, fell = {}, {}, {}
	for _, b in ipairs(P.BASES) do totals[b], missing[b], fell[b] = 0, false, 0 end
	for _, c in ipairs(AuctionIQ.Advisor.CostLines(result, r.picks, r.finishing)) do
		for _, b in ipairs(P.BASES) do
			local each, from
			if c.finishing or c.crafted or not c.id then each, from = c.unit, b
			elseif b == "held" then
				-- what you hold at what you paid (today's price if you never bought it), the rest at today's
				local buy = P.ReagentCost(c.id, "replacement")
				local own = math.min(c.n, P.Held and P.Held(c.id) or 0)
				local v = own > 0 and P.Get("aiqvalue", "i:" .. c.id) or nil
				local sell = v and v * AuctionIQ.AH_CUT
				if buy or (own == c.n and sell) then
					each, from = (own * (sell or buy or 0) + (c.n - own) * (buy or 0)) / c.n, (own > 0 and not sell) and "replacement" or b
				end
			else each, from = P.ReagentCost(c.id, b) end
			if not each then missing[b] = true
			else
				totals[b] = totals[b] + each * c.n
				if from ~= b then fell[b] = fell[b] + 1 end
			end
		end
	end
	table.insert(out, { T.Color("accent", "Costing basis") .. T.Color("muted", "  /aiq basis to change"), "" })
	local why = { held = "  yours at what they'd sell for", replacement = "  to buy them again today", tsm = "  as TSM's Crafting settings cost them", paid = "  what your last buys cost" }
	for _, b in ipairs(P.BASES) do
		local label = "   " .. P.BASIS_NAMES[b] .. (b == cur and T.Color("ok", "  in use") or T.Color("muted", why[b]))
		if fell[b] > 0 then label = label .. T.Color("muted", string.format("  (%d at replacement)", fell[b])) end
		table.insert(out, { label, missing[b] and T.Color("muted", "none") or M(math.floor(totals[b] + 0.5)) })
	end
	return out
end

--- What the item's posting operation would do, next to the market estimate (price): its min,
--- normal and max and where it would post against the freshest listings, or that it wouldn't.
function AUI.PostingLines(item, level, price)
	local out = {}
	local pc = item and AuctionIQ.Auction and AuctionIQ.Auction.PostCheck and AuctionIQ.Auction.PostCheck(item, level)
	if not pc then return out end
	local M, T = AuctionIQ.FormatMoney, AuctionIQ.Theme
	table.insert(out, { T.Color("accent", "Posting") .. T.Color("muted", "  " .. tostring(pc.op or "no operation")), "" })
	table.insert(out, { "   Min / normal / max", string.format("%s / %s / %s", pc.min and M(pc.min) or "-", pc.normal and M(pc.normal) or "-", pc.max and M(pc.max) or "-") })
	local from = pc.source == "ah" and ("your AH search " .. AuctionIQ.Scans.Age(pc.age) .. " ago")
		or pc.source == "scan" and ("your last AH scan, " .. AuctionIQ.Scans.Age(pc.age) .. " old") or "no AH listings seen"
	if pc.cheapest then table.insert(out, { "   Cheapest listed" .. T.Color("muted", "  " .. from), M(pc.cheapest) })
	else table.insert(out, { T.Color("muted", "   " .. from), "" }) end
	if pc.action == "post" then
		table.insert(out, { "   Would post at" .. T.Color("muted", "  " .. (pc.why or "")), M(pc.price) })
		if price and pc.price and pc.price < price * 0.95 then
			table.insert(out, { T.Color("bad", "   Posts under the market estimate: profit is likely lower"), "" })
		end
	else
		table.insert(out, { T.Color("bad", "   Would not post: " .. (pc.why or "")), "" })
		table.insert(out, { T.Color("bad", "   The profit above assumes a sale the operation won't make now"), "" })
	end
	return out
end

--- Replacement cost (today's prices: should I craft another?) against paid cost (your purchases:
--- what did the last batch likely cost?), per item made, and how much of the paid figure is from
--- known purchases. Empty without TradeSkillMaster's accounting or for an order.
function AUI.PaidLines(result, r)
	local out = {}
	if result.order or not (AuctionIQ.Ledger and AuctionIQ.Ledger.Available() and AuctionIQ.Scan and AuctionIQ.Scan.Accounts) then return out end
	local ok, acc = pcall(AuctionIQ.Scan.Accounts, result, r)
	if not ok or not acc then return out end
	local now = AuctionIQ.Scan.CraftEach(r, result.made)
	local paid, share = AuctionIQ.Ledger.CostAtPaid(acc, AuctionIQ.Ledger.Paid())
	if not now or not paid then return out end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	table.insert(out, { T.Color("accent", "Cost per item made") .. T.Color("muted", "  after Resourcefulness and Multicraft"), "" })
	table.insert(out, { "   Replacement, today's prices" .. T.Color("muted", "  craft another batch?"), M(now) })
	table.insert(out, { "   At what you paid" .. T.Color("muted", "  what this batch cost you"), M(paid) })
	table.insert(out, { T.Color("muted", string.format("   %s from your purchases (30 days), the rest at today's prices", pctText(share))), "" })
	return out
end

--- Lines for a row's hover breakdown: col 3 reagents, col 4 profit. Also used by the tests.
function AUI.BreakdownLines(result, r, col)
	local lines = {}
	local function add(l, rt) table.insert(lines, { l, rt }) end
	local B = AuctionIQ.Window.Book
	local function put(l) table.insert(lines, l) end
	if col == 3 then
		put(B.Head("Reagents", AuctionIQ.Theme.Color("muted", "estimated cost")))
		local live
		for _, c in ipairs(AuctionIQ.Advisor.CostLines(result, r.picks, r.finishing)) do
			local label = string.format("%dx %s%s", c.n, c.name, rankText(c.rank, c.tiers)) .. (c.unit and AuctionIQ.Theme.Color("muted", " @ " .. AuctionIQ.FormatMoney(c.unit)) or "")
				.. (c.crafted and AuctionIQ.Theme.Color("muted", "  cost to craft") or "")
			put(c.total and B.Line(label, -c.total, true) or B.Text(label, AuctionIQ.Theme.Color("bad", "no price"), "bad"))
			for _, t in ipairs(AuctionIQ.Advisor.HeldText(c)) do put(t) end
			-- what buying them really costs, from AH listings you've seen (walking up the book)
			for _, l in ipairs(AUI.BuyNowLines(c)) do put({ "   " .. l[1], l[2], "muted", "muted" }); live = true end
		end
		put(B.Total("Total", -(r.cost or 0)))
		-- the same reagents on each costing basis: they answer different questions
		for _, l in ipairs(AUI.BasisLines(result, r)) do put(l[2] == "" and B.Head(l[1]) or B.Sub(l[1], l[2])) end
		if live then put(B.Note("Buy now: the listings you've seen for that many, which is what you'd pay.")) end
		put(B.Note("Opportunity cost: what yours would bring at the sell price, after the 5% cut."))
		-- two questions, two costs: restocking today against what the reagents you hold cost you
		for _, l in ipairs(AUI.PaidLines(result, r)) do put(l[2] == "" and { l[1], "" } or B.Sub(l[1], l[2])) end
		if result.order and next(result.order.providedSlots or {}) then put(B.Note("The customer provides the rest.")) end
	elseif col == 4 then
		local name = C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(r.item) or ("item " .. tostring(r.item))
		add(AuctionIQ.Theme.Color("accent", name) .. rankText(r.quality, result.model and result.model.maxQ))
		for _, src in ipairs(AuctionIQ.Advisor.PriceSources(r.item)) do
			local v = src.value
			local text = not v and AuctionIQ.Theme.Color("muted", "none")
				or src.kind == "rate" and string.format("%.0f%%", v <= 1 and v * 100 or v / 10) -- TSM gives 0-1 or x1000
				or src.kind == "count" and string.format(v % 1 == 0 and "%d" or "%.1f", v)
				or AuctionIQ.FormatMoney(v)
			add("   " .. src.label, text)
		end
		local vals = AuctionIQ.Prices.Values(r.item)
		if vals.realized then add(string.format("   RZ  Realized, your %d sales", vals.n), AuctionIQ.FormatMoney(vals.realized)) end
		add("Market estimate (aiqvalue)", AuctionIQ.FormatMoney(r.price and r.price / (r.shade or 1)))
		if r.shade then
			add(string.format("Your record: x%.2f", r.shade) .. AuctionIQ.Theme.Color("muted", "  " .. (r.shadeWhy or "")), AuctionIQ.FormatMoney(r.price))
		end
		for _, l in ipairs(AUI.ExpectLines(r.ev)) do add(l[1], l[2]) end
		if (result.made or 1) ~= 1 then add(string.format("x %.1f made", result.made), AuctionIQ.FormatMoney(r.value)) end
		-- the operation that would post it decides separately from the estimate: show both
		if not result.order then
			local key = result.model and result.model.outputKeys and result.model.outputKeys[r.quality]
			local level = key and tonumber(tostring(key):match("::i(%d+)"))
			for _, l in ipairs(AUI.PostingLines(r.item, level, r.price)) do add(l[1], l[2]) end
		end
	elseif col == 5 then
		put(B.Head("Revenue", AuctionIQ.Theme.Color("muted", "average per craft")))
		put(B.Line(result.order and "Commission and rewards" or "Expected sale value", r.value))
		local pp = r.parts
		if pp and pp.mc > 0 and not result.order then
			put(B.Line(string.format("Multicraft  %d%% x %.1f more", math.floor(pp.mc * 100 + 0.5), pp.extraItems), pp.mcGold))
		end
		put(B.Head("Costs"))
		put(B.Line("Reagents", -(r.cost or 0), true))
		if pp and pp.res > 0 then
			put(B.Line(string.format("Resourcefulness  %d%% saves %s", math.floor(pp.res * 100 + 0.5), AuctionIQ.FormatMoney(pp.saved)), pp.resGold))
		end
		if r.oldValue then put(B.Line("The item you recraft", -r.oldValue, true)) end
		put(B.Total("Profit", r.profit))
		for _, l in ipairs(AuctionIQ.Advisor.CraftOrSellLines(result, r)) do put(l) end
		if r.profit and r.cost and r.cost > 0 then put(B.Text("Return on cost" .. AuctionIQ.Theme.Color("muted", "  profit / reagents"), string.format("%d%%", math.floor(r.profit / r.cost * 100 + 0.5)))) end
		-- margin: profit over what the craft brings in (proceeds, Multicraft's extras included)
		local proceeds = r.value and r.parts and (r.value + (r.parts.mcGold or 0))
		if r.profit and proceeds and proceeds > 0 and not result.order then
			put(B.Text("Margin" .. AuctionIQ.Theme.Color("muted", "  profit / proceeds"), string.format("%d%%", math.floor(r.profit / proceeds * 100 + 0.5))))
		end
		if r.breakEven then
			put(B.Text("Break-even sale price", AuctionIQ.FormatMoney(r.breakEven.price) .. " per item"))
			add(AuctionIQ.Theme.Color("muted", string.format("  estimate %s per item; can fall %s", AuctionIQ.FormatMoney(r.breakEven.estimate),
				pctText(math.max(0, r.breakEven.cushion)))), "")
		end
		if r.concentration then
			local g = r.gain
			if g then
				add(string.format("Concentration %d points", r.concentration), "")
				add("  Over the best plain craft" .. AuctionIQ.Theme.Color("muted", g.plain > 0 and "" or "  (none pays, so over not crafting)"), money(g.gain) .. " per craft")
				add("  Extra per expected point", money(g.perPoint))
				add(AuctionIQ.Theme.Color("muted", "  Whole profit per point (as CraftSim)"), money(r.perPoint))
			else
				add(string.format("Concentration %d points", r.concentration), money(r.perPoint) .. " per point")
			end
			if (r.ingenuity or 0) > 0 then
				add(string.format("  Ingenuity %d%%, %.0f points on average", math.floor(r.ingenuity * 100 + 0.5), r.avgConcentration or r.concentration), "")
			end
		end
		if result.sim and live then
			for _, lr in ipairs(live.rows) do
				if lr.quality == r.quality and (lr.concentration ~= nil) == (r.concentration ~= nil) and lr.profit and r.profit then
					add(AuctionIQ.Theme.Color("muted", "Now, without the simulation"), money(lr.profit))
					break
				end
			end
		end
	else
		local max, have = AuctionIQ.Advisor.MaxCraftable(result, r, concNow())
		add(AuctionIQ.Theme.Color("accent", "Can craft " .. max) .. AuctionIQ.Theme.Color("muted", "  bags, banks and warband bank"))
		for _, h in ipairs(have) do
			local ok = h.have >= h.need
			add(h.name .. rankText(h.rank, h.tiers), AuctionIQ.Theme.Color(ok and "fg" or "bad", string.format("%d have, %d each", h.have, h.need)))
		end
		if r.concentration then
			add("Concentration", string.format("%s have, %d each", tostring(concNow() or "?"), r.concentration))
		end
	end
	return lines
end

--- The hover column (cost, proceeds, profit, max) under the cursor on a row's frame, or nil.
function AUI.ColumnAt(frame)
	local left = frame.GetLeft and frame:GetLeft()
	if not left or not GetCursorPosition then return nil end
	local x = GetCursorPosition() / (frame:GetEffectiveScale() or 1) - left
	for _, col in ipairs(HOVER) do
		local c = COLS[col]
		if x >= 6 + c[2] and x <= 6 + c[2] + c[3] then return col end
	end
end

function AUI.ShowBreakdown(owner, i, col)
	local r = shown and shown.rows[i]
	if not r then return end
	AuctionIQ.Window.Tooltip(owner, AUI.BreakdownLines(shown, r, col))
end

--- Update the advisor for a recipe (or the one on screen). It comes to the front unless another tab
--- is open: then it updates quietly, ready for when you click its tab.
function AUI.Show(recipeID, force)
	-- the old Advisor window's X turned the advisor off for good; under the two windows that would
	-- keep the Craft window from opening, so clear it once when the two windows first load
	if AuctionIQ.db and not settings().twoWindows then settings().twoWindows = true; settings().hide = nil end
	if not AuctionIQ.db or (settings().hide and not force) or not ownProfession() then
		if panel then panel:Hide() end
		return
	end
	if recipeID and recipeID ~= current and not (order and order.spellID == recipeID) then order = nil end
	current = recipeID or current
	if not panel then build() end
	AUI.Place()
	if current then
		local ok, result, reason = pcall(AUI.Compute, current)
		if ok then
			AUI.Render(result, reason)
		else
			AUI.Render(nil, "Couldn't work this recipe out.")
			if AuctionIQ.debugErrors ~= false then AuctionIQ.Print("advisor error (please send this): " .. tostring(result)) end
		end
	else
		AUI.Render(nil)
	end
	if settings().classic then
		if force or not AuctionIQ.Window.Busy("advisor") then panel:Show() end
	else
		-- two windows, Craft and Queue: the recipe shows in the Craft window's card
		panel:Hide()
		if AuctionIQ.ScanUI and AuctionIQ.ScanUI.ShowRecipe then AuctionIQ.ScanUI.ShowRecipe(current, force) end
	end
end

--- Is the old standalone Advisor window on (Settings), instead of the Craft window's card?
--- Gold a day explained: profit per craft times how many a day you can expect to sell (Demand.lua).
function AUI.PerDayTip(scan)
	local function mut(t) return AuctionIQ.Theme.Color("muted", t) end
	local t = { { "Gold a day" },
		{ mut("What this recipe could earn in a day if you only sold what the market takes: profit per craft, times the sales a day you can expect.") } }
	local d = scan.item and AuctionIQ.Demand and AuctionIQ.Demand.Estimate(scan.item)
	if d then
		t[#t + 1] = { "Sales a day (" .. AuctionIQ.Demand.SOURCE[d.source] .. ")", AuctionIQ.Demand.Rate(d.units) }
		t[#t + 1] = { mut(AuctionIQ.Demand.Text(d)) }
	end
	if scan.soldPerDay then t[#t + 1] = { "Sold a day, region", string.format(scan.soldPerDay >= 100 and "%.0f" or "%.1f", scan.soldPerDay) } end
	if scan.perPoint then t[#t + 1] = { mut("Concentration crafts count up to what a day's refill (about 250 points) pays for.") } end
	t[#t + 1] = { mut("Use it to compare recipes: a big profit that sells once a week earns less than a small one that sells all day.") }
	return t
end

function AUI.Classic() return settings().classic == true end

--- The Advisor tab: bring it to the front (turning it back on if it was closed).
function AUI.Open()
	if not AuctionIQ.OpenProfessionID() and not current then
		AuctionIQ.Print("open a profession to see the Crafting Advisor.")
		return
	end
	settings().hide = false
	AUI.Show(nil, true)
end

--- The simulated stat change for a recipe, or nil when the simulation is off.
function AUI.SimDelta(recipeID)
	if sim.skill == 0 and not sim.plan then return nil end
	local d = AuctionIQ.Stats.New()
	d.skill = sim.skill
	local prof = AuctionIQ.OpenProfessionID()
	if sim.plan and sim.plan.ranks and prof == sim.plan.prof then
		local tree = AuctionIQ.Spec.Tree(prof)
		if tree then AuctionIQ.Stats.Add(d, AuctionIQ.Spec.Delta(prof, tree, sim.plan.ranks, recipeID)) end
	end
	return d
end

--- Measure the recipe (as an order or recraft when that's what's open) and evaluate it, with the
--- simulation if one is on. Also works out the top gear.
local gearCache, gearGen = {}, 0
AUI.GEAR_AGE = 300
function AUI.InvalidateGear() gearGen = gearGen + 1; gearCache = {} end
for _, ev in ipairs({ "BAG_UPDATE_DELAYED", "PLAYER_EQUIPMENT_CHANGED", "SKILL_LINES_CHANGED", "TRAIT_CONFIG_UPDATED" }) do
	AuctionIQ.On(ev, AUI.InvalidateGear)
end

-- Each recipe's worked-out result, from the scan or the first click, kept until something it
-- depends on changes: skill, specialization, gear, Shattering Essence, learned recipes (and your
-- bags, on the cost basis that counts what you hold), or ten minutes pass for prices. With it a
-- click on a recipe the scan already worked out is instant, as in CraftSim.
local known, knownGen = {}, 0
AUI.KNOWN_AGE = 600
function AUI.InvalidateKnown() knownGen = knownGen + 1; known = {} end
for _, ev in ipairs({ "PLAYER_EQUIPMENT_CHANGED", "SKILL_LINES_CHANGED", "TRAIT_CONFIG_UPDATED", "NEW_RECIPE_LEARNED" }) do
	AuctionIQ.On(ev, AUI.InvalidateKnown)
end
AuctionIQ.On("BAG_UPDATE_DELAYED", function()
	if AuctionIQ.Prices.CostBasis and AuctionIQ.Prices.CostBasis() == "held" then AUI.InvalidateKnown() end
end)
local hadShatter
AuctionIQ.OnPlayer("UNIT_AURA", function(_, unit)
	if unit ~= "player" or not (AuctionIQ.Queue and AuctionIQ.Queue.HasShatterBuff) then return end
	local has = AuctionIQ.Queue.HasShatterBuff()
	if has ~= hadShatter then hadShatter = has; AUI.InvalidateKnown() end
end)

--- Keep a recipe's live result (the scan hands over each one it works out).
function AUI.Remember(recipeID, model, result)
	if recipeID and model and result and not result.sim and not result.order then
		known[recipeID] = { gen = knownGen, at = time(), model = model, live = result }
	end
end

function AUI.KnownCount() local n = 0; for _ in pairs(known) do n = n + 1 end; return n end

local function knownFor(recipeID)
	local k = known[recipeID]
	if k and k.gen == knownGen and time() - k.at < AUI.KNOWN_AGE then return k end
end

function AUI.Compute(recipeID)
	local prof = AuctionIQ.OpenProfessionID()
	local opts = { professionID = prof }
	if order and order.spellID == recipeID then
		opts.order = AuctionIQ.Orders.FromOrder(order)
	else
		local rc = AuctionIQ.Orders and AuctionIQ.Orders.RecraftContext()
		if rc then opts.allocationGUID, opts.recraftQuality = rc.guid, rc.quality end
	end
	local M = AuctionIQ.Measure
	local model
	local k = not opts.order and not opts.allocationGUID and knownFor(recipeID)
	if k then
		model, live = k.model, k.live
		-- the craft with your own reagents is worked out again below, from the bags as they are now
		for i = #live.rows, 1, -1 do if live.rows[i].fromBags then table.remove(live.rows, i) end end
	else
		local reason
		model, reason = M("advisor: read recipe", AuctionIQ.Advisor.Measure, recipeID, opts)
		if not model then return nil, reason end
		live = M("advisor: work out", AuctionIQ.Advisor.Evaluate, model)
		if not opts.order and not opts.allocationGUID then AUI.Remember(recipeID, model, live) end
	end
	local result = live
	local d = AUI.SimDelta(recipeID)
	if d then result = M("advisor: simulate", AuctionIQ.Advisor.Evaluate, model, { sim = d }) end
	M("advisor: own reagents", AUI.AddHeldConc, result)
	gearPick = nil
	if not opts.order and AuctionIQ.Gear then
		-- trying each gear set is a full search per set: keep the answer per recipe until your gear,
		-- bags or skill change (or a few minutes pass, for prices)
		local mode = (live.bestConc and not live.best) and "conc" or nil
		local key = tostring(recipeID) .. ":" .. tostring(mode) .. ":" .. tostring(opts.allocationGUID)
		local c = gearCache[key]
		if c and c.gen == gearGen and time() - c.at < AUI.GEAR_AGE then
			gearPick = c.pick or nil
		elseif not (c and c.pending) then
			-- trying every set can take a while on a big recipe: do it in the background, a few
			-- milliseconds a frame, and show the answer when it's in
			local fin, gen, t0 = live.finishingPicks, gearGen, debugprofilestop and debugprofilestop()
			gearCache[key] = { pending = true, gen = gen, at = time() }
			AuctionIQ.Scan.Background(function() return AuctionIQ.Gear.Best(model, mode, nil, fin) end, function(ok, g)
				if t0 and AuctionIQ.MeasureAdd then AuctionIQ.MeasureAdd("advisor: gear (background, wall time)", debugprofilestop() - t0) end
				if gen ~= gearGen then return end
				gearCache[key] = { gen = gen, at = time(), pick = ok and g or false }
				if current == recipeID and not order then
					gearPick = ok and g or nil
					if shown and shown.recipeID == recipeID then
						AUI.Render(shown)
						if AuctionIQ.ScanUI and AuctionIQ.ScanUI.IsShown and AuctionIQ.ScanUI.IsShown() then AuctionIQ.ScanUI.Refresh() end
					end
				end
			end)
			if gearCache[key] and not gearCache[key].pending then gearPick = gearCache[key].pick or nil end
		end
	end
	return result
end

--- When no Concentration craft of a rank can be made now (its mix needs a rank of reagent you
--- don't hold), add the one with your own reagents: what the profession window charges when you
--- tick Concentrate. It goes right after that rank's other Concentration row.
function AUI.AddHeldConc(result)
	if not (result and result.rows and AuctionIQ.Advisor.HeldConcRow) or result.order or result.sim then return end
	local ok, h = pcall(AuctionIQ.Advisor.HeldConcRow, result)
	if not ok or not h then return end
	local cn = concNow()
	local at
	for i, r in ipairs(result.rows) do
		if r.concentration and r.quality == h.quality then
			-- one you can make already, or the same craft: nothing to add
			if AuctionIQ.Advisor.MaxCraftable(result, r, cn) > 0 or r.concentration == h.concentration then return end
			at = i
		end
	end
	table.insert(result.rows, (at or #result.rows) + 1, h)
end

--- The result on screen (for the results log to compare against).
function AUI.Current() return shown end

--- Show a crafting order from the Orders tab.
function AUI.ShowOrder(o)
	order = o
	if o and o.spellID then AUI.Show(o.spellID) end
end

--- Turn on the simulation of a knowledge point plan (from the Paths window).
function AUI.SetPlan(plan)
	sim.plan = plan
	if not plan then return end
	AuctionIQ.Print("simulating the " .. (plan.label or "") .. " plan in the crafting advisor. Press Off on its Simulate bar to stop.")
	if ProfessionsFrame and ProfessionsFrame:IsShown() then AUI.Open() end
end

function AUI.SetSimSkill(n) sim.skill = n or 0 end

--- Is this advisor row the selected one?
function AUI.IsSelected(r)
	return sel ~= nil and r ~= nil and r.quality == sel.quality and (r.concentration ~= nil) == sel.conc
		and (r.fromBags == true) == (sel.bags == true)
end

--- The selected row of the result on screen, or nil.
function AUI.SelectedRow()
	for i, r in ipairs(shown and shown.rows or {}) do
		if i > ROWS then break end
		if AUI.IsSelected(r) then return r end
	end
end

-- The same craft without the simulation: same quality, same Concentration choice.
local function liveMatch(r)
	for _, lr in ipairs(live and live.rows or {}) do
		if lr.quality == r.quality and (lr.concentration ~= nil) == (r.concentration ~= nil) then return lr end
	end
end

local function setLabel(b, t)
	if b.text then b.text:SetText(t) elseif b.SetText then b:SetText(t) end
end

--- What the queue button would do for the selected row: label, and why it can't (or nil).
function AUI.QueueAction()
	local r = AUI.SelectedRow()
	if not r then return "Queue", "Click a row to pick a craft first." end
	if shown.sim then
		local lr = liveMatch(r)
		if not lr then return "Queue live craft", "This quality is only reachable in the simulation. Press Off on the Simulate bar to see what you can make now." end
		return "Queue live craft", nil, lr
	end
	if r.short then
		return "Queue", string.format("This quality is below the Q%d the order asks for.", shown.order and shown.order.minQuality or 0)
	end
	return string.format("Queue %d %s", selQty, selQty == 1 and "craft" or "crafts"), nil, r
end

--- Draw the bar under the rows: the selected craft, the quantity, and the queue button.
function AUI.RenderAction()
	local act = panel and panel.act
	if not act then return end
	local T = AuctionIQ.Theme
	act.qty:SetText(tostring(selQty))
	local r = AUI.SelectedRow()
	if r then
		act.label:SetText(T.Color("muted", "Selected ") .. qualityIcon(r.quality, shown.model and shown.model.maxQ)
			.. (r.concentration and T.Color("accent", " + " .. r.concentration .. " Conc.") or T.Color("muted", " no Conc."))
			.. "  " .. money(r.profit) .. T.Color("muted", " a craft") .. (shown.sim and T.Color("bad", "  SIM") or ""))
	else
		act.label:SetText(T.Color("muted", shown and "Click a row to pick a craft." or ""))
	end
	local label, off, target = AUI.QueueAction()
	setLabel(act.queue, label)
	act.queue.off = off
	act.queue.tip = target and (shown.sim
		and string.format("A simulated row. This queues %d of the same quality as you can make it now: %s a craft.", selQty, AuctionIQ.FormatMoney(target.profit or 0))
		or string.format("Adds %d x Q%d%s with the reagents in the notes below.", selQty, target.quality,
			target.concentration and (", using " .. target.concentration .. " Concentration each") or ", no Concentration")) or nil
	act.queue:SetAlpha(off and 0.4 or 1)
	act:SetShown(shown ~= nil)
	AUI.RenderNext()
end

local nextCache = {} -- recovery chances by craft and quantity

--- The Next Move block's figures for the selected row and quantity: { head, sub, profit, breakEven,
--- recover (0..1 or nil), items, mc }. nil with nothing selected.
function AUI.NextMove()
	local r = shown and AUI.SelectedRow()
	if not r then return nil end
	local Dc = AuctionIQ.Decide
	local qty = selQty
	local made = shown.made or 1
	local per = Dc and Dc.Items(made, r.parts) or made
	local mc = r.parts and (r.parts.mc or 0) > 0
	local out = { qty = qty, row = r, profit = r.profit, items = qty * per, mc = mc,
		breakEven = r.breakEven and r.breakEven.price, estimate = r.price }
	out.head = string.format("Craft %d × %s", qty, shown.name or "?")
	local n = math.floor(out.items + 0.5)
	if mc then out.sub = string.format("about %d items expected with Multicraft", n)
	elseif made ~= 1 or qty > 1 then out.sub = string.format("%d items", n) end
	if Dc and not shown.order then
		local key = table.concat({ shown.recipeID or 0, r.quality, r.concentration and "c" or "", math.floor(r.cost or 0), math.floor(r.price or 0), qty }, ":")
		local hit = nextCache[key]
		if hit == nil then
			local inp = Dc.BatchInputs(shown, r)
			local b = inp and Dc.Batch(inp, { sizes = { qty } })
			hit = b and b[1] or false
			nextCache[key] = hit
		end
		if hit then out.recover, out.batch = hit.recover, hit end
	end
	return out
end

--- Fill the Next Move block. Returns NextMove's figures, for the tests.
function AUI.RenderNext()
	local nx = panel and panel.next
	if not nx then return nil end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local m = AUI.NextMove()
	nx.lastMove = m
	if not m then
		nx.head:SetText(T.Color("muted", shown and "Click a row to pick a craft." or "Select a recipe."))
		nx.sub:SetText("")
		for _, v in ipairs(nx.stats) do v:SetText(T.Color("muted", "-")) end
		nx.fill:Hide()
		return nil
	end
	nx.head:SetText(m.head .. (m.row.concentration and T.Color("accent", "  Conc.") or "") .. (shown.sim and T.Color("bad", "  SIM") or ""))
	nx.sub:SetText(m.sub and T.Color("muted", m.sub) or "")
	nx.stats[1]:SetText(money(m.profit))
	nx.stats[2]:SetText(m.breakEven and T.Color("gold", M(m.breakEven)) or T.Color("muted", shown.order and "order" or "-"))
	if m.recover then
		nx.stats[3]:SetText(pctText(m.recover))
		T.Gradient(nx.fill)
		nx.fill:SetWidth(math.max(1, nx.barW * m.recover))
		nx.fill:Show()
	else
		nx.stats[3]:SetText(T.Color("muted", "-"))
		nx.fill:Hide()
	end
	return m
end

--- The Next Move hovers. which: nil for the craft line, "profit", "breakEven" or "recover" for a
--- figure: what it means, then the breakdown that reaches it.
function AUI.NextTip(which)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local mut = function(t) return T.Color("muted", t) end
	local m = (panel and panel.next and panel.next.lastMove) or AUI.NextMove()
	if not m then return { { "Next move" }, { mut("Click a row in the table to pick a craft, and set how many under it.") } } end
	local r = m.row
	local pp = r.parts
	if which == "profit" then
		local tip = { { "Profit" }, { mut("Expected profit for one craft, on average: what it sells for after the AH cut and deposits, less the reagents.") } }
		table.insert(tip, { shown.order and "Commission and rewards" or "Expected sale value", M(r.value or 0) })
		table.insert(tip, { "Less reagents", M(-(r.cost or 0)) })
		if pp and (pp.mc or 0) > 0 and not shown.order then
			table.insert(tip, { string.format("Multicraft  %s x %.1f more", pctText(pp.mc), pp.extraItems or 0), "+" .. M(pp.mcGold or 0) })
		end
		if pp and (pp.res or 0) > 0 then table.insert(tip, { string.format("Resourcefulness  %s", pctText(pp.res)), "+" .. M(pp.resGold or 0) }) end
		if r.oldValue then table.insert(tip, { "Less the item you recraft", M(-r.oldValue) }) end
		table.insert(tip, { T.Color("accent", "Profit per craft"), money(r.profit) })
		if r.profit and r.cost and r.cost > 0 then table.insert(tip, { "Return on cost" .. mut("  profit / reagents"), pctText(r.profit / r.cost) }) end
		local proceeds = r.value and pp and (r.value + (pp.mcGold or 0))
		if r.profit and proceeds and proceeds > 0 and not shown.order then table.insert(tip, { "Margin" .. mut("  profit / proceeds"), pctText(r.profit / proceeds) }) end
		if m.qty > 1 and r.profit then table.insert(tip, { string.format("For %d crafts", m.qty), money(r.profit * m.qty) }) end
		return tip
	elseif which == "breakEven" then
		local be = r.breakEven
		local tip = { { "Break-even" }, { mut("The sale price per item that gets back what the reagents cost you: what you paid for those you hold, today's price for the rest. Below it, you sell at a loss.") } }
		if not be then
			table.insert(tip, { mut(shown.order and "An order pays a fixed commission, so it has no break-even price." or "No price to compare against yet.") })
			return tip
		end
		table.insert(tip, { "Break-even per item", T.Color("gold", M(be.price)) })
		table.insert(tip, { "Estimated sale price", M(be.estimate) })
		table.insert(tip, { "Room before a loss", be.cushion >= 0 and T.Color("ok", pctText(be.cushion)) or T.Color("bad", "already below") })
		if be.paid then table.insert(tip, { "  You paid for the ones you hold", M(be.paid) }) end
		if be.today and math.abs(be.today - be.price) >= 1 then
			table.insert(tip, { "At today's reagent prices", M(be.today) })
		end
		table.insert(tip, { mut(string.format("Reagents %s%s, spread over about %.1f items a craft%s.", M(be.spent or r.cost or 0),
			pp and (pp.resGold or 0) > 0 and (" less " .. M(pp.resGold) .. " Resourcefulness saves") or "", m.items / m.qty,
			r.oldValue and ", plus the item you recraft" or "")) })
		table.insert(tip, { mut("The AH cut and deposits are counted on every sale.") })
		return tip
	elseif which == "recover" then
		local tip = { { "Recover" }, { mut(string.format("The chance that a week's sales pay back what %d %s cost in reagents.", m.qty, m.qty == 1 and "craft" or "crafts")) } }
		local b = m.batch
		if not b then
			table.insert(tip, { mut(shown.order and "An order pays on delivery, so there's nothing to recover." or "Needs a price and a sales rate for this item.") })
			return tip
		end
		table.insert(tip, { "Chance to recover", pctText(b.recover) })
		table.insert(tip, { "Reagents spent", M(b.spend or 0) })
		table.insert(tip, { "Cash back by day " .. AuctionIQ.Decide.HORIZON, M(b.cashBack.p50 or 0) .. mut("  median") })
		table.insert(tip, { mut("  middle 80%"), M(b.cashBack.p10 or 0) .. " to " .. M(b.cashBack.p90 or 0) })
		table.insert(tip, { "Items made", string.format("%d", math.floor((b.items or 0) + 0.5)) .. mut(string.format(", about %d unsold", math.floor((b.left or 0) + 0.5))) })
		table.insert(tip, { mut(string.format("From %d simulated weeks: your Multicraft and Resourcefulness, the item's sales rate and price swings (Scenarios).", AuctionIQ.Decide.RUNS)) })
		return tip
	end
	local tip = { { "Next move" }, { mut(string.format("%d %s; the queue button adds them.", m.qty, m.qty == 1 and "craft" or "crafts")) } }
	if m.mc then table.insert(tip, { mut(string.format("Multicraft makes extra items: about %.1f in all, on average.", m.items)) }) end
	table.insert(tip, { mut("Hover Profit or Break-even for how each was reached.") })
	return tip
end

--- The Craft window's card for the recipe on screen: craft or sell, profit, reagents and margin,
--- which quality (each with its Concentration and profit, a click picks it), break-even and the
--- chance to recover in a week, and the Queue button. n is how many to queue. scan is the recipe's
--- scan row, for its craft-or-sell verdict and gold a day. nil when no recipe is worked out.
function AUI.Card(n, scan)
	local result = shown
	if not result then return nil end
	local T, M, W = AuctionIQ.Theme, AuctionIQ.FormatMoney, AuctionIQ.Window
	local mut = function(t) return T.Color("muted", t) end
	if n then selQty = math.max(1, math.min(999, math.floor(n))) end
	local maxQ = result.model and result.model.maxQ
	local r = AUI.SelectedRow()
	local m = r and AUI.NextMove()
	-- which quality: Highest at the top, Lowest at the bottom, and Best between them only when a
	-- middle rank earns the most plainly (else Best is a tag on Highest or Lowest). Under a rank, a
	-- Concentrate line when Concentration reaches it. A click on any line picks it.
	local function line(i, x, label)
		local tip = AUI.BreakdownLines(result, x, 5)
		local gpp = x.gain and x.gain.perPoint or x.perPoint
		if x.concentration and gpp then table.insert(tip, { "Extra profit per Concentration point", money(gpp) }) end
		if x.fromBags then table.insert(tip, 2, { mut("With the reagents you hold, as the profession window fills them when you tick Concentrate. The cheaper mix needs a rank you don't have.") }) end
		table.insert(tip, { mut("Click to pick it: Craft and Queue use this one.") })
		return { label, money(x.profit), tip = tip, on = AUI.IsSelected(x),
			run = function() AUI.RowClick(i); if AuctionIQ.ScanUI then AuctionIQ.ScanUI.Refresh() end end }
	end
	-- one plain and one Concentration craft per rank: the selected one, else yours (only there when
	-- the cheaper mix can't be made), else the one that earns more
	local plainAt, concAt = {}, {}
	for i, x in ipairs(result.rows) do
		local q = x.quality or 0
		local slot = x.concentration and concAt or plainAt
		local had = slot[q] and result.rows[slot[q]]
		if not had or AUI.IsSelected(x) or (not AUI.IsSelected(had) and (x.fromBags or (not had.fromBags and (x.profit or 0) > (had.profit or 0)))) then
			slot[q] = i
		end
	end
	-- Concentrate on or off, as the pick is; the toggle picks the best craft on the other side
	local concMode = r ~= nil and r.concentration ~= nil
	local slot = concMode and concAt or plainAt
	local function bestOf(t)
		local bq
		for q, i in pairs(t) do
			if not bq or (result.rows[i].profit or 0) > (result.rows[t[bq]].profit or 0) then bq = q end
		end
		return bq
	end
	local lo, hi
	for q in pairs(plainAt) do lo = math.min(lo or q, q); hi = math.max(hi or q, q) end
	for q in pairs(concAt) do hi = math.max(hi or q, q); lo = lo or q end
	local best = bestOf(slot)
	local qrows = {}
	if hi and maxQ and maxQ > hi then
		qrows[#qrows + 1] = { W.QualityIcon(maxQ, 13, maxQ) .. mut("  out of reach"), mut("-"),
			tip = { { "Rank " .. maxQ }, { mut("Even the best reagents and Concentration don't reach it with your skill now. Knowledge points or a skill finishing reagent can.") } } }
	end
	local function rank(q, name)
		if not q then return end
		local i = slot[q]
		local x = i and result.rows[i]
		local label = W.QualityIcon(q, 13, maxQ) .. "  " .. name .. (x and x.short and T.Color("bad", "  too low") or "")
		if x then
			local row = line(i, x, label)
			if x.concentration then row[2] = T.Color("accent", W.ConcIcon(11) .. " " .. x.concentration) .. "  " .. row[2] end
			qrows[#qrows + 1] = row
		else
			qrows[#qrows + 1] = { label, mut("-"),
				tip = { { "Rank " .. q }, { mut(concMode and "Concentration doesn't help here: turn Concentrate off to pick it."
					or "Only Concentration reaches it: turn Concentrate on to pick it.") } } }
		end
	end
	local tagBest = best and (best == hi or best == lo)
	rank(hi, "Highest" .. ((tagBest and best == hi) and mut(" · Best") or ""))
	if best and not tagBest then rank(best, "Best") end
	if lo and lo ~= hi then rank(lo, "Lowest" .. ((tagBest and best == lo) and mut(" · Best") or "")) end
	local other = concMode and plainAt or concAt
	local ob = bestOf(other)
	local toggle = next(concAt) ~= nil and {
		on = concMode,
		tip = { { "Concentrate" }, { mut(concMode and "On: each rank shows its Concentration craft. Click to see the plain crafts."
			or "Off: each rank shows its plain craft. Click to see what Concentration does at each.") } },
		run = ob and function() AUI.RowClick(other[ob]); if AuctionIQ.ScanUI then AuctionIQ.ScanUI.Refresh() end end or nil,
	} or nil
	-- craft or sell, from today's prices of what you hold (the scan's reagents)
	-- (not for the craft with your own reagents: the scan priced the cheaper mix, not yours)
	local acc = scan and not (r and r.fromBags) and (r and r.concentration and scan.concAccounts or scan.accounts)
	local cs = acc and AuctionIQ.CraftOrSell(acc)
	-- every option side by side (craft, sell the reagents, buy and relist, keep), one basis
	local alt = acc and AuctionIQ.Decide.Alternatives(acc, { bc = scan and scan.bc, at = scan and scan.at, item = scan and scan.item })
	local sub
	if alt then
		local text, color = AuctionIQ.Decide.AlternativesText(alt)
		sub = T.Color(color, text)
		if cs and cs.paid and math.max(cs.sell, cs.craft) < cs.paid then
			sub = sub .. mut(" Below what you paid: you lose " .. M(cs.paid - math.max(cs.sell, cs.craft)) .. " either way.")
		end
	elseif r then
		sub = r.profit and r.profit >= 0 and T.Color("ok", "Craft it: " .. M(r.profit) .. " a craft.")
			or T.Color("bad", "Each craft loses " .. M(-(r.profit or 0)) .. " at today's prices.")
	end
	-- the options, the whole notes, and craft or sell's numbers, on the sentence's hover
	local tip = alt and AuctionIQ.Decide.AlternativesLines(alt) or { { "Notes" } }
	if cs then for _, l in ipairs(AuctionIQ.CraftOrSellBook(acc)) do tip[#tip + 1] = l end end
	local notes = AUI.SummaryLines(result)
	for _, l in ipairs(AUI.FinishingLines(result)) do table.insert(notes, l) end
	local src = AUI.SourceLine(result)
	if src then table.insert(notes, src) end
	for _, l in ipairs(notes) do table.insert(tip, { l }) end
	-- margin as the scan list has it: profit over what the reagents cost
	local margin = r and r.profit and r.cost and r.cost > 0 and r.profit / r.cost
	local figures = {
		{ "PROFIT", r and money(r.profit) or mut("-"), tip = r and AUI.NextTip("profit") or nil },
		-- per craft, as the list counts it; how many items a craft makes, so break-even (each) adds up
		{ (function()
			local items = r and AuctionIQ.Decide.Items(result.made, r.parts)
			if not items or math.abs(items - 1) < 0.05 then return "COST" end
			return string.format(math.abs(items - math.floor(items + 0.5)) < 0.05 and "COST · MAKES %d" or "COST · MAKES %.1f", items)
		end)(), r and r.cost and M(r.cost) or mut("-"), tip = r and AUI.BreakdownLines(result, r, 3) or nil },
		{ "MARGIN", margin and T.Color(margin >= 0 and "ok" or "bad", pctText(margin)) or mut("-"),
			tip = { { "Margin" }, { mut("Profit over what the reagents cost: what each gold spent on a craft brings back on top.") } } } }
	local rows = {}
	if r then
		rows[#rows + 1] = { "Break-even, each", m and m.breakEven and T.Color("gold", M(m.breakEven)) or mut(result.order and "order" or "-"), tip = AUI.NextTip("breakEven") }
		-- how many: the suggestion (only as specific as the evidence), with can make / afford on hover
		local q = not result.order and not result.sim and AUI.QuantityFor(result, r) or nil
		if q then
			local label = q.action == "trial" and "Suggested (thin evidence)" or "Suggested"
			local color = (q.action == "make" and "ok") or (q.action == "trial" and "accent") or "muted"
			rows[#rows + 1] = { label, T.Color(color, AuctionIQ.Decide.QuantityLabel(q)), tip = AUI.QuantityTip(q) }
		end
		-- Max is a list column now; its reagent-by-reagent hover lives there
		if scan and scan.perDay then
			rows[#rows + 1] = { "Gold a day", money(scan.perDay), tip = AUI.PerDayTip(scan) }
		end
		if cs and cs.paid then rows[#rows + 1] = { "You paid for yours", M(cs.paid) } end
		-- a listing so far under value it pays to buy it out and relist: only shown when it does
		local bc = scan and scan.bc
		if bc and bc.flip and bc.flip > 0 and #rows < 5 then
			rows[#rows + 1] = { "Buy & relist", T.Color("ok", "+" .. M(bc.flip)),
				tip = { { "Buy & relist" }, { mut("Someone has it listed well under what it sells for. Buying it out and relisting pays, on top of crafting.") },
					{ "Cheapest listing", M(bc.buy) }, { "Resells for, after cut", bc.resell and M(bc.resell) or mut("-") },
					{ "Each one you flip", T.Color("ok", "+" .. M(bc.flip)) },
					{ mut("The cheapest listing may be only a few items: check the AH before buying out.") } } }
		end
	end
	local label, off = AUI.QueueAction()
	if r and not off and r.max and r.max < selQty then
		label = string.format("Queue %d · Max %d", selQty, r.max)
	end
	-- Craft the pick now, as many as the stepper says (up to what you can make)
	local can = r and math.min(selQty, r.max or 0) or 0
	local craftOff = not r and "Pick a quality first." or result.sim and "Turn the simulation off to craft."
		or r.short and "This rank is below what the order asks for." or can < 1 and "You don't have the reagents (or Concentration) for one."
		or nil
	local actions = { { label = string.format("Craft %d", math.max(1, can)), off = craftOff,
		tip = "Crafts the picked rank now, with these reagents" .. (r and r.concentration and " and Concentration" or "") .. ".",
		run = function(btn)
			local ok, why = AuctionIQ.Queue.CraftNow(result, r, can)
			if not ok then AuctionIQ.Print("can't craft that: " .. tostring(why)) end
			-- the button fills like a cast bar while the batch crafts
			if ok and btn then AuctionIQ.Theme.CraftProgress(btn, can) end
			return ok
		end },
		{ label = label, off = off, tip = "Adds the picked rank to the queue, with these reagents.",
		run = function() return AUI.QueueSelected() end } }
	actions[3] = { label = "Details", tip = "Break-even, a price check, whether it will sell and what drives the cost.",
		run = function() if AuctionIQ.ScanUI then AuctionIQ.ScanUI.SetDetails(true) end end }
	local g = gearPick
	if g and g.set and not result.sim then
		actions[4] = { label = "Equip top gear", tip = AuctionIQ.Gear.SwapText(g.set) .. "  +" .. M(g.gain) .. (g.mode == "conc" and " a point" or " a craft"),
			run = function() local ok, why = AuctionIQ.Gear.Equip(g.set); if not ok then AuctionIQ.Print("can't change gear " .. (why or "")) end
				if C_Timer then C_Timer.After(1, function() AUI.Show() end) end end }
	end
	local warn = AUI.PostLines(result)
	local itemID = (r and r.item) or (result.model and result.model.output)
	return { kicker = "CRAFT OR SELL?", title = W.ItemIcon(itemID, 16) .. (result.name or "?") .. (result.sim and T.Color("bad", "  SIM") or ""), item = itemID or false,
		sub = sub, subTip = tip, figures = figures, rows = rows,
		bar = m and m.recover or nil,
		section = { head = "QUALITY", rows = qrows, toggle = toggle },
		-- one short line for the pick; every rank's posting warning on its hover
		note = (r and r.post) and (T.Color("bad", "! ") .. mut(r.post.kind == "nopost" and "Your TSM operation doesn't post this item."
				or ("Below your TSM posting minimum of " .. M(r.post.min) .. ".")))
			or (#warn > 0 and mut("A posting warning on another rank: hover.")) or mut("Hover a number for how it was reached."),
		noteTip = #warn > 0 and (function() local t = { { "Posting" } }; for _, l in ipairs(warn) do t[#t + 1] = { l } end; return t end)() or nil,
		actions = actions, live = true }
end

--- The Craft window's Details view for the recipe on screen, one item at a time: the break-even
--- chart, a price check against the item's normal, whether it will sell, and what drives the
--- reagent cost. n is how many you'd make. { title, chart, chartLines, price, sell, cost }, each of
--- price, sell and cost { verdict, rows = { { label, value, tip } } }. nil with no recipe.
function AUI.Details(n, scan)
	local result = shown
	if not result then return nil end
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local mut = function(t) return T.Color("muted", t) end
	n = math.max(1, math.floor(n or selQty))
	local r = AUI.SelectedRow() or result.best or result.bestConc
	local item = r and r.item
	local out = { title = (result.name or "?"), chart = AUI.ChartData(result), n = n }
	out.chartLines = AUI.ChartLines(out.chart)
	-- 1. price check: today against its normal
	local mk = item and AuctionIQ.Prices.MarketAny and AuctionIQ.Prices.MarketAny(item)
	local scanned = item and AuctionIQ.Scans and AuctionIQ.Scans.Get(item)
	local pr = {}
	if mk and mk.market then pr[#pr + 1] = { "Today, your realm", M(mk.market) } end
	if mk and mk.avg7 then pr[#pr + 1] = { string.format("Normal, %d-day average", mk.avgDays or 7), M(mk.avg7) } end
	if mk and mk.region then pr[#pr + 1] = { "Region average", M(mk.region) } end
	if scanned and scanned.min then pr[#pr + 1] = { "Lowest listing", M(scanned.min),
		tip = { { "Lowest listing" }, { mut("From your last AH scan, " .. (AuctionIQ.Scans.Age and AuctionIQ.Scans.Age(scanned.age) or "?") .. " old.") } } } end
	local ch = mk and mk.change7
	local pv = not ch and mut("No average price to compare against yet.")
		or ch >= 0.1 and T.Color("ok", string.format("%d%% above normal: a good time to sell.", math.floor(ch * 100 + 0.5)))
		or ch <= -0.1 and T.Color("bad", string.format("%d%% below normal: crafting now locks in a low price.", math.floor(-ch * 100 + 0.5)))
		or T.Color("fg", "About its normal price.")
	out.price = { verdict = pv, rows = pr }
	-- 2. will it sell: the region's daily sales against what's listed plus what you'd make
	local per = item and AuctionIQ.Advisor.SoldPerDay and AuctionIQ.Advisor.SoldPerDay(item)
	local m = r and AUI.NextMove()
	local items = m and m.qty > 0 and (m.items / m.qty * n) or n * (result.made or 1)
	local listed = scanned and scanned.qty
	local sr = { { "Sold a day, region", per and string.format(per >= 100 and "%.0f" or "%.1f", per) or mut("-") },
		{ "Listed now", listed and tostring(listed) or mut("scan the AH"),
			tip = { { "Listed now" }, { mut(listed and ("From your last AH scan, " .. (AuctionIQ.Scans.Age and AuctionIQ.Scans.Age(scanned.age) or "?") .. " old.")
				or "Search the item at the Auction House and AuctionIQ keeps the count.") } } },
		{ string.format("You'd make, %d %s", n, n == 1 and "craft" or "crafts"), string.format("~%d", math.floor(items + 0.5)) } }
	local days = per and per > 0 and ((listed or 0) + items) / per
	if days then sr[#sr + 1] = { "Days to sell it all", string.format(days >= 10 and "%.0f" or "%.1f", days),
		tip = { { "Days to sell" }, { mut("What's listed now plus your batch, over the region's sales a day. Your realm sells only part of that, so treat it as the best case.") } } } end
	local sv = not per and mut("No sales rate for this item yet.")
		or days and days <= 3 and T.Color("ok", "Sells fast: the market takes it in days.")
		or days and days <= 14 and T.Color("fg", "Sells steadily: expect a week or two.")
		or T.Color("bad", "Slow: more listed than the market takes in two weeks.")
	out.sell = { verdict = sv, rows = sr }
	-- 3. what drives the cost: each reagent's share, and where it comes from
	local cl = r and AuctionIQ.Advisor.CostLines(result, r.picks, r.finishing) or {}
	local total = 0
	for _, c in ipairs(cl) do total = total + (c.total or 0) end
	table.sort(cl, function(a, b) return (a.total or 0) > (b.total or 0) end)
	local cr = {}
	for _, c in ipairs(cl) do
		if #cr >= 6 then break end
		local src = c.finishing and mut("finishing") or c.crafted and T.Color("accent", "cheaper to craft")
			or (c.own and c.own >= c.n) and T.Color("ok", "yours") or (c.own and c.own > 0) and T.Color("fg", string.format("%d yours", c.own))
			or mut("buy")
		local share = total > 0 and c.total and string.format("%d%%", math.floor(c.total / total * 100 + 0.5)) or "-"
		cr[#cr + 1] = { string.format("%dx %s", c.n, c.name or "?") .. "  " .. src, (c.total and M(c.total) or T.Color("bad", "no price")) .. "  " .. mut(share),
			tip = (function() local t = { { c.name or "?" } }; for _, l in ipairs(AuctionIQ.Advisor.HeldText(c)) do t[#t + 1] = l end
				if #t == 1 then t[2] = { mut("Bought at the cheapest listing you can get.") } end; return t end)() }
	end
	local top = cl[1]
	out.cost = { verdict = top and total > 0 and T.Color("fg", string.format("%s is %d%% of the cost.", top.name or "?", math.floor((top.total or 0) / total * 100 + 0.5))) or mut("No reagent prices."),
		rows = cr }
	return out
end

--- Set how many of the selected craft to queue (1 to 999).
function AUI.SetQty(n)
	selQty = math.max(1, math.min(999, math.floor(tonumber(n) or 1)))
	AUI.RenderAction()
	return selQty
end

--- Click a row to select it. Queueing is the button under the rows, so a stray click queues nothing.
function AUI.RowClick(i)
	local r = shown and shown.rows[i]
	if not r then return end
	if not AUI.IsSelected(r) then selQty = 1 end
	sel = { quality = r.quality, conc = r.concentration ~= nil, bags = r.fromBags or nil }
	AUI.Render(shown)
end

--- Queue the selected craft, as many as the quantity says. Returns the queue entry, or nil and why.
function AUI.QueueSelected()
	local _, off, target = AUI.QueueAction()
	if off then AuctionIQ.Print("can't queue that: " .. off); return nil, off end
	local e = AUI.QueueFrom(shown.sim and live or shown, target, selQty)
	if not AuctionIQ.Window.InTabs("queue") then AuctionIQ.QueueUI.Show() end
	return e
end

--- Queue qty of a live result's row and save the forecast and decision behind it: what the advisor's
--- Queue button and the Craft pane (while the profession window is open) both do. Returns the entry.
function AUI.QueueFrom(from, target, selQty, via)
	local e = AuctionIQ.Queue.Add(from, target, selQty)
	-- what the simulation says about this batch, kept to check against what it really brings in
	if AuctionIQ.Decide and not from.order then
		local inp = AuctionIQ.Decide.BatchInputs(from, target)
		local s = inp and AuctionIQ.Decide.Batch(inp, { sizes = { selQty }, runs = 300 })
		if s and s[1] then AuctionIQ.Decide.SaveForecast(target.item, from.recipeID, s[1]) end
		-- and the whole decision, so Accounting > Reports > Performance > Batch results can explain the outcome
		if inp and AuctionIQ.Forecast and AuctionIQ.Forecast.SaveDecision then
			local sc = AuctionIQ.Decide.Scenarios(inp, selQty).expected
			local ev = inp.evidence and AuctionIQ.Decide.EvidenceText(inp.evidence)
			AuctionIQ.Forecast.SaveDecision({ item = target.item, recipe = from.recipeID, name = from.name, quality = target.quality,
				conc = target.concentration and true or nil, n = selQty, itemsEach = AuctionIQ.Decide.ItemsPerCraft(inp),
				costEach = sc.cost / selQty, priceEach = inp.price, netEach = sc.each, daily = inp.daily, leftWeek = sc.left,
				profit = sc.items * sc.each - sc.cost, source = ev and ev.basis, from = via,
				plan = AuctionIQ.Decide.PlanRecord(AUI.QuantityFor(from, target)) })
		end
	end
	AuctionIQ.Print(string.format("queued %d x %s (Q%d%s)", selQty, from.name or "?", target.quality, target.concentration and ", Concentration" or ""))
	return e
end

--- Whether posting would treat a row's item differently from its expected proceeds: below its
--- operation's min price, or an operation that doesn't post it. nil when it posts normally.
--- { kind = "min" | "nopost", op, min, reset }.
function AUI.PostCheck(result, r)
	if result.order or not r.price or not r.item or not (AuctionIQ.Groups and AuctionIQ.Groups.Prices) then return nil end
	local key = result.model and result.model.outputKeys and result.model.outputKeys[r.quality]
	local level = key and tonumber(tostring(key):match("::i(%d+)"))
	local ok, p = pcall(AuctionIQ.Groups.Prices, r.item, nil, level)
	if not ok or not p then return nil end
	if p.post == false then return { kind = "nopost", op = p.op } end
	if p.min and r.price < p.min then return { kind = "min", op = p.op, min = p.min, reset = p.priceReset } end
end

--- Where the proceeds come from, in one muted line for the notes.
function AUI.SourceLine(result)
	local T = AuctionIQ.Theme
	if result.order then return T.Color("muted", "Expected proceeds: what the order pays, commission and rewards.") end
	local shaded, modeled = {}, false
	for i, r in ipairs(result.rows) do
		if i > ROWS then break end
		if r.shade then table.insert(shaded, string.format("Q%d x%.2f", r.quality, r.shade)) end
		if r.ev and r.ev.p then modeled = true end
	end
	local text = "Expected proceeds: TSM price (aiqvalue) after the 5% cut" .. (modeled and ", expected deposits and carrying" or "")
	if #shaded > 0 then text = text .. ". Your sales: " .. table.concat(shaded, ", ") end
	text = text .. ". Hover for each step."
	-- the evidence behind the recommended craft's estimate: source, age, and how much is yours
	local pick = result.best or result.bestConc
	if pick and pick.item and AuctionIQ.Decide then
		local e = AuctionIQ.Decide.EvidenceText(AuctionIQ.Decide.Evidence(pick.item))
		text = text .. "\n" .. e.price .. ". " .. e.rate .. ". " .. e.sales .. ". " .. e.volume .. "."
	end
	return T.Color("muted", text)
end

--- Lines for rows whose item posting wouldn't sell at the proceeds shown (marked ! in the table),
--- one for each quality: a plain and a Concentration row of one quality make the same item.
function AUI.PostLines(result)
	local T, M = AuctionIQ.Theme, AuctionIQ.FormatMoney
	local out, seen = {}, {}
	for i, r in ipairs(result.rows) do
		if i > ROWS then break end
		local p = r.post
		if p and not seen[r.quality] then
			seen[r.quality] = true
			local tag = T.Color("bad", string.format("Q%d !", r.quality))
			if p.kind == "nopost" then
				table.insert(out, tag .. T.Color("muted", string.format(" Your %s operation doesn't post this item.", p.op or "?")))
			else
				local what = (not p.reset or p.reset == "none" or p.reset == "ignore") and "posting would skip it"
					or ("posting lists it at your " .. tostring(p.reset):gsub("Price", "") .. " price instead")
				table.insert(out, tag .. T.Color("muted", string.format(" Below posting minimum (%s min %s): %s.", p.op or "?", M(p.min), what)))
			end
		end
	end
	return out
end

function AUI.UpdateQueueButton()
	if panel and panel.queue then
		local n = AuctionIQ.Queue.Count()
		local t = n > 0 and ("Queue " .. n) or "Queue"
		if panel.queue.text then panel.queue.text:SetText(t) elseif panel.queue.SetText then panel.queue:SetText(t) end
	end
end

function AUI.Hide()
	if panel then panel:Hide() end
end

function AUI.IsShown() return panel ~= nil and panel:IsShown() end

function AUI.ToggleSetting()
	local s = settings()
	s.hide = not s.hide
	if s.hide then AUI.Hide() elseif ProfessionsFrame and ProfessionsFrame:IsShown() then AUI.Show() end
	AuctionIQ.Print("crafting advisor " .. (s.hide and "off" or "on"))
end

local hooked = false
local pendingRecipe
local function hook()
	if hooked then return end
	if EventRegistry and EventRegistry.RegisterCallback then
		EventRegistry:RegisterCallback("ProfessionsRecipeListMixin.Event.OnRecipeSelected", function(_, info)
			if not (info and info.recipeID) then return end
			-- the game fires this in the middle of building its own recipe page: work the recipe out
			-- on the next frame, so the two don't share one frame's time (the game stops a frame
			-- that runs too long, and then neither finishes). Several picks in a row: the last wins.
			if not C_Timer then return AUI.Show(info.recipeID) end
			local first = pendingRecipe == nil
			pendingRecipe = info.recipeID
			if first then
				C_Timer.After(0, function()
					local id = pendingRecipe
					pendingRecipe = nil
					if id then AuctionIQ.Measure("profession: craft card", AUI.Show, id) end
				end)
			end
		end, AUI)
		hooked = true
	end
	if ProfessionsFrame and ProfessionsFrame.HookScript then
		ProfessionsFrame:HookScript("OnHide", function()
			AUI.Hide()
			if AuctionIQ.db.settings.advisor.docked ~= false then AuctionIQ.Window.CloseTabs() end
		end)
	end
end

AuctionIQ.On("TRADE_SKILL_SHOW", function() hook(); AUI.Show() end)
AuctionIQ.On("TRADE_SKILL_CLOSE", AUI.Hide)

-- /aiq perf: what building the Craft card spends its time on
for _, name in ipairs({ "Card", "SummaryLines", "BreakdownLines", "NextMove", "NextTip", "FinishingLines", "SourceLine", "PerDayTip" }) do
	local f = AUI[name]
	if f then
		AUI[name] = function(...)
			local t0 = debugprofilestop and debugprofilestop()
			local out = { n = 0 }
			local function keep(...) out.n = select("#", ...); for i = 1, out.n do out[i] = (select(i, ...)) end end
			keep(f(...))
			if t0 and AuctionIQ.MeasureAdd then AuctionIQ.MeasureAdd("card: " .. name, debugprofilestop() - t0) end
			return unpack(out, 1, out.n)
		end
	end
end

--- Drop every worked-out result kept for speed (/aiq cleanup). Each comes back the next time it's
--- asked for. Returns how many caches were emptied.
function AUI.ClearCaches()
	AUI.InvalidateKnown(); AUI.InvalidateGear()
	suggestCache, qtyCache, batchCache, nextCache = {}, {}, {}, {}
	return 6
end
