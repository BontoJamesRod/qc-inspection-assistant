"""Make the layout test PDFs: tables, two columns, bullets. All content is made up.

    python eval/layouts/make.py       (Windows, prints with the Edge browser)

dev_* are for building, test_* are held back until the end.
"""
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
STYLE = "@page{size:A4;margin:18mm} body{font:11pt Arial;line-height:1.35} table{border-collapse:collapse;width:100%} " \
        "td,th{padding:5px 8px;text-align:left;vertical-align:top} "
GRID = "td,th{border:1px solid #333} "


def table(rows: list[str], header: bool = True, cls: str = "") -> str:
    out = []
    for i, row in enumerate(rows):
        tag = "th" if header and i == 0 else "td"
        out.append("<tr>" + "".join(f"<{tag}>{c.strip()}</{tag}>" for c in row.split("|")) + "</tr>")
    return f"<table class='{cls}'>" + "".join(out) + "</table>"


def placed(items: list[tuple]) -> str:
    """Text at fixed places, written to the file in the order given (some programs save PDFs like this)."""
    return "".join(f"<div style='position:absolute;white-space:nowrap;left:{x}px;top:{y}px'>{t}</div>" for x, y, t in items)


def across(left: list[str], right: list[str], top: int) -> list[tuple]:
    """Two columns saved line by line across the page."""
    out = []
    for i in range(max(len(left), len(right))):
        out += [(x, top + 21 * i, col[i]) for x, col in ((0, left), (345, right)) if i < len(col)]
    return out


def down(columns: list[list[str]], top: int, widths: list[int]) -> list[tuple]:
    """A table saved column by column."""
    return [(sum(widths[:c]), top + 28 * r, f"<b>{t}</b>" if r == 0 else t)
            for c, col in enumerate(columns) for r, t in enumerate(col)]


DOCS = {
    "dev_fabric_limits": (GRID, "<h2>Fabric flaw limits by garment zone</h2><p>Zone A is the front, zone B the back, zone C the inside.</p>" + table([
        "Flaw|Zone A|Zone B|Zone C", "Pulled yarn|3 mm|8 mm|15 mm", "Oil stain|Not allowed|2 mm|6 mm",
        "Colour streak that can be seen on the collar, the cuffs or the front panel in normal daylight|5 mm|12 mm|25 mm",
        "Crease mark|10 mm|30 mm|No limit"])),
    "dev_toy_tests": ("", "<h2>Toy test plan</h2><p>Every test below is done on units taken from finished cartons.</p>" + table([
        "Test|Units|Setting|Passes when", "Torque test|4|0.45 Nm for 10 seconds|No part comes off",
        "Bite test|6|50 N|No crack longer than 2 mm", "Battery cover|8|Opened by hand, without a tool|The cover stays closed",
        "Sound level|3|Measured at 25 cm|85 dB or lower"])),
    "dev_warehouse_guide": (".c{column-count:2;column-gap:26px;text-align:justify}", """<h2>Warehouse receiving guide</h2><div class=c>
<p>Pallets are unloaded at dock 4 between 07:00 and 15:00. Drivers who arrive later wait until the next morning, unless the shift leader agrees by phone. Each pallet is weighed before it leaves the dock, and the weight is written on the yellow card.</p>
<p>Pallets above 850 kg are split into two before they are stored. Stacks may not be higher than three pallets. Chemicals are never stacked and are kept in the cage next to dock 9.</p>
<p>Damaged pallets go to the quarantine area. The supplier is told within 24 hours, with at least four photos: one of each side. A pallet stays in quarantine for at most 14 days, then the buyer decides what happens to it.</p>
<p>Temperature in the main hall is checked twice a day and must stay between 12 and 26 degrees Celsius. When the reading is outside this range, the shift leader opens a report and moves glue and tape to the cooled room.</p></div>"""),
    "dev_supplier_sheet": (GRID, "<h2>Supplier sheet: Harbor Textiles (fictional)</h2>" + table([
        "<b>Main contact</b>|Quality manager on duty", "<b>Lead time</b>|35 days after the sample is approved",
        "<b>Smallest order</b>|600 pieces per colour", "<b>Audit result</b>|B, valid until March 2027"], False)
        + "<h3>Colour checks</h3><table><tr><th>Fabric</th><th>Check</th><th>Lowest grade</th></tr>"
        "<tr><td rowspan=2>Cotton</td><td>Washing</td><td>Grade 4</td></tr><tr><td>Rubbing</td><td>Grade 3</td></tr>"
        "<tr><td rowspan=2>Polyester</td><td>Washing</td><td>Grade 4.5</td></tr><tr><td>Rubbing</td><td>Grade 3.5</td></tr></table>"),
    "dev_bullets": ("", """<h2>Shoe inspection notes</h2><h3>Glue marks</h3><ul><li>Glue marks longer than 5 mm are a major defect.</li>
<li>Glue marks of 5 mm or less are a minor defect.</li><li>Glue marks under the insole are ignored.</li></ul>
<h3>Laces</h3><ul><li>Both laces must have the same length. A difference above 2 cm is a minor defect.</li><li>A missing lace is a major defect.</li></ul>
<h3>Soles</h3><ul><li>A sole that opens at the toe is a major defect.<ul><li>On children's shoes it is a critical defect.</li></ul></li>
<li>Bend the sole 30 times before checking.</li></ul>"""),
    "dev_file_order": ("", placed([(0, 0, "<b>LAMP INSPECTION CARD</b>")] + across(
        ["Desk lamps are switched on for 45", "minutes. The base may not get warmer", "than 40 degrees Celsius. A lamp that", "flickers is a major defect.", "The arm is moved up and down 200", "times and must stay in place."],
        ["Floor lamps are switched on for 90", "minutes. They must not fall over when", "tilted by 6 degrees. A lamp that falls", "over is a critical defect.", "The cable must be at least 180 cm", "long, measured from the base."], 50)
        + down([["Bulb", "Small", "Medium", "Large"], ["Highest power", "7 W", "11 W", "18 W"], ["Units checked", "5", "9", "12"]], 230, [180, 200, 160]))),

    "test_glass_limits": ("tr:nth-child(even) td{background:#e4e9f2} th{background:#27406b;color:#fff}", "<h2>Glassware limits per product line</h2>" + table([
        "Fault|Wine glass|Water glass|Bowl|Vase", "Bubble|0.5 mm|0.8 mm|1.5 mm|2 mm", "Scratch|4 mm|7 mm|11 mm|20 mm",
        "Chip on the rim|Never allowed|Never allowed|0.3 mm|0.6 mm", "Lean to one side|1.2 mm|1.8 mm|2.5 mm|3.5 mm"])),
    "test_bag_tests": ("tr{border-bottom:1px solid #888}", "<h2>Bag strength tests</h2>" + table([
        "Part|Load|How it is tested|Fails when", "Handle|25 kg|Hung from a hook for 60 minutes and then lifted 500 times by the machine|The seam opens more than 3 mm",
        "Shoulder strap|18 kg|Pulled for 30 minutes|The buckle slips", "Zipper|8 kg|Opened and closed 300 times with the bag full|A tooth is missing",
        "Wheel|12 kg|Rolled for 5 km on a rough belt|It no longer turns"])),
    "test_lab_guide": (".c{column-count:2;column-gap:22px} .c table{font-size:9pt} .c td,.c th{border:1px solid #555}", """<h2>Sample room guide</h2><p>This page is for everyone who hands in samples for testing, including suppliers.</p><div class=c>
<p>Samples are handed in at counter 2 before 11:00. Each one needs a green label with the order number and the name of the factory. Samples without a label are kept for 5 days and then thrown away.</p>
<p>Fabric rests for 16 hours before it is tested, because damp fabric gives wrong results. The room is kept at 21 degrees Celsius.</p>"""
        + table(["Sample|Size needed", "Knitted fabric|40 x 40 cm", "Woven fabric|30 x 60 cm", "Leather|15 x 20 cm"]) +
        """<p>Urgent samples cost double and are ready in 2 working days. All others take 7 working days. Only the lab manager can mark a sample as urgent.</p>
<p>Results are sent by email. A failed sample can be tested again once, with new material from the same roll. The second result is final and is kept for 6 years in the archive.</p></div>"""),
    "test_furniture_sheet": (GRID, "<h2>Chair and table sheet</h2>" + table([
        "Wood type|Solid beech", "Finish|Two layers of water-based lacquer", "Highest moisture|9%", "Spare screws in the bag|3"], False)
        + "<h3>Load tests</h3><table><tr><th>Product</th><th>Where</th><th>Load</th><th>Repeats</th></tr>"
        "<tr><td rowspan=2>Chair</td><td>Seat</td><td>130 kg</td><td>1,000</td></tr><tr><td>Back</td><td>45 kg</td><td>700</td></tr>"
        "<tr><td rowspan=2>Table</td><td>Middle</td><td>75 kg</td><td>400</td></tr><tr><td>Corner</td><td>50 kg</td><td>250</td></tr></table>"),
    "test_bullets": ("li{margin:3px 0}", """<h2>Helmet inspection notes</h2><h3>Shell</h3><ul><li>A crack of any length is a critical defect.</li>
<li>Paint scratches longer than 20 mm are a major defect.</li><li>Paint scratches of 20 mm or less are a minor defect.</li></ul>
<h3>Chin strap</h3><ul><li>The strap must hold 50 kg for 2 minutes.</li><li>A twisted strap is a minor defect, but a strap that slips is a critical defect.</li></ul>
<h3>Padding</h3><ul><li>Loose padding is a major defect.</li><li>Padding in the wrong colour is a minor defect.<ul><li>For the racing model it is a major defect.</li></ul></li></ul>"""),
    "test_file_order": ("", placed([(0, 0, "<b>UMBRELLA AND RAINCOAT CARD</b>")] + across(
        ["Umbrellas are opened and closed 60", "times. The frame must survive wind of", "50 km per hour for 4 minutes. A bent", "rib is a major defect.", "A sharp tip is a critical defect on", "every model, not only for children."],
        ["Raincoats are sprayed with water for", "35 minutes. No more than 2 grams may", "get inside. A leaking seam is a major", "defect.", "Missing reflective tape is a minor", "defect, except on school models."], 50)
        + down([["Size", "Child", "Regular", "Golf"], ["Ribs", "6", "8", "16"], ["Highest weight", "280 g", "420 g", "750 g"]], 230, [180, 200, 160]))),
    "test_long_table": (GRID + "thead{display:table-row-group}", "<h2>Kitchen tool limits</h2>" + table(
        ["Tool|Pull force|Wash cycles|Pieces checked"] + [f"{t}|{30 + 7 * i} N|{100 + 15 * i}|{4 + i}" for i, t in enumerate(
            "Spatula,Ladle,Whisk,Peeler,Grater,Masher,Tongs,Skimmer,Corer,Zester,Sieve,Funnel,Brush,Scoop,Pizza wheel,Can opener,Rolling pin,Cutting board,Salad spinner,Measuring cup,Mixing bowl,Colander,Baking tray,Cake ring,Cookie press,Egg slicer,Garlic press,Lemon squeezer,Nutcracker,Pastry bag,Pepper mill,Potato ricer".split(","))])),
}

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, (css, body) in DOCS.items():
            page = Path(tmp) / f"{name}.html"
            page.write_text(f"<!DOCTYPE html><meta charset=utf-8><style>{STYLE}{css}</style><div style='position:relative'>{body}</div>", encoding="utf-8")
            subprocess.run([EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp}/edge", "--no-pdf-header-footer",
                            f"--print-to-pdf={HERE / (name + '.pdf')}", page.as_uri()], check=True, capture_output=True, timeout=60)
            print(name)
