--[[
    WinCondition - Core/Commands.lua

    Slash commands. Loads last so everything it calls already exists.

    /wc            open the settings panel
    /wc test [E]   run Test Mode (optional enemy comp, e.g. /wc test RLS)
    /wc stop       stop Test Mode
    /wc debug      toggle debug output
    /wc help       list commands
]]

local _, ns = ...
local AC = ns.AC

local function usage()
    AC:Print("commands:")
    AC:Print("  /wc            - open settings")
    AC:Print("  /wc test [comp]- demo with mock data (e.g. /wc test RLS)")
    AC:Print("  /wc stop       - stop demo / test mode")
    AC:Print("  /wc debug      - toggle debug output")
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
        AC:SetDebug(not (WinConditionDB.settings and WinConditionDB.settings.debug))
    else
        usage()
    end
end

local Commands = AC:NewModule("Commands")

function Commands:OnEnable()
    SLASH_WINCONDITION1 = "/wc"
    SLASH_WINCONDITION2 = "/wincondition"
    SlashCmdList["WINCONDITION"] = handler
    AC:Print("loaded v%s - type /wc for options, /wc test to demo", AC.version)
end
