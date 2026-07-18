--[[
    WinCondition - UI/Briefing.lua

    The strategy "dossier" card shown at arena start (on MATCHUP_RESOLVED).

    Shows: comp-vs-comp header + difficulty, win condition, kill order (numbered,
    class-colored), dangers, opener, notes, and class-colored enemy portraits.

    Behavior:
      * Auto-hides after appearance.autoHideSeconds (default 9), then collapses
        to a small handle you can click to re-expand.
      * A pin (◉) button cancels the auto-hide timer.
      * Honors appearance settings (anchor, scale, opacity, density).

    Built with plain textures/fontstrings (no BackdropTemplate dependency) so it
    works across Classic client versions. Only the "dossier" layout is
    implemented for MVP; compact/corner are stubbed for later.
]]

local _, ns = ...
local AC = ns.AC
local Matchup = AC.Matchup

local Briefing = AC:NewModule("Briefing")
AC.Briefing = Briefing

local CARD_WIDTH = 280
local PAD = 14

local frame, collapsed, pinned
local autoHideCancel
local linePool = {}

--------------------------------------------------------------------------------
-- Small helpers
--------------------------------------------------------------------------------

local function classColor(token)
    local c = RAID_CLASS_COLORS and RAID_CLASS_COLORS[token]
    if c then return c.r, c.g, c.b end
    return 0.9, 0.9, 0.9
end

local function settings()
    return (AC:GetSettings() and AC:GetSettings().appearance) or {}
end

-- Backing texture for a frame (manual background + border feel).
local function paintBackground(f, r, g, b, a)
    local bg = f:CreateTexture(nil, "BACKGROUND")
    bg:SetAllPoints(f)
    bg:SetColorTexture(r, g, b, a)
    return bg
end

--------------------------------------------------------------------------------
-- Text line pool (rebuilt every Show)
--------------------------------------------------------------------------------

local poolIndex = 0
local function resetLines()
    poolIndex = 0
    for _, fs in ipairs(linePool) do fs:Hide() end
end

-- Acquire a fontstring from the pool, anchored at (x, yTop) inside the content.
local function line(parent, fontObject, x, y, width, justify)
    poolIndex = poolIndex + 1
    local fs = linePool[poolIndex]
    if not fs then
        fs = parent:CreateFontString(nil, "OVERLAY")
        linePool[poolIndex] = fs
    end
    fs:SetParent(parent)
    fs:SetFontObject(fontObject or GameFontHighlightSmall)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", parent, "TOPLEFT", x, -y)
    fs:SetWidth(width or (CARD_WIDTH - x - PAD))
    fs:SetJustifyH(justify or "LEFT")
    fs:SetJustifyV("TOP")
    fs:Show()
    return fs
end

--------------------------------------------------------------------------------
-- Frame construction (lazy, once)
--------------------------------------------------------------------------------

local content, header, subHeader, portraitRow, pinButton, closeButton
local handle

local function buildFrame()
    if frame then return end

    frame = CreateFrame("Frame", "WinConditionBriefing", UIParent)
    frame:SetWidth(CARD_WIDTH)
    frame:SetHeight(200) -- adjusted dynamically
    frame:SetFrameStrata("HIGH")
    frame:SetClampedToScreen(true)
    frame:EnableMouse(true)
    frame:SetMovable(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", frame.StopMovingOrSizing)

    paintBackground(frame, 0.05, 0.06, 0.08, 0.95)

    -- Thin top accent bar.
    local accent = frame:CreateTexture(nil, "ARTWORK")
    accent:SetColorTexture(0.20, 1.0, 0.60, 0.9)
    accent:SetPoint("TOPLEFT", frame, "TOPLEFT", 0, 0)
    accent:SetPoint("TOPRIGHT", frame, "TOPRIGHT", 0, 0)
    accent:SetHeight(3)

    -- Header (comp vs comp).
    header = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    header:SetPoint("TOPLEFT", frame, "TOPLEFT", PAD, -PAD)
    header:SetPoint("RIGHT", frame, "RIGHT", -46, 0)
    header:SetJustifyH("LEFT")

    -- Sub header (difficulty + bracket).
    subHeader = frame:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    subHeader:SetPoint("TOPLEFT", header, "BOTTOMLEFT", 0, -2)

    -- Enemy portrait row sits just under the sub header.
    portraitRow = CreateFrame("Frame", nil, frame)
    portraitRow:SetPoint("TOPLEFT", subHeader, "BOTTOMLEFT", 0, -6)
    portraitRow:SetSize(CARD_WIDTH - PAD * 2, 22)

    -- Content region holds all the pooled text lines.
    content = CreateFrame("Frame", nil, frame)
    content:SetPoint("TOPLEFT", portraitRow, "BOTTOMLEFT", 0, -8)
    content:SetPoint("RIGHT", frame, "RIGHT", -PAD, 0)
    content:SetHeight(10)

    -- Pin button (cancels auto-hide). Uses Blizzard's lock-button textures so
    -- it renders on every client (font glyphs like ◉ aren't in the game font).
    pinButton = CreateFrame("Button", nil, frame)
    pinButton:SetSize(20, 20)
    pinButton:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -28, -10)
    pinButton:SetNormalTexture("Interface\\Buttons\\LockButton-Unlocked-Up")
    pinButton:SetPushedTexture("Interface\\Buttons\\LockButton-Locked-Up")
    pinButton:SetHighlightTexture("Interface\\Buttons\\ButtonHilight-Square", "ADD")
    pinButton:SetScript("OnClick", function() Briefing:TogglePin() end)
    pinButton:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:SetText(pinned and "Unpin (resume auto-hide)" or "Pin (stop auto-hide)")
        GameTooltip:Show()
    end)
    pinButton:SetScript("OnLeave", function() GameTooltip:Hide() end)

    -- Close/collapse button (minimize texture).
    closeButton = CreateFrame("Button", nil, frame)
    closeButton:SetSize(20, 20)
    closeButton:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -6, -10)
    closeButton:SetNormalTexture("Interface\\Buttons\\UI-Panel-MinimizeButton-Up")
    closeButton:SetPushedTexture("Interface\\Buttons\\UI-Panel-MinimizeButton-Down")
    closeButton:SetHighlightTexture("Interface\\Buttons\\UI-Panel-MinimizeButton-Highlight", "ADD")
    closeButton:SetScript("OnClick", function() Briefing:Collapse() end)
    closeButton:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:SetText("Collapse")
        GameTooltip:Show()
    end)
    closeButton:SetScript("OnLeave", function() GameTooltip:Hide() end)

    -- Collapsed handle (separate small frame). Plain text only (no glyphs).
    handle = CreateFrame("Button", "WinConditionBriefingHandle", UIParent)
    handle:SetSize(170, 22)
    paintBackground(handle, 0.05, 0.06, 0.08, 0.95)
    handle.text = handle:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    handle.text:SetPoint("LEFT", handle, "LEFT", 8, 0)
    handle.text:SetText("|cff33ff99WinCondition|r  (click to expand)")
    handle:SetScript("OnClick", function() Briefing:Expand() end)
    handle:SetHighlightTexture("Interface\\Buttons\\ButtonHilight-Square", "ADD")
    handle:Hide()

    Briefing:ApplyAppearance()
end

--------------------------------------------------------------------------------
-- Enemy portraits
--------------------------------------------------------------------------------

local portraitPool = {}
local function buildPortraits(classes)
    for _, p in ipairs(portraitPool) do p:Hide() end
    if not classes then return end

    local x = 0
    for i, token in ipairs(classes) do
        local p = portraitPool[i]
        if not p then
            p = CreateFrame("Frame", nil, portraitRow)
            p:SetSize(20, 20)
            p.bg = p:CreateTexture(nil, "ARTWORK")
            p.bg:SetAllPoints()
            p.letter = p:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
            p.letter:SetAllPoints()
            p.letter:SetJustifyH("CENTER")
            portraitPool[i] = p
        end
        p:ClearAllPoints()
        p:SetPoint("LEFT", portraitRow, "LEFT", x, 0)
        local r, g, b = classColor(token)
        p.bg:SetColorTexture(r, g, b, 0.85)
        p.letter:SetText(Matchup.CLASS_LETTER[token] or "?")
        p.letter:SetTextColor(0, 0, 0)
        p:Show()
        x = x + 24
    end
end

--------------------------------------------------------------------------------
-- Rendering
--------------------------------------------------------------------------------

-- Render a bulleted list section; returns the new y offset.
local function renderList(title, items, y, color)
    if not items or #items == 0 then return y end
    local h = line(content, GameFontNormalSmall, 0, y, CARD_WIDTH - PAD * 2)
    h:SetText(title)
    h:SetTextColor(0.6, 0.8, 1.0)
    y = y + 16
    for _, item in ipairs(items) do
        local l = line(content, GameFontHighlightSmall, 8, y, CARD_WIDTH - PAD * 2 - 8)
        l:SetText("\226\128\162 " .. item) -- bullet
        if color then l:SetTextColor(unpack(color)) end
        y = y + (l:GetStringHeight() + 3)
    end
    return y + 6
end

function Briefing:Render(data)
    buildFrame()
    resetLines()

    local strat = data.strategy
    local friendlyNick = data.friendlyComp ~= "" and data.friendlyComp or "?"
    local enemyNick = data.enemyDisplay or data.enemyComp or "?"

    -- While the enemy side is still revealing (prep phase / stealth), show its
    -- in-progress state rather than a misleading final comp name.
    local scouting = data.enemyComplete == false
    if scouting then
        if not data.enemyKnown or data.enemyKnown == 0 then
            enemyNick = "|cffaaaaaascouting\226\128\166|r" -- nothing seen yet
        else
            enemyNick = enemyNick .. "|cffaaaaaa\226\128\166|r" -- partial: "RM…"
        end
    end

    header:SetText(("%s vs %s"):format(friendlyNick, enemyNick))

    local diff = strat and strat.difficulty or "Unknown"
    -- e.g. "3v3  •  Hard  •  Rogue / Frost Mage / Disc Priest"
    local sub = ("%s  \226\128\162  %s"):format(data.bracket or "?", diff)
    if data.enemyReadable then
        sub = sub .. ("  \226\128\162  %s"):format(data.enemyReadable)
    end
    subHeader:SetText(sub)

    buildPortraits(data.enemyClasses)

    local y = 0

    if strat then
        -- Win condition (highlighted block).
        local wcTitle = line(content, GameFontNormalSmall, 0, y, CARD_WIDTH - PAD * 2)
        wcTitle:SetText("WIN CONDITION")
        wcTitle:SetTextColor(0.20, 1.0, 0.60)
        y = y + 16
        local wc = line(content, GameFontHighlight, 8, y, CARD_WIDTH - PAD * 2 - 8)
        wc:SetText(strat.winCondition or "-")
        y = y + (wc:GetStringHeight() + 8)

        -- Kill order (numbered, class-colored where we can match a class).
        if strat.kill_order and #strat.kill_order > 0 then
            local koTitle = line(content, GameFontNormalSmall, 0, y, CARD_WIDTH - PAD * 2)
            koTitle:SetText("KILL ORDER")
            koTitle:SetTextColor(0.6, 0.8, 1.0)
            y = y + 16
            for i, target in ipairs(strat.kill_order) do
                local l = line(content, GameFontHighlightSmall, 8, y, CARD_WIDTH - PAD * 2 - 8)
                l:SetText(("%d. %s"):format(i, target))
                local token = string.upper(target)
                if RAID_CLASS_COLORS and RAID_CLASS_COLORS[token] then
                    l:SetTextColor(classColor(token))
                end
                y = y + (l:GetStringHeight() + 3)
            end
            y = y + 6
        end

        local density = settings().density or "standard"

        y = renderList("DANGERS", strat.dangers, y, { 1.0, 0.5, 0.4 })

        if density ~= "minimal" then
            y = renderList("OPENER", strat.opener, y)
        end
        if density == "detailed" then
            y = renderList("NOTES", strat.notes, y, { 0.8, 0.8, 0.8 })
        end
    else
        -- Graceful fallback when no strategy entry exists.
        local l = line(content, GameFontHighlight, 0, y, CARD_WIDTH - PAD * 2)
        l:SetText("No strategy on file for this matchup yet.\nAdd one in WinCondition settings.")
        y = y + (l:GetStringHeight() + 8)
    end

    -- Size the content + frame to fit.
    content:SetHeight(math.max(10, y))
    local total = PAD + header:GetStringHeight() + 4 + subHeader:GetStringHeight()
        + 6 + 22 + 8 + y + PAD
    frame:SetHeight(total)
end

--------------------------------------------------------------------------------
-- Show / hide / collapse / pin
--------------------------------------------------------------------------------

function Briefing:ApplyAppearance()
    if not frame then return end
    local s = settings()
    frame:SetScale(s.scale or 1.0)
    frame:SetAlpha(s.opacity or 0.95)

    frame:ClearAllPoints()
    local anchor = s.anchor or "CENTER"
    -- Offset a little from the very center so it doesn't cover the unit frames.
    frame:SetPoint(anchor, UIParent, anchor, 0, anchor == "CENTER" and 120 or 0)

    if handle then
        handle:ClearAllPoints()
        handle:SetPoint(anchor, UIParent, anchor, 0, anchor == "CENTER" and 180 or 0)
        handle:SetScale(s.scale or 1.0)
    end
end

local function startAutoHide()
    if autoHideCancel then autoHideCancel(); autoHideCancel = nil end
    if pinned then return end
    local secs = settings().autoHideSeconds or 9
    if secs <= 0 then return end
    autoHideCancel = AC:After(secs, function()
        autoHideCancel = nil
        if not pinned and frame and frame:IsShown() then
            Briefing:Collapse()
        end
    end)
end

function Briefing:Show(data)
    self.lastData = data
    self:Render(data)
    self:ApplyAppearance()
    collapsed = false
    if handle then handle:Hide() end
    frame:Show()
    startAutoHide()
end

function Briefing:Hide()
    if autoHideCancel then autoHideCancel(); autoHideCancel = nil end
    if frame then frame:Hide() end
    if handle then handle:Hide() end
end

function Briefing:Collapse()
    if not frame then return end
    if autoHideCancel then autoHideCancel(); autoHideCancel = nil end
    collapsed = true
    frame:Hide()
    if handle then handle:Show() end
end

function Briefing:Expand()
    if not frame then return end
    collapsed = false
    if handle then handle:Hide() end
    frame:Show()
    startAutoHide()
end

function Briefing:TogglePin()
    pinned = not pinned
    -- Swap the lock icon to reflect state (locked = pinned).
    pinButton:SetNormalTexture(pinned
        and "Interface\\Buttons\\LockButton-Locked-Up"
        or  "Interface\\Buttons\\LockButton-Unlocked-Up")
    if pinned then
        if autoHideCancel then autoHideCancel(); autoHideCancel = nil end
        AC:Print("briefing pinned")
    else
        startAutoHide()
        AC:Print("briefing unpinned")
    end
end

--------------------------------------------------------------------------------
-- Wiring
--------------------------------------------------------------------------------

function Briefing:OnEnable()
    AC:On("MATCHUP_RESOLVED", function(_, data)
        Briefing:Show(data)
    end)
    -- Live-update when appearance settings change in the options panel.
    AC:On("SETTINGS_CHANGED", function()
        Briefing:ApplyAppearance()
        if frame and frame:IsShown() and Briefing.lastData then
            Briefing:Render(Briefing.lastData)
        end
    end)
end
