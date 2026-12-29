"""Render studio 4x-supersampled anime SVG accessories for Fubuki Live2D via Headless Chrome.

Outputs:
  - models/accessories/<id>.png (12 crisp transparent RGBA sprites)
  - models/accessories/accessories.json (version 1.5.0 manifest with 8 slots & 3 presets)

Dependencies: Python stdlib + Pillow + google-chrome (zero numpy/scipy/cairosvg).
"""
from __future__ import annotations

import base64
import http.server
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "models" / "accessories"
MANIFEST_PATH = OUT_DIR / "accessories.json"


# Cohesive dark plum-charcoal anime outline matching Fubuki Live2D lineart.
INK = "#2b222c"


def _svg_wrap(w: int, h: int, body: str, defs: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f"<defs>{defs}</defs>{body}</svg>"
    )


def _build_svgs() -> dict[str, tuple[int, int, str]]:
    """Return {id: (target_w, target_h, svg_xml)} for all 12 Fubuki accessories."""
    svgs: dict[str, tuple[int, int, str]] = {}

    # 1. fubuking_crown (240x180)
    svgs["fubuking_crown"] = (
        240,
        180,
        _svg_wrap(
            240,
            180,
            defs="""
              <linearGradient id="cg" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#fff199"/>
                <stop offset="42%" stop-color="#f7c948"/>
                <stop offset="100%" stop-color="#c98014"/>
              </linearGradient>
              <linearGradient id="vel" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#f2576b"/>
                <stop offset="65%" stop-color="#c8233c"/>
                <stop offset="100%" stop-color="#8a1226"/>
              </linearGradient>
              <linearGradient id="gemB" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#e0f7ff"/>
                <stop offset="45%" stop-color="#38bdf8"/>
                <stop offset="100%" stop-color="#0369a1"/>
              </linearGradient>
              <linearGradient id="gemR" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#ffc2cb"/>
                <stop offset="50%" stop-color="#ef4444"/>
                <stop offset="100%" stop-color="#991b1b"/>
              </linearGradient>
              <radialGradient id="prl" cx="35%" cy="32%" r="65%">
                <stop offset="0%" stop-color="#ffffff"/>
                <stop offset="65%" stop-color="#e7eef5"/>
                <stop offset="100%" stop-color="#b6c6d8"/>
              </radialGradient>
            """,
            body=f"""
              <ellipse cx="120" cy="148" rx="70" ry="12" fill="rgba(43,34,44,0.22)"/>
              <!-- Crimson velvet cushion -->
              <path d="M52,126 C42,84 68,58 92,68 C102,42 138,42 148,68 C172,58 198,84 188,126 Z"
                    fill="url(#vel)" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>
              <path d="M72,88 C78,66 96,60 112,64" fill="none" stroke="rgba(255,255,255,0.45)" stroke-width="5" stroke-linecap="round"/>
              <!-- Main 5-point royal gold crown body -->
              <path d="M40,128 L28,60 L69,96 L88,46 L120,82 L152,46 L171,96 L212,60 L200,128 Q120,152 40,128 Z"
                    fill="url(#cg)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
              <!-- Crown central peak -->
              <path d="M96,98 L120,30 L144,98 Z"
                    fill="url(#cg)" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>
              <!-- Cel highlight facets -->
              <path d="M48,124 L42,76 L72,102 L68,126 Z" fill="rgba(255,255,255,0.34)"/>
              <path d="M104,96 L120,44 L120,96 Z" fill="rgba(255,255,255,0.38)"/>
              <path d="M174,126 L170,104 L199,78 L192,124 Z" fill="rgba(160,90,10,0.22)"/>
              <!-- Lower gold rim band -->
              <path d="M40,126 Q120,148 200,126 L203,142 Q120,164 37,142 Z"
                    fill="url(#cg)" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>
              <path d="M48,131 Q120,150 192,131" fill="none" stroke="#fff7c2" stroke-width="3.5" stroke-linecap="round"/>
              <!-- Pearl tips -->
              <circle cx="28" cy="58" r="10.5" fill="url(#prl)" stroke="{INK}" stroke-width="4.5"/>
              <circle cx="88" cy="44" r="9.5" fill="url(#prl)" stroke="{INK}" stroke-width="4.5"/>
              <circle cx="120" cy="26" r="12" fill="url(#prl)" stroke="{INK}" stroke-width="4.5"/>
              <circle cx="152" cy="44" r="9.5" fill="url(#prl)" stroke="{INK}" stroke-width="4.5"/>
              <circle cx="212" cy="58" r="10.5" fill="url(#prl)" stroke="{INK}" stroke-width="4.5"/>
              <!-- Center cyan diamond gem -->
              <polygon points="120,94 134,113 120,132 106,113" fill="url(#gemB)" stroke="{INK}" stroke-width="4.2" stroke-linejoin="round"/>
              <polygon points="120,99 127,111 120,115 113,111" fill="rgba(255,255,255,0.68)"/>
              <!-- Side rubies -->
              <ellipse cx="76" cy="119" rx="9" ry="7.5" fill="url(#gemR)" stroke="{INK}" stroke-width="3.8"/>
              <ellipse cx="73" cy="116" rx="3" ry="2" fill="rgba(255,255,255,0.75)"/>
              <ellipse cx="164" cy="119" rx="9" ry="7.5" fill="url(#gemR)" stroke="{INK}" stroke-width="3.8"/>
              <ellipse cx="161" cy="116" rx="3" ry="2" fill="rgba(255,255,255,0.75)"/>
              <!-- Tiny gold studs -->
              <circle cx="54" cy="139" r="3.5" fill="#fff6c7" stroke="{INK}" stroke-width="2"/>
              <circle cx="96" cy="147" r="3.5" fill="#fff6c7" stroke="{INK}" stroke-width="2"/>
              <circle cx="144" cy="147" r="3.5" fill="#fff6c7" stroke="{INK}" stroke-width="2"/>
              <circle cx="186" cy="139" r="3.5" fill="#fff6c7" stroke="{INK}" stroke-width="2"/>
              <!-- Anime sparkles -->
              <path d="M56,28 L60,39 L71,43 L60,47 L56,58 L52,47 L41,43 L52,39 Z" fill="#fff7b8" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>
              <path d="M188,24 L190.5,31 L197.5,33.5 L190.5,36 L188,43 L185.5,36 L178.5,33.5 L185.5,31 Z" fill="#bae6fd" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>
            """,
        ),
    )

    # 2. head_sukonbu (260x220)
    svgs["head_sukonbu"] = (
        260,
        220,
        _svg_wrap(
            260,
            220,
            defs="""
              <linearGradient id="skFur" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#ffffff"/>
                <stop offset="68%" stop-color="#f7f4ec"/>
                <stop offset="100%" stop-color="#e4e8f0"/>
              </linearGradient>
              <linearGradient id="skScarf" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#7dd3fc"/>
                <stop offset="100%" stop-color="#0284c7"/>
              </linearGradient>
              <linearGradient id="skCorn" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#fef08a"/>
                <stop offset="100%" stop-color="#eab308"/>
              </linearGradient>
            """,
            body=f"""
              <!-- Soft tail peeking behind right side -->
              <path d="M174,158 C218,150 232,108 214,88 C206,112 192,126 168,136 Z"
                    fill="url(#skFur)" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>
              <path d="M214,88 C218,98 215,109 208,116 L199,106 C206,100 211,94 214,88 Z" fill="#5eead4" opacity="0.65"/>
              <!-- Ears (left corn-yellow tipped, right teal-dark tipped for iconic mascot look) -->
              <path d="M74,90 L60,30 Q90,38 112,72 Z" fill="url(#skFur)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
              <path d="M78,80 L68,42 Q86,47 100,71 Z" fill="#ffe5d9"/>
              <path d="M60,30 Q74,34 83,46 L67,56 Z" fill="url(#skCorn)" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>
              <path d="M186,90 L200,30 Q170,38 148,72 Z" fill="url(#skFur)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
              <path d="M182,80 L192,42 Q174,47 160,71 Z" fill="#ffe5d9"/>
              <path d="M200,30 Q186,34 177,46 L193,56 Z" fill="#334155" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>
              <!-- Chubby head/body blob -->
              <ellipse cx="130" cy="128" rx="68" ry="58" fill="url(#skFur)" stroke="{INK}" stroke-width="6"/>
              <path d="M84,96 Q130,68 176,96" fill="none" stroke="rgba(255,255,255,0.9)" stroke-width="8" stroke-linecap="round"/>
              <!-- Forehead tuft -->
              <path d="M116,74 C122,56 134,54 136,72 C142,60 150,62 146,78" fill="url(#skFur)" stroke="{INK}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
              <!-- Sky-cyan scarf with fluttering tail -->
              <path d="M170,156 C198,162 214,174 220,186 C204,192 186,184 166,170 Z"
                    fill="url(#skScarf)" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>
              <path d="M74,154 Q130,178 186,154 L182,174 Q130,196 78,174 Z"
                    fill="url(#skScarf)" stroke="{INK}" stroke-width="5.2" stroke-linejoin="round"/>
              <path d="M88,163 Q130,180 172,163" fill="none" stroke="rgba(255,255,255,0.55)" stroke-width="3.5" stroke-linecap="round"/>
              <!-- Happy ^ ^ eyes & cute omega mouth -->
              <path d="M96,120 Q106,106 116,120" fill="none" stroke="{INK}" stroke-width="5.5" stroke-linecap="round"/>
              <path d="M144,120 Q154,106 164,120" fill="none" stroke="{INK}" stroke-width="5.5" stroke-linecap="round"/>
              <ellipse cx="90" cy="134" rx="11" ry="6.5" fill="rgba(255,143,177,0.58)"/>
              <ellipse cx="170" cy="134" rx="11" ry="6.5" fill="rgba(255,143,177,0.58)"/>
              <path d="M120,130 Q125,138 130,131 Q135,138 140,130" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
              <!-- Little corn icon pin on scarf -->
              <ellipse cx="130" cy="172" rx="7" ry="10" fill="url(#skCorn)" stroke="{INK}" stroke-width="2.8"/>
              <path d="M124,180 Q130,184 136,180" fill="none" stroke="#16a34a" stroke-width="3.2" stroke-linecap="round"/>
              <!-- Cute little paws resting on Fubuki's head -->
              <ellipse cx="94" cy="184" rx="16" ry="11.5" fill="url(#skFur)" stroke="{INK}" stroke-width="5"/>
              <path d="M89,184 L89,192 M99,184 L99,192" stroke="{INK}" stroke-width="2.8" stroke-linecap="round"/>
              <ellipse cx="166" cy="184" rx="16" ry="11.5" fill="url(#skFur)" stroke="{INK}" stroke-width="5"/>
              <path d="M161,184 L161,192 M171,184 L171,192" stroke="{INK}" stroke-width="2.8" stroke-linecap="round"/>
            """,
        ),
    )

    # 3. star_halo (320x110)
    svgs["star_halo"] = (
        320,
        110,
        _svg_wrap(
            320,
            110,
            defs="""
              <linearGradient id="haloGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stop-color="#38bdf8"/>
                <stop offset="35%" stop-color="#e0f7ff"/>
                <stop offset="52%" stop-color="#fef08a"/>
                <stop offset="70%" stop-color="#e0f7ff"/>
                <stop offset="100%" stop-color="#0284c7"/>
              </linearGradient>
              <filter id="hGlow" x="-20%" y="-40%" width="140%" height="180%">
                <feGaussianBlur stdDeviation="4.5" result="b"/>
                <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
              </filter>
            """,
            body=f"""
              <g filter="url(#hGlow)">
                <ellipse cx="160" cy="56" rx="118" ry="24" fill="none" stroke="rgba(56,189,248,0.55)" stroke-width="14"/>
                <ellipse cx="160" cy="56" rx="118" ry="24" fill="none" stroke="url(#haloGrad)" stroke-width="7.5"/>
                <ellipse cx="160" cy="56" rx="118" ry="24" fill="none" stroke="#ffffff" stroke-width="2.5"/>
                <!-- Delicate inner ring -->
                <ellipse cx="160" cy="56" rx="94" ry="15" fill="none" stroke="rgba(254,240,138,0.85)" stroke-width="2.8" stroke-dasharray="14 10"/>
              </g>
              <!-- Center floating star diamond -->
              <path d="M160,12 L166,28 L182,34 L166,40 L160,56 L154,40 L138,34 L154,28 Z"
                    fill="#fff7b8" stroke="{INK}" stroke-width="2.8" stroke-linejoin="round"/>
              <path d="M160,20 L163.5,30 L173,34 L163.5,38 L160,48 L156.5,38 L147,34 L156.5,30 Z" fill="#ffffff"/>
              <!-- Side anime 4-point sparkles -->
              <path d="M38,30 L42,42 L54,46 L42,50 L38,62 L34,50 L22,46 L34,42 Z"
                    fill="#bae6fd" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>
              <path d="M282,42 L285.5,51 L294.5,54.5 L285.5,58 L282,67 L278.5,58 L269.5,54.5 L278.5,51 Z"
                    fill="#fef08a" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>
              <circle cx="88" cy="24" r="4" fill="#e0f7ff"/>
              <circle cx="236" cy="26" r="4.5" fill="#fef08a"/>
            """,
        ),
    )

    # 4. red_glasses (360x128) — elevated studio SVG matching glasses_fubuki.png framing
    svgs["red_glasses"] = (
        360,
        128,
        _svg_wrap(
            360,
            128,
            defs="""
              <linearGradient id="rgRim" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#f43f5e"/>
                <stop offset="50%" stop-color="#d62234"/>
                <stop offset="100%" stop-color="#8f1120"/>
              </linearGradient>
              <linearGradient id="lensIce" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="rgba(224,247,255,0.34)"/>
                <stop offset="100%" stop-color="rgba(186,230,253,0.16)"/>
              </linearGradient>
            """,
            body="""
              <!-- Lenses -->
              <rect x="28" y="25" width="132" height="76" rx="22" fill="url(#lensIce)" stroke="#8a1220" stroke-width="3.6"/>
              <rect x="200" y="25" width="132" height="76" rx="22" fill="url(#lensIce)" stroke="#8a1220" stroke-width="3.6"/>
              <!-- Diagonal anime sheen -->
              <polygon points="48,96 72,96 112,28 88,28" fill="rgba(255,255,255,0.46)"/>
              <polygon points="118,28 129,28 89,96 78,96" fill="rgba(255,255,255,0.24)"/>
              <polygon points="220,96 244,96 284,28 260,28" fill="rgba(255,255,255,0.46)"/>
              <polygon points="290,28 301,28 261,96 250,96" fill="rgba(255,255,255,0.24)"/>
              <!-- Thin lower contour + bold crimson upper half-rim -->
              <rect x="28" y="25" width="132" height="76" rx="22" fill="none" stroke="url(#rgRim)" stroke-width="3.2"/>
              <rect x="200" y="25" width="132" height="76" rx="22" fill="none" stroke="url(#rgRim)" stroke-width="3.2"/>
              <path d="M22,28 Q94,16 162,28 L161,35 Q94,25 23,35 Z" fill="url(#rgRim)" stroke="#6f0d19" stroke-width="1.8" stroke-linejoin="round"/>
              <path d="M198,28 Q266,16 338,28 L337,35 Q266,25 199,35 Z" fill="url(#rgRim)" stroke="#6f0d19" stroke-width="1.8" stroke-linejoin="round"/>
              <!-- Bridge -->
              <path d="M159,56 Q180,38 201,56" fill="none" stroke="#6f0d19" stroke-width="7.5" stroke-linecap="round"/>
              <path d="M159,55 Q180,37 201,55" fill="none" stroke="url(#rgRim)" stroke-width="4.5" stroke-linecap="round"/>
              <!-- Temple stubs & silver rivets -->
              <path d="M14,34 L30,27 L32,33 L16,40 Z" fill="url(#rgRim)"/>
              <path d="M346,34 L330,27 L328,33 L344,40 Z" fill="url(#rgRim)"/>
              <circle cx="38" cy="29" r="2.6" fill="#f8fafc"/>
              <circle cx="322" cy="29" r="2.6" fill="#f8fafc"/>
            """,
        ),
    )

    # 5. gold_glasses (360x136)
    svgs["gold_glasses"] = (
        360,
        136,
        _svg_wrap(
            360,
            136,
            defs="""
              <linearGradient id="ggMetal" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#fff4b8"/>
                <stop offset="45%" stop-color="#eab308"/>
                <stop offset="100%" stop-color="#a16207"/>
              </linearGradient>
              <linearGradient id="ggLens" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="rgba(255,253,235,0.28)"/>
                <stop offset="100%" stop-color="rgba(186,230,253,0.14)"/>
              </linearGradient>
            """,
            body="""
              <ellipse cx="94" cy="68" rx="64" ry="44" fill="url(#ggLens)"/>
              <ellipse cx="266" cy="68" rx="64" ry="44" fill="url(#ggLens)"/>
              <!-- Subtle specular arcs -->
              <path d="M52,54 Q66,34 90,34" fill="none" stroke="rgba(255,255,255,0.62)" stroke-width="5" stroke-linecap="round"/>
              <path d="M224,54 Q238,34 262,34" fill="none" stroke="rgba(255,255,255,0.62)" stroke-width="5" stroke-linecap="round"/>
              <circle cx="52" cy="66" r="2.8" fill="rgba(255,255,255,0.58)"/>
              <circle cx="224" cy="66" r="2.8" fill="rgba(255,255,255,0.58)"/>
              <!-- Dark rim outline for crisp readability -->
              <ellipse cx="94" cy="68" rx="64" ry="44" fill="none" stroke="#6b4208" stroke-width="7.2"/>
              <ellipse cx="266" cy="68" rx="64" ry="44" fill="none" stroke="#6b4208" stroke-width="7.2"/>
              <!-- Warm gold wire rim -->
              <ellipse cx="94" cy="68" rx="64" ry="44" fill="none" stroke="url(#ggMetal)" stroke-width="4.4"/>
              <ellipse cx="266" cy="68" rx="64" ry="44" fill="none" stroke="url(#ggMetal)" stroke-width="4.4"/>
              <!-- Delicate nose pads & arched bridge -->
              <path d="M156,64 Q180,44 204,64" fill="none" stroke="#6b4208" stroke-width="7" stroke-linecap="round"/>
              <path d="M156,64 Q180,44 204,64" fill="none" stroke="url(#ggMetal)" stroke-width="4.2" stroke-linecap="round"/>
              <ellipse cx="152" cy="75" rx="4" ry="7" fill="rgba(255,255,255,0.65)" stroke="#a16207" stroke-width="1.6"/>
              <ellipse cx="208" cy="75" rx="4" ry="7" fill="rgba(255,255,255,0.65)" stroke="#a16207" stroke-width="1.6"/>
              <!-- Temple hinges -->
              <path d="M16,58 L31,56 L31,63 L16,65 Z" fill="url(#ggMetal)" stroke="#6b4208" stroke-width="1.8"/>
              <path d="M344,58 L329,56 L329,63 L344,65 Z" fill="url(#ggMetal)" stroke="#6b4208" stroke-width="1.8"/>
            """,
        ),
    )

    # 6. neon_shades (360x132)
    svgs["neon_shades"] = (
        360,
        132,
        _svg_wrap(
            360,
            132,
            defs="""
              <linearGradient id="nsLens" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#1e293b"/>
                <stop offset="55%" stop-color="#0f172a"/>
                <stop offset="100%" stop-color="#1e1b4b"/>
              </linearGradient>
              <linearGradient id="nsBar" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stop-color="#fde047"/>
                <stop offset="50%" stop-color="#fef9c3"/>
                <stop offset="100%" stop-color="#d97706"/>
              </linearGradient>
              <linearGradient id="nsCyan" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="rgba(56,189,248,0.88)"/>
                <stop offset="100%" stop-color="rgba(244,114,182,0.58)"/>
              </linearGradient>
              <clipPath id="clL"><path d="M22,30 Q92,22 162,32 L156,74 Q148,104 94,104 Q38,104 30,74 Z"/></clipPath>
              <clipPath id="clR"><path d="M198,32 Q268,22 338,30 L330,74 Q322,104 266,104 Q212,104 204,74 Z"/></clipPath>
            """,
            body="""
              <!-- Dark obsidian idol lenses -->
              <path d="M22,30 Q92,22 162,32 L156,74 Q148,104 94,104 Q38,104 30,74 Z"
                    fill="url(#nsLens)" stroke="#0f172a" stroke-width="5.5" stroke-linejoin="round"/>
              <path d="M198,32 Q268,22 338,30 L330,74 Q322,104 266,104 Q212,104 204,74 Z"
                    fill="url(#nsLens)" stroke="#0f172a" stroke-width="5.5" stroke-linejoin="round"/>
              <!-- Neon diagonal reflection stripes -->
              <g clip-path="url(#clL)">
                <polygon points="36,108 66,108 118,22 88,22" fill="url(#nsCyan)"/>
                <polygon points="104,108 118,108 164,24 150,24" fill="rgba(255,255,255,0.34)"/>
              </g>
              <g clip-path="url(#clR)">
                <polygon points="210,108 240,108 292,22 262,22" fill="url(#nsCyan)"/>
                <polygon points="278,108 292,108 338,24 324,24" fill="rgba(255,255,255,0.34)"/>
              </g>
              <!-- Crisp neon bottom rim -->
              <path d="M36,88 Q94,102 150,86" fill="none" stroke="rgba(56,189,248,0.68)" stroke-width="2.6" stroke-linecap="round"/>
              <path d="M210,86 Q266,102 324,88" fill="none" stroke="rgba(244,114,182,0.68)" stroke-width="2.6" stroke-linecap="round"/>
              <!-- Brushed gold brow bar & bridge -->
              <path d="M14,32 Q180,14 346,32 L344,39 Q180,22 16,39 Z"
                    fill="url(#nsBar)" stroke="#78350f" stroke-width="2.2" stroke-linejoin="round"/>
              <path d="M159,54 Q180,44 201,54 L200,60 Q180,52 160,60 Z"
                    fill="url(#nsBar)" stroke="#78350f" stroke-width="2"/>
            """,
        ),
    )

    # 7. kitsune_mask (220x220)
    svgs["kitsune_mask"] = (
        220,
        220,
        _svg_wrap(
            220,
            220,
            defs="""
              <linearGradient id="kmBase" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#ffffff"/>
                <stop offset="72%" stop-color="#f8f5ef"/>
                <stop offset="100%" stop-color="#e5e0dc"/>
              </linearGradient>
              <linearGradient id="kmRed" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#ef4444"/>
                <stop offset="100%" stop-color="#b91c1c"/>
              </linearGradient>
              <linearGradient id="kmGold" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#fef08a"/>
                <stop offset="100%" stop-color="#d97706"/>
              </linearGradient>
            """,
            body=f"""
              <!-- Red braided cord & tassel on left side -->
              <path d="M46,118 C22,126 16,158 28,176" fill="none" stroke="url(#kmRed)" stroke-width="6.5" stroke-linecap="round"/>
              <circle cx="28" cy="176" r="8" fill="url(#kmGold)" stroke="{INK}" stroke-width="3.2"/>
              <path d="M21,182 L15,212 L41,212 L35,182 Z" fill="url(#kmRed)" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>
              <path d="M24,186 L22,208 M32,186 L34,208" stroke="rgba(255,220,220,0.45)" stroke-width="2" stroke-linecap="round"/>
              <!-- Mask ears + face silhouette -->
              <path d="M56,92 L48,20 Q80,28 96,62 Q110,58 124,62 Q140,28 172,20 L164,92 C178,128 166,162 110,192 C54,162 42,128 56,92 Z"
                    fill="url(#kmBase)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
              <!-- Subtle side cel shade -->
              <path d="M148,108 C158,136 144,162 110,185 C138,162 146,136 140,112 Z" fill="rgba(160,150,155,0.22)"/>
              <!-- Vermilion inner ears -->
              <path d="M62,74 L57,34 Q76,40 86,62 Z" fill="url(#kmRed)" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>
              <path d="M158,74 L163,34 Q144,40 134,62 Z" fill="url(#kmRed)" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>
              <!-- Forehead flame crest -->
              <path d="M110,64 C118,74 122,86 110,98 C98,86 102,74 110,64 Z" fill="url(#kmRed)"/>
              <circle cx="110" cy="83" r="4" fill="url(#kmGold)"/>
              <!-- Traditional kitsune curved narrow eye slits + red eyeliner -->
              <path d="M68,116 Q84,102 100,116 Q84,113 68,116 Z" fill="{INK}"/>
              <path d="M63,111 Q82,94 102,110" fill="none" stroke="url(#kmRed)" stroke-width="4.2" stroke-linecap="round"/>
              <path d="M152,116 Q136,102 120,116 Q136,113 152,116 Z" fill="{INK}"/>
              <path d="M157,111 Q138,94 118,110" fill="none" stroke="url(#kmRed)" stroke-width="4.2" stroke-linecap="round"/>
              <!-- Cheek swirls -->
              <path d="M58,136 Q74,142 84,152" fill="none" stroke="url(#kmRed)" stroke-width="4" stroke-linecap="round"/>
              <path d="M62,147 Q72,152 80,160" fill="none" stroke="url(#kmRed)" stroke-width="3" stroke-linecap="round"/>
              <path d="M162,136 Q146,142 136,152" fill="none" stroke="url(#kmRed)" stroke-width="4" stroke-linecap="round"/>
              <path d="M158,147 Q148,152 140,160" fill="none" stroke="url(#kmRed)" stroke-width="3" stroke-linecap="round"/>
              <!-- Cute nose & smile -->
              <polygon points="110,160 103,152 117,152" fill="{INK}"/>
              <path d="M98,166 Q104,173 110,167 Q116,173 122,166" fill="none" stroke="{INK}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
            """,
        ),
    )

    # 8. fox_whiskers (360x110) — STRICTLY transparent center (x=120..240)!
    svgs["fox_whiskers"] = (
        360,
        110,
        _svg_wrap(
            360,
            110,
            defs="""
              <radialGradient id="blushP" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stop-color="rgba(255,126,165,0.52)"/>
                <stop offset="100%" stop-color="rgba(255,126,165,0)"/>
              </radialGradient>
            """,
            body=f"""
              <!-- Left cheek (x=22..118) -->
              <ellipse cx="80" cy="54" rx="34" ry="20" fill="url(#blushP)"/>
              <path d="M108,42 Q76,34 38,38" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <path d="M110,55 Q74,52 28,58" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <path d="M104,68 Q74,70 42,80" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <!-- Gold star sticker on viewer-left cheek -->
              <path d="M72,24 L76,34 L86,35 L78,42 L80,52 L72,46 L64,52 L66,42 L58,35 L68,34 Z"
                    fill="#fde047" stroke="{INK}" stroke-width="2.6" stroke-linejoin="round"/>
              <!-- Right cheek (x=242..338) -->
              <ellipse cx="280" cy="54" rx="34" ry="20" fill="url(#blushP)"/>
              <path d="M252,42 Q284,34 322,38" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <path d="M250,55 Q286,52 332,58" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <path d="M256,68 Q286,70 318,80" fill="none" stroke="{INK}" stroke-width="4.2" stroke-linecap="round"/>
              <!-- Sky-cyan sparkle star sticker on viewer-right cheek -->
              <path d="M288,24 L292,34 L302,35 L294,42 L296,52 L288,46 L280,52 L282,42 L274,35 L284,34 Z"
                    fill="#7dd3fc" stroke="{INK}" stroke-width="2.6" stroke-linejoin="round"/>
            """,
        ),
    )

    # 9. suzu_bell (180x160)
    svgs["suzu_bell"] = (
        180,
        160,
        _svg_wrap(
            180,
            160,
            defs="""
              <linearGradient id="ribRed" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#fb7185"/>
                <stop offset="55%" stop-color="#e11d48"/>
                <stop offset="100%" stop-color="#9f1239"/>
              </linearGradient>
              <linearGradient id="ribCyan" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#7dd3fc"/>
                <stop offset="100%" stop-color="#0284c7"/>
              </linearGradient>
              <radialGradient id="bellGold" cx="38%" cy="32%" r="65%">
                <stop offset="0%" stop-color="#fff9c4"/>
                <stop offset="38%" stop-color="#facc15"/>
                <stop offset="82%" stop-color="#d97706"/>
                <stop offset="100%" stop-color="#92400e"/>
              </radialGradient>
            """,
            body=f"""
              <!-- Trailing cyan accent tails -->
              <path d="M84,58 L32,126 L56,118 L66,138 L92,66 Z" fill="url(#ribCyan)" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round"/>
              <path d="M96,58 L148,126 L124,118 L114,138 L88,66 Z" fill="url(#ribCyan)" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round"/>
              <!-- Crimson ribbon bow loops -->
              <path d="M88,52 C52,18 22,28 24,58 C26,82 58,80 86,62 Z" fill="url(#ribRed)" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>
              <path d="M92,52 C128,18 158,28 156,58 C154,82 122,80 94,62 Z" fill="url(#ribRed)" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>
              <path d="M38,44 Q56,34 72,48" fill="none" stroke="rgba(255,255,255,0.45)" stroke-width="3.5" stroke-linecap="round"/>
              <path d="M142,44 Q124,34 108,48" fill="none" stroke="rgba(255,255,255,0.45)" stroke-width="3.5" stroke-linecap="round"/>
              <!-- Center ribbon knot -->
              <rect x="75" y="42" width="30" height="24" rx="8" fill="url(#ribRed)" stroke="{INK}" stroke-width="4.8"/>
              <!-- Gold mounting ring -->
              <circle cx="90" cy="70" r="8" fill="none" stroke="#b45309" stroke-width="6"/>
              <circle cx="90" cy="70" r="8" fill="none" stroke="#fde047" stroke-width="2.8"/>
              <!-- Golden Shinto Suzu bell -->
              <circle cx="90" cy="108" r="34" fill="url(#bellGold)" stroke="{INK}" stroke-width="5.5"/>
              <!-- Ridge seam -->
              <path d="M57,104 Q90,118 123,104" fill="none" stroke="#92400e" stroke-width="4.5" stroke-linecap="round"/>
              <path d="M58,99 Q90,112 122,99" fill="none" stroke="#fef9c3" stroke-width="2.5" stroke-linecap="round"/>
              <!-- Specular oval -->
              <ellipse cx="76" cy="91" rx="9" ry="5.5" transform="rotate(-26 76 91)" fill="rgba(255,255,255,0.78)"/>
              <!-- Bottom bell slit & keyhole -->
              <path d="M74,126 Q90,132 106,126" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round"/>
              <circle cx="90" cy="128" r="6" fill="{INK}"/>
            """,
        ),
    )

    # 10. gamer_mic (220x140) — anchored on viewer-right jaw edge (anchorX=0.84, anchorY=0.34)
    svgs["gamer_mic"] = (
        220,
        140,
        _svg_wrap(
            220,
            140,
            defs="""
              <linearGradient id="gmArm" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stop-color="#475569"/>
                <stop offset="50%" stop-color="#1e293b"/>
                <stop offset="100%" stop-color="#334155"/>
              </linearGradient>
              <linearGradient id="gmFoam" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#475569"/>
                <stop offset="55%" stop-color="#1e293b"/>
                <stop offset="100%" stop-color="#0f172a"/>
              </linearGradient>
              <linearGradient id="gmClip" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#ffffff"/>
                <stop offset="100%" stop-color="#cbd5e1"/>
              </linearGradient>
            """,
            body=f"""
              <!-- Curved metallic boom arm from jaw clip down-left to mouth side -->
              <path d="M184,48 C182,88 140,104 82,92" fill="none" stroke="{INK}" stroke-width="15" stroke-linecap="round"/>
              <path d="M184,48 C182,88 140,104 82,92" fill="none" stroke="url(#gmArm)" stroke-width="8.5" stroke-linecap="round"/>
              <path d="M178,52 C176,84 138,98 86,88" fill="none" stroke="rgba(148,163,184,0.45)" stroke-width="2.4" stroke-linecap="round"/>
              <!-- White & glowing sky-cyan cheek clip -->
              <rect x="166" y="22" width="38" height="48" rx="14" fill="url(#gmClip)" stroke="{INK}" stroke-width="5"/>
              <rect x="176" y="34" width="18" height="24" rx="7" fill="#38bdf8" stroke="{INK}" stroke-width="3"/>
              <rect x="180" y="37" width="6" height="10" rx="3" fill="rgba(255,255,255,0.75)"/>
              <!-- Mic capsule windscreen + glowing cyan LED ring -->
              <g transform="translate(64,88) rotate(-14)">
                <rect x="-34" y="-19" width="62" height="38" rx="19" fill="url(#gmFoam)" stroke="{INK}" stroke-width="5"/>
                <line x1="-22" y1="-10" x2="-12" y2="-10" stroke="rgba(255,255,255,0.22)" stroke-width="3" stroke-linecap="round"/>
                <line x1="-22" y1="-1" x2="-10" y2="-1" stroke="rgba(255,255,255,0.18)" stroke-width="3" stroke-linecap="round"/>
                <line x1="-22" y1="8" x2="-12" y2="8" stroke="rgba(255,255,255,0.14)" stroke-width="3" stroke-linecap="round"/>
                <rect x="10" y="-17" width="9" height="34" rx="4" fill="#38bdf8" stroke="{INK}" stroke-width="3.2"/>
                <rect x="12" y="-13" width="3.5" height="12" rx="1.8" fill="#e0f7ff"/>
              </g>
            """,
        ),
    )

    # 11. oruyan_shoulder (220x240) — cute tall white mascot Oruyan peeking over viewer-right shoulder
    svgs["oruyan_shoulder"] = (
        220,
        240,
        _svg_wrap(
            220,
            240,
            defs="""
              <linearGradient id="orBody" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#ffffff"/>
                <stop offset="72%" stop-color="#f3f6fb"/>
                <stop offset="100%" stop-color="#d5deec"/>
              </linearGradient>
            """,
            body=f"""
              <!-- Little side tuft/antenna ear feel -->
              <path d="M110,24 C104,40 120,40 124,26" fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round"/>
              <!-- Tall plush rounded Oruyan body -->
              <path d="M60,192 C48,144 58,42 112,38 C166,34 176,142 162,192 C142,204 82,204 60,192 Z"
                    fill="url(#orBody)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
              <!-- Top cel sheen -->
              <path d="M78,66 Q106,46 138,58" fill="none" stroke="#ffffff" stroke-width="8" stroke-linecap="round"/>
              <!-- Curious dot eyes, rosy blush, cute 'o' mouth -->
              <circle cx="92" cy="96" r="6.5" fill="{INK}"/>
              <circle cx="90" cy="94" r="2.2" fill="#ffffff"/>
              <circle cx="132" cy="96" r="6.5" fill="{INK}"/>
              <circle cx="130" cy="94" r="2.2" fill="#ffffff"/>
              <ellipse cx="78" cy="112" rx="9.5" ry="5.5" fill="rgba(255,140,175,0.52)"/>
              <ellipse cx="146" cy="112" rx="9.5" ry="5.5" fill="rgba(255,140,175,0.52)"/>
              <ellipse cx="112" cy="114" rx="5.5" ry="6.5" fill="#f472b6" stroke="{INK}" stroke-width="3.2"/>
              <!-- Sky-cyan collar ribbon -->
              <path d="M72,146 Q112,162 152,146 L150,158 Q112,174 74,158 Z"
                    fill="#38bdf8" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>
              <!-- Cute little paws gripping shoulder -->
              <ellipse cx="72" cy="186" rx="18" ry="13" fill="url(#orBody)" stroke="{INK}" stroke-width="5.2"/>
              <ellipse cx="150" cy="186" rx="18" ry="13" fill="url(#orBody)" stroke="{INK}" stroke-width="5.2"/>
              <!-- Tiny playful exclamation bubble -->
              <path d="M172,44 L179,60" stroke="#38bdf8" stroke-width="5.5" stroke-linecap="round"/>
              <circle cx="182" cy="69" r="3.4" fill="#38bdf8"/>
              <path d="M188,36 L200,48" stroke="#fde047" stroke-width="4.5" stroke-linecap="round"/>
            """,
        ),
    )

    # 12. fox_burger (220x220) — gourmet cel-shaded anime burger with fox-ear toothpick flag
    svgs["fox_burger"] = (
        220,
        220,
        _svg_wrap(
            220,
            220,
            defs="""
              <linearGradient id="fbBun" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#fde68a"/>
                <stop offset="45%" stop-color="#f59e0b"/>
                <stop offset="100%" stop-color="#c2640c"/>
              </linearGradient>
              <linearGradient id="fbPatty" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#8c4a27"/>
                <stop offset="100%" stop-color="#4e2612"/>
              </linearGradient>
            """,
            body=f"""
              <!-- Toothpick shaft & adorable white fox-ear flag topper -->
              <line x1="112" y1="36" x2="112" y2="86" stroke="#a16207" stroke-width="6" stroke-linecap="round"/>
              <path d="M112,26 L160,26 L168,14 L170,38 L168,54 L160,46 L112,48 Z"
                    fill="#ffffff" stroke="{INK}" stroke-width="4.2" stroke-linejoin="round"/>
              <!-- Tiny fox silhouette mark on flag -->
              <polygon points="130,36 135,28 140,35 145,28 150,36 140,44" fill="#38bdf8"/>
              <!-- Bottom bun -->
              <path d="M40,152 Q40,180 110,180 Q180,180 180,152 L176,144 L44,144 Z"
                    fill="url(#fbBun)" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>
              <!-- Juicy patty -->
              <rect x="34" y="130" width="152" height="24" rx="11" fill="url(#fbPatty)" stroke="{INK}" stroke-width="5.2"/>
              <path d="M54,140 L72,140 M96,142 L114,142 M138,140 L158,140" stroke="rgba(40,18,8,0.48)" stroke-width="3.2" stroke-linecap="round"/>
              <!-- Melted golden cheese slice -->
              <path d="M36,126 L184,126 L174,136 L146,133 L122,150 L98,133 L62,138 Z"
                    fill="#facc15" stroke="{INK}" stroke-width="4.2" stroke-linejoin="round"/>
              <!-- Tomato slice -->
              <rect x="40" y="114" width="140" height="14" rx="7" fill="#ef4444" stroke="{INK}" stroke-width="4.2"/>
              <!-- Wavy crisp lettuce -->
              <path d="M30,114 Q42,102 56,112 Q70,122 86,110 Q104,100 120,112 Q138,122 156,110 Q174,100 190,114 Q182,126 164,120 Q144,114 128,122 Q110,128 92,120 Q72,112 52,122 Q38,126 30,114 Z"
                    fill="#4ade80" stroke="{INK}" stroke-width="4.2" stroke-linejoin="round"/>
              <!-- Glossy sesame top bun -->
              <path d="M38,108 C38,54 182,54 182,108 Q110,118 38,108 Z"
                    fill="url(#fbBun)" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>
              <path d="M56,96 C66,76 90,71 114,73" fill="none" stroke="rgba(255,255,255,0.48)" stroke-width="6" stroke-linecap="round"/>
              <!-- Sesame seeds -->
              <ellipse cx="78" cy="78" rx="4.5" ry="2.6" transform="rotate(-18 78 78)" fill="#fffbeb"/>
              <ellipse cx="108" cy="70" rx="4.5" ry="2.6" transform="rotate(10 108 70)" fill="#fffbeb"/>
              <ellipse cx="140" cy="78" rx="4.5" ry="2.6" transform="rotate(22 140 78)" fill="#fffbeb"/>
              <ellipse cx="64" cy="94" rx="4.5" ry="2.5" transform="rotate(-24 64 94)" fill="#fffbeb"/>
              <ellipse cx="128" cy="92" rx="4.5" ry="2.5" transform="rotate(12 128 92)" fill="#fffbeb"/>
              <ellipse cx="158" cy="94" rx="4.5" ry="2.5" transform="rotate(26 158 94)" fill="#fffbeb"/>
            """,
        ),
    )

    return svgs


def _build_manifest() -> dict:
    return {
        "version": "1.5.0",
        "slots": [
            {"id": "head", "label": "머리 위"},
            {"id": "eyewear", "label": "아이웨어"},
            {"id": "ear_side", "label": "옆머리"},
            {"id": "face", "label": "양볼 장식"},
            {"id": "mic", "label": "방송 마이크"},
            {"id": "neck", "label": "목걸이"},
            {"id": "shoulder_r", "label": "오른쪽 어깨"},
            {"id": "shoulder_l", "label": "왼쪽 어깨"},
        ],
        "presets": [
            {
                "id": "fubuking",
                "name": "후부킹 세트",
                "items": ["fubuking_crown", "neon_shades", "fox_burger"],
            },
            {
                "id": "sukonbu",
                "name": "마스코트 세트",
                "items": ["head_sukonbu", "kitsune_mask", "suzu_bell", "oruyan_shoulder"],
            },
            {
                "id": "streamer",
                "name": "방송인 세트",
                "items": ["gold_glasses", "fox_whiskers", "gamer_mic"],
            },
        ],
        "accessories": [
            {
                "id": "fubuking_crown",
                "name": "후부킹 왕관",
                "slot": "head",
                "desc": "머리 위 · 로열 미니 왕관",
                "icon": "👑",
                "url": "/models/accessories/fubuking_crown.png",
                "anchor": "head",
                "xMul": 0.0,
                "yMul": -1.82,
                "wMul": 1.06,
                "anchorX": 0.5,
                "anchorY": 0.80,
                "rotDeg": -2.5,
                "parallaxX": -0.18,
                "parallaxY": 0.20,
                "petSquish": True,
            },
            {
                "id": "head_sukonbu",
                "name": "머리 위 수콘부",
                "slot": "head",
                "desc": "머리 위 · 공식 팬 마스코트",
                "icon": "🌽",
                "url": "/models/accessories/head_sukonbu.png",
                "anchor": "head",
                "xMul": 0.0,
                "yMul": -1.74,
                "wMul": 1.22,
                "anchorX": 0.5,
                "anchorY": 0.82,
                "rotDeg": 0.0,
                "parallaxX": -0.16,
                "parallaxY": 0.18,
                "petSquish": True,
            },
            {
                "id": "star_halo",
                "name": "여우별 헤일로",
                "slot": "head",
                "desc": "머리 위 · 아이스 시안 광륜",
                "icon": "✨",
                "url": "/models/accessories/star_halo.png",
                "anchor": "head",
                "xMul": 0.0,
                "yMul": -2.24,
                "wMul": 1.62,
                "anchorX": 0.5,
                "anchorY": 0.50,
                "rotDeg": 0.0,
                "parallaxX": -0.22,
                "parallaxY": 0.22,
                "floatAmp": 2.8,
                "floatFreq": 2.6,
                "pitchTiltScaleY": 0.012,
            },
            {
                "id": "red_glasses",
                "name": "만능 빨간 안경",
                "slot": "eyewear",
                "desc": "아이웨어 · 시그니처 반무테",
                "icon": "👓",
                "url": "/models/accessories/red_glasses.png",
                "anchor": "eyes",
                "scaleMul": 0.96,
                "eyeOffsetY": 4.2,
                "anchorX": 0.5,
                "anchorY": 0.5,
            },
            {
                "id": "gold_glasses",
                "name": "금테 둥근 안경",
                "slot": "eyewear",
                "desc": "아이웨어 · 지성파 라운드테",
                "icon": "🧐",
                "url": "/models/accessories/gold_glasses.png",
                "anchor": "eyes",
                "scaleMul": 1.00,
                "eyeOffsetY": 4.0,
                "anchorX": 0.5,
                "anchorY": 0.5,
            },
            {
                "id": "neon_shades",
                "name": "네온 선글라스",
                "slot": "eyewear",
                "desc": "아이웨어 · 아이돌 다크 쉐이드",
                "icon": "😎",
                "url": "/models/accessories/neon_shades.png",
                "anchor": "eyes",
                "scaleMul": 0.97,
                "eyeOffsetY": 4.2,
                "anchorX": 0.5,
                "anchorY": 0.5,
            },
            {
                "id": "kitsune_mask",
                "name": "여우 가면",
                "slot": "ear_side",
                "desc": "옆머리 · 신사 여우 가면",
                "icon": "🦊",
                "url": "/models/accessories/kitsune_mask.png",
                "anchor": "ear_side",
                "xMul": -1.02,
                "yMul": -1.32,
                "wMul": 1.00,
                "anchorX": 0.5,
                "anchorY": 0.55,
                "rotDeg": -16.0,
                "parallaxX": -0.10,
                "parallaxY": 0.12,
                "yawScaleX": -0.010,
                "earFollow": "R",
            },
            {
                "id": "fox_whiskers",
                "name": "여우 수염 · 별",
                "slot": "face",
                "desc": "양볼 · 수염 & 별 스티커",
                "icon": "🐾",
                "url": "/models/accessories/fox_whiskers.png",
                "anchor": "face",
                "xMul": 0.0,
                "yMul": 0.42,
                "wMul": 1.88,
                "anchorX": 0.5,
                "anchorY": 0.5,
                "rotDeg": 0.0,
                "parallaxX": 0.06,
                "parallaxY": 0.04,
            },
            {
                "id": "suzu_bell",
                "name": "여우 방울",
                "slot": "neck",
                "desc": "목걸이 · 금빛 방울 리본",
                "icon": "🔔",
                "url": "/models/accessories/suzu_bell.png",
                "anchor": "body",
                "xMul": 0.02,
                "yMul": 0.18,
                "wMul": 0.68,
                "anchorX": 0.5,
                "anchorY": 0.42,
                "rotDeg": 0.0,
                "bodyRotMul": 1.15,
            },
            {
                "id": "gamer_mic",
                "name": "방송용 마이크",
                "slot": "mic",
                "desc": "볼 옆 · 스트리머 붐마이크",
                "icon": "🎤",
                "url": "/models/accessories/gamer_mic.png",
                "anchor": "mic",
                "xMul": 0.80,
                "yMul": 0.60,
                "wMul": 0.82,
                "anchorX": 0.84,
                "anchorY": 0.34,
                "rotDeg": 0.0,
                "parallaxX": 0.08,
                "parallaxY": 0.05,
                "yawScaleX": 0.010,
            },
            {
                "id": "oruyan_shoulder",
                "name": "어깨 위 오루얀",
                "slot": "shoulder_r",
                "desc": "오른쪽 어깨 · 오루얀 인형",
                "icon": "👻",
                "url": "/models/accessories/oruyan_shoulder.png",
                "anchor": "body",
                "xMul": 1.10,
                "yMul": 0.08,
                "wMul": 0.86,
                "anchorX": 0.5,
                "anchorY": 0.62,
                "rotDeg": 5.0,
                "bodyRotMul": 1.0,
            },
            {
                "id": "fox_burger",
                "name": "폭스 버거",
                "slot": "shoulder_l",
                "desc": "왼쪽 어깨 · 여우 깃발 버거",
                "icon": "🍔",
                "url": "/models/accessories/fox_burger.png",
                "anchor": "body",
                "xMul": -1.12,
                "yMul": -0.04,
                "wMul": 0.86,
                "anchorX": 0.5,
                "anchorY": 0.55,
                "rotDeg": -6.0,
                "bodyRotMul": 0.5,
                "floatAmp": 2.4,
                "floatFreq": 2.3,
            },
        ],
    }


class _CDP:
    def __init__(self, ws_url: str) -> None:
        u = urllib.parse.urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {u.path} HTTP/1.1\r\n"
            f"Host: {u.hostname}:{u.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]
        self._id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self.extra) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("CDP socket closed")
            self.extra += chunk
        out = self.extra[:n]
        self.extra = self.extra[n:]
        return out

    def _send(self, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        ln = len(raw)
        if ln < 126:
            hdr.append(0x80 | ln)
        elif ln < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", ln))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", ln))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(raw))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_msg(self) -> str:
        chunks = []
        while True:
            b0, b1 = self._recv_exact(2)
            op = b0 & 0x0F
            ln = b1 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._recv_exact(8))[0]
            data = self._recv_exact(ln)
            if op == 8:
                raise EOFError("CDP closed")
            if op in (9, 10):
                continue
            chunks.append(data)
            if b0 & 0x80:
                return b"".join(chunks).decode("utf-8")

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        self._send({"id": cid, "method": method, "params": params or {}})
        while True:
            obj = json.loads(self._recv_msg())
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(obj["error"])
                return obj.get("result", {})

    def eval_js(self, expr: str, await_promise: bool = False):
        res = self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise, "returnByValue": True})
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


class _BlankHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        raw = b"<!DOCTYPE html><html><body style='margin:0;background:transparent'><canvas id='c'></canvas></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    svgs = _build_svgs()
    manifest = _build_manifest()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _BlankHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    tmp_prof = tempfile.mkdtemp(prefix="ag_acc_svg_")
    proc = subprocess.Popen(
        [
            "google-chrome",
            "--headless=new",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--window-size=1600,1200",
            "--remote-debugging-port=0",
            f"--user-data-dir={tmp_prof}",
            f"http://127.0.0.1:{port}/",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    ws: _CDP | None = None
    try:
        dt_port = None
        for _ in range(120):
            pf = Path(tmp_prof) / "DevToolsActivePort"
            if pf.exists():
                lines = pf.read_text().splitlines()
                if lines:
                    dt_port = int(lines[0])
                    break
            time.sleep(0.1)
        if dt_port is None:
            raise RuntimeError("DevToolsActivePort missing")
        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
        page = next(t for t in targets if t.get("type") == "page")
        ws = _CDP(page["webSocketDebuggerUrl"])
        ws.call("Runtime.enable")

        for acc_id, (tw, th, svg_xml) in svgs.items():
            hi_w, hi_h = tw * 4, th * 4
            js = f"""(async () => {{
                const svg = {json.dumps(svg_xml)};
                const url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
                const img = new Image();
                await new Promise((res, rej) => {{
                    img.onload = res;
                    img.onerror = () => rej(new Error("SVG load failed for {acc_id}"));
                    img.src = url;
                }});
                const c = document.createElement("canvas");
                c.width = {hi_w};
                c.height = {hi_h};
                const ctx = c.getContext("2d");
                ctx.clearRect(0, 0, {hi_w}, {hi_h});
                ctx.drawImage(img, 0, 0, {hi_w}, {hi_h});
                return c.toDataURL("image/png");
            }})()"""
            data_url = ws.eval_js(js, await_promise=True)
            raw = base64.b64decode(data_url.split(",", 1)[1])
            with Image.open(io.BytesIO(raw)) as hi_im:
                im = hi_im.convert("RGBA").resize((tw, th), Image.Resampling.LANCZOS)
            assert im.getpixel((0, 0))[3] == 0, f"Corner (0,0) not transparent for {acc_id}"
            assert im.getbbox() is not None, f"Empty image bbox for {acc_id}"
            out_path = OUT_DIR / f"{acc_id}.png"
            im.save(out_path, optimize=True)
            print(f"[OK] {out_path.name:24s} {im.size} {out_path.stat().st_size:6d} B")

        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Wrote {MANIFEST_PATH} ({len(manifest['accessories'])} accessories, {len(manifest['presets'])} presets)")
    finally:
        if ws is not None:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp_prof, ignore_errors=True)


if __name__ == "__main__":
    main()
