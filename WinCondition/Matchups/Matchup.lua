--[[
    WinCondition - Matchups/Matchup.lua

    Comp + matchup utilities shared across the addon:
      * class token -> shorthand letter mapping (fallback display only)
      * a class "signature" (order-independent) used to resolve a detected set
        of classes to a named comp via the Comps registry (see StrategyDB)
      * matchup key construction using comp NAMES (e.g. "WLD_vs_RMP")

    The signature ({ROGUE,MAGE,PRIEST} -> "MAGE|PRIEST|ROGUE") is how we turn
    raw detected classes into a known comp name. The human-readable comp name is
    then used for matchup keys and display.
]]

local _, ns = ...
local AC = ns.AC

local Matchup = AC:NewModule("Matchup")
AC.Matchup = Matchup

-- WoW class file token (UnitClass second return) -> comp shorthand letter.
-- Note: Warrior=W, Warlock=L (lock), to avoid colliding on "W".
Matchup.CLASS_LETTER = {
    WARRIOR     = "W",
    WARLOCK     = "L",
    DRUID       = "D",
    ROGUE       = "R",
    MAGE        = "M",
    PRIEST      = "P",
    HUNTER      = "H",
    SHAMAN      = "S",
    PALADIN     = "A", -- pAladin; avoids clash with Priest "P"
}

-- Reverse map for display/debug.
Matchup.LETTER_CLASS = {}
for class, letter in pairs(Matchup.CLASS_LETTER) do
    Matchup.LETTER_CLASS[letter] = class
end

-- Letters from a list of class tokens, e.g. {"ROGUE","MAGE","PRIEST"} -> "RMP".
-- Unknown classes are skipped (keeps detection resilient to surprises).
function Matchup:LettersFromClasses(classList)
    local letters = {}
    for _, class in ipairs(classList) do
        local letter = self.CLASS_LETTER[class and class:upper() or ""]
        if letter then
            table.insert(letters, letter)
        end
    end
    return table.concat(letters)
end

-- Order-independent class signature used to identify a comp from a class set.
-- {"ROGUE","MAGE","PRIEST"} -> "MAGE|PRIEST|ROGUE"
function Matchup:Signature(classList)
    local tokens = {}
    for _, class in ipairs(classList) do
        if class then tokens[#tokens + 1] = class:upper() end
    end
    table.sort(tokens)
    return table.concat(tokens, "|")
end

-- Build a matchup key from two comp NAMES (already canonical).
-- Example: BuildKey("WLD", "RMP") -> "WLD_vs_RMP"
function Matchup:BuildKey(friendlyName, enemyName)
    return tostring(friendlyName) .. "_vs_" .. tostring(enemyName)
end

-- An enemy-only key: a generic guide that applies to any friendly comp.
-- Example: EnemyKey("RMP") -> "ANY_vs_RMP"
function Matchup:EnemyKey(enemyName)
    return "ANY_vs_" .. tostring(enemyName)
end

--------------------------------------------------------------------------------
-- Resolution: turn a detected arena into a matchup + strategy
--------------------------------------------------------------------------------

function Matchup:OnEnable()
    -- When a comp is detected (live or via Test Mode), resolve both sides to
    -- named comps, look up the best matchup guide, and announce
    -- MATCHUP_RESOLVED for the UI and coaching modules.
    AC:On("ARENA_DETECTED", function(_, info)
        -- Resolve class sets -> comp names (e.g. "WLD", "RMP"). Falls back to
        -- the raw letter code when the class set isn't a known comp.
        local friendlyName, friendlyEntry =
            AC.StrategyDB:ResolveComp(info.bracket, info.friendlyClasses)
        local enemyName, enemyEntry =
            AC.StrategyDB:ResolveComp(info.bracket, info.enemyClasses)

        local strategy, key = AC.StrategyDB:Lookup(friendlyName, enemyName)

        AC:Debug("MATCHUP_RESOLVED %s (guide=%s)", key, strategy and "yes" or "none")

        AC:Fire("MATCHUP_RESOLVED", {
            key = key,
            bracket = info.bracket,
            friendlyName = friendlyName,
            enemyName = enemyName,
            -- Display fields consumed by the Briefing UI.
            friendlyComp = friendlyName,
            enemyComp = enemyName,
            enemyDisplay = enemyName,
            friendlyReadable = friendlyEntry and friendlyEntry.comp,
            enemyReadable = enemyEntry and enemyEntry.comp,
            enemyClasses = info.enemyClasses,
            friendlyClasses = info.friendlyClasses,
            enemyNames = info.enemyNames,
            friendlyNames = info.friendlyNames,
            -- Progressive-detection flags: the enemy side may still be revealing
            -- (gates not open yet, or opponents stealthed).
            enemyComplete = info.enemyComplete,
            enemyKnown = info.enemyKnown,
            expected = info.expected,
            strategy = strategy, -- may be nil; UI shows a graceful placeholder
            source = info.source,
        })
    end)
end
