"""Render docs/*.fa.md to standalone RTL HTML (opened from the Start-menu shortcuts).
Usage: python packaging/render_docs.py   (needs: pip install markdown)"""
from pathlib import Path

import markdown

DOCS = Path(__file__).resolve().parent.parent / "docs"
TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>{title}</title>
<style>
@font-face{{font-family:Vazirmatn;src:url('../vendor/fonts/Vazirmatn-Regular.woff2') format('woff2');font-weight:400}}
@font-face{{font-family:Vazirmatn;src:url('../vendor/fonts/Vazirmatn-Bold.woff2') format('woff2');font-weight:700}}
body{{font-family:Vazirmatn,Tahoma,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.9;color:#1e293b}}
h1,h2{{color:#4338ca}} table{{border-collapse:collapse;width:100%}} td,th{{border:1px solid #cbd5e1;padding:.4rem .6rem}}
th{{background:#eef2ff}} code,pre{{direction:ltr;unicode-bidi:embed;background:#f1f5f9;border-radius:4px;padding:.1rem .3rem}}
pre{{padding:.8rem;overflow:auto;text-align:left}} blockquote{{border-right:4px solid #6366f1;margin:0;padding:.2rem 1rem;background:#f8fafc}}
</style></head><body>
{body}
</body></html>
"""

for md_file in sorted(DOCS.glob("*.md")):
    text = md_file.read_text(encoding="utf-8")
    title = text.splitlines()[0].lstrip("# ").strip() if text else md_file.stem
    body = markdown.markdown(text, extensions=["tables", "fenced_code"])
    out = md_file.with_suffix(".html")
    out.write_text(TEMPLATE.format(title=title, body=body), encoding="utf-8")
    print("wrote", out.relative_to(DOCS.parent))
