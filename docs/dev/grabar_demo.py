"""Graba el video de la demo (webm) con Playwright: cursor visible y tecleo lento.

No es dependencia del proyecto: instalalo aparte (`pip install playwright`, usa el Chrome
instalado y `playwright install ffmpeg` para codificar). Con la web en marcha:
`python docs/dev/grabar_demo.py salidas/video/demo.webm`. Usa el modelo de verdad: gasta peticiones.
"""

import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:7860/"
OUT = Path(sys.argv[1])
W, H = 1366, 800
PROMPT = (
    "Hola, tengo una Kawasaki Z650 con 12000 km. Quiero hacerle la revisión y además "
    "hace ruido al frenar y la palanca va un poco blanda."
)
AJENA = "¿Podéis pintarme el depósito de mi coche y cambiarle el aceite?"

CURSOR_JS = """
(() => {
  const mk = () => {
    if (document.getElementById('fake-cursor')) return;
    const c = document.createElement('div'); c.id = 'fake-cursor';
    c.style.cssText = 'position:fixed;left:-50px;top:-50px;width:26px;height:26px;z-index:2147483647;pointer-events:none;transition:transform .08s;';
    c.innerHTML = '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M3 2l7 19 2.6-7.4L20 11z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.appendChild(c);
    addEventListener('mousemove', e => { c.style.left = e.clientX - 3 + 'px'; c.style.top = e.clientY - 2 + 'px'; }, true);
    addEventListener('mousedown', e => {
      c.style.transform = 'scale(.82)';
      const r = document.createElement('div');
      r.style.cssText = `position:fixed;left:${e.clientX-20}px;top:${e.clientY-20}px;width:40px;height:40px;border-radius:50%;border:3px solid #ea580c;z-index:2147483646;pointer-events:none;transition:all .5s ease-out;opacity:.9`;
      document.documentElement.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
      setTimeout(() => r.remove(), 600);
    }, true);
    addEventListener('mouseup', () => { c.style.transform = 'scale(1)'; }, true);
  };
  if (document.readyState !== 'loading') mk(); else addEventListener('DOMContentLoaded', mk);
})();
"""

pos = {"x": 80.0, "y": 80.0}


def mover(page, x, y, ms=700):
    x0, y0 = pos["x"], pos["y"]
    pasos = max(12, int(ms / 16))
    for i in range(1, pasos + 1):
        t = i / pasos
        e = t * t * (3 - 2 * t)
        page.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e)
        page.wait_for_timeout(16)
    pos["x"], pos["y"] = x, y


def centro(loc):
    loc.scroll_into_view_if_needed()
    b = loc.bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def clic(page, loc, ms=700):
    x, y = centro(loc)
    mover(page, x, y, ms)
    page.wait_for_timeout(200)
    page.mouse.down()
    page.wait_for_timeout(90)
    page.mouse.up()
    page.wait_for_timeout(350)


def escribir(page, texto, retardo=75):
    for ch in texto:
        page.keyboard.type(ch)
        page.wait_for_timeout(retardo + (120 if ch in ",.?" else 0))


def desplazar(page, dy, pasos=24, pausa=30):
    for _ in range(pasos):
        page.mouse.wheel(0, dy / pasos)
        page.wait_for_timeout(pausa)


def main():
    tmp = OUT.parent / "_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with sync_playwright() as p:
        br = p.chromium.launch(channel="chrome", headless=True)
        ctx = br.new_context(
            viewport={"width": W, "height": H},
            record_video_dir=str(tmp),
            record_video_size={"width": W, "height": H},
            locale="es-ES",
        )
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        page.goto(URL)
        page.wait_for_selector("#enviar")
        page.wait_for_timeout(2500)
        mover(page, 700, 300, 900)
        page.wait_for_timeout(1500)

        # 1. Peticion compleja del cliente
        caja = page.locator("textarea[placeholder^='Por ejemplo']")
        clic(page, caja)
        escribir(page, PROMPT)
        page.wait_for_timeout(900)
        clic(page, page.locator("#enviar"))
        page.wait_for_selector(
            ':text("Preparando el presupuesto"), .tarjeta .totales', timeout=60000
        )
        page.wait_for_timeout(2500)
        fin = time.time() + 300
        while time.time() < fin and page.locator(".tarjeta .totales").count() == 0:
            page.wait_for_timeout(1000)
            if (
                page.locator(".message-row, .bot").filter(has_text="No he podido").count()
                or page.locator("text=error inesperado").count()
            ):
                raise SystemExit("La peticion fallo: grabacion abortada")
        if page.locator(".tarjeta .totales").count() == 0:
            raise SystemExit("Sin presupuesto tras 5 minutos")
        page.wait_for_timeout(2500)
        mover(page, 1050, 380, 900)
        page.wait_for_timeout(1800)
        desplazar(page, 330)
        page.wait_for_timeout(2200)
        desplazar(page, -330)
        page.wait_for_timeout(800)

        # 2. Peticion ajena: el asistente la rechaza sin gastar peticiones
        clic(page, page.locator("button", has_text="Empezar una conversación nueva"))
        page.wait_for_timeout(1000)
        clic(page, caja)
        escribir(page, AJENA)
        page.wait_for_timeout(700)
        page.keyboard.press("Enter")
        page.wait_for_timeout(3500)

        # 3. Vista de taller
        clic(page, page.get_by_role("tab", name="Taller"), 900)
        page.wait_for_timeout(2500)
        page.wait_for_selector("#vista-taller .row-odd, #vista-taller .row-even", timeout=15000)
        fila = page.locator(
            "#vista-taller .row-odd, #vista-taller .row-even", has_text="Kawasaki"
        ).first
        clic(page, fila.locator("[role=gridcell]").nth(1), 900)
        page.wait_for_selector(
            "#vista-taller .tarjeta, #vista-taller td:has-text('Filtro')", timeout=8000
        ) if False else None
        page.wait_for_timeout(2500)
        desplazar(page, 420)
        page.wait_for_timeout(2500)
        desplazar(page, 420)
        page.wait_for_timeout(2500)
        if page.get_by_role("button", name="Aprobar").is_disabled():
            raise SystemExit("El borrador no se abrio")
        clic(page, page.get_by_text("Veredicto del evaluador (C1-C6)"), 800)
        page.wait_for_timeout(2500)
        desplazar(page, 300)
        page.wait_for_timeout(1500)
        com = page.get_by_label("Comentario (opcional)")
        clic(page, com)
        escribir(
            page, "Revisado con el manual: coincide con el intervalo de 12000 km. Aprobado.", 55
        )
        page.wait_for_timeout(900)
        clic(page, page.get_by_role("button", name="Aprobar"), 800)
        page.wait_for_timeout(2500)
        desplazar(page, -1400, 30)
        page.wait_for_timeout(2500)
        clic(page, page.locator("#vista-taller label", has_text="Aprobados"), 800)
        page.wait_for_timeout(3500)
        ctx.close()
        br.close()
    vid = next(tmp.glob("*.webm"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(vid), OUT)
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK", OUT)


main()
