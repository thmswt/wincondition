--[[
    ArenaCoach - Core/Commands.lua

    Slash commands. Loads last so everything it calls already exists.

    /ac            open the settings panel
    /ac test [E]   run Test Mode (optional enemy comp, e.g. /ac test RLS)
    /ac stop       stop Test Mode
    /ac debug      toggle debug output
    /ac help       list commands
]]

local _, ns = ...
local AC = ns.AC

local function usage()
    AC:Print("commands:")
    AC:Print("  /ac            - open settings")
    AC:Print("  /ac test [comp]- demo with mock data (e.g. /ac test RLS)")
    AC:Print("  /ac stop       - stop demo / test mode")
    AC:Print("  /ac debug      - toggle debug output")
end

local function handler(msg)
    msg = (msg or ""):gsub("^%s+", ""):gsub("%s+$", "")
    local cmd, rest = msg:match("^(%S*)%s*(.*)$")
    cmd = (cmd or ""):lower()

    if cmd == "" or cmd == "config" or cmd == "options" then
        AC.Settings:Open()
    elseif cmd == "test" or cmd == "demo" then
        local enemy = (rest ~= "" and rest) or "RMP"
        AC.Mock:Start({ enemy = enemy:upper() })
    elseif cmd == "stop" then
        AC.Mock:Stop()
    elseif cmd == "debug" then
        AC:SetDebug(not (ArenaCoachDB.settings and ArenaCoachDB.settings.debug))
    else
        usage()
    end
end

local Commands = AC:NewModule("Commands")

function Commands:OnEnable()
    SLASH_ARENACOACH1 = "/ac"
    SLASH_ARENACOACH2 = "/arenacoach"
    SlashCmdList["ARENACOACH"] = handler
    AC:Print("loaded v%s - type /ac for options, /ac test to demo", AC.version)
end
