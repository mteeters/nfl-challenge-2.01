"""Which code overlay is in memory (the PLINK86 overlay manager, root 191F).

NFL.EXE keeps most of its code in overlays that share one memory area (segment 196D
upwards); root code calls them through thunks (segment 18B4) and the overlay manager
(191F:02D1) reads an overlay from the EXE file when it is not in memory. Nothing the game
computes depends on that, with one exception: the Advanced coach's play check (ov7
196D:0000) reads two locals it does not always set, and when the manager has just read
ov7 from the disk those stack slots hold what the loader left there (step 3.13). So the
port follows which overlay is loaded:

    root overlays at 196D: ov0 (with its children ov1, ov2), ov3, ov4 (ov5, ov6), ov7
    (ov8, ov9), ov10. Loading one evicts the others; calling a child loads its parent.

enter(mem, n) is called where the original calls a thunk of overlay n; it returns True
when the manager had to load the overlay (its root) from the disk.
"""
ROOT = {0: 0, 1: 0, 2: 0, 3: 3, 4: 4, 5: 4, 6: 4, 7: 7, 8: 7, 9: 7, 10: 10, 11: 11}


def enter(mem, n):
    root = ROOT[n]
    loaded = getattr(mem, 'overlay', 7) != root
    mem.overlay = root
    return loaded
