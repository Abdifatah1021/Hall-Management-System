import calendar
from datetime import date
import qrcode
import qrcode.image.svg
#it draws the QR code as SVG, which is smaller than PNG.

def add_months(d, months):
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)
def format_rm(sen):

    return f"RM {sen / 100:,.2f}"

def qr_svg(text):
    # Turns any text (our check-in link) into a QR code, as SVG code we can put straight into the page.
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10)
    return image.to_string(encoding="unicode")