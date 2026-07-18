--[[
    WinCondition - Core/Timers.lua

    Small timer/throttle helpers. Built on C_Timer where available (Classic and
    Retail both ship it) with a manual OnUpdate fallback just in case.
]]

local _, ns = ...
local AC = ns.AC

-- AC:After(seconds, func) -> run func once after a delay. Returns a cancel fn.
function AC:After(seconds, func)
    if C_Timer and C_Timer.NewTimer then
        local timer = C_Timer.NewTimer(seconds, func)
        return function() timer:Cancel() end
    end

    -- Fallback: a one-shot OnUpdate frame.
    local frame = CreateFrame("Frame")
    local elapsed = 0
    local cancelled = false
    frame:SetScript("OnUpdate", function(self, dt)
        if cancelled then return end
        elapsed = elapsed + dt
        if elapsed >= seconds then
            self:SetScript("OnUpdate", nil)
            func()
        end
    end)
    return function()
        cancelled = true
        frame:SetScript("OnUpdate", nil)
    end
end

-- AC:NewTicker(interval, func) -> repeating timer. Returns a cancel fn.
function AC:NewTicker(interval, func)
    if C_Timer and C_Timer.NewTicker then
        local ticker = C_Timer.NewTicker(interval, func)
        return function() ticker:Cancel() end
    end

    local frame = CreateFrame("Frame")
    local elapsed = 0
    local cancelled = false
    frame:SetScript("OnUpdate", function(_, dt)
        if cancelled then return end
        elapsed = elapsed + dt
        if elapsed >= interval then
            elapsed = 0
            func()
        end
    end)
    return function()
        cancelled = true
        frame:SetScript("OnUpdate", nil)
    end
end

-- AC:Throttle(seconds, func) -> wrap func so it runs at most once per window,
-- on the leading edge. Useful for high-frequency events.
function AC:Throttle(seconds, func)
    local lastRun = 0
    return function(...)
        local now = GetTime()
        if now - lastRun >= seconds then
            lastRun = now
            return func(...)
        end
    end
end
