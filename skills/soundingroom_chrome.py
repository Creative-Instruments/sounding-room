"""Trusted offline assets shared by the SoundingRoom HTML compilers."""
from base64 import b64encode
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "ask-the-panel" / "assets"


def stylesheet() -> str:
    parts = []
    for family, stem, weight in (
        ("Public Sans", "public-sans", "400 700"),
        ("DM Serif Display", "dm-serif-display", "400"),
    ):
        font = b64encode((ASSETS / f"{stem}.woff2").read_bytes()).decode("ascii")
        license_name = family.replace(" ", "-") + "-OFL.txt"
        license_text = (ASSETS / license_name).read_text(encoding="utf-8")
        parts.append(f'/* {license_text} */\n@font-face{{font-family:"{family}";'
                     f'font-weight:{weight};font-display:swap;'
                     f'src:url(data:font/woff2;base64,{font}) format("woff2")}}')
    parts.append(Path(__file__).with_name("studio.css").read_text(encoding="utf-8"))
    return "\n".join(parts)


def masthead(number: str, name: str) -> str:
    # A family of crossing Bézier curves gives each instrument its own envelope.
    bend = 96 + int(number) * 9
    curves = "".join(
        f'<path d="M0 50 C80 50 {bend} {y} 203 50 S315 {100-y} 392 50 S531 {y} 660 50"/>'
        for y in range(-11, 112, 5)
    )
    return f'''<div class="sr-band"><div class="sr-rail">
      <div class="sr-sign">
        <svg viewBox="0 0 48 48" width="46" height="46" aria-hidden="true" fill="none"
             stroke="currentColor" stroke-width="4" stroke-linecap="round">
          <path d="M4 21v6M12 14v20M20 4v40M28 16v16M36 9v30M44 20v8"/>
        </svg>
        <div>SoundingRoom<small>by Creative Instruments</small></div>
      </div>
      <svg class="sr-wave" viewBox="0 0 660 100" preserveAspectRatio="none"
           fill="none" aria-hidden="true" stroke="currentColor" stroke-width="1.5">{curves}</svg>
      <div class="sr-unit">{escape(name)}</div>
    </div></div>'''
