"""Converte um .ico em objeto COFF .syso (RT_ICON e RT_GROUP_ICON) para o linker do Go, sem ferramentas externas."""
import struct


def converter(ico_path, syso_path):
    ico = open(ico_path, "rb").read()
    _, kind, count = struct.unpack_from("<HHH", ico, 0)
    assert kind == 1, "arquivo não é um .ico"
    frames = []
    for i in range(count):
        w, h, colors, _r, planes, bits, size, off = struct.unpack_from("<BBBBHHII", ico, 6 + 16 * i)
        frames.append((w, h, colors, planes, bits, ico[off:off + size]))

    group = struct.pack("<HHH", 0, 1, count)
    for i, (w, h, colors, planes, bits, data) in enumerate(frames, 1):
        group += struct.pack("<BBBBHHIH", w, h, colors, 0, planes, bits, len(data), i)

    # (tipo, id, bytes)
    resources = [(3, i, f[5]) for i, f in enumerate(frames, 1)] + [(14, 1, group)]
    types = sorted({r[0] for r in resources})

    # raiz, diretórios de tipo, diretórios de idioma, entradas de dados e, por fim, os dados
    pos = 16 + 8 * len(types)
    type_dir = {}
    for t in types:
        type_dir[t] = pos
        pos += 16 + 8 * sum(1 for r in resources if r[0] == t)
    lang_dir = {}
    for r in resources:
        lang_dir[(r[0], r[1])] = pos
        pos += 16 + 8
    entry_off = {}
    for r in resources:
        entry_off[(r[0], r[1])] = pos
        pos += 16
    data_off = {}
    for r in resources:
        pos = (pos + 3) & ~3
        data_off[(r[0], r[1])] = pos
        pos += len(r[2])
    total = pos

    sec = bytearray(total)

    def directory(at, entries):
        # entries: (id, deslocamento, é_subdiretório)
        struct.pack_into("<IIHHHH", sec, at, 0, 0, 4, 0, 0, len(entries))
        for k, (ident, target, sub) in enumerate(entries):
            struct.pack_into("<II", sec, at + 16 + 8 * k, ident, target | (0x80000000 if sub else 0))

    directory(0, [(t, type_dir[t], True) for t in types])
    for t in types:
        directory(type_dir[t], [(r[1], lang_dir[(t, r[1])], True) for r in resources if r[0] == t])
    relocs = []
    for r in resources:
        key = (r[0], r[1])
        directory(lang_dir[key], [(0x0409, entry_off[key], False)])
        struct.pack_into("<IIII", sec, entry_off[key], data_off[key], len(r[2]), 0, 0)
        relocs.append(entry_off[key])
        sec[data_off[key]:data_off[key] + len(r[2])] = r[2]

    raw_ptr = 20 + 40
    reloc_ptr = raw_ptr + total
    sym_ptr = reloc_ptr + 10 * len(relocs)
    out = struct.pack("<HHIIIHH", 0x8664, 1, 0, sym_ptr, 2, 0, 0)  # 2 = símbolo + registro auxiliar
    out += struct.pack("<8sIIIIIIHHI", b".rsrc", 0, 0, total, raw_ptr, reloc_ptr, 0,
                       len(relocs), 0, 0x40000040)
    out += bytes(sec)
    for r in relocs:
        out += struct.pack("<IIH", r, 0, 3)  # IMAGE_REL_AMD64_ADDR32NB contra o símbolo 0
    out += struct.pack("<8sIhHBB", b".rsrc", 0, 1, 0, 3, 1)
    out += struct.pack("<IHH", total, len(relocs), 0) + bytes(10)
    out += struct.pack("<I", 4)
    open(syso_path, "wb").write(out)
