"""The hand-drawn parts of the page: styles, header, answer line and stock wall."""

from base64 import b64encode
from html import escape
from pathlib import Path

LOGO = (Path(__file__).parent / "assets" / "logo.svg").read_text(encoding="utf-8")
REPO = "https://github.com/jeeninub/QueryPilot-AI"

STYLES = """<style>
.block-container { max-width: 68rem; padding-top: 4rem; padding-bottom: 3rem; }
::selection { background: #FFC83D; color: #12211B; }
input { caret-color: #0A6B4F; }
a:focus-visible, button:focus-visible, summary:focus-visible {
  outline: 3px solid #FFC83D !important; outline-offset: 2px; }
.qp-bar { display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.qp-brand { display: flex; align-items: center; gap: .6rem; font-weight: 700; font-size: 1.1rem; }
.qp-brand img { width: 2.1rem; height: 2.1rem; }
.qp-bar a, .qp-foot a { color: #0A6B4F; text-underline-offset: .2em; }
.qp-answer { font-family: 'Bricolage Grotesque', sans-serif; font-weight: 700;
  font-size: clamp(2rem, 6vw, 3.25rem); line-height: 1.1; letter-spacing: -.02em;
  font-variant-numeric: tabular-nums; overflow-wrap: anywhere; margin: 0; }
.qp-answer mark { background: #FFC83D; color: inherit; padding: 0 .18em; border-radius: 4px;
  box-decoration-break: clone; -webkit-box-decoration-break: clone; }
.qp-answer.qp-plain { font-size: 1.35rem; letter-spacing: 0; }
.qp-wall { width: 100%; border-collapse: collapse; table-layout: fixed;
  font-variant-numeric: tabular-nums; }
.qp-wall th, .qp-wall td { border: 0; border-bottom: 1px solid #C9D6D0; padding: .8rem .25rem;
  text-align: center; }
.qp-wall thead th { padding: .4rem .25rem; font-weight: 600; }
.qp-wall th[scope=row] { text-align: left; font-weight: 700; width: 26%; }
.qp-wall img { display: block; width: min(4.5rem, 90%); margin: 0 auto .3rem; }
.qp-wall td { font-weight: 600; }
.qp-foot { border-top: 1px solid #C9D6D0; padding-top: 1rem; font-size: .92rem; max-width: 70ch; }
</style>"""

SHIRT_FILL = {"Red": "#D2372C", "Blue": "#2459B8", "Black": "#1B1F1D", "White": "#FFFFFF"}


def header() -> str:
    return (
        f'<div class="qp-bar"><div class="qp-brand">{_image(LOGO)}<span>QueryPilot</span></div>'
        f'<a href="{REPO}" target="_blank" rel="noopener">Code on GitHub</a></div>'
    )


def answer_line(text: str, is_value: bool) -> str:
    if is_value:
        return f'<p class="qp-answer"><mark>{escape(text)}</mark></p>'
    return f'<p class="qp-answer qp-plain">{escape(text)}</p>'


def column_names(columns: list[str]) -> list[str]:
    """Readable, unique headers. SQL allows SUM(a * b) and repeats; a table should not."""
    names: list[str] = []
    for column in columns:
        base = "result" if "(" in column else column.replace("_", " ")
        name, n = base, 2
        while name in names:
            name, n = f"{base} {n}", n + 1
        names.append(name)
    return names


def stock_wall(rows: list[tuple[str, str, int]]) -> str:
    """One drawn shirt per brand and color, with the units in stock under it."""
    units = {(brand, color): count for brand, color, count in rows}
    brands = sorted({brand for brand, _ in units})
    head = "".join(f'<th scope="col">{color}</th>' for color in SHIRT_FILL)
    body = "".join(
        f'<tr><th scope="row">{escape(brand)}</th>'
        + "".join(
            f"<td>{_shirt(fill)}{units.get((brand, color), 0)}</td>"
            for color, fill in SHIRT_FILL.items()
        )
        + "</tr>"
        for brand in brands
    )
    return (
        '<table class="qp-wall"><thead><tr><th scope="col" style="text-align:left">Brand</th>'
        f"{head}</tr></thead><tbody>{body}</tbody></table>"
    )


def _shirt(fill: str) -> str:
    return _image(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><path fill="{fill}" '
        'stroke="#12211B" stroke-width="1.2" stroke-linejoin="round" d="M16 5 3 13l5 10 5-2.5V43'
        'h22V20.5l5 2.5 5-10-13-8c-1.5 3.5-4.5 5-8 5s-6.5-1.5-8-5Z"/></svg>'
    )


def _image(svg: str) -> str:
    """st.html removes inline <svg>, so drawings go in as images."""
    return f'<img alt="" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}">'


def footer() -> str:
    return (
        '<div class="qp-foot">Your question and the table structure are sent to Google\'s Gemini '
        "API, so please do not type anything private. The database holds made-up demo data and "
        f'can only be read. Built by Sujal Jain. <a href="{REPO}#safety" target="_blank" '
        'rel="noopener">How the safety checks work</a></div>'
    )
