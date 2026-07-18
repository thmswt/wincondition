--[[
    WinCondition - Storage/SavedVars.lua

    Owns WinConditionDB. Defines defaults and deep-merges them into the persisted
    table so new settings appear for existing users without wiping their data.

    AC:InitDB() is called from Init.lua's ADDON_LOADED handler, before any module
    OnLoad runs, so the DB is always ready when modules load.
]]

local _, ns = ...
local AC = ns.AC

-- Default database shape. Anything added here later is back-filled on next load.
local DEFAULTS = {
    version = 1,

    settings = {
        debug = false,

        -- Your own comp per bracket (used as the friendly side of the matchup).
        -- Values should be comp names from the registry (Matchups/Data/Comps*).
        teamSetup = {
            ["2v2"] = "WD",   -- Warrior / Druid
            ["3v3"] = "WLD",  -- Warrior / Warlock / Druid (project default)
            ["5v5"] = "",
        },

        appearance = {
            layout = "dossier",   -- dossier | compact | corner
            density = "standard", -- minimal | standard | detailed
            anchor = "CENTER",
            scale = 1.0,
            opacity = 0.95,
            autoHideSeconds = 9,
        },

        alerts = {
            enabled = true,
            audio = true,
            mode = "beep",        -- beep | voice
            volume = 0.6,
            categories = {
                trinket = true,
                cooldown = true,
                cc = true,
                danger = true,
            },
        },
    },

    -- User EDITS to matchup guides, keyed by matchup ("WLD_vs_RMP"). Sparse:
    -- only edited guides live here and override the built-ins shipped in code
    -- (Matchups/Data/*). See StrategyDB:GetGuide / SetOverride.
    strategyDB = {},

    -- Recorded arena replays (Phase 2). Always serializable.
    replays = {},
}

-- Recursively copy any missing keys/sub-tables from defaults into target.
local function applyDefaults(target, defaults)
    for key, value in pairs(defaults) do
        if type(value) == "table" then
            if type(target[key]) ~= "table" then
                target[key] = {}
            end
            applyDefaults(target[key], value)
        elseif target[key] == nil then
            target[key] = value
        end
    end
    return target
end

function AC:InitDB()
    WinConditionDB = WinConditionDB or {}
    applyDefaults(WinConditionDB, DEFAULTS)
    self.db = WinConditionDB
    AC:Debug("SavedVars initialized (version %d)", WinConditionDB.version or 0)
    return WinConditionDB
end

-- Convenience accessor used throughout the addon.
function AC:GetSettings()
    return WinConditionDB and WinConditionDB.settings
end

-- Expose defaults so a "reset to defaults" action can deep-copy them later.
AC.DBDefaults = DEFAULTS
