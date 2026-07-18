--[[
    WinCondition - ArenaDetection/Detection.lua

    Detects arena start and resolves both team compositions, then fires the
    internal "ARENA_DETECTED" message with friendly + enemy comps.

    Why this is *progressive* rather than one-shot:
      * The friendly side is known immediately on entry (you're grouped with
        them), so we brief the player during the ~60s prep behind the gates.
      * Enemy units ("arena1".."arena5") are NOT visible during prep and do not
        all appear at once when the gates open. Worse, stealthed opponents
        (Rogues, Feral Druids) stay unknown until they reveal mid-fight.
      * Therefore detection must keep refining the enemy side for the whole
        match, re-firing ARENA_DETECTED whenever a new opponent becomes known,
        instead of locking on the first scan.

    Enemy knowledge is *sticky / monotonic*: once we've seen a class in a slot we
    keep it, so a Rogue re-stealthing never reverts the comp to "incomplete".

    Test Mode (Core/Mock.lua) bypasses this module entirely and fires
    ARENA_DETECTED directly, so we early-out whenever AC.testMode is set.
]]

local _, ns = ...
local AC = ns.AC
local Matchup = AC.Matchup

local Detection = AC:NewModule("Detection")
AC.Detection = Detection

-- Current detection state for this instance.
local state = {
    inArena = false,
    bracket = nil,          -- "2v2" | "3v3" | "5v5"
    ticker = nil,           -- cancel fn for the refresh ticker
    enemySlots = {},        -- [i] = { class=, name= }  (sticky, only grows)
    enemyComplete = false,
    fired = false,          -- has the first briefing gone out yet?
    lastEnemySig = nil,     -- de-dupe: only re-fire when the set actually changes
    lastFriendlySig = nil,
}
Detection.state = state

--------------------------------------------------------------------------------
-- Group / unit helpers
--------------------------------------------------------------------------------

-- Friendly unit tokens including the player. Arena groups are parties, but we
-- stay defensive about the count API across client versions.
local function friendlyUnits()
    local units = { "player" }
    local n = (GetNumGroupMembers and GetNumGroupMembers())
        or (GetNumPartyMembers and GetNumPartyMembers())
        or 0
    -- In a party GetNumGroupMembers includes the player; party tokens are 1..n-1.
    local partyCount = math.max(0, n - 1)
    for i = 1, partyCount do
        units[#units + 1] = "party" .. i
    end
    return units
end

-- Map a bracket size (#players per team) to a label.
local function bracketLabel(size)
    if size == 2 then return "2v2" end
    if size == 3 then return "3v3" end
    if size == 5 then return "5v5" end
    return tostring(size) .. "v" .. tostring(size)
end

-- Are we currently inside an arena instance?
local function isInArena()
    if IsActiveBattlefieldArena and IsActiveBattlefieldArena() then
        return true
    end
    if GetInstanceInfo then
        local _, instanceType = GetInstanceInfo()
        return instanceType == "arena"
    end
    return false
end

--------------------------------------------------------------------------------
-- Comp scanning
--------------------------------------------------------------------------------

-- Returns classList, names for the friendly side (fully known from the group).
local function scanFriendly()
    local classes, names = {}, {}
    for _, unit in ipairs(friendlyUnits()) do
        if UnitExists(unit) then
            local _, classToken = UnitClass(unit)
            if classToken then
                classes[#classes + 1] = classToken
                names[#names + 1] = UnitName(unit)
            end
        end
    end
    return classes, names
end

-- Fold the currently-visible enemy units into the sticky slot table. We never
-- remove a slot we've already learned, so the known enemy set only ever grows.
local function accumulateEnemies()
    for i = 1, 5 do
        local unit = "arena" .. i
        if not state.enemySlots[i] and UnitExists(unit) then
            local _, classToken = UnitClass(unit)
            if classToken then
                state.enemySlots[i] = { class = classToken, name = UnitName(unit) }
            end
        end
    end
end

-- Build classList, names from the sticky slot table.
local function knownEnemies()
    local classes, names = {}, {}
    for i = 1, 5 do
        local slot = state.enemySlots[i]
        if slot then
            classes[#classes + 1] = slot.class
            names[#names + 1] = slot.name
        end
    end
    return classes, names
end

--------------------------------------------------------------------------------
-- Detection flow
--------------------------------------------------------------------------------

-- Re-scan both sides and, if anything changed, (re-)announce ARENA_DETECTED.
-- Safe to call as often as we like; it de-dupes on the comp signatures.
local function refresh()
    if not state.inArena or AC.testMode then return end

    local friendlyClasses, friendlyNames = scanFriendly()
    -- Wait for the party to populate before the first briefing so we don't
    -- guess the wrong bracket (e.g. "1v1") for a frame on a slow load.
    if #friendlyClasses < 2 then return end

    accumulateEnemies()
    local enemyClasses, enemyNames = knownEnemies()

    local expected = #friendlyClasses
    state.bracket = bracketLabel(expected)
    state.enemyComplete = #enemyClasses >= expected and expected > 0

    local fSig = Matchup:Signature(friendlyClasses)
    local eSig = Matchup:Signature(enemyClasses)
    if state.fired and fSig == state.lastFriendlySig and eSig == state.lastEnemySig then
        return -- nothing changed since the last announcement
    end
    state.fired = true
    state.lastFriendlySig = fSig
    state.lastEnemySig = eSig

    local friendlyComp = Matchup:LettersFromClasses(friendlyClasses)
    local enemyComp = Matchup:LettersFromClasses(enemyClasses)

    AC:Debug("ARENA_DETECTED friendly=%s enemy=%s (%d/%d known) bracket=%s",
        friendlyComp, enemyComp ~= "" and enemyComp or "-",
        #enemyClasses, expected, tostring(state.bracket))

    -- Rich payload so downstream modules (UI, Replay) need not re-scan.
    AC:Fire("ARENA_DETECTED", {
        bracket = state.bracket,
        friendlyComp = friendlyComp,
        enemyComp = enemyComp,
        friendlyClasses = friendlyClasses,
        enemyClasses = enemyClasses,
        friendlyNames = friendlyNames,
        enemyNames = enemyNames,
        -- Progressive-detection flags for the UI.
        enemyComplete = state.enemyComplete,
        enemyKnown = #enemyClasses,
        expected = expected,
        source = "live",
    })
end

-- Begin scanning when we enter an arena.
local function beginArena()
    if AC.testMode then return end
    if state.inArena then return end
    state.inArena = true
    state.fired = false
    state.enemyComplete = false
    state.lastEnemySig = nil
    state.lastFriendlySig = nil
    wipe(state.enemySlots)
    AC:Debug("entered arena - scanning (progressive)")

    -- Drive detection off ARENA_OPPONENT_UPDATE (immediate) plus a slow safety
    -- poll that keeps running the whole match to catch stealth reveals we might
    -- otherwise miss. refresh() de-dupes, so the poll is cheap and quiet.
    refresh()
    if state.ticker then state.ticker() end
    state.ticker = AC:NewTicker(1.0, refresh)
end

-- Reset when leaving the arena.
local function endArena()
    if not state.inArena then return end
    state.inArena = false
    state.fired = false
    state.enemyComplete = false
    if state.ticker then state.ticker(); state.ticker = nil end
    wipe(state.enemySlots)
    AC:Debug("left arena - detection reset")
    AC:Fire("ARENA_ENDED")
end

function Detection:OnEnable()
    -- These events all exist on the TBC Classic client.
    AC:RegisterEvent("PLAYER_ENTERING_WORLD", function()
        if isInArena() then beginArena() else endArena() end
    end)

    AC:RegisterEvent("ZONE_CHANGED_NEW_AREA", function()
        if isInArena() then beginArena() else endArena() end
    end)

    -- Fires as each enemy becomes visible/known (gates open, stealth breaks).
    AC:RegisterEvent("ARENA_OPPONENT_UPDATE", function()
        if state.inArena then refresh() end
    end)
end

-- Allow Test Mode / Settings to force a fresh detection cycle next entry.
function Detection:Reset()
    endArena()
end
