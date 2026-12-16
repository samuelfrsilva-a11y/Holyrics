"""Desenha tools/ad-kasper.ico (ícone do iniciador). Uso: python tools/gerar_icone.py [saida.ico]"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

S = 1024  # desenho em alta resolução, reduzido depois


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = min(1, max(0, (y * 0.8 + x * 0.2) / size))
            px[x, y] = lerp(top, bottom, t)
    return img


def rounded_mask(size, r):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size - 1, size - 1), r, fill=255)
    return m


# fundo: azul-noite -> dourado suave no rodapé
bg = gradient(S, (14, 24, 64), (214, 150, 60))
# mistura para manter o topo escuro e o rodapé quente
dark = gradient(S, (12, 20, 56), (28, 44, 104))
mask_t = Image.new("L", (S, S))
mp = mask_t.load()
for y in range(S):
    v = int(255 * max(0, min(1, 1.25 - y / S * 1.6)))
    for x in range(S):
        mp[x, y] = v
bg = Image.composite(dark, bg, mask_t)

icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
icon.paste(bg, (0, 0), rounded_mask(S, 230))

# feixe de luz saindo do livro (projeção)
glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
g = ImageDraw.Draw(glow)
g.polygon([(512, 600), (250, 90), (774, 90)], fill=(255, 226, 150, 120))
glow = glow.filter(ImageFilter.GaussianBlur(30))
icon = Image.alpha_composite(icon, glow)

# brilho
sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(sh)
cx, cy = 512, 215
for r, a in ((95, 45), (60, 90), (30, 255)):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 238, 190, a))
icon = Image.alpha_composite(icon, sh)
d = ImageDraw.Draw(icon)
d.polygon([(cx, cy - 70), (cx + 14, cy - 14), (cx + 70, cy), (cx + 14, cy + 14),
           (cx, cy + 70), (cx - 14, cy + 14), (cx - 70, cy), (cx - 14, cy - 14)],
          fill=(255, 250, 225, 255))

# livro aberto
page = (252, 246, 228, 255)
edge = (222, 196, 140, 255)
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(shadow).polygon(
    [(512, 700), (120, 610), (120, 790), (512, 880), (904, 790), (904, 610)],
    fill=(0, 0, 0, 120))
shadow = shadow.filter(ImageFilter.GaussianBlur(22))
icon = Image.alpha_composite(icon, shadow)
d = ImageDraw.Draw(icon)
# capa
d.polygon([(512, 740), (110, 650), (110, 770), (512, 860), (914, 770), (914, 650)],
          fill=(120, 72, 38, 255))
# páginas esquerda/direita
d.polygon([(512, 720), (150, 530), (150, 730), (512, 830)], fill=edge)
d.polygon([(512, 720), (874, 530), (874, 730), (512, 830)], fill=edge)
d.polygon([(512, 700), (150, 500), (150, 700), (512, 810)], fill=page)
d.polygon([(512, 700), (874, 500), (874, 700), (512, 810)], fill=page)
# lombada e linhas de texto
d.line([(512, 700), (512, 810)], fill=(190, 160, 100, 255), width=8)
for i in range(4):
    o = i * 38
    d.line([(190, 560 + o), (480, 715 + o * 0.9)], fill=(200, 176, 128, 255), width=7)
    d.line([(834, 560 + o), (544, 715 + o * 0.9)], fill=(200, 176, 128, 255), width=7)

# selo de telão (canto inferior direito)
bx, by, bw, bh = 640, 700, 300, 210
ImageDraw.Draw(icon).rounded_rectangle((bx + 8, by + 10, bx + bw + 8, by + bh + 10), 34, fill=(0, 0, 0, 110))
d = ImageDraw.Draw(icon)
d.rounded_rectangle((bx, by, bx + bw, by + bh), 34, fill=(16, 26, 70, 255), outline=(255, 214, 120, 255), width=12)
d.rounded_rectangle((bx + 30, by + 30, bx + bw - 30, by + bh - 30), 14, fill=(245, 190, 80, 255))
d.polygon([(bx + 120, by + 65), (bx + 120, by + bh - 65), (bx + 205, by + bh // 2)], fill=(16, 26, 70, 255))

# aro de brilho na borda
rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(rim).rounded_rectangle((6, 6, S - 7, S - 7), 226, outline=(255, 255, 255, 60), width=8)
icon = Image.alpha_composite(icon, rim)

out = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).with_name("ad-kasper.ico"))
sizes = [256, 128, 64, 48, 40, 32, 24, 20, 16]
icon.resize((256, 256), Image.LANCZOS).save(
    out, format="ICO", sizes=[(s, s) for s in sizes],
    append_images=[icon.resize((s, s), Image.LANCZOS) for s in sizes[1:]])
print("ok", out)
