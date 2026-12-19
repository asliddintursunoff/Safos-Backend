"""
Receipt printing.

The bot used to put the whole receipt into the "🖨 Print" button url. For long orders
that url is bigger than Telegram allows ("Reply markup is too long"). Now the bot uses
a short signed link to this service instead.

This service serves the print page itself. It used to redirect to a page on GitHub Pages
with the receipt in the url, but GitHub answers "414 URI Too Long" above ~8000 characters
(about 10 products), and that page crashed on any "%" in the text. Here the receipt is
inside the page, so its size and content do not matter. The page hands the same data to
the RawBT app (rawbt://) as before, so the printed result does not change.
"""
import hashlib
import hmac
import json
from datetime import datetime
from typing import Optional

from app.core.config import settings

# __RECEIPT__ is replaced with the receipt as a JSON string
PRINT_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="uz">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Order Print</title>
  <style>
    body { font-family: sans-serif; margin: 16px; text-align: center; }
    #print { display: block; padding: 18px; border-radius: 10px; background: #1a73e8;
             color: #fff; font-size: 20px; text-decoration: none; }
  </style>
</head>
<body>
<a id="print" href="#">🖨 Chop etish</a>
<p>Chop etish o'zi boshlanmasa, tugmani bosing. Telefonda RawBT ilovasi o'rnatilgan bo'lishi kerak.</p>
<script>
const receipt = __RECEIPT__;
const pad = (n) => n.toString().padStart(2, "0");
const now = new Date();
const formatted = pad(now.getDate()) + "-" + pad(now.getMonth() + 1) + "-" + now.getFullYear() +
  " " + pad(now.getHours()) + ":" + pad(now.getMinutes());

// Insert after "Olingan vaqt" line
const text = receipt.replace(/(Olingan vaqt.*\n)/i, (line) => line + "Topshirilgan: " + formatted + "\n");

const url = "rawbt://" + encodeURIComponent(text);
// the browser may block opening an app without a tap, then the button is used
document.getElementById("print").href = url;
window.location.href = url;
</script>
</body>
</html>
"""


def _secret() -> bytes:
    raw = settings.PRINT_SECRET or ("print:" + settings.DATABASE_URL)
    return hashlib.sha256(raw.encode()).digest()


def sign_order_id(order_id: int) -> str:
    return hmac.new(_secret(), f"order:{order_id}".encode(), hashlib.sha256).hexdigest()[:24]


def verify_order_signature(order_id: int, token: str) -> bool:
    return hmac.compare_digest(sign_order_id(order_id), token or "")


def public_base_url() -> Optional[str]:
    if settings.PUBLIC_URL:
        return settings.PUBLIC_URL.rstrip("/")
    if settings.RAILWAY_PUBLIC_DOMAIN:
        return f"https://{settings.RAILWAY_PUBLIC_DOMAIN}"
    return None


def signed_print_url(order_id: int) -> Optional[str]:
    """Print link; only the path ("/print/orders/...") when the public address is not
    configured, the bot then adds the backend address it already uses (API_URL)."""
    if order_id is None:
        return None
    return f"{public_base_url() or ''}/print/orders/{order_id}?t={sign_order_id(order_id)}"


def _fmt_dt(value) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.strftime("%d-%m-%Y %H:%M")


def build_receipt_text(order) -> str:
    """Same layout as formatter/printer_check.py in the bot."""
    ESC = "\x1B"
    GS = "\x1D"

    bold_on = ESC + "E" + "\x01"
    bold_off = ESC + "E" + "\x00"
    center = ESC + "a" + "\x01"
    left = ESC + "a" + "\x00"
    big_on = GS + "!" + "\x33"
    big_off = GS + "!" + "\x00"

    line_width = 48
    sep_line = "█" * line_width

    name_w = 16
    price_w = 10
    qty_w = 12
    sum_w = 10

    lines = []

    lines.append(center + bold_on + big_on + "SAFOS\n" + big_off + bold_off)
    lines.append(center + "Sof mahsulot\n")
    lines.append(sep_line + "\n")

    agent = order.agent
    if agent:
        agent_name = f"{agent.first_name or ''} {agent.last_name or ''}".strip()
        lines.append(left + bold_on + "Agent: " + bold_off + f"{agent_name}\n")

    dostavchik = order.dostavchik
    if dostavchik:
        d_name = f"{dostavchik.first_name or ''} {dostavchik.last_name or ''}".strip()
        lines.append(bold_on + "Dostavchik: " + bold_off + f"{d_name}\n")

    lines.append("\n")

    for_who = order.for_who if order.for_who is not None else "Noma’lum"
    lines.append(bold_on + "Buyurtma egasi: " + bold_off + f"{for_who}\n")

    if order.order_date:
        lines.append(bold_on + "Olingan vaqt: " + bold_off + f"{_fmt_dt(order.order_date)}\n")

    if order.delivered_date:
        lines.append(bold_on + "Yetkazilgan: " + bold_off + f"{_fmt_dt(order.delivered_date)}\n")

    lines.append(sep_line + "\n")

    lines.append(
        bold_on +
        f"{'Nomi':<{name_w}}{'Narx':<{price_w}}{'Soni':<{qty_w}}{'Summa':>{sum_w}}\n" +
        bold_off
    )
    lines.append(sep_line + "\n")

    total = 0
    for item in order.items:
        if not item.product:
            continue
        product_name = (item.product.name or "")[:name_w]
        price = int(item.product.price or 0)
        qty = int(item.quantity or 0)
        unit = item.product.unit
        unit = getattr(unit, "value", unit)
        line_total = qty * price
        total += line_total

        price_str = f"{price:,}"
        qty_str = f"{qty:,} {unit}"
        total_str = f"{line_total:,}"

        lines.append(
            f"{product_name:<{name_w}}{price_str:<{price_w}}{qty_str:<{qty_w}}{total_str:>{sum_w}}\n"
        )
        lines.append(sep_line + "\n")

    total_str = f"{total:,}"
    lines.append(bold_on + f"{'Jami:':<{name_w+price_w+qty_w}}{total_str:>{sum_w}}\n" + bold_off)

    lines.append("\n")
    lines.append("\n")
    sign_line = "IMZO:  "
    lines.append(sign_line + "\n")
    lines.append("       " + "█" * (line_width - len(sign_line)))

    lines.append(center + bold_on + "Rahmat! Yana kutib qolamiz!\n" + bold_off)
    lines.append(center + "\n\n\n")

    return "".join(lines)


def build_print_page(order) -> str:
    # json.dumps escapes control and non-ascii characters; "<" is escaped so that a name
    # like "</script>" can not break out of the script
    receipt = json.dumps(build_receipt_text(order)).replace("<", "\\u003c")
    return PRINT_PAGE_HTML.replace("__RECEIPT__", receipt)

