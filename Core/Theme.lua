-- AuctionIQ look, after ToxiUI's Dark style: graphite panels with black 1px borders and a soft
-- shadow, the player's class colour as the accent, ToxiUI's class gradients on progress bars and
-- Montserrat titles. Every tab uses the AuctionIQ palette (the old plum Accounting palette is kept but unused). With ElvUI (and ToxiUI on
-- top of it) the frames keep ElvUI's templates, borders, fonts, shadows and noise, tinted with the
-- palette; /aiq theme switches to ElvUI's own colours instead. See docs/theme.md.
local _, AuctionIQ = ...

local function hex(h)
	return { tonumber(h:sub(1, 2), 16) / 255, tonumber(h:sub(3, 4), 16) / 255, tonumber(h:sub(5, 6), 16) / 255 }
end

local PALETTES = {
	-- ToxiUI's ElvUI colours: backdrop #1a1a1a, see-through backdrop #292929 at 80%, black borders.
	-- The accent follows the theme colour (ElvUI's value colour, which ToxiUI sets to the class
	-- colour), else stays AuctionIQ blue.
	auctioniq = { bg = "292929", panel = "1a1a1a", line = "000000", fg = "f2f2f2", muted = "a3a3ab", accent = "3fc7eb", iq = "34c77b", ok = "34c77b", bad = "ef7d72", gold = "e0a83a", bgAlpha = 0.96, themeAccent = true },
	-- the earlier navy look
	navy = { bg = "0e1729", panel = "15213b", line = "263a63", fg = "e6e8ee", muted = "9aa6bd", accent = "e0a83a", iq = "34c77b", ok = "6cc58f", bad = "ef7d72", gold = "e0a83a" },
	accounting = { bg = "1c1222", panel = "281a30", line = "45304f", fg = "efe4c8", muted = "b8a69a", accent = "e0a83a", iq = "d8c39a", ok = "6cc58f", bad = "ef7d72", gold = "e0a83a" },
}
-- ToxiUI's class gradients (its Gradient Mode colours): left (shifted) to right (normal).
local GRADIENTS = {
	DEATHKNIGHT = { "911622", "ff2855" }, DEMONHUNTER = { "8200a9", "e500d1" }, DRUID = { "e76200", "ffa900" },
	EVOKER = { "33706f", "32fedc" }, HUNTER = { "4acc35", "abed4f" }, MAGE = { "0080d7", "00d8ff" },
	MONK = { "009463", "00ff8c" }, PALADIN = { "d960a4", "ff95d8" }, PRIEST = { "b9b9b9", "fcfcfc" },
	ROGUE = { "ffb759", "fff368" }, SHAMAN = { "0061bf", "0a7ded" }, WARLOCK = { "562fbd", "9946ff" },
	WARRIOR = { "946837", "dfaa73" },
}
-- AuctionIQ blue, the brand colour and accent without ElvUI, and its gradient.
local BRAND = "3fc7eb"
local BRAND_GRADIENT = { "0080d7", "00d8ff" }
local T = { hex = {}, PALETTES = PALETTES, GRADIENTS = GRADIENTS, BRAND = BRAND }
local toxiLoaded
AuctionIQ.Theme = T

toxiLoaded = function()
	local f = (C_AddOns and C_AddOns.IsAddOnLoaded) or IsAddOnLoaded
	return f and f("ElvUI_ToxiUI") and true or false
end
T.ToxiLoaded = toxiLoaded

local function playerClass()
	if not UnitClass then return nil end
	local _, class = UnitClass("player")
	return class
end

local function toHex(c)
	local function b(v) return math.floor(v * 255 + 0.5) end
	return string.format("%02x%02x%02x", b(c[1]), b(c[2]), b(c[3]))
end

--- The theme colour as hex: ElvUI's value colour when ElvUI is loaded (ToxiUI sets it to the class
--- colour, so it changes with the character), else AuctionIQ blue. Second result: where it came from,
--- "toxiui", "elvui" or "auctioniq".
function T.ThemeHex()
	local E = T.Elv()
	local c = E and E.media and E.media.rgbvaluecolor
	if c and c[1] then return toHex(c), toxiLoaded() and "toxiui" or "elvui" end
	return BRAND, "auctioniq"
end

--- The gradient for progress bars: two colours { r, g, b }. With ToxiUI, its class gradient (from
--- its own settings, which may be customised); with ElvUI alone, a shade of its value colour into
--- it; otherwise AuctionIQ blue's gradient.
function T.GradientColors(class)
	local _, from = T.ThemeHex()
	if from == "auctioniq" and not class then return hex(BRAND_GRADIENT[1]), hex(BRAND_GRADIENT[2]) end
	if from == "elvui" and not class then
		local a = hex((T.ThemeHex()))
		return { a[1] * 0.6, a[2] * 0.6, a[3] * 0.6 }, a
	end
	class = class or playerClass()
	local E = T.Elv()
	local db = E and E.db and E.db.TXUI and E.db.TXUI.themes and E.db.TXUI.themes.gradientMode
	local map = db and db.classColorMap
	if map and class then
		local l, r = map.SHIFT and map.SHIFT[class], map.NORMAL and map.NORMAL[class]
		if not l then for k, v in pairs(map) do if type(v) == "table" and v[class] then if l then r = r or v[class] else l = v[class] end end end end
		if l and r and l.r and r.r then return { l.r, l.g, l.b }, { r.r, r.g, r.b } end
	end
	local g = class and GRADIENTS[class]
	if g then return hex(g[1]), hex(g[2]) end
	local a = T.accent or { 1, 1, 1 }
	return { a[1] * 0.7, a[2] * 0.7, a[3] * 0.7 }, a
end

--- Paint a bar texture with the class gradient, left to right (a flat accent where the game has
--- no gradients).
function T.Gradient(tex)
	if not tex then return tex end
	local l, r = T.GradientColors()
	if tex.SetGradient and CreateColor then
		tex:SetColorTexture(1, 1, 1, 1)
		tex:SetGradient("HORIZONTAL", CreateColor(l[1], l[2], l[3], 1), CreateColor(r[1], r[2], r[3], 1))
	else
		tex:SetColorTexture(r[1], r[2], r[3], 1)
	end
	tex.aiqGradient = { l, r }
	return tex
end

-- ToxiUI's title fonts, when it is installed.
local FONTS = { black = "Montserrat-Black.ttf", bold = "Montserrat-Bold.ttf" }

--- A title in Montserrat Black (bold for "bold"), as ToxiUI sets its headings; keeps the game font
--- without ToxiUI. size defaults to the string's own.
function T.TitleFont(fs, size, kind)
	if not (fs and fs.SetFont) then return fs end
	local _, own, flags = fs.GetFont and fs:GetFont()
	size = size or own or 12
	if toxiLoaded() then
		fs:SetFont("Interface\\AddOns\\ElvUI_ToxiUI\\Media\\Fonts\\" .. FONTS[kind or "black"], size, flags or "")
	elseif fs.GetFont and fs:GetFont() then
		fs:SetFont((fs:GetFont()), size, flags or "")
	end
	fs.aiqTitle = kind or "black"
	return fs
end

--- The brand: "AUCTIONIQ" with IQ in the theme colour (on every palette, Accounting too).
function T.Wordmark()
	return T.Color("fg", "AUCTION") .. "|cff" .. (T.hex.brand or BRAND) .. "IQ|r"
end

-- Title bars and accent rules that follow the theme colour when it changes.
local brandTitles, accentTex, primaries = {}, {}, {}
local btnFonts -- the button lettering font objects (T.ButtonFonts)

--- Put the brand in a title bar: the wordmark in Montserrat Black, then the window's name in grey.
--- It follows the theme colour if that changes while you play.
function T.BrandTitle(fs, name)
	T.TitleFont(fs, 13)
	fs.aiqName = name
	fs:SetText(T.Wordmark() .. (name and name ~= "" and ("  " .. T.Color("muted", name)) or ""))
	brandTitles[#brandTitles + 1] = fs
	return fs
end

--- A rule or bar in the accent colour that follows it when it changes.
function T.AccentTexture(tex)
	tex:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 1)
	accentTex[#accentTex + 1] = tex
	return tex
end

--- Re-apply the theme colour (ElvUI or ToxiUI changed it): accent rules, brand titles, open windows.
function T.Follow()
	T.Use(T.palette)
	for _, t in ipairs(accentTex) do t:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 1) end
	if btnFonts then T.ButtonFonts() end
	for _, fs in ipairs(brandTitles) do
		local name = rawget(fs, "aiqName")
		fs:SetText(T.Wordmark() .. (type(name) == "string" and name ~= "" and ("  " .. T.Color("muted", name)) or ""))
	end
	if AuctionIQ.TintMinimapButton then AuctionIQ.TintMinimapButton() end
	local f = _G.AuctionIQFrame
	if f and f.IsShown and f:IsShown() and AuctionIQ.UI and AuctionIQ.UI.Refresh then AuctionIQ.UI.Refresh() end
	if AuctionIQ.AdvisorUI and AuctionIQ.AdvisorUI.Show and _G.AuctionIQAdvisor and _G.AuctionIQAdvisor:IsShown() then AuctionIQ.AdvisorUI.Show() end
end

local function elvColours()
	return AuctionIQ.db and AuctionIQ.db.settings and AuctionIQ.db.settings.theme == "elvui"
end

--- Switch palette: "auctioniq" (default) or "accounting" (the Accounting tab). ElvUI's colours win when /aiq theme says so.
function T.Use(name)
	T.palette = PALETTES[name] and name or "auctioniq"
	local pal = PALETTES[T.palette]
	for k, h in pairs(pal) do if type(h) == "string" then T.hex[k] = h; T[k] = hex(h) end end
	T.bgAlpha = pal.bgAlpha
	local brand, from = T.ThemeHex()
	T.hex.brand, T.brand, T.themeFrom = brand, hex(brand), from
	-- the theme colour (ElvUI/ToxiUI) for the accent, and for what was gold emphasis too
	if pal.themeAccent then T.hex.accent = brand; T.accent = hex(brand); T.hex.gold = brand; T.gold = hex(brand) end
	if T.Sync then T.Sync() end
	-- filled buttons repaint, so their label stays readable on the new accent (dark on a light one)
	if btnFonts then T.ButtonFonts() end
	for _, b in ipairs(primaries) do T.Primary(b) end
end

--- Relative luminance (WCAG) of a colour { r, g, b } in 0..1.
function T.Luminance(c)
	local function ch(v) v = v or 0; return v <= 0.03928 and v / 12.92 or ((v + 0.055) / 1.055) ^ 2.4 end
	return 0.2126 * ch(c[1]) + 0.7152 * ch(c[2]) + 0.0722 * ch(c[3])
end

--- The label colour for text on an accent fill (T.Primary): white, or the dark panel colour when the
--- accent is so light that white would vanish (Priest's white, Rogue's yellow, Monk's jade).
function T.OnAccent(accent)
	accent = accent or T.accent
	if accent and T.Luminance(accent) > 0.6 then return { 0.102, 0.102, 0.102 } end
	return { 1, 1, 1 }
end

-- "|cffe0a83atext|r" in a theme colour.
function T.Color(name, text)
	return "|cff" .. T.hex[name] .. text .. "|r"
end

-- Game fonts have no ▾ ▲ ● ≈ −, so those are drawn with textures (or plain ASCII) instead.
--- A small arrow inline in text: "down" (dropdowns, descending sort) or "up".
function T.Arrow(dir, size)
	size = size or 12
	local tex = dir == "up" and "Interface\\Buttons\\Arrow-Up-Up" or "Interface\\Buttons\\Arrow-Down-Up"
	return ("|T%s:%d:%d:0:%d|t"):format(tex, size, size, dir == "up" and 1 or -2)
end

--- A small square dot inline in text, in a palette colour.
function T.Dot(name, size)
	local c = T[name] or T.accent
	size = size or 7
	return ("|TInterface\\Buttons\\WHITE8X8:%d:%d:0:0:8:8:0:8:0:8:%d:%d:%d|t"):format(size, size,
		math.floor(c[1] * 255 + 0.5), math.floor(c[2] * 255 + 0.5), math.floor(c[3] * 255 + 0.5))
end

local FLAT = "Interface\\Buttons\\WHITE8X8"
local BACKDROP = { bgFile = FLAT, edgeFile = FLAT, edgeSize = 1 }

-- Pixel-perfect borders: a border is one SCREEN pixel, whatever the UI scale or the window's own size
-- setting. In frame units that's 768 / (screen height x the frame's effective scale); a 1-unit edge
-- would be 1.2 or 0.8 pixels at most scales and come out blurred or uneven.
local edges = {}
local function backdropFor(edge)
	local k = math.floor(edge * 1000 + 0.5)
	if not edges[k] then edges[k] = { bgFile = FLAT, edgeFile = FLAT, edgeSize = k / 1000 } end
	return edges[k]
end
function T.PixelEdge(frame)
	local h = GetPhysicalScreenSize and select(2, GetPhysicalScreenSize())
	local s = frame and frame.GetEffectiveScale and frame:GetEffectiveScale()
	if type(h) ~= "number" or h <= 0 or type(s) ~= "number" or s <= 0 then return 1 end
	return 768 / (h * s)
end

--- Re-fit every plain-backdrop panel under a frame to one screen pixel (after its scale changed).
function T.Edges(frame)
	if not frame or T.Elv() then return end
	local function walk(f)
		if type(f.aiqBg) == "string" and type(f.aiqEdge) == "number" and f.SetBackdrop then
			local e = T.PixelEdge(f)
			if math.abs(e - f.aiqEdge) > 1e-3 then f.aiqEdge = e; f:SetBackdrop(backdropFor(e)); T.Tint(f) end
		end
		if f.GetChildren then for _, c in ipairs({ f:GetChildren() }) do walk(c) end end
	end
	walk(frame)
end

-- ElvUI, when it's loaded: its own templates, fonts and value colour, so AuctionIQ looks like
-- the rest of the UI. ToxiUI hooks ElvUI's SetTemplate, so its shadows and noise come along too.
function T.Elv()
	if T.noElv then return nil end
	local E = ElvUI and ElvUI[1]
	return E and E.media and E or nil
end

-- Pull ElvUI's colours into the theme (border, backdrop, value colour). Call before building frames.
function T.Sync()
	local E = T.Elv()
	if not E or not elvColours() then return end
	local m = E.media
	local function set(name, c)
		if c and c[1] then
			T[name] = { c[1], c[2], c[3] }
			local function b(v) return math.floor(v * 255 + 0.5) end
			T.hex[name] = string.format("%02x%02x%02x", b(c[1]), b(c[2]), b(c[3]))
		end
	end
	set("accent", m.rgbvaluecolor)
	set("line", m.bordercolor)
	set("bg", m.backdropfadecolor)
	set("panel", m.backdropcolor)
end

-- ElvUI's font on every font string in a frame and its children, keeping each one's size.
function T.Fonts(frame)
	if not T.Elv() or not frame then return end
	for _, r in ipairs({ frame:GetRegions() }) do
		if r.GetObjectType and r:GetObjectType() == "FontString" and r.FontTemplate and not r.aiqTitle then
			local _, size = r:GetFont()
			r:FontTemplate(nil, size)
		end
	end
	for _, c in ipairs({ frame:GetChildren() }) do T.Fonts(c) end
end

-- A flat panel: background colour, 1px border. With ElvUI, its Transparent or Default template.
function T.Panel(frame, bg, alpha)
	frame.aiqBg, frame.aiqAlpha = bg or "bg", alpha
	if T.Elv() and frame.SetTemplate then
		-- Default, not Transparent: ElvUI repaints Transparent frames with its own (see-through)
		-- fade colour whenever its media updates, which undoes the tint below
		frame:SetTemplate("Default")
		T.Tint(frame)
		return frame
	end
	if not frame.SetBackdrop then Mixin(frame, BackdropTemplateMixin) end
	frame.aiqEdge = T.PixelEdge(frame)
	frame:SetBackdrop(backdropFor(frame.aiqEdge))
	T.Tint(frame)
	return frame
end

T.OPAQUE = 0.94 -- the least a window's background may show through

--- Colour a panel from the current palette. With ElvUI the template's border, shadow and alpha stay.
function T.Tint(frame)
	if not frame.SetBackdropColor or not frame.aiqBg then return end
	local c = T[frame.aiqBg] or T.bg
	local E = T.Elv()
	if E then
		-- near-opaque graphite even under ElvUI's Transparent template: the game world behind a
		-- table costs contrast (its own colours still apply when /aiq theme elvui is on)
		local fade = E.media.backdropfadecolor
		local a = frame.aiqBg == "panel" and 1 or math.max((fade and fade[4]) or 0.8, type(frame.aiqAlpha) == "number" and frame.aiqAlpha or T.OPAQUE)
		frame:SetBackdropColor(c[1], c[2], c[3], a)
		return
	end
	local a = frame.aiqAlpha or 0.95
	if frame.aiqBg == "bg" and T.bgAlpha then a = math.min(a, T.bgAlpha) end
	frame:SetBackdropColor(c[1], c[2], c[3], a)
	frame:SetBackdropBorderColor(T.line[1], T.line[2], T.line[3], 1)
end

--- Re-tint a window and everything in it after a palette switch.
function T.Repaint(root)
	if not root then return end
	T.Tint(root)
	if root.GetChildren then for _, c in ipairs({ root:GetChildren() }) do T.Repaint(c) end end
end

-- A flat text button that turns gold on hover (ElvUI: its button skin, or its close button for "x").
-- Button lettering in the theme colour (ElvUI's buttons use the game's gold font otherwise): one
-- font object each for normal, hover and the white label on a main button's fill, recoloured when
-- the theme colour changes.
function T.ButtonFonts()
	if not CreateFont then return nil end
	if not btnFonts then
		btnFonts = { normal = CreateFont("AuctionIQButtonFont"), hover = CreateFont("AuctionIQButtonHover"), dark = CreateFont("AuctionIQButtonDark") }
		for _, f in pairs(btnFonts) do if f.CopyFontObject and GameFontNormal then f:CopyFontObject(GameFontNormal) end end
	end
	if btnFonts.normal.SetTextColor then
		btnFonts.normal:SetTextColor(T.accent[1], T.accent[2], T.accent[3])
		btnFonts.hover:SetTextColor(T.fg[1], T.fg[2], T.fg[3])
		local on = T.OnAccent() -- the label on an accent-filled button (T.Primary): white, dark on a light accent
		btnFonts.dark:SetTextColor(on[1], on[2], on[3])
	end
	return btnFonts
end

function T.Button(parent, label, w, h)
	local E = T.Elv()
	if E then
		local S = E.GetModule and E:GetModule("Skins", true)
		if label == "x" and S and S.HandleCloseButton then
			local c = CreateFrame("Button", nil, parent, "UIPanelCloseButton")
			c:SetSize(w or 20, h or 20)
			S:HandleCloseButton(c)
			return c
		end
		if S and S.HandleButton then
			local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
			b:SetSize(w or 20, h or 20)
			b:SetText(label)
			S:HandleButton(b)
			local f = T.ButtonFonts()
			if f and b.SetNormalFontObject then b:SetNormalFontObject(f.normal); b:SetHighlightFontObject(f.hover) end
			return b
		end
	end
	local b = CreateFrame("Button", nil, parent, "BackdropTemplate")
	b:SetSize(w or 20, h or 20)
	T.Panel(b, "panel", 1)
	local fs = b:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
	fs:SetPoint("CENTER", 0, 1)
	fs:SetText(label)
	b.text = fs
	-- hover: the accent border and text; a main action (T.Primary) keeps its white label on the fill
	b:SetScript("OnEnter", function(self)
		self:SetBackdropBorderColor(T.accent[1], T.accent[2], T.accent[3], 1)
		if not self.aiqPrimary then fs:SetTextColor(T.fg[1], T.fg[2], T.fg[3]) end
	end)
	b:SetScript("OnLeave", function(self)
		self:SetBackdropBorderColor(T.line[1], T.line[2], T.line[3], 1)
		if self.aiqPrimary then local on = T.OnAccent(); fs:SetTextColor(on[1], on[2], on[3]) else fs:SetTextColor(T.accent[1], T.accent[2], T.accent[3]) end
	end)
	fs:SetTextColor(T.accent[1], T.accent[2], T.accent[3])
	return b
end

--- A shaded card behind a block of a window (the design's darker panels): black over the panel, and
--- with accent, a 2 px accent line along its top for the block that matters most. Returns the textures.
function T.Card(parent, x, y, w, h, accent)
	local t = parent:CreateTexture(nil, "BACKGROUND", nil, 1)
	t:SetPoint("TOPLEFT", x, y)
	t:SetSize(w, h)
	t:SetColorTexture(0, 0, 0, 0.45)
	local a
	if accent then
		a = parent:CreateTexture(nil, "BORDER")
		a:SetPoint("TOPLEFT", x, y)
		a:SetSize(w, 2)
		T.AccentTexture(a)
	end
	return t, a
end

--- The main action of a panel, as the design draws it: the button filled solid with the accent
--- colour, its label white and bold (dark on a light accent such as Priest white, so it stays
--- readable). Hovering brightens it instead of recolouring the label. Follows theme changes.
function T.Primary(b)
	if not b or not b.CreateTexture then return b end
	local t = type(b.aiqFill) == "table" and b.aiqFill or b:CreateTexture(nil, "BORDER")
	t:SetPoint("TOPLEFT", 1, -1)
	t:SetPoint("BOTTOMRIGHT", -1, 1)
	t:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 0.92)
	b.aiqFill = t
	if not primaries[b] then primaries[b] = true; primaries[#primaries + 1] = b end
	b.aiqPrimary = true
	local f = T.ButtonFonts and T.ButtonFonts()
	if f and b.SetNormalFontObject and not b.text then b:SetNormalFontObject(f.dark); b:SetHighlightFontObject(f.dark) end
	local fs = b.text or (b.GetFontString and b:GetFontString())
	if fs and fs.SetTextColor then
		T.TitleFont(fs, nil, "bold")
		local on = T.OnAccent()
		fs:SetTextColor(on[1], on[2], on[3])
	end
	return b
end

--- T.Crafting(b): whether b is showing craft progress now.
function T.Crafting(b) return b ~= nil and craftBtn == b end

--- Craft progress on a main button: once a craft of total starts from b, the button's fill grows left
--- to right with the cast (like a cast bar) and its label counts "Crafting 3 / 10" for a batch. It
--- ends when the batch is done, the cast fails or is interrupted, or no cast starts within 3 s;
--- onDone (optional) runs then, to redraw the window.
local craftBtn, craftState, craftDriver -- the button crafting now and its batch
-- made once per button: craftTick runs every frame of a cast and only resizes it
local function craftShade(b)
	local t = b.aiqShade
	if type(t) == "table" then return t end
	t = b:CreateTexture(nil, "BORDER", nil, 2)
	t:ClearAllPoints()
	t:SetPoint("TOPRIGHT", -1, -1)
	t:SetPoint("BOTTOMRIGHT", -1, 1)
	t:SetColorTexture(0, 0, 0, 0.5)
	b.aiqShade = t
	return t
end
local function craftEnd()
	local b, c = craftBtn, craftState
	craftBtn, craftState = nil, nil
	if craftDriver then craftDriver:Hide() end
	if not b then return end
	if type(b.aiqShade) == "table" then b.aiqShade:Hide() end
	local fs = b.text or (b.GetFontString and b:GetFontString())
	-- the label the window last gave it (a detail panel's buttons read in capitals), else the one it had
	local txt = type(b.label) == "string" and b.label:upper() or (c and c.label)
	if fs and txt then fs:SetText(txt) end
	if c and type(c.onDone) == "function" then pcall(c.onDone) end
end
T.CraftEnd = craftEnd
local function craftTick()
	local b, c = craftBtn, craftState
	if not (b and c) then return craftEnd() end
	local now = GetTime and GetTime() or 0
	local part = 0
	if c.startT and c.endT and c.endT > c.startT then part = math.min(1, math.max(0, (now - c.startT) / (c.endT - c.startT)))
	elseif not c.startT and now - c.clicked > 3 then return craftEnd() end
	local pct = math.min(1, (c.done + part) / c.total)
	local w = (b.GetWidth and b:GetWidth() or 0) - 2
	local shade = craftShade(b)
	local left = math.floor(w * (1 - pct) + 0.5) -- whole pixels: a fractional edge blurs
	if left > 0 then shade:SetWidth(left) end
	shade:SetShown(left > 0)
	-- the label changes once per craft, so it's set then, not every frame
	local step = math.min(c.done + 1, c.total)
	if c.shownStep ~= step or c.shownOn ~= b then
		local fs = b.text or (b.GetFontString and b:GetFontString())
		if fs then
			fs:SetText(c.total > 1 and ("Crafting %d / %d"):format(step, c.total) or "Crafting...")
			c.shownStep, c.shownOn = step, b
		end
	end
end
T.CraftTick = craftTick
local function craftEvent(_, event, unit)
	local c = craftState
	if unit ~= "player" or not c then return end
	if event == "UNIT_SPELLCAST_START" then
		local s, e = select(4, UnitCastingInfo("player"))
		if s and e then c.startT, c.endT = s / 1000, e / 1000 else c.startT, c.endT = GetTime(), GetTime() end
	elseif event == "UNIT_SPELLCAST_SUCCEEDED" then
		if not c.startT then return end -- an instant cast that isn't ours
		c.done = c.done + 1
		c.startT, c.endT = nil, nil
		c.clicked = GetTime and GetTime() or 0 -- the next craft of the batch has 3 s to start
		if c.done >= c.total then return craftEnd() end
	elseif event == "UNIT_SPELLCAST_INTERRUPTED" or event == "UNIT_SPELLCAST_FAILED" then
		if c.startT or event == "UNIT_SPELLCAST_INTERRUPTED" then return craftEnd() end
	end
	craftTick()
end
function T.CraftProgress(b, total, onDone)
	if not (b and b.CreateTexture and CreateFrame) then return end
	if craftBtn and craftBtn ~= b then craftEnd() end
	if not craftDriver then
		craftDriver = CreateFrame("Frame")
		-- the player's casts only: every nameplate's casts would otherwise reach Lua
		local reg = craftDriver.RegisterUnitEvent
		for _, ev in ipairs({ "UNIT_SPELLCAST_START", "UNIT_SPELLCAST_SUCCEEDED", "UNIT_SPELLCAST_INTERRUPTED", "UNIT_SPELLCAST_FAILED" }) do
			if reg then pcall(reg, craftDriver, ev, "player") else pcall(craftDriver.RegisterEvent, craftDriver, ev) end -- the handler keeps to the player too
		end
		craftDriver:SetScript("OnEvent", craftEvent)
		craftDriver:SetScript("OnUpdate", craftTick)
	end
	local fs = b.text or (b.GetFontString and b:GetFontString())
	local old = craftBtn == b and craftState
	craftState = { total = math.max(1, tonumber(total) or 1), done = 0, clicked = GetTime and GetTime() or 0,
		label = old and old.label or (fs and fs.GetText and fs:GetText()), onDone = onDone }
	craftBtn = b
	craftDriver:Show()
	craftTick()
end

--- n screen pixels, in a region's units at its scale: a 1 px line stays one crisp pixel at any UI
--- scale instead of blurring across two or vanishing.
function T.Px(region, n)
	n = n or 1
	local scale = region and region.GetEffectiveScale and region:GetEffectiveScale()
	local h = GetPhysicalScreenSize and select(2, GetPhysicalScreenSize())
	if type(scale) ~= "number" or scale <= 0 or type(h) ~= "number" or h <= 0 then return n end
	return n * 768 / h / scale
end

--- A card as the design draws it: a dark block (#1a1a1a) with a black 1 px border, behind a table or a
--- panel's block. Returns the background texture.
function T.BorderCard(parent, x, y, w, h, layer)
	local bg = parent:CreateTexture(nil, layer or "BACKGROUND", nil, 1)
	bg:SetPoint("TOPLEFT", x, y)
	bg:SetSize(w, h)
	bg:SetColorTexture(0.102, 0.102, 0.102, 0.94)
	local edges = {}
	local p = T.Px(parent)
	for k, e in ipairs({ { 0, 0, w, p }, { 0, -(h - p), w, p }, { 0, 0, p, h }, { w - p, 0, p, h } }) do
		local t = parent:CreateTexture(nil, layer or "BACKGROUND", nil, 2)
		t:SetPoint("TOPLEFT", x + e[1], y + e[2])
		t:SetSize(e[3], e[4])
		t:SetColorTexture(0, 0, 0, 1)
		edges[k] = t
	end
	bg.edges = edges
	--- Move and resize the card with its border.
	function bg.Place(_, nx, ny, nw, nh)
		bg:ClearAllPoints(); bg:SetPoint("TOPLEFT", nx, ny); bg:SetSize(nw, nh)
		for k, e in ipairs({ { 0, 0, nw, p }, { 0, -(nh - p), nw, p }, { 0, 0, p, nh }, { nw - p, 0, p, nh } }) do
			edges[k]:ClearAllPoints(); edges[k]:SetPoint("TOPLEFT", nx + e[1], ny + e[2]); edges[k]:SetSize(e[3], e[4])
		end
	end
	function bg.Visible(_, on) bg:SetShown(on); for _, t in ipairs(edges) do t:SetShown(on) end end
	return bg
end

--- A tab as the design draws it: bold text, muted until it's the open one, which turns the accent
--- colour with a 2 px accent line under it. T.SetTab(b, on) switches it.
function T.Tab(parent, label, w, h)
	local b = CreateFrame("Button", nil, parent)
	b:SetSize(w, h or 22)
	local fs = b:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	fs:SetPoint("CENTER", 0, 1)
	fs:SetText(label)
	T.TitleFont(fs, nil, "bold")
	b.text = fs
	local line = b:CreateTexture(nil, "ARTWORK")
	line:SetPoint("BOTTOMLEFT", 2, 0)
	line:SetSize(w - 4, 2)
	line:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 1)
	b.line = line
	b:SetScript("OnEnter", function(self) if not self.on then fs:SetTextColor(T.fg[1], T.fg[2], T.fg[3]) end end)
	b:SetScript("OnLeave", function(self) T.SetTab(self, self.on); GameTooltip:Hide() end)
	T.SetTab(b, false)
	return b
end
function T.SetTab(b, on)
	if not b then return end
	b.on = on and true or false
	local c = on and T.accent or T.muted
	if b.text and b.text.SetTextColor then b.text:SetTextColor(c[1], c[2], c[3]) end
	if b.line then
		b.line:SetColorTexture(T.accent[1], T.accent[2], T.accent[3], 1)
		b.line:SetShown(on and true or false)
	end
end

-- ElvUI sets its media during its own login; take its colours once everything has loaded.
T.Use("auctioniq")
AuctionIQ.On("PLAYER_LOGIN", function()
	T.Use(T.palette)
	-- ElvUI tells its listeners when the value colour changes (ToxiUI's theme settings): follow it
	local E = T.Elv()
	if E and type(E.valueColorUpdateFuncs) == "table" then
		E.valueColorUpdateFuncs[function() T.Follow() end] = true
	end
end)
