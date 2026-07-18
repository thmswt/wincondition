--[[
    WinCondition - Matchups/StrategyDB.lua

    The strategy "engine": registries + resolution + lookup. The actual content
    (comp definitions and matchup guides) lives in the data files under
    Matchups/Data/ and registers itself here. This separation keeps the content
    easy to maintain and extend without touching logic.

    Registries (populated by the data files at load time):
      AC.Comps[bracket][name]   = { name, comp, classes = {tokens}, category }
      AC.BuiltinMatchups[key]   = { difficulty, winCondition, kill_order,
                                    dangers, opener, notes, bracket }

    Matchup keys use comp NAMES:
      specific:  "<friendly>_vs_<enemy>"   e.g. "WLD_vs_RMP"
      generic:   "ANY_vs_<enemy>"          applies to any friendly comp

    User edits are stored as sparse overrides in WinConditionDB.strategyDB and win
    over the built-in guide, so shipping updated built-ins never clobbers them.
]]

local _, ns = ...
local AC = ns.AC
local Matchup = AC.Matchup

local StrategyDB = AC:NewModule("StrategyDB")
AC.StrategyDB = StrategyDB

-- Registries.
AC.Comps = AC.Comps or {}              -- per bracket
AC.BuiltinMatchups = AC.BuiltinMatchups or {}
AC.SpecDB = AC.SpecDB or {}            -- class/spec archetypes (id -> def)

-- Per-bracket signature -> comp name index, built on load.
local signatureIndex = {}

--------------------------------------------------------------------------------
-- Registration API (called by the data files)
--------------------------------------------------------------------------------

-- AC:RegisterSpecs({ ["Arms"] = { class="WARRIOR", role="melee", label="Arms Warrior" }, ... })
-- A small archetype database so comps can carry spec info (e.g. an Enhancement
-- Shaman is melee DPS, not a healer) for display and future analytics.
function AC:RegisterSpecs(specs)
    for id, def in pairs(specs) do
        def.id = id
        AC.SpecDB[id] = def
    end
end

-- Readable class name fallback when a unit has no spec, e.g. "WARRIOR" -> "Warrior".
local function classTitle(class)
    if not class or class == "" then return "?" end
    return class:sub(1, 1):upper() .. class:sub(2):lower()
end

-- Derive classes / specs / readable comp string from a `units` list of
-- { class=, spec= } pairs, so each comp is defined in exactly one place.
local function deriveFromUnits(def)
    if not def.units then return end
    local classes, specs, labels = {}, {}, {}
    for i, u in ipairs(def.units) do
        classes[i] = u.class
        specs[i] = u.spec or false
        local specDef = u.spec and AC.SpecDB[u.spec]
        labels[i] = (specDef and specDef.label) or classTitle(u.class)
    end
    def.classes = def.classes or classes
    def.specs = def.specs or specs
    def.comp = def.comp or table.concat(labels, " / ")
end

-- AC:RegisterComps("3v3", { ["RMP"] = { units = {...} }, ... })
-- A comp may provide `units` (preferred) or `classes`/`comp` directly.
function AC:RegisterComps(bracket, comps)
    AC.Comps[bracket] = AC.Comps[bracket] or {}
    for name, def in pairs(comps) do
        def.name = def.name or name
        def.category = def.category or bracket
        deriveFromUnits(def)
        AC.Comps[bracket][name] = def
    end
end

-- AC:RegisterMatchups("3v3", { ["WLD_vs_RMP"] = { ... }, ... })
function AC:RegisterMatchups(bracket, matchups)
    for key, guide in pairs(matchups) do
        guide.bracket = guide.bracket or bracket
        AC.BuiltinMatchups[key] = guide
    end
end

--------------------------------------------------------------------------------
-- Index build
--------------------------------------------------------------------------------

local function buildSignatureIndex()
    wipe(signatureIndex)
    for bracket, comps in pairs(AC.Comps) do
        signatureIndex[bracket] = signatureIndex[bracket] or {}
        for name, def in pairs(comps) do
            if def.classes then
                local sig = Matchup:Signature(def.classes)
                -- First registration wins as the "primary" for a signature;
                -- alternates (same classes, different spec/name) are ignored for
                -- detection but can still have their own matchup guides.
                if not signatureIndex[bracket][sig] then
                    signatureIndex[bracket][sig] = name
                end
            end
        end
    end
end

function StrategyDB:OnLoad()
    buildSignatureIndex()
    AC:Debug("StrategyDB ready: %d comps loaded, %d builtin guides",
        self:CountComps(), self:CountGuides())
end

function StrategyDB:CountComps()
    local n = 0
    for _, comps in pairs(AC.Comps) do
        for _ in pairs(comps) do n = n + 1 end
    end
    return n
end

function StrategyDB:CountGuides()
    local n = 0
    for _ in pairs(AC.BuiltinMatchups) do n = n + 1 end
    return n
end

--------------------------------------------------------------------------------
-- Comp resolution
--------------------------------------------------------------------------------

-- ResolveComp(bracket, classList) -> name, compEntry
-- Maps a detected set of classes to a known comp name. Falls back to the raw
-- letter code (e.g. "WMP") with no entry when the comp isn't in the registry.
function StrategyDB:ResolveComp(bracket, classList)
    if classList and #classList > 0 and signatureIndex[bracket] then
        local sig = Matchup:Signature(classList)
        local name = signatureIndex[bracket][sig]
        if name then
            return name, AC.Comps[bracket][name]
        end
    end
    -- Fallback: letters (still useful, just no curated guide/comp entry).
    local letters = classList and Matchup:LettersFromClasses(classList) or "?"
    return (letters ~= "" and letters or "?"), nil
end

-- Look up a spec archetype by id, e.g. GetSpec("Enhancement") -> { role="melee", ... }.
function StrategyDB:GetSpec(id)
    return id and AC.SpecDB[id] or nil
end

-- Count how many units in a comp match a role (e.g. "melee"). Handy for future
-- coaching logic like "double melee burst" detection.
function StrategyDB:CountRole(compDef, role)
    if not (compDef and compDef.specs) then return 0 end
    local n = 0
    for _, specId in ipairs(compDef.specs) do
        local s = specId and AC.SpecDB[specId]
        if s and s.role == role then n = n + 1 end
    end
    return n
end

-- Look up a comp entry by name across brackets (used by Mock / Settings).
-- Case-insensitive so typed input like "shadowplay" or "WLD" both resolve.
function StrategyDB:GetComp(name, bracket)
    if not name then return nil end
    local lname = name:lower()

    local function find(comps)
        if comps[name] then return comps[name] end
        for n, def in pairs(comps) do
            if n:lower() == lname then return def end
        end
    end

    if bracket and AC.Comps[bracket] then
        local def = find(AC.Comps[bracket])
        if def then return def, bracket end
    end
    for b, comps in pairs(AC.Comps) do
        local def = find(comps)
        if def then return def, b end
    end
    return nil
end

--------------------------------------------------------------------------------
-- Matchup guide lookup
--------------------------------------------------------------------------------

-- Resolve a guide for a key, preferring user overrides over built-ins.
local function resolveGuide(key)
    local override = WinConditionDB and WinConditionDB.strategyDB and WinConditionDB.strategyDB[key]
    if override then return override end
    return AC.BuiltinMatchups[key]
end

-- Lookup(friendlyName, enemyName) -> guide, key
-- Fallback chain: specific comp matchup -> enemy-only generic -> nil.
function StrategyDB:Lookup(friendlyName, enemyName)
    local specific = Matchup:BuildKey(friendlyName, enemyName)
    local guide = resolveGuide(specific)
    if guide then return guide, specific end

    local generic = Matchup:EnemyKey(enemyName)
    guide = resolveGuide(generic)
    if guide then return guide, generic end

    return nil, specific
end

-- Effective guide for a key (override or built-in), for the Settings editor.
function StrategyDB:GetGuide(key)
    return resolveGuide(key)
end

-- Built-in guide only (so the editor can show "reset to default").
function StrategyDB:GetBuiltin(key)
    return AC.BuiltinMatchups[key]
end

-- Save a user override.
function StrategyDB:SetOverride(key, guide)
    WinConditionDB.strategyDB[key] = guide
end

-- All known matchup keys (built-ins + overrides), sorted, for the editor.
function StrategyDB:AllKeys()
    local seen, list = {}, {}
    for key in pairs(AC.BuiltinMatchups) do
        if not seen[key] then seen[key] = true; list[#list + 1] = key end
    end
    if WinConditionDB and WinConditionDB.strategyDB then
        for key in pairs(WinConditionDB.strategyDB) do
            if not seen[key] then seen[key] = true; list[#list + 1] = key end
        end
    end
    table.sort(list)
    return list
end
