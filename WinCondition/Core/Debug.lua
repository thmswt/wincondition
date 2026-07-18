--[[
    WinCondition - Core/Debug.lua

    Print/debug helpers. AC:Print is always shown; AC:Debug is gated behind a
    runtime toggle (also persisted in settings once SavedVars is loaded).
]]

local _, ns = ...
local AC = ns.AC

local PREFIX = "|cff33ff99WinCondition|r: "

-- Runtime fallback used before SavedVariables are available.
AC._debugEnabled = false

-- Reads the persisted flag if settings exist, otherwise the runtime fallback.
local function debugOn()
    local db = WinConditionDB
    if db and db.settings and db.settings.debug ~= nil then
        return db.settings.debug
    end
    return AC._debugEnabled
end

-- AC:Print("hello %s", name) -> always prints to the default chat frame.
function AC:Print(fmt, ...)
    local msg = (select("#", ...) > 0) and fmt:format(...) or fmt
    DEFAULT_CHAT_FRAME:AddMessage(PREFIX .. tostring(msg))
end

-- AC:Debug(...) -> prints only when debug is enabled.
function AC:Debug(fmt, ...)
    if not debugOn() then return end
    local msg = (select("#", ...) > 0) and fmt:format(...) or fmt
    DEFAULT_CHAT_FRAME:AddMessage(PREFIX .. "|cff888888[dbg]|r " .. tostring(msg))
end

-- AC:SetDebug(true/false) -> toggle, persisting to settings when possible.
function AC:SetDebug(enabled)
    enabled = not not enabled
    AC._debugEnabled = enabled
    if WinConditionDB and WinConditionDB.settings then
        WinConditionDB.settings.debug = enabled
    end
    AC:Print("debug %s", enabled and "ON" or "OFF")
end
