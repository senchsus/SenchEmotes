local ui = vise.ui
local down = vise.input.is_key_down
local opened, cancelled, slot = false, false, 1
local left, right = false, false
vise.on_tick(function()
    local b = down(0x42)
    local l, r = down(37), down(39)
    if b then
        if not opened then cancelled = false end
        cancelled = cancelled or down(27)
        if l and not left then slot = (slot+7)%9+1 end
        if r and not right then slot = slot%9+1 end
        for i=1,9 do
            if down(48+i) then slot=i end
        end
    elseif opened and not cancelled and not down(27) then
        local ok, played = pcall(vise.audio.play, "emotes/"..slot..".wav")
        if not ok or played == false then vise.log("SenchEmotes audio failed "..slot) end
    end
    opened, left, right = b,l,r
end)

vise.ui.on_hud(function()
    if not opened or cancelled then return end
    local w,h = ui.viewport_size()
    local x,y = w/2,h/2
    local radius = math.min(w,h)*0.34
    local step = math.pi*2/9
    local scale = radius/112
    ui.draw_text(x-48,y-radius-38,"LOCKER EMOTES",1,1,1,1)
    for i=1,9 do
        local center = (i-1)*step
        local active = i==slot
        local c = active and 1 or 0.62
        for j=-52,52 do
            local angle = center+step*j/107
            local dx,dy = math.sin(angle)*radius,-math.cos(angle)*radius
            ui.draw_line(x+dx*.56,y+dy*.56,x+dx,y+dy,
                active and 0 or .17,active and .38 or .17,active and 1 or .18,1,radius*.008)
        end
        local px = x+math.sin(center)*radius*.78
        local py = y-math.cos(center)*radius*.78
        local runs = icons[i]
        for k=1,#runs,3 do
            local row = py+(runs[k+2]-26)*scale
            ui.draw_line(px+(runs[k]-24)*scale,row,px+(runs[k+1]-24)*scale,row,c,c,c,1,scale+.2)
        end
        ui.draw_text(px-radius*.15,py-radius*.12,tostring(i),c,c,c,1)
    end
    ui.draw_text(x-34,y+radius+12,"EMOTE 0"..slot,1,1,1,1)
    ui.draw_text(x-108,y+radius+36,"1-9 / LEFT / RIGHT     ESC Cancel",1,1,1,.9)
end)