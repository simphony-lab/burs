# Replaces one ARGB colour value in a compiled resources.arsc (Res_value TYPE_INT_COLOR_ARGB8).
# Lira 7.7.0 uses it to turn the window background (shown before the page draws) from the old
# navy #070b20 into graphite #0b0b0e. The value must occur exactly once.
# usage: python3 arsc_color.py in.arsc out.arsc ff070b20 ff0b0b0e
import struct, sys
src, dst, old, new = sys.argv[1:5]
d = open(src, 'rb').read()
a = struct.pack('<HBBI', 8, 0, 0x1c, int(old, 16))
b = struct.pack('<HBBI', 8, 0, 0x1c, int(new, 16))
assert d.count(a) == 1, ('expected exactly one #' + old, d.count(a))
open(dst, 'wb').write(d.replace(a, b))
print('ok', old, '->', new)
