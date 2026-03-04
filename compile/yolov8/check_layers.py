import os
orig = open('Neural-Network-Accelerator-main/compile/simulation_data/output.txt').readlines()
mod = open('Neural-Network-Accelerator-main_modify/compile/simulation_data/output.txt').readlines()

for lid in [17, 27, 28, 50, 51]:
    marker = '#' + str(lid)
    next_marker = '#' + str(lid+1)
    
    os = oe = ms = me = -1
    for i in range(len(orig)):
        if orig[i].strip() == marker: os = i
        if orig[i].strip() == next_marker and os > 0: 
            oe = i
            break
    for i in range(len(mod)):
        if mod[i].strip() == marker: ms = i
        if mod[i].strip() == next_marker and ms > 0:
            me = i
            break
    
    if os > 0 and ms > 0:
        cnt = min(oe-os, me-ms) - 1
        diff = 0
        first = 0
        for j in range(1, cnt+1):
            if orig[os+j].strip() != mod[ms+j].strip():
                if first == 0: first = j
                diff += 1
        if diff == 0:
            print('Layer #%d: ALL CORRECT (%d lines)' % (lid, cnt))
        else:
            print('Layer #%d: ERROR from line %d, correct=%d/%d (%.1f%%)' % (lid, first, first-1, cnt, 100.0*(first-1)/cnt))
