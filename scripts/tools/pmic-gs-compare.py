import sys
gs = [l.split() for l in open(sys.argv[1]) if l.strip()]
live = {}
for l in open(sys.argv[2]):
    if ':' in l:
        a, v = l.split(':')
        live[int(a, 16)] = int(v, 16)
for a, m, g, name in gs:
    a, m, g = int(a, 16), int(m, 16), int(g, 16)
    v = live.get(a)
    if v is None:
        print(f"{a:#06x} {name:28s} not readable")
    elif v & m != g:
        print(f"{a:#06x} {name:28s} mask {m:#06x} golden {g:#06x} live {v & m:#06x} (raw {v:#06x})")
