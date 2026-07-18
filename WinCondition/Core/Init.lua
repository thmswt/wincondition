--[[
    WinCondition - Core/Init.lua

    Bootstraps the global addon table, a tiny module registry, and the
    central event-dispatch frame that every other module hangs off of.

    Load order: this must be the FIRST file in the .toc.
]]

local ADDON_NAME, ns = ...

-- Public global table (referenced by other modules and by slash commands).
WinCondition = WinCondition or {}
local AC = WinCondition

AC.name = ADDON_NAME
AC.version = "0.1.0"

-- Shared private namespace passed between files via the `...` vararg.
AC.ns = ns
ns.AC = AC

--------------------------------------------------------------------------------
-- Module registry
--------------------------------------------------------------------------------
-- Modules register themselves so we have a single place to find them and so we
-- can call optional lifecycle hooks (OnLoad / OnEnable) in a predictable order.

AC.modules = AC.modules or {}

-- AC:NewModule("Detection") -> returns a fresh module table registered by name.
function AC:NewModule(name)
    assert(type(name) == "string", "module name must be a string")
    assert(not self.modules[name], "module already registered: " .. name)

    local module = { name = name }
    self.modules[name] = module
    return module
end

-- AC:GetModule("Detection") -> the module table, or nil.
function AC:GetModule(name)
    return self.modules[name]
end

--------------------------------------------------------------------------------
-- WoW event dispatch frame
--------------------------------------------------------------------------------
-- A single hidden frame receives all Blizzard events. Modules subscribe through
-- AC:RegisterEvent(); we fan the event out to every registered handler.

local dispatcher = CreateFrame("Frame", "WinConditionEventFrame")
AC._frame = dispatcher

-- map: eventName -> array of handler functions
local handlers = {}

-- AC:RegisterEvent("PLAYER_ENTERING_WORLD", function(event, ...) ... end)
function AC:RegisterEvent(event, handler)
    assert(type(event) == "string", "event must be a string")
    assert(type(handler) == "function", "handler must be a function")

    if not handlers[event] then
        handlers[event] = {}
        dispatcher:RegisterEvent(event)
    end
    table.insert(handlers[event], handler)
end

-- AC:UnregisterEvent("PLAYER_ENTERING_WORLD") removes all handlers for an event.
function AC:UnregisterEvent(event)
    handlers[event] = nil
    pcall(dispatcher.UnregisterEvent, dispatcher, event)
end

dispatcher:SetScript("OnEvent", function(_, event, ...)
    local list = handlers[event]
    if not list then return end
    for _, handler in ipairs(list) do
        -- Isolate handler errors so one bad module can't break the others.
        local ok, err = pcall(handler, event, ...)
        if not ok then
            AC:Debug("event handler error (%s): %s", event, tostring(err))
        end
    end
end)

--------------------------------------------------------------------------------
-- Lifecycle
--------------------------------------------------------------------------------
-- ADDON_LOADED fires the module OnLoad hooks (after SavedVariables exist).
-- PLAYER_LOGIN fires the OnEnable hooks (after the world is mostly ready).

AC:RegisterEvent("ADDON_LOADED", function(_, loadedName)
    if loadedName ~= ADDON_NAME then return end
    -- Initialize SavedVariables defaults BEFORE any module OnLoad runs, so every
    -- module can safely read WinConditionDB during its own load hook.
    if AC.InitDB then AC:InitDB() end
    for _, module in pairs(AC.modules) do
        if type(module.OnLoad) == "function" then
            local ok, err = pcall(module.OnLoad, module)
            if not ok then
                AC:Debug("module OnLoad error (%s): %s", module.name, tostring(err))
            end
        end
    end
    AC:Fire("ADDON_READY")
end)

AC:RegisterEvent("PLAYER_LOGIN", function()
    for _, module in pairs(AC.modules) do
        if type(module.OnEnable) == "function" then
            local ok, err = pcall(module.OnEnable, module)
            if not ok then
                AC:Debug("module OnEnable error (%s): %s", module.name, tostring(err))
            end
        end
    end
    AC:Fire("PLAYER_READY")
end)
