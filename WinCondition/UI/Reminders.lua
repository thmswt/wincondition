--[[
    WinCondition - UI/Reminders.lua

    Rule-based, INFORMATIONAL coaching reminders shown as small fading toasts,
    e.g. "Priest Trinket Used", "Rogue Cloak Used", "Danger: Ice Block".

    Two feeds drive the same Trigger():
      1. A minimal live combat-log watcher (Phase 1 subset of what Phase 2's
         CombatLog module will eventually provide) that recognizes a handful of
         important spells by name while in an arena.
      2. The internal "COACH_EVENT" message, which Test Mode (Core/Mock.lua)
         fires to exercise the system without a real arena.

    These are display-only. WinCondition never recommends or performs actions.
]]

local _, ns = ...
local AC = ns.AC

local Reminders = AC:NewModule("Reminders")
AC.Reminders = Reminders

--------------------------------------------------------------------------------
-- Toast UI (a small vertical stack of fading messages)
--------------------------------------------------------------------------------

local MAX_TOASTS = 4
local TOAST_SECONDS = 4
local toastFrame, toastPool = nil, {}
local active = {} -- list of {fs, expireCancel}

local CATEGORY_COLOR = {
    trinket  = { 1.0, 0.85, 0.2 },
    cooldown = { 0.5, 0.8, 1.0 },
    cc       = { 0.8, 0.5, 1.0 },
    danger   = { 1.0, 0.45, 0.4 },
    info     = { 0.9, 0.9, 0.9 },
}

local function ensureToastFrame()
    if toastFrame then return end
    toastFrame = CreateFrame("Frame", "WinConditionToasts", UIParent)
    toastFrame:SetSize(360, 120)
    toastFrame:SetPoint("TOP", UIParent, "TOP", 0, -160)
    toastFrame:SetFrameStrata("HIGH")
end

local function relayout()
    local y = 0
    for _, t in ipairs(active) do
        t.fs:ClearAllPoints()
        t.fs:SetPoint("TOP", toastFrame, "TOP", 0, -y)
        y = y + 22
    end
end

local function acquireToast()
    for _, fs in ipairs(toastPool) do
        if not fs._inUse then return fs end
    end
    local fs = toastFrame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    fs:SetShadowOffset(1, -1)
    toastPool[#toastPool + 1] = fs
    return fs
end

local function removeToast(entry)
    if entry.expireCancel then entry.expireCancel(); entry.expireCancel = nil end
    entry.fs._inUse = false
    entry.fs:Hide()
    for i, t in ipairs(active) do
        if t == entry then table.remove(active, i); break end
    end
    relayout()
end

local function showToast(text, color)
    ensureToastFrame()

    -- Drop the oldest if we're at capacity.
    if #active >= MAX_TOASTS then
        removeToast(active[1])
    end

    local fs = acquireToast()
    fs._inUse = true
    fs:SetText(text)
    fs:SetTextColor(color[1], color[2], color[3])
    fs:SetAlpha(1)
    fs:Show()

    local entry = { fs = fs }
    active[#active + 1] = entry
    relayout()

    entry.expireCancel = AC:After(TOAST_SECONDS, function()
        entry.expireCancel = nil
        -- Quick fade then remove.
        if fs.FadeOut then fs:FadeOut() end
        removeToast(entry)
    end)
end

--------------------------------------------------------------------------------
-- Audio cue
--------------------------------------------------------------------------------

local function playCue(category)
    local alerts = AC:GetSettings() and AC:GetSettings().alerts
    if not (alerts and alerts.enabled and alerts.audio) then return end
    -- Simple, dependency-free cue. (Voice mode is a future enhancement.)
    local kit = (category == "danger") and 8959 or 8960 -- RAID_WARNING / READY_CHECK-ish ids
    pcall(PlaySound, kit, "Master")
end

--------------------------------------------------------------------------------
-- Public trigger
--------------------------------------------------------------------------------

-- Reminders:Trigger("trinket", "Priest Trinket Used")
function Reminders:Trigger(category, text)
    category = category or "info"

    local alerts = AC:GetSettings() and AC:GetSettings().alerts
    if alerts and alerts.enabled == false then return end
    -- Respect per-category toggles when present.
    if alerts and alerts.categories and alerts.categories[category] == false then
        return
    end

    AC:Debug("reminder [%s] %s", category, text)
    showToast(text, CATEGORY_COLOR[category] or CATEGORY_COLOR.info)
    playCue(category)
end

--------------------------------------------------------------------------------
-- Rule table + live combat-log watcher (Phase 1 subset)
--------------------------------------------------------------------------------

-- Match by spell name (resilient across spell-rank IDs in TBC). Phase 2 will
-- replace/augment this with full event capture and ID-based matching.
local SPELL_RULES = {
    -- name (lowercased)      = { category, label }
    ["will of the forsaken"]  = { "trinket",  "%s used Will of the Forsaken" },
    ["cloak of shadows"]      = { "cooldown", "%s used Cloak of Shadows" },
    ["ice block"]             = { "cooldown", "%s used Ice Block" },
    ["divine shield"]         = { "cooldown", "%s used Divine Shield" },
    ["blessing of protection"]= { "cooldown", "%s used Blessing of Protection" },
    ["death coil"]            = { "danger",   "%s used Death Coil" },
    ["blind"]                 = { "danger",   "%s used Blind" },
    ["nature's swiftness"]    = { "cooldown", "%s Nature's Swiftness up" },
}

-- PvP trinket shows up under a few different cast names across factions/items.
local TRINKET_NAMES = {
    ["insignia of the alliance"] = true,
    ["insignia of the horde"]    = true,
    ["medallion of the alliance"]= true,
    ["medallion of the horde"]   = true,
    ["pvp trinket"]              = true,
}

local function handleCast(sourceName, spellName)
    if not spellName then return end
    local key = spellName:lower()

    if TRINKET_NAMES[key] then
        Reminders:Trigger("trinket", ("%s Trinket Used"):format(sourceName or "Enemy"))
        return
    end

    local rule = SPELL_RULES[key]
    if rule then
        Reminders:Trigger(rule[1], rule[2]:format(sourceName or "Enemy"))
    end
end

local function onCombatLog()
    -- Only run inside an arena to avoid noise elsewhere.
    if not (AC.Detection and AC.Detection.state.inArena) and not AC.testMode then
        return
    end
    local t = { CombatLogGetCurrentEventInfo() }
    -- Standard layout: timestamp, subevent, _, sourceGUID, sourceName, ...,
    -- spellId, spellName, ...
    local subevent = t[2]
    local sourceName = t[5]
    if subevent == "SPELL_CAST_SUCCESS" or subevent == "SPELL_AURA_APPLIED" then
        local spellName = t[13]
        handleCast(sourceName, spellName)
    end
end

function Reminders:OnEnable()
    AC:RegisterEvent("COMBAT_LOG_EVENT_UNFILTERED", onCombatLog)

    -- Mock / external feed.
    AC:On("COACH_EVENT", function(_, ev)
        Reminders:Trigger(ev.category, ev.text)
    end)

    -- Clear any lingering toasts when the arena ends.
    AC:On("ARENA_ENDED", function()
        for i = #active, 1, -1 do removeToast(active[i]) end
    end)
end
