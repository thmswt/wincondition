--[[
    WinCondition - Core/Events.lua

    A lightweight internal pub/sub bus, separate from Blizzard's WoW events.
    Modules talk to each other through named messages like "ARENA_DETECTED"
    or "MATCHUP_RESOLVED" instead of calling into each other directly.
]]

local _, ns = ...
local AC = ns.AC

-- map: message -> array of listener functions
local listeners = {}

-- AC:On("ARENA_DETECTED", function(message, ...) ... end)
function AC:On(message, listener)
    assert(type(message) == "string", "message must be a string")
    assert(type(listener) == "function", "listener must be a function")

    if not listeners[message] then
        listeners[message] = {}
    end
    table.insert(listeners[message], listener)
end

-- AC:Off("ARENA_DETECTED") removes all listeners for a message.
function AC:Off(message)
    listeners[message] = nil
end

-- AC:Fire("ARENA_DETECTED", friendlyComp, enemyComp) notifies all listeners.
function AC:Fire(message, ...)
    local list = listeners[message]
    if not list then return end
    for _, listener in ipairs(list) do
        local ok, err = pcall(listener, message, ...)
        if not ok then
            AC:Debug("message listener error (%s): %s", message, tostring(err))
        end
    end
end
