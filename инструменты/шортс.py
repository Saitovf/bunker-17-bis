"""Вертикальная серия для Shorts / TikTok (9:16) в стиле канала Вэлл: тонкий тёплый контур, плоская яркая заливка,
румянец, большие блестящие глаза. Карты игроков прилетают и переворачиваются.

    python инструменты/шортс.py Шортс/Серия_01/кадры.txt

Рядом с исходником появится аниматик.html (смотреть в браузере). Видео:
    node инструменты/аниматик_в_mp4.js Шортс/Серия_01/аниматик.html --вертикально

Исходник в том же формате, что и большая раскадровка (разбор, проверка реплик и тайминг берутся из раскадровка.py),
реплики — из реплики.csv рядом с исходником, озвучка — из папки аудио/ рядом с ним.
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import раскадровка as rk  # noqa: E402

W, H = 360, 640
LINE = "#4a2b2b"          # тёплый тёмно-коричневый контур, как у Вэлла
OW = 1.5                  # толщина контура в единицах кадра (≈4,5 px на 1080×1920)
BLUSH = "#ff8f8f"
MOUTH_IN = "#8a2b36"

# h — рост, R — радиус головы, bw — ширина плеч, hw — ширина бёдер, leg — длина ног (всё в «единицах героя»)
CH = {
    "ЗИНАИДА": dict(h=150, R=33, bw=58, hw=32, leg=30, skin="#f6c9a4", top="#3d5a99", bottom="#8a4f8f", dress=True,
                    hair="платок", hair_c="#d8404d", brow="#9a9a9a", iris="#5a7bb0", lashes=True, glasses=True),
    "ТЁМА": dict(h=200, R=34, bw=50, hw=24, leg=72, skin="#f7d2b0", top="#ffd43b", bottom="#3e6fb5",
                 hair="кепка", hair_c="#7a4a2a", brow="#6a3f22", iris="#7a5230", freckles=True),
    "ЭДУАРД": dict(h=182, R=34, bw=58, hw=30, leg=64, skin="#f2c7a0", top="#f7f9fb", shirt="#a8d4f0", bottom="#5c6b7c",
                   hair="лысина", hair_c="#8a6448", brow="#6e4c33", iris="#5f8a4a", glasses=True, mustache=True),
    "КАРИНА": dict(h=178, R=32, bw=48, hw=25, leg=66, skin="#eec09a", top="#2f4a7a", bottom="#2f4a7a",
                   hair="каре", hair_c="#24212b", brow="#24212b", iris="#5a4632", lashes=True, heavy=True, bags=True),
    "БЫЧОК": dict(h=250, R=36, bw=104, hw=50, leg=82, skin="#eab48e", top="#2b2b31", bottom="#3d3d48",
                  hair="ёжик", hair_c="#4a3a29", brow="#3a2a1c", iris="#5a4632", small_eyes=True, stubble=True),
    "ЛИЛИЯ": dict(h=184, R=33, bw=50, hw=30, leg=64, skin="#f8d8bc", top="#8a4fb8", bottom="#8a4fb8", dress=True,
                  hair="длинные", hair_c="#f08a2c", brow="#c0601a", iris="#3fa37a", lashes=True, belly=True),
    "МУХИН": dict(h=176, R=37, bw=86, hw=48, leg=48, skin="#f6b694", top="#7d8891", shirt="#ffffff", bottom="#66717a",
                  hair="начёс", hair_c="#2e3236", brow="#2e3236", iris="#5a4632", heavy=True, nose_red=True, belly=True),
    "МУЖЧИНА": dict(h=182, R=33, bw=52, hw=28, leg=64, skin="#f2c8a2", top="#9fd3e6", bottom="#9fd3e6",
                    hair="лохматый", hair_c="#6b4b2e", brow="#5a3d22", iris="#4a6a8a"),
}
NAME_C = {"ЗИНАИДА": "#ff6b7a", "ТЁМА": "#ffd43b", "ЭДУАРД": "#9fd8ff", "КАРИНА": "#8fb0ff", "БЫЧОК": "#c8c8d0",
          "ЛИЛИЯ": "#d9a2ff", "МУХИН": "#b8c4cc", "КУЗЬМИЧ": "#ffb703", "МАМА": "#ff9ec4", "ПЫЛЕСОС": "#ff6b6b",
          "МУЖЧИНА": "#9fd3e6", "ВСЕ ХОРОМ": "#ffffff"}
CARD_C = {"ПРОФЕССИЯ": "#3f7be0", "БИОЛОГИЯ": "#2fb59a", "ЗДОРОВЬЕ": "#e8566e", "ХОББИ": "#f08a24", "БАГАЖ": "#8c5cd6",
          "ФАКТ": "#e8a91a", "ОСОБОЕ УСЛОВИЕ": "#3b3b48", "КАТАСТРОФА": "#d83a34", "БУНКЕР": "#3a9a5a", "УГРОЗА": "#7a1f2b"}
# профессии, открытые в серии 1: значки над головами в следующих сериях (серия может переопределить картой ПРОФЕССИЯ)
PROF = {"ЗИНАИДА": "Вахтёр общежития", "ТЁМА": "Блогер", "ЭДУАРД": "Я ВРАЧ!", "КАРИНА": "Инженер-электрик",
        "БЫЧОК": "Охранник ТЦ", "ЛИЛИЯ": "Астролог", "МУХИН": "Депутат"}
GROUP_BACK = ["ЭДУАРД", "БЫЧОК", "МУХИН", "ЛИЛИЯ"]
GROUP_FRONT = ["ЗИНАИДА", "ТЁМА", "КАРИНА"]


def f(v):
    return f"{v:.1f}"


def S(w, c=LINE):
    return f'stroke="{c}" stroke-width="{w:.2f}" stroke-linejoin="round" stroke-linecap="round"'


def dark(c, k=0.82):
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


def tube(pts, w, fill, ow):
    p = " ".join(f"{f(x)},{f(y)}" for x, y in pts)
    return (f'<polyline points="{p}" fill="none" {S(w + 2 * ow)}/>'
            f'<polyline points="{p}" fill="none" stroke="{fill}" stroke-width="{w:.2f}" stroke-linecap="round" stroke-linejoin="round"/>')


def star(x, y, r, fill="#ffd23f", ow=0.0):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append(f"{f(x + rr * math.cos(a))},{f(y + rr * math.sin(a))}")
    st = S(ow) if ow else 'stroke="none"'
    return f'<polygon points="{" ".join(pts)}" fill="{fill}" {st}/>'


def sparkle(x, y, r, fill="#fff"):
    return (f'<path class="tw" d="M{f(x)},{f(y - r)} Q{f(x + r * .18)},{f(y - r * .18)} {f(x + r)},{f(y)} Q{f(x + r * .18)},{f(y + r * .18)} '
            f'{f(x)},{f(y + r)} Q{f(x - r * .18)},{f(y + r * .18)} {f(x - r)},{f(y)} Q{f(x - r * .18)},{f(y - r * .18)} {f(x)},{f(y - r)}Z" fill="{fill}"/>')


def wrap(text, n):
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines


# ----------------------------------------------------------------------------- лицо

def face(c, st, R, cy, ow):
    out = []
    ey, ex = cy + R * 0.1, R * 0.37
    big = 1.15 if st == "испуг" else (0.78 if c.get("small_eyes") else 1.0)
    erx, ery = R * 0.21 * big, R * 0.26 * big
    skin = c["skin"]
    for sg in (-1, 1):
        out.append(f'<ellipse cx="{f(sg * R * 0.56)}" cy="{f(ey + R * 0.33)}" rx="{f(R * 0.17)}" ry="{f(R * 0.09)}" fill="{BLUSH}" opacity=".6"/>')
    if c.get("freckles"):
        for sg in (-1, 1):
            for dx, dy in ((0, 0), (0.09, 0.05), (-0.08, 0.06)):
                out.append(f'<circle cx="{f(sg * R * (0.5 + dx))}" cy="{f(ey + R * (0.3 + dy))}" r="{f(R * .025)}" fill="#c47a4a"/>')
    eyes = []
    for sg in (-1, 1):
        x = sg * ex
        inner, outer = x - sg * erx, x + sg * erx
        if st == "обморок":   # глаза-крестики
            k = erx * .8
            eyes.append(f'<path d="M{f(x - k)},{f(ey - k)} L{f(x + k)},{f(ey + k)} M{f(x + k)},{f(ey - k)} L{f(x - k)},{f(ey + k)}" fill="none" {S(ow * 1.8)}/>')
            continue
        if st in ("закрыты", "спит"):
            eyes.append(f'<path d="M{f(x - erx)},{f(ey)} Q{f(x)},{f(ey + ery * .9)} {f(x + erx)},{f(ey)}" fill="none" {S(ow * 1.7)}/>')
            if c.get("lashes"):
                eyes.append(f'<path d="M{f(outer)},{f(ey)} l{f(sg * erx * .4)},{f(ery * .25)}" fill="none" {S(ow * 1.3)}/>')
            continue
        if st == "радость":
            eyes.append(f'<path d="M{f(x - erx)},{f(ey + ery * .25)} Q{f(x)},{f(ey - ery * 1.15)} {f(x + erx)},{f(ey + ery * .25)}" fill="none" {S(ow * 1.9)}/>')
            continue
        eyes.append(f'<ellipse cx="{f(x)}" cy="{f(ey)}" rx="{f(erx)}" ry="{f(ery)}" fill="#fff" {S(ow)}/>')
        irx, iry = erx * 0.78, ery * 0.8
        if st == "испуг":
            irx, iry = irx * 0.55, iry * 0.55
        ix, iy = x + sg * erx * 0.04, ey + ery * 0.1
        eyes.append(f'<ellipse cx="{f(ix)}" cy="{f(iy)}" rx="{f(irx)}" ry="{f(iry)}" fill="{c["iris"]}"/>')
        eyes.append(f'<ellipse cx="{f(ix)}" cy="{f(iy + iry * .1)}" rx="{f(irx * .5)}" ry="{f(iry * .55)}" fill="#241818"/>')
        eyes.append(f'<circle cx="{f(ix + irx * .35)}" cy="{f(iy - iry * .42)}" r="{f(irx * .36)}" fill="#fff"/>')
        eyes.append(f'<circle cx="{f(ix - irx * .38)}" cy="{f(iy + iry * .38)}" r="{f(irx * .16)}" fill="#fff"/>')
        if c.get("heavy") and st != "испуг":
            eyes.append(f'<path d="M{f(x - erx * 1.2)},{f(ey - ery * 1.3)} L{f(x + erx * 1.2)},{f(ey - ery * 1.3)} L{f(x + erx * 1.12)},{f(ey - ery * .1)} '
                        f'Q{f(x)},{f(ey - ery * .42)} {f(x - erx * 1.12)},{f(ey - ery * .1)}Z" fill="{skin}"/>')
            eyes.append(f'<path d="M{f(x - erx * 1.1)},{f(ey - ery * .1)} Q{f(x)},{f(ey - ery * .44)} {f(x + erx * 1.1)},{f(ey - ery * .1)}" fill="none" {S(ow * 1.9)}/>')
        elif st == "злой":
            eyes.append(f'<path d="M{f(inner)},{f(ey - ery * .05)} L{f(outer)},{f(ey - ery * .8)} L{f(outer)},{f(ey - ery * 1.4)} '
                        f'L{f(inner)},{f(ey - ery * 1.4)}Z" fill="{skin}"/>')
            eyes.append(f'<path d="M{f(inner)},{f(ey - ery * .05)} L{f(outer + sg * erx * .1)},{f(ey - ery * .85)}" fill="none" {S(ow * 1.9)}/>')
        else:
            eyes.append(f'<path d="M{f(x - erx)},{f(ey)} A{f(erx)},{f(ery)} 0 0 1 {f(x + erx)},{f(ey)}" fill="none" {S(ow * 2.1)}/>')
        eyes.append(f'<path d="M{f(outer)},{f(ey - ery * .2)} l{f(sg * erx * .42)},{f(-ery * .42)}" fill="none" {S(ow * 1.5)}/>')
        if c.get("lashes"):
            eyes.append(f'<path d="M{f(outer - sg * erx * .3)},{f(ey - ery * .75)} l{f(sg * erx * .3)},{f(-ery * .5)}" fill="none" {S(ow * 1.3)}/>')
    out.append(f'<g class="eyes" data-y="{f(ey)}">{"".join(eyes)}</g>')
    if c.get("bags"):
        for sg in (-1, 1):
            out.append(f'<path d="M{f(sg * ex - erx * .8)},{f(ey + ery * 1.25)} Q{f(sg * ex)},{f(ey + ery * 1.65)} {f(sg * ex + erx * .8)},{f(ey + ery * 1.25)}" '
                       f'fill="none" stroke="#b58a7a" stroke-width="{ow:.2f}" stroke-linecap="round"/>')
    if c.get("glasses"):
        for sg in (-1, 1):
            out.append(f'<circle cx="{f(sg * ex)}" cy="{f(ey)}" r="{f(erx * 1.45)}" fill="#e8f4ff" fill-opacity=".18" {S(ow * 1.3)}/>')
        out.append(f'<path d="M{f(-ex + erx * 1.45)},{f(ey)} Q0,{f(ey - R * .08)} {f(ex - erx * 1.45)},{f(ey)}" fill="none" {S(ow * 1.3)}/>')
    by = ey - ery * 1.4 - R * 0.07
    for sg in (-1, 1):
        a, b = sg * (ex - erx * 0.95), sg * (ex + erx * 1.05)
        if st == "злой":
            ya, yb, ym = by + R * .13, by - R * .05, by
        elif st in ("испуг", "плачет"):
            ya, yb, ym = by - R * .12, by + R * .03, by - R * .1
        else:
            ya, yb, ym = by, by + R * .03, by - R * .07
        out.append(f'<path d="M{f(a)},{f(ya)} Q{f((a + b) / 2)},{f(ym)} {f(b)},{f(yb)}" fill="none" stroke="{c["brow"]}" stroke-width="{f(R * .1)}" stroke-linecap="round"/>')
    ny = cy + R * 0.42
    if c.get("nose_red"):
        out.append(f'<ellipse cx="0" cy="{f(ny)}" rx="{f(R * .17)}" ry="{f(R * .14)}" fill="#ec806e" {S(ow)}/>')
        out.append(f'<ellipse cx="{f(-R * .05)}" cy="{f(ny - R * .05)}" rx="{f(R * .05)}" ry="{f(R * .03)}" fill="#fff" opacity=".8"/>')
    else:
        out.append(f'<path d="M{f(R * .02)},{f(ny - R * .1)} Q{f(R * .12)},{f(ny + R * .02)} {f(-R * .02)},{f(ny + R * .05)}" fill="none" {S(ow * 1.1)}/>')
    if c.get("mustache"):
        out.append(f'<path d="M0,{f(ny + R * .1)} Q{f(-R * .22)},{f(ny + R * .06)} {f(-R * .3)},{f(ny + R * .22)} Q{f(-R * .12)},{f(ny + R * .26)} 0,{f(ny + R * .16)} '
                   f'Q{f(R * .12)},{f(ny + R * .26)} {f(R * .3)},{f(ny + R * .22)} Q{f(R * .22)},{f(ny + R * .06)} 0,{f(ny + R * .1)}Z" fill="{c["hair_c"]}" {S(ow)}/>')
    my, mw = cy + R * 0.68, R * 0.2
    if st == "злой":
        mr = f'<path d="M{f(-mw)},{f(my + R * .05)} Q0,{f(my - R * .08)} {f(mw)},{f(my + R * .05)}" fill="none" {S(ow * 1.4)}/>'
    elif st == "испуг":
        mr = (f'<path d="M{f(-mw)},{f(my)} Q{f(-mw / 2)},{f(my - R * .06)} 0,{f(my)} Q{f(mw / 2)},{f(my + R * .06)} {f(mw)},{f(my)}" '
              f'fill="none" {S(ow * 1.4)}/>')
    elif st == "радость":
        gold = (f'<rect x="{f(R * .04)}" y="{f(my - R * .02)}" width="{f(R * .1)}" height="{f(R * .09)}" fill="#f2c14e" {S(ow * .6)}/>'
                + sparkle(R * .3, my - R * .12, R * .12)) if c.get("nose_red") else ""
        mr = (f'<path d="M{f(-mw * 1.35)},{f(my - R * .03)} Q0,{f(my + R * .36)} {f(mw * 1.35)},{f(my - R * .03)}Z" fill="{MOUTH_IN}" {S(ow * 1.2)}/>'
              f'<path d="M{f(-mw * .6)},{f(my + R * .17)} Q0,{f(my + R * .08)} {f(mw * .6)},{f(my + R * .17)} Q0,{f(my + R * .28)} {f(-mw * .6)},{f(my + R * .17)}Z" fill="#ff8f9a"/>'
              f'<path d="M{f(-mw * 1.2)},{f(my - R * .01)} L{f(mw * 1.2)},{f(my - R * .01)} L{f(mw)},{f(my + R * .06)} L{f(-mw)},{f(my + R * .06)}Z" fill="#fff"/>' + gold)
    elif st == "плачет":
        mr = f'<path d="M{f(-mw)},{f(my + R * .08)} Q0,{f(my - R * .12)} {f(mw)},{f(my + R * .08)}Z" fill="{MOUTH_IN}" {S(ow * 1.2)}/>'
    else:
        mr = f'<path d="M{f(-mw)},{f(my)} Q0,{f(my + R * .13)} {f(mw)},{f(my)}" fill="none" {S(ow * 1.4)}/>'
    out.append(f'<g class="mr">{mr}</g>')
    out.append(f'<ellipse class="mo" cx="0" cy="{f(my + R * .05)}" rx="{f(mw)}" ry="0" fill="{MOUTH_IN}" {S(ow)}/>')
    if st == "плачет":
        out.append('<g class="tear">' + "".join(
            f'<path d="M{f(sg * ex)},{f(ey + ery)} q{f(R * .06)},{f(R * .15)} 0,{f(R * .22)} q{f(-R * .06)},{f(-R * .07)} 0,{f(-R * .22)}Z" fill="#8fd3ff" {S(ow * .7)}/>'
            for sg in (-1, 1)) + "</g>")
    if st == "испуг":
        out.append(f'<path d="M{f(R * .78)},{f(cy - R * .45)} q{f(R * .1)},{f(R * .18)} 0,{f(R * .26)} q{f(-R * .1)},{f(-R * .08)} 0,{f(-R * .26)}Z" fill="#9fdcff" {S(ow * .8)}/>')
    if c.get("stubble"):
        for k in range(9):
            a = math.pi * (0.2 + 0.6 * k / 8)
            out.append(f'<circle cx="{f(R * .72 * math.cos(a))}" cy="{f(cy + R * .5 + R * .35 * math.sin(a))}" r="{f(R * .022)}" fill="#8a6a55"/>')
    return "".join(out)


# ----------------------------------------------------------------------------- причёски

def hair_back(c, R, cy, ow):
    hc, kind = c["hair_c"], c["hair"]
    if kind in ("лысина", "начёс"):   # волосы над ушами — позади ушей, иначе похоже на наушники
        return "".join(f'<path d="M{f(sg * R * .7)},{f(cy - R * .55)} Q{f(sg * R * 1.22)},{f(cy - R * .5)} {f(sg * R * 1.1)},{f(cy + R * .1)} '
                       f'L{f(sg * R * .85)},{f(cy + R * .05)}Z" fill="{hc}" {S(ow)}/>' for sg in (-1, 1))
    if kind == "каре":
        return (f'<path d="M{f(-R * 1.16)},{f(cy + R * .88)} L{f(-R * 1.2)},{f(cy - R * .2)} C{f(-R * 1.22)},{f(cy - R * 1.38)} {f(R * 1.22)},{f(cy - R * 1.38)} '
                f'{f(R * 1.2)},{f(cy - R * .2)} L{f(R * 1.16)},{f(cy + R * .88)} Q0,{f(cy + R * 1.0)} {f(-R * 1.16)},{f(cy + R * .88)}Z" fill="{hc}" {S(ow)}/>')
    if kind == "длинные":
        wave = " ".join(f"Q{f(x0 + R * .27)},{f(cy + R * 3.45)} {f(x0 + R * .54)},{f(cy + R * 3.2)}" for x0 in [(-1.6 + .54 * k) * R for k in range(6)])
        return (f'<path d="M{f(-R * 1.6)},{f(cy + R * 3.2)} C{f(-R * 1.5)},{f(cy + R * 1.2)} {f(-R * 1.45)},{f(cy - R * 1.5)} 0,{f(cy - R * 1.22)} '
                f'C{f(R * 1.45)},{f(cy - R * 1.5)} {f(R * 1.6)},{f(cy + R * 1.2)} {f(R * 1.64)},{f(cy + R * 3.2)} {wave[0:0]}L{f(-R * 1.6)},{f(cy + R * 3.2)}Z" fill="{hc}" {S(ow)}/>'
                f'<path d="M{f(-R * 1.6)},{f(cy + R * 3.18)} {wave}" fill="{hc}" {S(ow)}/>')
    return ""


def hair_front(c, R, cy, ow, st):
    hc, kind, out = c["hair_c"], c["hair"], []
    if kind == "платок":
        out.append(f'<path d="M{f(-R * 1.14)},{f(cy + R * .55)} C{f(-R * 1.32)},{f(cy - R * 1.45)} {f(R * 1.32)},{f(cy - R * 1.45)} {f(R * 1.14)},{f(cy + R * .55)} '
                   f'L{f(R * .86)},{f(cy + R * .5)} C{f(R * .9)},{f(cy - R * .35)} {f(R * .4)},{f(cy - R * .58)} 0,{f(cy - R * .58)} '
                   f'C{f(-R * .4)},{f(cy - R * .58)} {f(-R * .9)},{f(cy - R * .35)} {f(-R * .86)},{f(cy + R * .5)}Z" fill="{hc}" {S(ow)}/>')
        for dx, dy in ((-.7, -.55), (-.25, -.95), (.25, -.98), (.72, -.55), (-.98, .1), (.98, .1), (0, -.78)):
            out.append(f'<circle cx="{f(R * dx)}" cy="{f(cy + R * dy)}" r="{f(R * .07)}" fill="#fff"/>')
        for dx in (-.32, 0, .32):
            out.append(f'<circle cx="{f(R * dx)}" cy="{f(cy - R * .5)}" r="{f(R * .14)}" fill="#d9d9de" {S(ow * .8)}/>')
        out.append(f'<path d="M{f(-R * .2)},{f(cy + R * 1.02)} L{f(-R * .5)},{f(cy + R * 1.35)} L{f(-R * .05)},{f(cy + R * 1.18)}Z '
                   f'M{f(R * .2)},{f(cy + R * 1.02)} L{f(R * .5)},{f(cy + R * 1.35)} L{f(R * .05)},{f(cy + R * 1.18)}Z" fill="{hc}" {S(ow)}/>')
    elif kind == "кепка":
        for sg in (-1, 1):
            out.append(f'<path d="M{f(sg * R * .95)},{f(cy - R * .3)} l{f(sg * R * .2)},{f(R * .12)} l{f(-sg * R * .12)},{f(R * .08)} l{f(sg * R * .1)},{f(R * .14)} '
                       f'l{f(-sg * R * .22)},{f(-R * .04)}Z" fill="{hc}" {S(ow)}/>')
        cap = "#e2463f"
        out.append(f'<path d="M{f(R * .55)},{f(cy - R * .72)} Q{f(R * 1.3)},{f(cy - R * .78)} {f(R * 1.55)},{f(cy - R * .42)} Q{f(R * 1.2)},{f(cy - R * .3)} {f(R * .7)},{f(cy - R * .38)}Z" '
                   f'fill="{dark(cap)}" {S(ow)}/>')
        out.append(f'<path d="M{f(-R * 1.03)},{f(cy - R * .2)} C{f(-R * 1.02)},{f(cy - R * 1.4)} {f(R * 1.02)},{f(cy - R * 1.4)} {f(R * 1.03)},{f(cy - R * .2)} '
                   f'Q0,{f(cy - R * .5)} {f(-R * 1.03)},{f(cy - R * .2)}Z" fill="{cap}" {S(ow)}/>')
        out.append(f'<circle cx="0" cy="{f(cy - R * 1.05)}" r="{f(R * .08)}" fill="{dark(cap)}" {S(ow * .8)}/>')
        out.append(f'<path d="M{f(-R * .55)},{f(cy - R * .95)} Q{f(-R * .2)},{f(cy - R * 1.18)} {f(R * .2)},{f(cy - R * 1.1)}" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="{f(R * .07)}" stroke-linecap="round"/>')
        out.append(f'<path d="M{f(-R * .5)},{f(cy - R * .35)} l{f(R * .12)},{f(R * .2)} l{f(R * .08)},{f(-R * .14)} l{f(R * .12)},{f(R * .18)} l{f(R * .1)},{f(-R * .2)}" '
                   f'fill="{hc}" {S(ow * .9)}/>')
    elif kind == "лысина":
        out.append(f'<ellipse cx="{f(-R * .35)}" cy="{f(cy - R * .68)}" rx="{f(R * .2)}" ry="{f(R * .09)}" fill="#fff" opacity=".6" transform="rotate(-25 {f(-R * .35)} {f(cy - R * .68)})"/>')
    elif kind == "каре":
        out.append(f'<path d="M{f(-R * 1.04)},{f(cy + R * .15)} C{f(-R * 1.08)},{f(cy - R * 1.26)} {f(R * 1.08)},{f(cy - R * 1.26)} {f(R * 1.04)},{f(cy + R * .15)} '
                   f'L{f(R * .84)},{f(cy + R * .2)} L{f(R * .82)},{f(cy - R * .3)} L{f(-R * .82)},{f(cy - R * .3)} L{f(-R * .84)},{f(cy + R * .2)}Z" fill="{hc}" {S(ow)}/>')
        out.append(f'<path d="M{f(-R * .55)},{f(cy - R * .9)} Q{f(-R * .1)},{f(cy - R * 1.08)} {f(R * .35)},{f(cy - R * .96)}" fill="none" stroke="#6a6680" stroke-width="{f(R * .07)}" stroke-linecap="round"/>')
    elif kind == "ёжик":
        out.append(f'<path d="M{f(-R * .99)},{f(cy - R * .12)} C{f(-R * 1.02)},{f(cy - R * 1.2)} {f(R * 1.02)},{f(cy - R * 1.2)} {f(R * .99)},{f(cy - R * .12)} '
                   f'Q{f(R * .62)},{f(cy - R * .52)} 0,{f(cy - R * .56)} Q{f(-R * .62)},{f(cy - R * .52)} {f(-R * .99)},{f(cy - R * .12)}Z" fill="{hc}" {S(ow)}/>')
        for k in range(14):
            a = math.pi * (1.1 + .8 * k / 13)
            out.append(f'<circle cx="{f(R * .75 * math.cos(a))}" cy="{f(cy - R * .25 + R * .7 * math.sin(a))}" r="{f(R * .03)}" fill="#6a5640"/>')
    elif kind == "длинные":
        out.append(f'<path d="M{f(-R * 1.06)},{f(cy + R * .4)} C{f(-R * 1.15)},{f(cy - R * 1.35)} {f(R * 1.15)},{f(cy - R * 1.35)} {f(R * 1.06)},{f(cy + R * .4)} '
                   f'C{f(R * .95)},{f(cy - R * .3)} {f(R * .5)},{f(cy - R * .55)} {f(-R * .1)},{f(cy - R * .62)} C{f(-R * .5)},{f(cy - R * .45)} {f(-R * .85)},{f(cy - R * .1)} {f(-R * 1.06)},{f(cy + R * .4)}Z" '
                   f'fill="{hc}" {S(ow)}/>')
        for sg in (-1, 1):
            out.append(f'<path d="M{f(sg * R * .95)},{f(cy)} C{f(sg * R * 1.2)},{f(cy + R * 1.0)} {f(sg * R * .8)},{f(cy + R * 1.6)} {f(sg * R * 1.15)},{f(cy + R * 2.3)} '
                       f'L{f(sg * R * 1.45)},{f(cy + R * 2.2)} C{f(sg * R * 1.2)},{f(cy + R * 1.5)} {f(sg * R * 1.45)},{f(cy + R * .6)} {f(sg * R * 1.08)},{f(cy - R * .2)}Z" fill="{hc}" {S(ow)}/>')
        out.append(f'<path d="M{f(-R * .6)},{f(cy - R * .95)} Q{f(-R * .1)},{f(cy - R * 1.15)} {f(R * .45)},{f(cy - R * .95)}" fill="none" stroke="#ffc27a" stroke-width="{f(R * .07)}" stroke-linecap="round"/>')
        out.append(star(R * .7, cy - R * .62, R * .17, "#ffe066", ow * .8))
    elif kind == "начёс":
        out.append(f'<ellipse cx="{f(R * .3)}" cy="{f(cy - R * .74)}" rx="{f(R * .2)}" ry="{f(R * .08)}" fill="#fff" opacity=".55" transform="rotate(20 {f(R * .3)} {f(cy - R * .74)})"/>')
        for k in range(4):   # пряди зачёсаны слева направо и лежат на лысине
            y0 = cy - R * (0.42 + k * 0.13)
            out.append(f'<path d="M{f(-R * .9 + k * R * .06)},{f(y0 + R * .1)} Q{f(-R * .1)},{f(y0 - R * .32)} {f(R * .78 - k * R * .08)},{f(y0 + R * .02)}" '
                       f'fill="none" stroke="{hc}" stroke-width="{f(R * .07)}" stroke-linecap="round"/>')
        out.append(f'<path d="M{f(R * .1)},{f(cy - R * 1.02)} q{f(R * .1)},{f(-R * .3)} {f(R * .28)},{f(-R * .1)}" fill="none" stroke="{hc}" stroke-width="{f(R * .06)}" stroke-linecap="round"/>')
    elif kind == "лохматый":
        pts = []
        for k in range(11):
            a = math.pi * (1.0 + k / 10)
            rr = R * (1.18 if k % 2 else 0.95)
            pts.append(f"{f(rr * math.cos(a))},{f(cy - R * .1 + rr * math.sin(a))}")
        out.append(f'<polygon points="{" ".join(pts)} {f(R * .8)},{f(cy - R * .25)} {f(-R * .8)},{f(cy - R * .25)}" fill="{hc}" {S(ow)}/>')
    return "".join(out)


# ----------------------------------------------------------------------------- герой целиком

def hero(name, st, s):
    c = CH[name]
    ow = OW / s
    R, Hh = c["R"], c["h"]
    cy = -(Hh - R * 1.02)
    neck = cy + R * 0.95
    sh = cy + R * 1.12
    hip = -c["leg"]
    bw, hw = c["bw"], c["hw"]
    out = [f'<g class="fig" data-who="{name}" data-st="{st}">']
    out.append(f'<ellipse cx="0" cy="-1" rx="{f(bw * .55)}" ry="6" fill="#000" opacity=".13"/>')
    if c["hair"] == "длинные":
        out.append(hair_back(c, R, cy, ow))
    lx, lw = hw * 0.48, max(11, hw * 0.42)
    leg_c = "#e9b99a" if c.get("dress") else c["bottom"]
    for sg in (-1, 1):
        out.append(tube([(sg * lx, hip), (sg * lx * 1.05, -7)], lw, leg_c, ow))
        out.append(f'<ellipse cx="{f(sg * lx * 1.12)}" cy="-5" rx="{f(lw * .75)}" ry="{f(lw * .45)}" fill="#3a2a2a" {S(ow)}/>')
    top_c = c["top"]
    waist = hip
    out.append(f'<path d="M{f(-bw / 2 + 9)},{f(sh)} Q{f(-bw / 2)},{f(sh)} {f(-bw / 2)},{f(sh + 9)} L{f(-hw)},{f(waist)} '
               f'Q{f(-hw)},{f(waist + 5)} {f(-hw + 5)},{f(waist + 5)} L{f(hw - 5)},{f(waist + 5)} Q{f(hw)},{f(waist + 5)} {f(hw)},{f(waist)} '
               f'L{f(bw / 2)},{f(sh + 9)} Q{f(bw / 2)},{f(sh)} {f(bw / 2 - 9)},{f(sh)}Z" fill="{top_c}" {S(ow)}/>')
    if c.get("dress"):
        sk = c["bottom"]
        out.append(f'<path d="M{f(-hw)},{f(waist)} L{f(-hw * 1.35)},{f(hip * .35)} Q0,{f(hip * .25)} {f(hw * 1.35)},{f(hip * .35)} L{f(hw)},{f(waist)}Z" fill="{sk}" {S(ow)}/>')
    if c.get("belly"):
        bx = hw * (1.05 if name == "МУХИН" else .8)
        out.append(f'<ellipse cx="{f(hw * .1)}" cy="{f((sh + hip) / 2 + 6)}" rx="{f(bx)}" ry="{f((hip - sh) * .38)}" fill="{top_c}" {S(ow)}/>')
    out.append(clothes(name, c, sh, hip, bw, hw, ow))
    out.append(arms(name, c, st, sh, hip, cy, R, bw, hw, ow))
    head = [f'<g class="head" data-y="{f(neck)}">']
    head.append(f'<rect x="{f(-R * .22)}" y="{f(cy + R * .7)}" width="{f(R * .44)}" height="{f(sh - cy - R * .6)}" fill="{dark(c["skin"], .9)}" {S(ow)}/>')
    if c["hair"] != "длинные":
        head.append(hair_back(c, R, cy, ow))
    for sg in (-1, 1):
        head.append(f'<ellipse cx="{f(sg * R * .98)}" cy="{f(cy + R * .12)}" rx="{f(R * .17)}" ry="{f(R * .22)}" fill="{c["skin"]}" {S(ow)}/>')
    if name == "МУХИН":
        head.append(f'<ellipse cx="0" cy="{f(cy + R * .95)}" rx="{f(R * .62)}" ry="{f(R * .26)}" fill="{c["skin"]}" {S(ow)}/>')
    if name == "БЫЧОК":
        head.append(f'<path d="M{f(-R)},{f(cy - R * .1)} C{f(-R * 1.02)},{f(cy - R * 1.1)} {f(R * 1.02)},{f(cy - R * 1.1)} {f(R)},{f(cy - R * .1)} '
                    f'L{f(R * .92)},{f(cy + R * .7)} Q{f(R * .7)},{f(cy + R * 1.08)} 0,{f(cy + R * 1.08)} Q{f(-R * .7)},{f(cy + R * 1.08)} {f(-R * .92)},{f(cy + R * .7)}Z" '
                    f'fill="{c["skin"]}" {S(ow)}/>')
    else:
        head.append(f'<ellipse cx="0" cy="{f(cy)}" rx="{f(R)}" ry="{f(R * 1.02)}" fill="{c["skin"]}" {S(ow)}/>')
    head.append(face(c, st, R, cy, ow))
    head.append(hair_front(c, R, cy, ow, st))
    head.append("</g>")
    out.append("".join(head))
    out.append("</g>")
    return "".join(out)


def clothes(name, c, sh, hip, bw, hw, ow):
    o = []
    mid = (sh + hip) / 2
    if name == "ЗИНАИДА":
        o.append(f'<path d="M0,{f(sh)} L0,{f(hip)}" {S(ow)} fill="none"/>')
        for k in range(3):
            o.append(f'<circle cx="-4" cy="{f(sh + 8 + k * (hip - sh - 12) / 3)}" r="2.2" fill="#ffd23f" {S(ow * .6)}/>')
        o.append(f'<circle cx="{f(hw * .7)}" cy="{f(hip - 2)}" r="4" fill="none" stroke="#c9a227" stroke-width="1.6"/>')
        o.append(f'<rect x="{f(hw * .75)}" y="{f(hip + 1)}" width="2" height="7" fill="#c9a227"/>')
    elif name == "ТЁМА":
        o.append(f'<path d="M{f(-hw * .75)},{f(mid + 4)} L{f(hw * .75)},{f(mid + 4)} L{f(hw * .6)},{f(hip - 4)} L{f(-hw * .6)},{f(hip - 4)}Z" fill="{dark(c["top"], .9)}" {S(ow)}/>')
        o.append(f'<path d="M-6,{f(sh + 2)} l-1,16 M6,{f(sh + 2)} l1,16" {S(ow)} fill="none"/>')
        o.append(f'<text x="0" y="{f(mid)}" font-size="10" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#e2463f">TL</text>')
    elif name == "ЭДУАРД":
        o.append(f'<path d="M-12,{f(sh)} L0,{f(sh + 30)} L12,{f(sh)}Z" fill="{c["shirt"]}" {S(ow)}/>')
        o.append(f'<path d="M-12,{f(sh)} L-4,{f(hip)} M12,{f(sh)} L4,{f(hip)}" {S(ow)} fill="none"/>')
        o.append(f'<rect x="{f(-bw * .38)}" y="{f(mid - 4)}" width="13" height="11" fill="#fff" {S(ow)}/>')
        o.append(f'<path d="M{f(-bw * .33)},{f(mid - 4)} l0,-6 M{f(-bw * .28)},{f(mid - 4)} l1,-7" stroke="#3f7be0" stroke-width="2" stroke-linecap="round"/>')
        o.append(f'<path d="M-14,{f(sh + 2)} Q-18,{f(mid + 6)} 0,{f(mid + 12)} Q18,{f(mid + 6)} 14,{f(sh + 2)}" fill="none" stroke="#6b7c8c" stroke-width="2.6"/>')
        o.append(f'<circle cx="0" cy="{f(mid + 14)}" r="4" fill="#c9d3dc" {S(ow)}/>')
    elif name == "КАРИНА":
        o.append(f'<rect x="{f(-hw - 1)}" y="{f(hip - 9)}" width="{f(hw * 2 + 2)}" height="7" fill="#f08a24" {S(ow)}/>')
        o.append(f'<rect x="{f(hw * .3)}" y="{f(hip - 10)}" width="10" height="12" rx="2" fill="#c96a14" {S(ow)}/>')
        o.append(f'<rect x="{f(-bw * .32)}" y="{f(sh + 10)}" width="12" height="10" rx="2" fill="{dark(c["top"], .85)}" {S(ow)}/>')
        o.append(f'<path d="M0,{f(sh + 2)} L0,{f(hip - 9)}" stroke="{dark(c["top"], .7)}" stroke-width="1.4"/>')
    elif name == "БЫЧОК":
        o.append(f'<text x="0" y="{f(mid - 6)}" font-size="13" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#fff" '
                 f'textLength="{f(bw * .7)}" lengthAdjust="spacingAndGlyphs">ОХРАНА</text>')
        o.append(f'<rect x="{f(bw * .18)}" y="{f(sh + 10)}" width="14" height="9" rx="2" fill="#ffd23f" {S(ow)}/>')
    elif name == "ЛИЛИЯ":
        for dx, dy in ((-.5, .2), (.45, .35), (-.2, .7), (.35, .85), (0, .45)):
            o.append(star(hw * dx, sh + (hip - sh) * dy, 3.4, "#ffd23f"))
        o.append(f'<path d="M-8,{f(sh + 2)} L0,{f(sh + 14)} L8,{f(sh + 2)}" fill="none" stroke="#c9a227" stroke-width="1.2"/>')
        o.append(f'<path d="M0,{f(sh + 12)} l3,4 l-3,5 l-3,-5Z" fill="#9fe6ff" {S(ow * .7)}/>')
    elif name == "МУХИН":
        o.append(f'<path d="M-14,{f(sh)} L0,{f(sh + 34)} L14,{f(sh)}Z" fill="{c["shirt"]}" {S(ow)}/>')
        o.append(f'<path d="M-4,{f(sh + 4)} L4,{f(sh + 4)} L6,{f(sh + 26)} L0,{f(sh + 33)} L-6,{f(sh + 26)}Z" fill="#d8323c" {S(ow)}/>')
        o.append(f'<path d="M-14,{f(sh)} L-6,{f(sh + 34)} M14,{f(sh)} L6,{f(sh + 34)}" {S(ow)} fill="none"/>')
        o.append(f'<circle cx="{f(bw * .28)}" cy="{f(sh + 10)}" r="4" fill="#d8323c" stroke="#f2c14e" stroke-width="1.6"/>')
        for k in range(2):
            o.append(f'<circle cx="0" cy="{f(sh + 40 + k * 10)}" r="2.2" fill="#3b4148"/>')
    elif name == "МУЖЧИНА":
        o.append(f'<path d="M-12,{f(sh)} L4,{f(hip)} M12,{f(sh)} L-2,{f(mid)}" {S(ow)} fill="none"/>')
        o.append(f'<rect x="{f(-hw)}" y="{f(mid + 4)}" width="{f(hw * 2)}" height="5" fill="#5aa6c4" {S(ow)}/>')
    return "".join(o)


def arms(name, c, st, sh, hip, cy, R, bw, hw, ow):
    o = []
    aw = max(10.5, bw * 0.2)
    L = (hip - sh) * 0.95 + 12
    sleeve = c["skin"] if name == "БЫЧОК" else c["top"]
    for sg in (-1, 1):
        s0 = (sg * (bw / 2 - aw * .45), sh + aw * .55)
        free = 0   # 1 — рука свободно висит: шаблон машет ею в такт речи (жест)
        if st == "обморок":   # руки чуть в стороны — падает
            el, ha = (sg * (bw / 2 + 14), sh + L * .4), (sg * (bw / 2 + 24), sh + L * .75)
        elif st == "злой" and not (name == "ЗИНАИДА" and sg == 1):
            el, ha = (sg * (bw / 2 + 16), sh + L * .45), (sg * (hw + 1), hip - 6)
        elif st == "злой":   # Зинаида: правая рука вперёд, «Стоп!»
            el, ha = (sg * (bw / 2 + 14), sh + L * .15), (sg * (bw / 2 + 22), sh - L * .25)
        elif st == "испуг":
            el, ha = (sg * (bw / 2 + 10), sh + L * .35), (sg * R * .78, cy + R * .6)
        elif st == "плачет":
            el, ha = (sg * (bw / 2 + 6), sh + L * .4), (sg * R * .4, cy + R * .25)
        elif st == "радость" and sg == 1:
            el, ha = (sg * (bw / 2 + 12), sh - L * .3), (sg * (bw / 2 + 14), sh - L * .78)
        elif st == "закрыты" and name == "ЛИЛИЯ":
            el, ha = (sg * (bw / 2 + 4), sh + L * .45), (sg * 5, sh + L * .5)
        else:
            el, ha = (sg * (bw / 2 + 5), sh + L * .48), (sg * (bw / 2 + 2), sh + L * .95)
            free = 1
        o.append(f'<g class="arm" data-x="{f(s0[0])}" data-y="{f(s0[1])}" data-sg="{sg}" data-free="{free}">')
        o.append(tube([s0, el, ha], aw, sleeve, ow))
        if name == "БЫЧОК":
            o.append(f'<ellipse cx="{f(s0[0])}" cy="{f(s0[1] + 2)}" rx="{f(aw * .75)}" ry="{f(aw * .6)}" fill="{c["top"]}" {S(ow)}/>')
        o.append(f'<circle cx="{f(ha[0])}" cy="{f(ha[1])}" r="{f(aw * .55)}" fill="{c["skin"]}" {S(ow)}/>')
        if name == "ТЁМА" and sg == 1 and st == "радость":
            o.append(f'<rect x="{f(ha[0] - 6)}" y="{f(ha[1] - 24)}" width="13" height="22" rx="2.5" fill="#26262e" {S(ow)}/>'
                     f'<rect x="{f(ha[0] - 4)}" y="{f(ha[1] - 21)}" width="9" height="15" fill="#7fd6ff"/>'
                     f'<circle cx="{f(ha[0] + 2)}" cy="{f(ha[1] - 18)}" r="1.6" fill="#ff3b3b"/>')
        if name == "КАРИНА" and sg == -1 and st != "испуг":
            o.append(f'<circle cx="{f(ha[0])}" cy="{f(ha[1] + 2)}" r="7" fill="#2f78e0" {S(ow)}/><circle cx="{f(ha[0])}" cy="{f(ha[1] + 2)}" r="3" fill="#cfe3ff" {S(ow * .7)}/>')
        o.append("</g>")
    return "".join(o)


# ----------------------------------------------------------------------------- роботы

def kuzmich(st="", s=1.0):
    ow = OW / s
    o = ['<g class="fig" data-who="КУЗЬМИЧ">']
    o.append('<ellipse cx="0" cy="-2" rx="90" ry="8" fill="#000" opacity=".15"/>')
    for sg in (-1, 1):
        o.append(f'<rect x="{f(sg * 52 - 12)}" y="-16" width="24" height="16" rx="4" fill="#6a5e48" {S(ow)}/>')
    o.append(f'<line x1="30" y1="-250" x2="44" y2="-282" {S(ow * 1.3)}/><circle cx="44" cy="-286" r="7" fill="#ff6b6b" {S(ow)}/>')
    o.append(f'<rect x="-86" y="-252" width="172" height="240" rx="22" fill="#e3cf9d" {S(ow)}/>')
    o.append('<path d="M66,-250 Q84,-250 84,-232 L84,-34 Q84,-14 66,-14 Z" fill="#cdb67f"/>')
    o.append(f'<rect x="-70" y="-236" width="140" height="120" rx="16" fill="#f8f0d8" {S(ow)}/>')
    for sg in (-1, 1):
        x, y = sg * 34, -184
        o.append(f'<circle cx="{x}" cy="{y}" r="27" fill="#fff" {S(ow)}/>')
        o.append(f'<g class="reel" data-x="{x}" data-y="{y}"><circle cx="{x}" cy="{y}" r="19" fill="#3a3540" {S(ow)}/>'
                 + "".join(f'<circle cx="{f(x + 11 * math.cos(k * 2.094))}" cy="{f(y + 11 * math.sin(k * 2.094))}" r="4.2" fill="#f8f0d8"/>' for k in range(3))
                 + f'<circle cx="{x}" cy="{y}" r="4" fill="#f8f0d8"/></g><circle cx="{x - 8}" cy="{y - 10}" r="4" fill="#fff" opacity=".9"/>')
        if st == "злой":
            inner, outer = x - sg * 30, x + sg * 30
            o.append(f'<path d="M{inner},{y - 2} L{outer},{y - 26} L{outer},{y - 34} L{inner},{y - 34}Z" fill="#f8f0d8"/>'
                     f'<path d="M{inner},{y - 2} L{outer},{y - 26}" fill="none" {S(ow * 2.2)}/>')
        elif st == "радость":
            o.append(f'<path d="M{x - 29},{y + 8} Q{x},{y - 8} {x + 29},{y + 8} L{x + 29},{y + 30} L{x - 29},{y + 30}Z" fill="#f8f0d8"/>'
                     f'<path d="M{x - 27},{y + 9} Q{x},{y - 6} {x + 27},{y + 9}" fill="none" {S(ow * 1.8)}/>')
        else:
            o.append(f'<path d="M{x - 27},{y - 4} A27,27 0 0 1 {x + 27},{y - 4}" fill="none" {S(ow * 2.4)}/>')
    for sg in (-1, 1):
        o.append(f'<ellipse cx="{sg * 52}" cy="-140" rx="11" ry="6" fill="{BLUSH}" opacity=".75"/>')
    lamp_c = "#7ee081" if st == "радость" else ("#ff5a4f" if st == "злой" else "#ffb703")
    lamps = "".join(f'<circle cx="{-36 + 12 * k}" cy="-140" r="5" fill="{lamp_c}" {S(ow * .8)}/>' for k in range(7))
    o.append(f'<rect x="-46" y="-150" width="92" height="20" rx="10" fill="#3a3540" {S(ow)}/><g class="lamps">{lamps}</g>')
    for k in range(4):
        o.append(f'<rect x="{-58 + k * 30}" y="-100" width="20" height="12" rx="3" fill="#f8f0d8" {S(ow)}/><rect x="{-52 + k * 30}" y="-104" width="7" height="10" rx="2" fill="#d8323c" {S(ow * .8)}/>')
    o.append(f'<rect x="-50" y="-76" width="100" height="22" rx="4" fill="#3a3540" {S(ow)}/>')
    o.append('<text x="0" y="-60" font-size="12" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#ffd23f">КУЗЬМИЧ-2</text>')
    o.append(f'<rect x="-30" y="-44" width="60" height="6" rx="3" fill="#3a3540"/><path d="M-20,-41 L-18,-24 L18,-24 L20,-41Z" fill="#fff" {S(ow)}/>')
    for k in range(4):
        o.append(f'<circle cx="{-10 + k * 6}" cy="-32" r="1.4" fill="#4a2b2b"/>')
    o.append("</g>")
    return "".join(o)


def vacuum(s=1.0):
    ow = OW / s
    return (f'<g class="fig" data-who="ПЫЛЕСОС">'
            f'<ellipse cx="0" cy="-2" rx="30" ry="5" fill="#000" opacity=".15"/>'
            f'<path d="M-30,-14 L-30,-6 Q0,6 30,-6 L30,-14Z" fill="#2c3038" {S(ow)}/>'
            f'<ellipse cx="0" cy="-15" rx="30" ry="11" fill="#4a5160" {S(ow)}/>'
            f'<ellipse cx="0" cy="-17" rx="20" ry="6" fill="#5f6878"/>'
            f'<ellipse cx="12" cy="-9" rx="9" ry="7" fill="#fff" {S(ow)}/><circle cx="14" cy="-9" r="4.4" fill="#e53935"/><circle cx="15.5" cy="-10.5" r="1.4" fill="#fff"/>'
            f'<path d="M2,-18 L23,-12 L23,-17 L2,-21Z" fill="#4a5160" {S(ow)}/>'
            f'<path d="M-30,-4 l-6,4 M-27,-2 l-4,6 M-24,-1 l-1,6" fill="none" {S(ow * .8)}/>'
            f'<circle cx="-8" cy="-23" r="2" fill="#ff5a4f"/></g>')


def mama_screen():
    o = [f'<rect x="40" y="120" width="280" height="230" rx="18" fill="#3a3540" {S(OW)}/>',
         f'<rect x="54" y="134" width="252" height="202" rx="12" fill="#ffe3ee" {S(OW)}/>',
         '<g class="fig" data-who="МАМА">']
    for sg in (-1, 1):
        x = 180 + sg * 52
        o.append(f'<ellipse cx="{x}" cy="215" rx="16" ry="22" fill="#2b1d2a"/><circle cx="{x + 5}" cy="206" r="6" fill="#fff"/><circle cx="{x - 5}" cy="224" r="2.6" fill="#fff"/>')
        o.append(f'<ellipse cx="{180 + sg * 86}" cy="258" rx="20" ry="11" fill="#ff8fb3" opacity=".8"/>')
    o.append('<g class="mr"><path d="M150,268 Q180,292 210,268" fill="none" stroke="#2b1d2a" stroke-width="5" stroke-linecap="round"/></g>')
    o.append(f'<ellipse class="mo" cx="180" cy="276" rx="22" ry="0" fill="{MOUTH_IN}" stroke="#2b1d2a" stroke-width="3"/>')
    o.append('</g>')
    o.append('<text x="180" y="328" font-size="13" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#ff5c93">МАМА ♥ ЗАБОТИТСЯ</text>')
    o.append(f'<rect x="168" y="350" width="24" height="60" fill="#5a5560" {S(OW)}/>')
    return "".join(o)


# ----------------------------------------------------------------------------- фоны

def bunker(dark_mode=False):
    o = ['<rect width="360" height="640" fill="#f1e2bd"/>',
         '<rect y="300" width="360" height="175" fill="#6fa58f"/>',
         f'<rect y="296" width="360" height="8" fill="#4e8a74" {S(OW * .8)}/>',
         '<rect y="470" width="360" height="170" fill="#c08a5a"/>',
         f'<line x1="0" y1="470" x2="360" y2="470" {S(OW)}/>']
    for k in range(-6, 8):
        o.append(f'<line x1="{180 + k * 18}" y1="470" x2="{180 + k * 70}" y2="640" stroke="#a87245" stroke-width="1.5"/>')
    for y in (520, 585):
        o.append(f'<line x1="0" y1="{y}" x2="360" y2="{y}" stroke="#a87245" stroke-width="1.5"/>')
    for y in (36, 56):
        o.append(f'<rect x="-5" y="{y}" width="370" height="11" rx="5" fill="#a9b4b8" {S(OW * .8)}/>')
        for x in (60, 190, 310):
            o.append(f'<rect x="{x}" y="{y - 3}" width="12" height="17" rx="3" fill="#8d999e" {S(OW * .8)}/>')
    o.append(f'<rect x="22" y="110" width="86" height="112" rx="4" fill="#e04a3f" {S(OW)}/>'
             '<text x="65" y="148" font-size="19" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#fff">ТИШЕ!</text>'
             '<text x="65" y="172" font-size="10.5" font-family="Arial" font-weight="bold" text-anchor="middle" fill="#fff">ЭВМ</text>'
             '<text x="65" y="186" font-size="10.5" font-family="Arial" font-weight="bold" text-anchor="middle" fill="#fff">РАБОТАЕТ</text>'
             + star(65, 206, 8, "#ffd23f"))
    o.append(f'<rect x="272" y="150" width="58" height="66" rx="3" fill="#fff" {S(OW)}/><rect x="272" y="150" width="58" height="16" fill="#e04a3f" {S(OW)}/>'
             '<text x="301" y="198" font-size="17" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#4a2b2b">1979</text>')
    o.append(f'<rect x="286" y="244" width="52" height="34" rx="4" fill="#b8c2c6" {S(OW)}/>'
             + "".join(f'<line x1="292" y1="{252 + k * 7}" x2="332" y2="{252 + k * 7}" {S(OW * .7)}/>' for k in range(4)))
    o.append('<defs><radialGradient id="glow"><stop offset="0" stop-color="#fff3b0" stop-opacity=".75"/><stop offset="1" stop-color="#fff3b0" stop-opacity="0"/></radialGradient></defs>')
    o.append('<circle cx="190" cy="110" r="170" fill="url(#glow)"/>')
    o.append(f'<line x1="190" y1="0" x2="190" y2="80" {S(OW)}/><path d="M168,98 L176,80 L204,80 L212,98Z" fill="#3f7a5f" {S(OW)}/><circle cx="190" cy="102" r="7" fill="#fff6c8" {S(OW * .8)}/>')
    if dark_mode:
        o.append('<rect width="360" height="640" fill="#1b1030" opacity=".82"/>')
        o.append('<circle cx="180" cy="360" r="200" fill="url(#glow)" opacity=".5"/>')
    return "".join(o)


def street():
    o = ['<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7cc8ff"/><stop offset="1" stop-color="#d6f0ff"/></linearGradient></defs>',
         '<rect width="360" height="640" fill="url(#sky)"/>',
         f'<circle cx="300" cy="80" r="34" fill="#ffd23f" {S(OW)}/>']
    for x, y, s in ((60, 90, 1.0), (200, 150, .8)):
        o.append(f'<g transform="translate({x},{y}) scale({s})"><path d="M-40,10 Q-44,-10 -24,-12 Q-18,-32 2,-24 Q14,-38 30,-20 Q48,-18 42,10Z" fill="#fff" {S(OW)}/></g>')
    for x, top, w, col in ((0, 230, 120, "#ffb4a2"), (112, 190, 130, "#ffe08a"), (236, 250, 124, "#a8d8b9")):
        o.append(f'<rect x="{x}" y="{top}" width="{w}" height="{470 - top}" fill="{col}" {S(OW)}/>')
        for r in range(int((440 - top) // 46)):
            for k in range(int(w // 38)):
                wx, wy = x + 14 + k * 38, top + 18 + r * 46
                o.append(f'<rect x="{wx}" y="{wy}" width="22" height="28" rx="3" fill="#d8f2ff" {S(OW * .8)}/><line x1="{wx + 11}" y1="{wy}" x2="{wx + 11}" y2="{wy + 28}" {S(OW * .6)}/>')
    for x in (40, 320):
        o.append(f'<rect x="{x - 5}" y="400" width="10" height="70" fill="#9a6a44" {S(OW)}/><circle cx="{x}" cy="392" r="30" fill="#6cc46f" {S(OW)}/>')
    o.append(f'<rect y="470" width="360" height="60" fill="#e3d4bd" {S(OW)}/><rect y="530" width="360" height="110" fill="#8d8f9a"/>')
    o.append("".join(f'<rect x="{x}" y="582" width="40" height="7" fill="#fff"/>' for x in range(10, 360, 80)))
    return "".join(o)


def square():
    o = ['<defs><linearGradient id="sky2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb3c7"/><stop offset="1" stop-color="#ffe2cf"/></linearGradient></defs>',
         '<rect width="360" height="640" fill="url(#sky2)"/>',
         f'<rect x="10" y="60" width="340" height="420" fill="#cfd8e3" {S(OW)}/>']
    for r in range(2):
        for k in range(6):
            o.append(f'<rect x="{26 + k * 54}" y="{390 + r * 36}" width="34" height="24" rx="3" fill="#eaf4ff" {S(OW * .8)}/>')
    o.append(f'<rect y="480" width="360" height="160" fill="#e8c9a0" {S(OW)}/>')
    o.append("".join(f'<line x1="{x}" y1="480" x2="{f(x * 1.6 - 108)}" y2="640" stroke="#d2ad80" stroke-width="1.5"/>' for x in range(0, 380, 45)))
    return "".join(o)


def poster():
    o = ['<rect width="360" height="640" fill="#d63a33"/>']
    for k in range(24):
        a0, a1 = k * math.pi / 12, (k + 0.5) * math.pi / 12
        o.append(f'<path d="M180,300 L{f(180 + 900 * math.cos(a0))},{f(300 + 900 * math.sin(a0))} L{f(180 + 900 * math.cos(a1))},{f(300 + 900 * math.sin(a1))}Z" fill="#e8473f"/>')
    for x, y, r in ((50, 110, 10), (310, 160, 7), (70, 520, 8), (300, 470, 11), (180, 80, 6)):
        o.append(star(x, y, r, "#ffd23f"))
    return "".join(o)


def background(name):
    if name == "улица":
        return street()
    if name == "площадь":
        return square()
    if name in ("плакат", "схема", "чёрный"):
        return poster()
    if name == "бункер-тьма":
        return bunker(dark_mode=True)
    return bunker()


# ----------------------------------------------------------------------------- карты

def card_svg(kind, title, sub, cx, cy, sc, delay=0.2, front_only=False):
    col = CARD_C.get(kind, "#3f7be0")
    w, h, r = 180, 244, 16
    x0, y0 = -w / 2, -h / 2
    ow = 2.4
    lines = wrap(title, 12)
    longest = max(len(t) for t in lines)
    fs = 26 if longest <= 9 else (21 if longest <= 12 else 17)
    ty = -8 - (len(lines) - 1) * fs * 0.55
    front = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="{r}" fill="#fffaf0" {S(ow)}/>',
             f'<path d="M{x0},{y0 + 58} L{x0},{y0 + r} Q{x0},{y0} {x0 + r},{y0} L{-x0 - r},{y0} Q{-x0},{y0} {-x0},{y0 + r} L{-x0},{y0 + 58}Z" fill="{col}" {S(ow)}/>',
             f'<text x="0" y="{y0 + 37}" font-size="17" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#fff"'
             + (f' textLength="{w - 50}" lengthAdjust="spacingAndGlyphs"' if len(kind) > 10 else "") + f'>{rk.esc(kind)}</text>',
             star(x0 + 16, y0 + 30, 7, "#ffd23f"), star(-x0 - 16, y0 + 30, 7, "#ffd23f")]
    for k, t in enumerate(lines):
        front.append(f'<text x="0" y="{f(ty + k * fs * 1.1)}" font-size="{fs}" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#4a2b2b">{rk.esc(t)}</text>')
    for k, t in enumerate(wrap(sub, 22)[:3]):
        front.append(f'<text x="0" y="{f(62 + k * 15)}" font-size="12" font-family="Arial" font-weight="bold" text-anchor="middle" fill="#7a5a5a">{rk.esc(t)}</text>')
    front.append(f'<text x="0" y="{-y0 - 10}" font-size="8" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="{col}" opacity=".7">БУНКЕР 17-БИС</text>')
    back = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="{r}" fill="#2c2553" {S(ow)}/>']
    for k in range(-6, 6):
        back.append(f'<line x1="{x0 + 12}" y1="{k * 22}" x2="{-x0 - 12}" y2="{k * 22 + 40}" stroke="#3b3270" stroke-width="5"/>')
    back.append(f'<rect x="{x0 + 9}" y="{y0 + 9}" width="{w - 18}" height="{h - 18}" rx="{r - 6}" fill="none" stroke="#f2c14e" stroke-width="2.4"/>')
    back.append(f'<circle cx="0" cy="0" r="46" fill="#f2c14e" {S(ow)}/><circle cx="0" cy="0" r="37" fill="#2c2553"/>'
                '<text x="0" y="-1" font-size="16" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#f2c14e">БУНКЕР</text>'
                '<text x="0" y="16" font-size="11" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#f2c14e">17-БИС</text>')
    inner = f'<g transform="translate({f(cx)},{f(cy)}) scale({sc})">'
    if front_only:
        return f'<g class="pop" data-x="{f(cx)}" data-y="{f(cy)}" data-delay="{delay:.2f}">{inner}{"".join(front)}</g></g>'
    return (f'<g class="card" data-x="{f(cx)}" data-y="{f(cy)}" data-delay="{delay:.2f}">{inner}'
            f'<g class="back">{"".join(back)}</g><g class="front" style="display:none">{"".join(front)}</g></g></g>')


def fan(kinds):
    o = []
    n = len(kinds)
    for k, kind in enumerate(kinds):
        a = -33 + 66 * k / max(1, n - 1)
        o.append(f'<g transform="rotate({f(a)} 180 680)">' + card_svg(kind, "?", "", 180, 400, 0.54, delay=0.15 + 0.13 * k, front_only=True) + "</g>")
    return "".join(o)


def mini_card(text, x, y, kind="ПРОФЕССИЯ", delay=.2):
    """Маленький значок открытой карты над головой: цветная полоска = тип карты. y — НИЖНИЙ край значка."""
    lines = wrap(text, 14)[:2]
    w = min(82, max(46, max(len(t) for t in lines) * 5 + 14))
    h = 6 + 10 * len(lines)
    top = y - h
    col = CARD_C.get(kind, CARD_C["ПРОФЕССИЯ"])
    txt = "".join(f'<text x="{f(x + 3)}" y="{f(top + 11 + 10 * k)}" font-size="8.3" font-family="Arial" font-weight="bold" text-anchor="middle" '
                  f'fill="#4a2b2b"' + (' textLength="66" lengthAdjust="spacingAndGlyphs"' if len(t) * 5 > 68 else "") + f'>{rk.esc(t)}</text>'
                  for k, t in enumerate(lines))
    return (f'<g class="pop" data-x="{f(x)}" data-y="{f(top + h / 2)}" data-delay="{delay:.2f}"><rect x="{f(x - w / 2)}" y="{f(top)}" width="{f(w)}" height="{f(h)}" rx="4" '
            f'fill="#fffaf0" {S(1.4)}/><rect x="{f(x - w / 2)}" y="{f(top)}" width="6" height="{f(h)}" rx="2" fill="{col}"/>{txt}</g>')


BALLOT = ["ЗИНАИДА", "ТЁМА", "ЭДУАРД", "КАРИНА", "БЫЧОК", "ЛИЛИЯ", "МУХИН"]


def spread(items):
    """Расклад: все карты изгнанного. items — «ТИП=Заголовок=мелкая»; «!» в начале — карта уже открыта (без переворота).
    До 3 карт — один ряд, больше — 3 сверху и остальные снизу. Закрытые переворачиваются по очереди, шаг 1,6 с."""
    o, n, nxt = [], len(items), .3
    for k, item in enumerate(items):
        opened = item.startswith("!")
        kind, title, sub = ([p.strip() for p in item.lstrip("!").split("=")] + ["", ""])[:3]
        row, col = (0, k) if k < 3 else (1, k - 3)
        in_row = min(3, n) if row == 0 else n - 3
        x = 180 + (col - (in_row - 1) / 2) * 118
        y = 300 if n <= 3 else (222 if row == 0 else 392)
        if opened:
            o.append(card_svg(kind, title, sub, x, y, .62, delay=.05 * k, front_only=True))
        else:
            o.append(card_svg(kind, title, sub, x, y, .62, delay=nxt))
            nxt += 1.6
    return "".join(o)


def stamp(cx, cy, text, col):
    w = len(text) * 11 + 18
    return (f'<g transform="rotate(-12 {f(cx)} {f(cy)})"><rect x="{f(cx - w / 2)}" y="{f(cy - 15)}" width="{f(w)}" height="30" rx="5" fill="#fffaf0" fill-opacity=".85" '
            f'stroke="{col}" stroke-width="3"/><text x="{f(cx)}" y="{f(cy + 7)}" font-size="19" font-family="Arial Black, Arial" font-weight="900" '
            f'text-anchor="middle" fill="{col}">{text}</text></g>')


def ballot(badges, idx, note, out=(), immune=(), stamp_at=.3):
    """Бюллетень для голосования зрителей: 7 карточек 2×4 — номер, лицо, профессия, открытая карта. note — текст восьмой клетки.
    out — выбывшие (карточка бледнеет, штамп «ВЫБЫЛ»), immune — с иммунитетом (штамп, голосовать нельзя)."""
    o = []
    cw, chh, x0, y0, gap = 164, 100, 12, 118, 6
    for k, name in enumerate(BALLOT + ["*"]):
        col, row = k % 2, k // 2
        x, y = x0 + col * (cw + 8), y0 + row * (chh + gap)
        cx, cy = x + cw / 2, y + chh / 2
        o.append(f'<g class="pop" data-x="{f(cx)}" data-y="{f(cy)}" data-delay="{.1 + .12 * k:.2f}">')
        if name == "*":
            lines = [t.strip() for t in (note or "3 МЕСТА / 7 ИГРОКОВ").split("/")]
            o.append(f'<rect x="{f(x)}" y="{f(y)}" width="{cw}" height="{chh}" rx="12" fill="#2c2553" stroke="#f2c14e" stroke-width="2"/>')
            for j, t in enumerate(lines):
                o.append(f'<text x="{f(cx)}" y="{f(cy - 10 * (len(lines) - 1) + 22 * j + 7)}" font-size="19" font-family="Arial Black, Arial" font-weight="900" '
                         f'text-anchor="middle" fill="#ffd23f">{rk.esc(t)}</text>')
            o.append("</g>")
            continue
        o.append(f'<rect x="{f(x)}" y="{f(y)}" width="{cw}" height="{chh}" rx="12" fill="#fffaf0" {S(1.8)}/>')
        clip = f"bc{idx}_{k}"
        o.append(f'<clipPath id="{clip}"><rect x="{f(x + 1)}" y="{f(y + 1)}" width="{cw - 2}" height="{chh - 2}" rx="11"/></clipPath>'
                 f'<rect x="{f(x + 1)}" y="{f(y + 1)}" width="62" height="{chh - 2}" rx="11" fill="{NAME_C[name]}" opacity=".35"/>')
        c = CH[name]
        s = 25 / c["R"]
        head_y = y + 44
        o.append(f'<g clip-path="url(#{clip})">' + place(hero(name, "", s), x + 33, head_y + (c["h"] - c["R"] * 1.02) * s, s) + "</g>")
        o.append(f'<circle cx="{f(x + 14)}" cy="{f(y + 14)}" r="11" fill="#e8566e" {S(1.6)}/>'
                 f'<text x="{f(x + 14)}" y="{f(y + 19)}" font-size="14" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#fff">{k + 1}</text>')
        o.append(f'<text x="{f(x + 68)}" y="{f(y + 19)}" font-size="12" font-family="Arial Black, Arial" font-weight="900" fill="#4a2b2b">{rk.esc(name)}</text>')
        yy = y + 27
        for kind, text in badges.get(name, []):
            lines = wrap(text, 15)[:2]
            h = 4 + 10.5 * len(lines)
            o.append(f'<rect x="{f(x + 68)}" y="{f(yy)}" width="4" height="{f(h)}" rx="2" fill="{CARD_C.get(kind, "#888")}"/>')
            for j, t in enumerate(lines):
                fit = ' textLength="80" lengthAdjust="spacingAndGlyphs"' if len(t) * 5.6 > 82 else ""
                o.append(f'<text x="{f(x + 76)}" y="{f(yy + 10 + 10.5 * j)}" font-size="9.5" font-family="Arial" font-weight="bold" fill="#4a2b2b"{fit}>{rk.esc(t)}</text>')
            yy += h + 5
        if name in out:
            o.append(f'<g class="pop" data-x="{f(cx)}" data-y="{f(cy)}" data-delay="{stamp_at:.2f}">'
                     f'<rect x="{f(x)}" y="{f(y)}" width="{cw}" height="{chh}" rx="12" fill="#8a8590" opacity=".55"/>' + stamp(cx, cy, "ВЫБЫЛ", "#d83a34") + "</g>")
        elif name in immune:
            o.append(stamp(cx + 10, cy + 22, "ИММУНИТЕТ", "#2f9a5a"))
        o.append("</g>")
    return "".join(o)


# ----------------------------------------------------------------------------- кадр

def place(svg, x, ground, s):
    return f'<g transform="translate({f(x)},{f(ground)}) scale({s:.3f})">{svg}</g>'


def render_frame(shot, idx, prof):
    plan, cast, ext = shot["plan"], shot["cast"], shot["ext"]
    bg = "плакат" if plan == "ТИТР" else shot["bg"]
    card = ext.get("карта")
    o = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" class="frame"><g class="cam">']
    if plan == "ДЕТ":
        o.append(f'<defs><filter id="blur{idx}"><feGaussianBlur stdDeviation="5"/></filter></defs><g filter="url(#blur{idx})">{background("бункер")}</g>'
                 '<rect width="360" height="640" fill="#2a1b3d" opacity=".55"/>')
    else:
        o.append(background(bg))
    names = [c["name"] for c in cast]
    if plan == "КП" and cast:
        c = cast[0]
        top = 300 if card else 150
        if c["name"] == "КУЗЬМИЧ":
            s = 1.42
            o.append(place(kuzmich(c["state"], s), 180, top + 290 * s, s))
        elif c["name"] in CH:
            ch = CH[c["name"]]
            s = 78 / ch["R"]
            if c["name"] == "МУХИН" and "ящик" in shot["action"]:
                o.append(f'<rect x="90" y="{f(top + 330)}" width="180" height="200" fill="#b5844f" {S(OW)}/>'
                         f'<line x1="90" y1="{f(top + 380)}" x2="270" y2="{f(top + 380)}" {S(OW)}/>')
            o.append(place(hero(c["name"], c["state"], s), 180, top + ch["h"] * s, s))
            if c["name"] == "ЛИЛИЯ":
                for x, y, r in ((60, 380, 9), (300, 420, 7), (80, 520, 6), (290, 330, 10), (320, 560, 6)):
                    o.append(sparkle(x, y, r, "#fff6b0"))
    elif plan == "СП":
        people = [c for c in cast if c["name"] in CH]
        tallest = max((CH[c["name"]]["h"] for c in people), default=180)
        s = 1.7
        ground = 230 + tallest * s
        for c in people:
            o.append(place(hero(c["name"], c["state"], s), c["pos"] * W, ground, s))
    elif plan == "ОП":
        if "КУЗЬМИЧ" in names:
            o.append(place(kuzmich("", .78), 180, 330, .78))
        st = {c["name"]: c["state"] for c in cast}
        for row, xs, ground, s in ((GROUP_BACK, (48, 132, 228, 314), 468, .64), (GROUP_FRONT, (72, 180, 288), 612, .78)):
            for name, x in zip(row, xs):
                if name in st:
                    o.append(place(hero(name, st[name] if st[name] != "далеко" else "", s), x, ground, s))
                    if ext.get("значки") and name in prof:
                        y = ground - CH[name]["h"] * s - 6
                        for k, (kind, text) in enumerate(prof[name]):   # снизу профессия, над ней — карты следующих раундов
                            card_m = mini_card(text, x, y, kind, delay=.2 + .25 * k)
                            o.append(card_m)
                            y -= 8 + 10 * len(wrap(text, 14)[:2])
    elif plan == "ВСТ":
        if "ЭКРАН" in names:
            o.append(mama_screen())
        if "ПЫЛЕСОСЫ" in names or "ПЫЛЕСОС" in names:
            for x, y, s in ((50, 505, 1.6), (150, 490, 1.4), (110, 560, 2.0), (40, 610, 2.3), (200, 625, 2.5)):
                o.append(place(vacuum(s), x, y, s))
        for c in cast:   # человек, за которым гонятся пылесосы: МУЖЧИНА или любой герой (изгнанный)
            if c["name"] in CH:
                o.append(place(hero(c["name"], c["state"], 1.35), 285, 560, 1.35))
    o.append("</g>")  # конец .cam
    if card and plan in ("КП", "ДЕТ"):
        parts = [p.strip() for p in card.split("/")] + ["", ""]
        if plan == "ДЕТ":
            o.append(card_svg(parts[0], parts[1], parts[2], 180, 320, 1.3))
        else:
            o.append(card_svg(parts[0], parts[1], parts[2], 180, 175, 0.92))
    if ext.get("веер"):
        o.append(fan([k.strip() for k in ext["веер"].split(",")]))
    if ext.get("расклад"):
        o.append(spread([x.strip() for x in ext["расклад"].split("+")]))
    if "бюллетень" in ext:
        names_of = lambda key: {x.strip() for x in ext.get(key, "").split(",") if x.strip()}
        o.append(ballot(prof, idx, ext["бюллетень"], names_of("выбыли"), names_of("иммунитет"), float(ext.get("штамп", ".3"))))
    t = shot["title"]
    if plan == "ТИТР":
        lines = [x.strip() for x in t.split(" / ")]
        y = 230
        for k, line in enumerate(lines):
            fs = 15 if (k == 0 and len(lines) > 1) else 40
            for piece in (wrap(line, 11) if fs > 20 else [line]):
                y += fs * 1.15
                fit = ' textLength="320" lengthAdjust="spacingAndGlyphs"' if len(piece) * fs * .72 > 320 else ""
                o.append(f'<g class="pop" data-x="180" data-y="{f(y - fs * .35)}" data-delay="{.15 + .3 * k:.2f}"><text x="180" y="{f(y)}" font-size="{fs}" '
                         f'text-anchor="middle"{fit} font-family="Arial Black, Arial" font-weight="900" fill="#ffd23f" stroke="#5a0a0f" '
                         f'stroke-width="{3.2 if fs > 20 else 1.4}" paint-order="stroke" stroke-linejoin="round">{rk.esc(piece)}</text></g>')
            y += 10
    elif t:
        lines = wrap(t, 18)
        hh = 22 + 26 * len(lines)
        o.append(f'<g class="pop" data-x="180" data-y="{f(56 + hh / 2)}" data-delay=".1"><rect x="18" y="56" width="324" height="{hh}" rx="14" fill="#ffd23f" {S(2.2)}/>'
                 + "".join(f'<text x="180" y="{f(84 + 26 * k)}" font-size="22" font-family="Arial Black, Arial" font-weight="900" text-anchor="middle" fill="#4a2b2b"'
                           + (' textLength="300" lengthAdjust="spacingAndGlyphs"' if len(x) * 22 * .7 > 300 else "") + f'>{rk.esc(x)}</text>' for k, x in enumerate(lines))
                 + "</g>")
    if shot["vote"]:
        v = shot["vote"]
        w = len(v) * 6.6 + 26
        o.append(f'<g><rect x="12" y="16" width="{f(w)}" height="24" rx="12" fill="#2c2553" stroke="#f2c14e" stroke-width="1.6"/>'
                 f'<text x="{f(12 + w / 2)}" y="32.5" font-size="11.5" font-family="Arial" font-weight="bold" text-anchor="middle" fill="#fff">{rk.esc(v)}</text></g>')
    o.append('</svg>')
    return "".join(o)


def carried_cards(src: Path):
    """Последние открытые карты (не профессии) из прошлых серий сезона: Шортс/Серия_01 … Серия_(N-1)/кадры.txt.
    Нужны, чтобы бюллетень в начале серии показывал то, по чему зрители голосовали."""
    m = re.search(r"(\d+)$", src.parent.name)
    last = {}
    if not m:
        return last
    for n in range(1, int(m.group(1))):
        prev = src.parent.parent / f"Серия_{n:02d}" / src.name
        if not prev.exists():
            continue
        for row in prev.read_text(encoding="utf-8-sig").splitlines():
            parts = row.split("|")
            if len(parts) < 8 or parts[0].strip() != "КП":
                continue
            name = re.split(r"[@:,]", parts[2])[0].strip()
            for item in parts[7].split(";"):
                k, _, v = item.partition(":")
                if k.strip() == "карта" and name in CH:
                    kind, title = ([p.strip() for p in v.split("/")] + [""])[:2]
                    if kind != "ПРОФЕССИЯ":
                        last[name] = (kind, title.strip("«»"))
    return last


def build(src: Path):
    voice = src.parent / "реплики.csv"
    if not voice.exists():
        sys.exit(f"Нет таблицы реплик: {voice}")
    lines = rk.load_lines(voice)
    voiced = rk.attach_audio(lines, src.parent / "аудио")
    print(f"Озвучено: {voiced} из {len(lines)} реплик" + ("" if voiced == len(lines) else " (остальные — оценка по числу знаков)"))
    scenes, shots, problems = rk.parse_source(src)
    raw = src.read_text(encoding="utf-8-sig").splitlines()
    for s in shots:   # свои поля ДОП: карта, веер, значки
        parts = raw[s["line"] - 1].split("|")
        extra = parts[7] if len(parts) > 7 else ""
        s["ext"] = {}
        for item in filter(None, (x.strip() for x in extra.split(";"))):
            k, _, v = item.partition(":")
            s["ext"][k.strip()] = v.strip()
    errors, warnings = rk.check(shots, lines)
    for p in problems + warnings:
        print("!", p)
    for e in errors:
        print("ОШИБКА:", e)
    if errors:
        sys.exit("Аниматик не собран: исправьте ошибки в исходнике.")
    total = rk.time_shots(shots, lines)
    # открытые карты героев для значков: профессии известны с серии 1, дальше — то, что открыто к этому кадру
    profession, last = dict(PROF), carried_cards(src)
    for i, s in enumerate(shots, 1):
        card = s["ext"].get("карта", "")
        if card and s["plan"] == "КП" and s["cast"] and s["cast"][0]["name"] in CH:
            kind, title = [p.strip() for p in (card.split("/") + [""])[:2]]
            title = title.strip("«»")
            if kind == "ПРОФЕССИЯ":
                profession[s["cast"][0]["name"]] = title
            else:
                last[s["cast"][0]["name"]] = (kind, title)
        s["idx"] = i
        badges = {n: [("ПРОФЕССИЯ", p)] + ([last[n]] if n in last else []) for n, p in profession.items()}
        s["svg"] = render_frame(s, i, badges)
    times = rk.line_times(shots, lines)
    cues = rk.sfx_cues(shots, src.parent.parent.parent / "Звуки")
    for cue in cues:   # звон карты — в момент переворота, а не в начале кадра
        if cue["f"] == "dzyn.mp3":
            cue["t"] = round(cue["t"] + 0.9, 2)
    data = dict(
        total=round(total, 2), heroes=rk.HEROES, colors=NAME_C,
        audioDir="аудио/", sfxDir="../../Звуки/", sfx=cues,
        scenes=[dict(n=sc["num"], name=sc["title"], s=sc["shots"][0]["start"]) for sc in scenes if sc["shots"]],
        shots=[dict(s=s["start"], d=s["dur"], idx=s["idx"], scene=s["scene"]["num"], plan=rk.PLAN_NAMES.get(s["plan"], s["plan"]),
                    cam=rk.CAMERA_NAMES.get(s["cam"], s["cam"]), tr=s["trans"], bg=s["bg"], act=rk.esc(s["action"]), snd=rk.esc(s["sound"]))
               for s in shots],
        lines=[dict(r=r, who=lines[r]["who"], text=rk.esc(lines[r]["text"]), file=lines[r]["file"], a=a, b=b)
               for r, (a, b) in sorted(times.items(), key=lambda kv: kv[1][0])],
        svg=[s["svg"] for s in shots],
    )
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    tpl = (Path(__file__).parent / "шортс_шаблон.html").read_text(encoding="utf-8")
    out = src.parent / "аниматик.html"
    m = re.search(r"Серия_(\d+)", str(src))
    out.write_text(tpl.replace("{{ДАННЫЕ}}", blob).replace("{{СЕРИЯ}}", m.group(1) if m else "?"), encoding="utf-8")
    print(f"Кадров: {len(shots)}, реплик: {len(lines)}, длина ≈ {rk.tc(total)}" + ("  ← длиннее 3 минут, Shorts не примет!" if total > 180 else ""))
    for sc in scenes:
        if sc["shots"]:
            a, b = sc["shots"][0], sc["shots"][-1]
            print(f"  {sc['num']:>3}. {sc['title']:<22} {rk.tc(a['start'])}–{rk.tc(b['start'] + b['dur'])}")
    print(f"Готово: {out}")


def main():
    ap = argparse.ArgumentParser(description="Вертикальная серия для Shorts/TikTok")
    ap.add_argument("исходник", type=Path)
    build(ap.parse_args().исходник.resolve())


if __name__ == "__main__":
    main()
