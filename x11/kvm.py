"""The measured VX2479-4K-HD / DHK1202G HDMI path on the R7000."""
import re

# Match the model and capability blocks, never the panel's serial number.
HEADER = bytes.fromhex('00ffffffffffff005a633f93')
ORIGINAL = bytes.fromhex('50d000a0f0703e8030203500')
CTA60 = bytes.fromhex('08e80030f2705a80b0588a00')
CAPS = bytes.fromhex(
    '020338f14b101f0413031201055f606123090701830100006d030c0020003878'
    '201060030201e305c200e6060501606048e200e7e30f0007')
# HDMI 2 direct retains the HDMI Forum block missing behind the DHK1202G.
DIRECT_CAPS = bytes.fromhex(
    '020340f14b101f0413031201055f606123090701830100006d030c0020003878'
    '20106003020167d85dc401788000e305c200e6060501606048e200e7e30f0007')
# Remove VIC 97 from the ordinary video block, cap TMDS at 300 MHz and
# advertise 97 only in the YCbCr 4:2:0 video block. Keep the other timings.
CAPS420 = bytes.fromhex(
    '02033af14a101f0413031201055f6023090701830100006d030c002000383c'
    '201060030201e305c200e6060501606048e200e7e30f0003e20e61')


def matches(data, timing, caps):
    return (len(data) == 256 and data.startswith(HEADER) and data[126] == 1
            and data[54:66] == timing and data.startswith(caps, 128)
            and sum(data[:128]) % 256 == sum(data[128:]) % 256 == 0)


def profile(data):
    """Create a local Xorg override, or accept a previously verified copy."""
    if matches(data, CTA60, CAPS420):
        return data
    if not matches(data, ORIGINAL, CAPS) or any(data[253:255]):
        raise ValueError('无法确认 VX2479-4K-HD 与 DHK1202G 的原始 EDID')
    out = bytearray(data[:128] + CAPS420 + data[128+len(CAPS):253] + b'\0')
    out[54:66] = CTA60
    out[127] = -sum(out[:127]) % 256
    out[255] = -sum(out[128:255]) % 256
    return bytes(out)


def hdmi(text):
    block = re.search(r'^HDMI-0 connected\b.*(?:\n[ \t].*)*', text, re.M)
    return block[0] if block else ''


def edid(block):
    match = re.search(r'^[ \t]+EDID:[ \t]*\n((?:[ \t]+[a-fA-F0-9]{32}[ \t]*\n)+)', block+'\n', re.M)
    return bytes.fromhex(match[1]) if match else b''


def tested_mode(text):
    """Only use the 60 Hz timing verified for this particular signal path."""
    block = hdmi(text)
    data = edid(block)
    if matches(data, ORIGINAL, DIRECT_CAPS):
        clock, horizontal, vertical = '533.280', (3888, 3920, 4000), (2163, 2168, 2222)
    elif matches(data, CTA60, CAPS420):
        clock, horizontal, vertical = '594.000', (4016, 4104, 4400), (2168, 2178, 2250)
    else:
        return ''
    lines = block.splitlines()
    for index, line in enumerate(lines[:-2]):
        mode = re.fullmatch(r'\s+3840x2160(?:_60(?:_\d+)?)? \((0x[\da-fA-F]+)\)'
                            r'\s+(\d+\.\d+)MHz \+HSync \+VSync(?:\s+(?:\*current|\+preferred))*\s*', line)
        if not mode or mode[2] != clock:
            continue
        sync = r'\s+start\s+(\d+)\s+end\s+(\d+)\s+total\s+(\d+)\b'
        h = re.match(r'\s+h:\s+width\s+3840' + sync, lines[index+1])
        v = re.fullmatch(r'\s+v:\s+height\s+2160' + sync + r'\s+clock\s+60\.00Hz\s*', lines[index+2])
        if (h and v and tuple(map(int, h.groups())) == horizontal
                and tuple(map(int, v.groups())) == vertical):
            return mode[1]
    return ''
