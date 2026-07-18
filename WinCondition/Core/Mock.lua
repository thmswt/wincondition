--[[
    WinCondition - Core/Mock.lua

    Test / Demo mode. Runs the whole pipeline on fake data so you can preview
    settings changes live and debug without queueing for a real arena -- the
    "Test" button every good addon's options page has.

    How it works:
      * Sets AC.testMode = true so live Detection stands down.
      * Builds fake friendly/enemy comps from letter codes and fires the SAME
        internal "ARENA_DETECTED" message the real detector would, so the real
        Briefing UI and matchup logic render exactly as in a match.
      * Plays a short scripted stream of "COACH_EVENT" messages (trinket,
        cooldown, CC, kill) to exercise the reminder toasts.

    Everything mock-related lives in this single file so it is trivial to
    disable or remove for a release build.
]]

local _, ns = ...
local AC = ns.AC
local Matchup = AC.Matchup

local Mock = AC:NewModule("Mock")
AC.Mock = Mock

AC.testMode = false

-- Pending scripted-event cancels, so Stop() can tear everything down.
local pending = {}

-- Turn a comp name/code into a list of class tokens for fake unit data.
-- Prefers a known comp from the registry (so "Shadowplay" works), then falls
-- back to parsing letter codes (so "WMP" works too).
local function classesFromComp(comp, bracket)
    local entry = AC.StrategyDB:GetComp(comp, bracket)
    if entry and entry.classes then
        local copy = {}
        for i, c in ipairs(entry.classes) do copy[i] = c end
        return copy
    end

    local classes = {}
    for ch in comp:gmatch("%a") do
        local token = Matchup.LETTER_CLASS[ch:upper()]
        if token then classes[#classes + 1] = token end
    end
    return classes
end

-- Build readable fake names like "EnemyRogue", "AllyMage".
local function namesFor(classes, prefix)
    local names = {}
    for i, token in ipairs(classes) do
        local pretty = token:sub(1, 1) .. token:sub(2):lower()
        names[i] = prefix .. pretty
    end
    return names
end

-- A scripted reminder timeline (seconds -> event) to demo the toasts.
local SCRIPT = {
    { 1.5, "trinket",  "Priest Trinket Used" },
    { 3.5, "danger",   "Danger: Blind Available" },
    { 5.5, "cooldown", "Rogue used Cloak of Shadows" },
    { 7.5, "cooldown", "Mage used Ice Block" },
    { 9.5, "cc",       "Polymorph on Druid" },
    { 11.5,"danger",   "Kill window: Priest no Trinket" },
}

--------------------------------------------------------------------------------
-- Public API
--------------------------------------------------------------------------------

-- Mock:Start({ bracket=, friendly=, enemy= }) -- all optional.
function Mock:Start(scenario)
    scenario = scenario or {}

    -- Defaults: your configured 3v3 comp vs RMP.
    local settings = AC:GetSettings()
    local defaultFriendly = (settings and settings.teamSetup and settings.teamSetup["3v3"]) or "WLD"

    local bracket  = scenario.bracket  or "3v3"
    local friendly = scenario.friendly or defaultFriendly
    local enemy    = scenario.enemy    or "RMP"

    self:Stop() -- clear any prior run first

    AC.testMode = true
    if AC.Detection then AC.Detection:Reset() end

    local friendlyClasses = classesFromComp(friendly, bracket)
    local enemyClasses    = classesFromComp(enemy, bracket)

    AC:Print("Test Mode: %s vs %s (%s)", friendly, enemy, bracket)

    AC:Fire("ARENA_DETECTED", {
        bracket = bracket,
        friendlyComp = Matchup:LettersFromClasses(friendlyClasses),
        enemyComp = Matchup:LettersFromClasses(enemyClasses),
        friendlyClasses = friendlyClasses,
        enemyClasses = enemyClasses,
        friendlyNames = namesFor(friendlyClasses, "Ally"),
        enemyNames = namesFor(enemyClasses, "Enemy"),
        -- Test Mode always supplies a full enemy comp.
        enemyComplete = true,
        enemyKnown = #enemyClasses,
        expected = #enemyClasses,
        source = "mock",
    })

    -- Fire the scripted reminder stream.
    for _, ev in ipairs(SCRIPT) do
        local delay, category, text = ev[1], ev[2], ev[3]
        pending[#pending + 1] = AC:After(delay, function()
            if AC.testMode then
                AC:Fire("COACH_EVENT", { category = category, text = text })
            end
        end)
    end
end

-- Mock:Stop() tears down mock state and restores live behavior.
function Mock:Stop()
    for _, cancel in ipairs(pending) do
        if cancel then cancel() end
    end
    wipe(pending)

    if AC.testMode then
        AC.testMode = false
        AC:Print("Test Mode stopped")
    end
    if AC.Briefing then AC.Briefing:Hide() end
    AC:Fire("ARENA_ENDED")
end

function Mock:IsActive()
    return AC.testMode == true
end
