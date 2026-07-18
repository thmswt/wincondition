--[[
    WinCondition - UI/Settings.lua

    The configuration panel (registered into the Interface > AddOns options).
    Live-updates the overlay: every setter writes to WinConditionDB and fires
    "SETTINGS_CHANGED" so the Briefing reflects changes immediately.

    Sections:
      * Team Setup        - your comp per bracket
      * Appearance        - layout, density, anchor, scale, opacity, auto-hide
      * Alerts & Audio    - master/audio toggles, per-category toggles, mode
      * Strategy Database - edit fields for a chosen matchup
      * Test / Demo       - run / stop Test Mode with a chosen scenario

    Dropdowns are implemented as simple "cycle" buttons to keep the code compact
    and version-proof across Classic clients.
]]

local _, ns = ...
local AC = ns.AC

local Settings = AC:NewModule("Settings")
AC.Settings = Settings

local function S() return AC:GetSettings() end
local function changed() AC:Fire("SETTINGS_CHANGED") end

--------------------------------------------------------------------------------
-- Widget helpers (operate on a content frame, advancing a y cursor)
--------------------------------------------------------------------------------

local function sectionHeader(parent, y, text)
    local fs = parent:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    fs:SetPoint("TOPLEFT", parent, "TOPLEFT", 16, -y)
    fs:SetText(text)
    fs:SetTextColor(0.20, 1.0, 0.60)
    return y + 26
end

local function label(parent, y, x, text)
    local fs = parent:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    fs:SetPoint("TOPLEFT", parent, "TOPLEFT", x or 24, -y)
    fs:SetText(text)
    return fs
end

local function makeCheck(parent, y, text, getter, setter)
    local cb = CreateFrame("CheckButton", nil, parent, "UICheckButtonTemplate")
    cb:SetPoint("TOPLEFT", parent, "TOPLEFT", 20, -y)
    cb:SetSize(24, 24)
    cb.text = cb:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    cb.text:SetPoint("LEFT", cb, "RIGHT", 2, 0)
    cb.text:SetText(text)
    cb:SetChecked(getter() and true or false)
    cb:SetScript("OnClick", function(self)
        setter(self:GetChecked() and true or false)
        changed()
    end)
    return y + 26
end

-- A self-contained slider built from a bare Slider frame + explicit track/thumb
-- textures. Avoids OptionsSliderTemplate, which didn't render reliably on the
-- target client.
local sliderCount = 0
local function makeSlider(parent, y, text, minV, maxV, step, getter, setter)
    sliderCount = sliderCount + 1
    label(parent, y, 26, text)

    local slider = CreateFrame("Slider", "WinConditionSlider" .. sliderCount, parent)
    slider:SetOrientation("HORIZONTAL")
    slider:SetSize(200, 18)
    slider:SetPoint("TOPLEFT", parent, "TOPLEFT", 26, -(y + 16))

    -- Visible track behind the thumb.
    local track = slider:CreateTexture(nil, "BACKGROUND")
    track:SetColorTexture(0, 0, 0, 0.6)
    track:SetPoint("LEFT", slider, "LEFT", 0, 0)
    track:SetPoint("RIGHT", slider, "RIGHT", 0, 0)
    track:SetHeight(6)
    local trackHi = slider:CreateTexture(nil, "BORDER")
    trackHi:SetColorTexture(0.20, 1.0, 0.60, 0.25)
    trackHi:SetPoint("TOPLEFT", track, "TOPLEFT")
    trackHi:SetPoint("BOTTOMRIGHT", track, "BOTTOMRIGHT")

    -- Draggable thumb.
    slider:SetThumbTexture("Interface\\Buttons\\UI-SliderBar-Button-Horizontal")
    local thumb = slider:GetThumbTexture()
    if thumb then thumb:SetSize(20, 20) end

    slider:SetMinMaxValues(minV, maxV)
    slider:SetValueStep(step)
    if slider.SetObeyStepOnDrag then slider:SetObeyStepOnDrag(true) end
    slider:SetValue(getter())

    slider.valueText = parent:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    slider.valueText:SetPoint("LEFT", slider, "RIGHT", 14, 0)
    local function refresh(v)
        slider.valueText:SetText(("%.2f"):format(v))
    end
    refresh(getter())
    slider:SetScript("OnValueChanged", function(_, v)
        refresh(v)
        setter(v)
        changed()
    end)
    return y + 48
end

local function makeCycle(parent, y, text, values, getter, setter)
    label(parent, y, 24, text)
    local btn = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    btn:SetSize(130, 22)
    btn:SetPoint("TOPLEFT", parent, "TOPLEFT", 150, -(y - 2))
    local function currentIndex()
        local cur = getter()
        for i, v in ipairs(values) do if v == cur then return i end end
        return 1
    end
    btn:SetText(tostring(getter()))
    btn:SetScript("OnClick", function()
        local idx = currentIndex() % #values + 1
        setter(values[idx])
        btn:SetText(tostring(values[idx]))
        changed()
    end)
    return y + 28
end

local function makeEdit(parent, y, text, width, getter, setter)
    label(parent, y, 24, text)
    local eb = CreateFrame("EditBox", nil, parent, "InputBoxTemplate")
    eb:SetSize(width or 160, 22)
    eb:SetPoint("TOPLEFT", parent, "TOPLEFT", 160, -(y - 2))
    eb:SetAutoFocus(false)
    eb:SetText(getter() or "")
    eb:SetCursorPosition(0)
    local function commit()
        setter(eb:GetText())
        changed()
        eb:ClearFocus()
    end
    eb:SetScript("OnEnterPressed", commit)
    eb:SetScript("OnEditFocusLost", commit) -- save on blur
    return y + 28, eb
end

local function makeButton(parent, y, x, text, width, onClick)
    local btn = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    btn:SetSize(width or 120, 24)
    btn:SetPoint("TOPLEFT", parent, "TOPLEFT", x, -y)
    btn:SetText(text)
    btn:SetScript("OnClick", onClick)
    return btn
end

-- Serialize/deserialize list fields as " | " separated text for editing.
local function listToText(list)
    if not list then return "" end
    return table.concat(list, " | ")
end
local function textToList(text)
    local out = {}
    for item in (text or ""):gmatch("[^|]+") do
        local trimmed = item:gsub("^%s+", ""):gsub("%s+$", "")
        if trimmed ~= "" then out[#out + 1] = trimmed end
    end
    return out
end

--------------------------------------------------------------------------------
-- Panel construction
--------------------------------------------------------------------------------

local panel, content
-- State for the strategy editor.
local stratState = { keys = {}, index = 1 }

local function refreshStrategyKeys()
    -- Browse all known matchups (built-ins + user overrides).
    stratState.keys = AC.StrategyDB:AllKeys()
    if stratState.index > #stratState.keys then stratState.index = 1 end
end

-- Shallow-ish copy of a guide so edits become a user override without mutating
-- the shared built-in table.
local function copyGuide(g)
    local out = { difficulty = g.difficulty, winCondition = g.winCondition, bracket = g.bracket }
    for _, f in ipairs({ "kill_order", "dangers", "opener", "notes" }) do
        if g[f] then
            out[f] = {}
            for i, v in ipairs(g[f]) do out[f][i] = v end
        end
    end
    return out
end

-- Ensure an editable override exists for key, seeded from the effective guide.
local function ensureOverride(key)
    local existing = WinConditionDB.strategyDB[key]
    if existing then return existing end
    local effective = AC.StrategyDB:GetGuide(key)
    local override = effective and copyGuide(effective) or {}
    WinConditionDB.strategyDB[key] = override
    return override
end

local function buildPanel()
    if panel then return end

    panel = CreateFrame("Frame", "WinConditionOptionsPanel", UIParent)
    panel.name = "WinCondition"

    -- Scroll frame so the (tall) content fits any resolution.
    local scroll = CreateFrame("ScrollFrame", "WinConditionOptionsScroll", panel, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", panel, "TOPLEFT", 4, -8)
    scroll:SetPoint("BOTTOMRIGHT", panel, "BOTTOMRIGHT", -28, 8)

    content = CreateFrame("Frame", nil, scroll)
    content:SetSize(560, 1000)
    scroll:SetScrollChild(content)

    local y = 8

    -- Title.
    local title = content:CreateFontString(nil, "OVERLAY", "GameFontNormalHuge")
    title:SetPoint("TOPLEFT", content, "TOPLEFT", 16, -y)
    title:SetText("WinCondition")
    y = y + 40

    --------------------------------------------------------------------------
    -- Team Setup
    --------------------------------------------------------------------------
    y = sectionHeader(content, y, "Team Setup")
    for _, bracket in ipairs({ "2v2", "3v3", "5v5" }) do
        y = (makeEdit(content, y, "Your comp (" .. bracket .. ")", 140,
            function() return S().teamSetup[bracket] end,
            function(v) S().teamSetup[bracket] = (v:gsub("^%s+", ""):gsub("%s+$", "")) end))
    end
    y = y + 8

    --------------------------------------------------------------------------
    -- Appearance
    --------------------------------------------------------------------------
    y = sectionHeader(content, y, "Appearance")
    y = makeCycle(content, y, "Layout", { "dossier", "compact", "corner" },
        function() return S().appearance.layout end,
        function(v) S().appearance.layout = v end)
    y = makeCycle(content, y, "Density", { "minimal", "standard", "detailed" },
        function() return S().appearance.density end,
        function(v) S().appearance.density = v end)
    y = makeCycle(content, y, "Anchor", { "CENTER", "TOP", "TOPLEFT", "TOPRIGHT", "LEFT", "RIGHT" },
        function() return S().appearance.anchor end,
        function(v) S().appearance.anchor = v end)
    y = makeSlider(content, y, "Scale", 0.6, 1.6, 0.05,
        function() return S().appearance.scale end,
        function(v) S().appearance.scale = v end)
    y = makeSlider(content, y, "Opacity", 0.3, 1.0, 0.05,
        function() return S().appearance.opacity end,
        function(v) S().appearance.opacity = v end)
    y = makeSlider(content, y, "Auto-hide (seconds, 0 = never)", 0, 30, 1,
        function() return S().appearance.autoHideSeconds end,
        function(v) S().appearance.autoHideSeconds = v end)
    y = y + 8

    --------------------------------------------------------------------------
    -- Alerts & Audio
    --------------------------------------------------------------------------
    y = sectionHeader(content, y, "Alerts & Audio")
    y = makeCheck(content, y, "Enable reminders",
        function() return S().alerts.enabled end,
        function(v) S().alerts.enabled = v end)
    y = makeCheck(content, y, "Audio cue",
        function() return S().alerts.audio end,
        function(v) S().alerts.audio = v end)
    y = makeCycle(content, y, "Audio mode", { "beep", "voice" },
        function() return S().alerts.mode end,
        function(v) S().alerts.mode = v end)
    y = makeSlider(content, y, "Volume", 0.0, 1.0, 0.05,
        function() return S().alerts.volume end,
        function(v) S().alerts.volume = v end)
    for _, cat in ipairs({ "trinket", "cooldown", "cc", "danger" }) do
        y = makeCheck(content, y, "Alert: " .. cat,
            function() return S().alerts.categories[cat] end,
            function(v) S().alerts.categories[cat] = v end)
    end
    y = y + 8

    --------------------------------------------------------------------------
    -- Strategy Database (simple per-matchup editor)
    --------------------------------------------------------------------------
    y = sectionHeader(content, y, "Strategy Database")
    refreshStrategyKeys()

    local keyLabel = label(content, y, 24, "Matchup:")
    local keyName = content:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    keyName:SetPoint("LEFT", keyLabel, "RIGHT", 8, 0)
    y = y + 24

    local fields = {}
    local function currentKey()
        return stratState.keys[stratState.index]
    end
    local function loadEntry()
        local key = currentKey()
        local e = (key and AC.StrategyDB:GetGuide(key)) or {}
        local overridden = key and WinConditionDB.strategyDB[key] ~= nil
        keyName:SetText((key or "(none)") .. (overridden and "  |cffffd200(edited)|r" or ""))
        fields.winCondition:SetText(e.winCondition or "")
        fields.kill_order:SetText(listToText(e.kill_order))
        fields.dangers:SetText(listToText(e.dangers))
        fields.opener:SetText(listToText(e.opener))
        fields.notes:SetText(listToText(e.notes))
        for _, f in pairs(fields) do f:SetCursorPosition(0) end
    end

    -- Prev / Next selector.
    makeButton(content, y, 24, "< Prev", 70, function()
        if #stratState.keys == 0 then return end
        stratState.index = (stratState.index - 2) % #stratState.keys + 1
        loadEntry()
    end)
    makeButton(content, y, 100, "Next >", 70, function()
        if #stratState.keys == 0 then return end
        stratState.index = stratState.index % #stratState.keys + 1
        loadEntry()
    end)
    makeButton(content, y, 176, "Reset to default", 130, function()
        local key = currentKey()
        if key and WinConditionDB.strategyDB[key] then
            WinConditionDB.strategyDB[key] = nil -- drop override; built-in returns
            loadEntry()
            changed()
        end
    end)
    y = y + 32

    local function stratEdit(text, fieldKey, isWinCond)
        local newY, eb = makeEdit(content, y, text, 320,
            function() return "" end, function() end)
        -- Saving creates/updates a user override (built-ins stay pristine).
        eb:SetScript("OnEditFocusLost", function()
            local key = currentKey()
            if not key then return end
            local e = ensureOverride(key)
            if isWinCond then
                e.winCondition = eb:GetText()
            else
                e[fieldKey] = textToList(eb:GetText())
            end
            keyName:SetText(key .. "  |cffffd200(edited)|r")
            changed()
        end)
        eb:SetScript("OnEnterPressed", function() eb:ClearFocus() end)
        fields[fieldKey] = eb
        y = newY
    end

    stratEdit("Win condition", "winCondition", true)
    stratEdit("Kill order (a | b)", "kill_order")
    stratEdit("Dangers (a | b)", "dangers")
    stratEdit("Opener (a | b)", "opener")
    stratEdit("Notes (a | b)", "notes")
    loadEntry()
    y = y + 8

    --------------------------------------------------------------------------
    -- Test / Demo
    --------------------------------------------------------------------------
    y = sectionHeader(content, y, "Test / Demo")
    local demo = { bracket = "3v3", friendly = nil, enemy = "RMP" }
    y = (makeEdit(content, y, "Friendly comp", 140,
        function() return demo.friendly or (S().teamSetup["3v3"]) end,
        function(v) demo.friendly = (v:gsub("^%s+", ""):gsub("%s+$", "")) end))
    y = (makeEdit(content, y, "Enemy comp", 140,
        function() return demo.enemy end,
        function(v) demo.enemy = (v:gsub("^%s+", ""):gsub("%s+$", "")) end))
    y = makeCycle(content, y, "Bracket", { "2v2", "3v3", "5v5" },
        function() return demo.bracket end,
        function(v) demo.bracket = v end)

    makeButton(content, y, 24, "Test", 110, function()
        AC.Mock:Start({ bracket = demo.bracket, friendly = demo.friendly, enemy = demo.enemy })
    end)
    makeButton(content, y, 144, "Stop Test", 110, function()
        AC.Mock:Stop()
    end)
    y = y + 40

    content:SetHeight(y + 20)

    -- Register with the Interface options (Classic API).
    -- NOTE: our module is also named "Settings", which shadows the global
    -- Settings API in this file -- always reach the Blizzard API via _G.Settings.
    if InterfaceOptions_AddCategory then
        InterfaceOptions_AddCategory(panel)
    elseif _G.Settings and _G.Settings.RegisterCanvasLayoutCategory then
        local category = _G.Settings.RegisterCanvasLayoutCategory(panel, panel.name)
        _G.Settings.RegisterAddOnCategory(category)
        AC.Settings._category = category
    end
end

function Settings:Open()
    buildPanel()
    if InterfaceOptionsFrame_OpenToCategory then
        InterfaceOptionsFrame_OpenToCategory(panel)
        InterfaceOptionsFrame_OpenToCategory(panel) -- twice: known Blizzard quirk
    elseif _G.Settings and _G.Settings.OpenToCategory and AC.Settings._category then
        _G.Settings.OpenToCategory(AC.Settings._category:GetID())
    end
end

function Settings:OnEnable()
    buildPanel()
end
