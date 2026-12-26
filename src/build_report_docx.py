from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / 'data' / 'processed'
REPORTS = ROOT / 'reports'
FIG = REPORTS / 'figures'
FIG.mkdir(parents=True, exist_ok=True)

# Load reviewed outputs only. No new analytical calculations are introduced here.
city = pd.read_csv(PROC / 'night_economics_by_city.csv')
effects = pd.read_csv(PROC / 'experiment_effects.csv').set_index('metric')
weekly = pd.read_csv(PROC / 'experiment_weekly_trend.csv')
forecast = pd.read_csv(PROC / 'night_demand_forecast_4w.csv')
all_fc = forecast[forecast.scope.eq('All cities')].copy()
summary = pd.read_csv(PROC / 'experiment_summary.csv').set_index('experiment_group')
quality = pd.read_csv(PROC / 'data_quality_summary.csv').set_index('check')['value'].to_dict()

# Figures
plt.figure(figsize=(8.2, 3.6))
city_sorted = city.sort_values('contribution_margin_per_delivered_order_inr')
plt.barh(city_sorted['city'], city_sorted['contribution_margin_per_delivered_order_inr'])
plt.axvline(0, linewidth=1)
plt.xlabel('Contribution margin per delivered night order (INR)')
plt.title('Night contribution margin is negative in every city')
plt.tight_layout()
city_fig = FIG / 'city_cm_per_order.png'
plt.savefig(city_fig, dpi=180, bbox_inches='tight')
plt.close()

# Experiment effect charts, split by unit (not combined on one incomparable axis).
exp_figs = {}
for metric, title, unit_scale, unit_label, fmt in [
    ('Night successful conversion', 'Night conversion: no significant lift', 100, 'Percentage points', 'pp'),
    ('Night delivered orders per assigned user', 'Night order frequency: significant increase', 1, 'Orders per assigned user', 'orders'),
    ('Contribution margin per assigned user', 'Contribution margin: treatment reduces value', 1, 'INR per assigned customer', 'INR'),
]:
    row = effects.loc[metric]
    point = float(row['treatment_minus_control']) * unit_scale
    lo = float(row['ci95_low']) * unit_scale
    hi = float(row['ci95_high']) * unit_scale
    plt.figure(figsize=(6.3, 2.15))
    plt.errorbar([point], [0], xerr=[[point-lo], [hi-point]], fmt='o', capsize=5, markersize=6)
    plt.axvline(0, color='black', linewidth=1, alpha=.65)
    plt.yticks([])
    plt.xlabel(unit_label)
    plt.title(title)
    plt.tight_layout()
    path = FIG / f'exp_{fmt}.png'
    plt.savefig(path, dpi=180, bbox_inches='tight')
    plt.close()
    exp_figs[fmt] = path

plt.figure(figsize=(8.2, 3.3))
plt.plot(weekly['week'], weekly['lift_pct'], marker='o')
plt.axhline(0, color='black', linewidth=1, alpha=.7)
plt.xticks(weekly['week'])
plt.xlabel('Experiment week')
plt.ylabel('Treatment lift in night orders per assigned user (%)')
plt.title('Free-delivery frequency lift fades by week 8')
plt.tight_layout()
novelty_fig = FIG / 'weekly_novelty_lift.png'
plt.savefig(novelty_fig, dpi=180, bbox_inches='tight')
plt.close()

plt.figure(figsize=(8.2, 3.3))
plt.plot(all_fc['date'], all_fc['forecast_orders'], label='Expected orders')
plt.fill_between(all_fc['date'], all_fc['prediction_interval95_low'], all_fc['prediction_interval95_high'], alpha=.18, label='95% prediction interval')
plt.xticks(rotation=30, ha='right')
plt.ylabel('Delivered night orders per day')
plt.title('Exploratory four-week Night Owl demand forecast')
plt.legend(frameon=False)
plt.tight_layout()
forecast_fig = FIG / 'night_demand_forecast.png'
plt.savefig(forecast_fig, dpi=180, bbox_inches='tight')
plt.close()

# DOCX helpers
NAVY = '18324B'
TEAL = '147D82'
PALE = 'EAF2F5'
LIGHT = 'F3F6F8'
AMBER = 'F4B942'
DARK = '243746'
MUTED = '607482'
RED = 'A33D3D'
GREEN = '2F7D55'

def set_cell_shading(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd')
        tcPr.append(shd)
    shd.set(qn('w:fill'), fill)

def set_cell_margins(cell, top=80, start=100, bottom=80, end=100):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcMar = tcPr.first_child_found_in('w:tcMar')
    if tcMar is None:
        tcMar = OxmlElement('w:tcMar')
        tcPr.append(tcMar)
    for m, v in [('top', top), ('start', start), ('bottom', bottom), ('end', end)]:
        node = tcMar.find(qn(f'w:{m}'))
        if node is None:
            node = OxmlElement(f'w:{m}')
            tcMar.append(node)
        node.set(qn('w:w'), str(v))
        node.set(qn('w:type'), 'dxa')

def set_repeat_table_header(row):
    trPr = row._tr.get_or_add_trPr()
    tblHeader = OxmlElement('w:tblHeader')
    tblHeader.set(qn('w:val'), 'true')
    trPr.append(tblHeader)

def set_cell_text(cell, text, bold=False, color=DARK, size=8.5):
    cell.text = ''
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(str(text))
    r.bold = bold
    r.font.name = 'Aptos'
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor.from_string(color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    set_cell_margins(cell)

def add_table(doc, headers, rows, widths=None, font_size=8.5):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = 'Table Grid'
    table.autofit = False
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for i, h in enumerate(headers):
        set_cell_text(hdr.cells[i], h, bold=True, color='FFFFFF', size=font_size)
        set_cell_shading(hdr.cells[i], NAVY)
        if widths:
            hdr.cells[i].width = Inches(widths[i])
    for ri, row in enumerate(rows):
        cells = table.add_row().cells
        for i, val in enumerate(row):
            set_cell_text(cells[i], val, size=font_size)
            if ri % 2 == 1:
                set_cell_shading(cells[i], LIGHT)
            if widths:
                cells[i].width = Inches(widths[i])
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table

def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f'Heading {level}')
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    return p

def add_bullet(doc, text, style='List Bullet'):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(3)
    p.add_run(text)
    return p

def add_caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(5)
    r = p.add_run(text)
    r.italic = True
    r.font.size = Pt(8)
    r.font.color.rgb = RGBColor.from_string(MUTED)

def add_callout(doc, text, fill=PALE, accent=TEAL, size=10):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.cell(0, 0)
    set_cell_shading(cell, fill)
    set_cell_margins(cell, top=150, start=180, bottom=150, end=180)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor.from_string(accent)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)

def add_picture(doc, path, width=6.6):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(width))
    p.paragraph_format.space_after = Pt(1)

# Create document
doc = Document()
sec = doc.sections[0]
sec.top_margin = Inches(.62)
sec.bottom_margin = Inches(.58)
sec.left_margin = Inches(.68)
sec.right_margin = Inches(.68)
sec.header_distance = Inches(.28)
sec.footer_distance = Inches(.28)

styles = doc.styles
styles['Normal'].font.name = 'Aptos'
styles['Normal'].font.size = Pt(9.2)
styles['Normal'].font.color.rgb = RGBColor.from_string(DARK)
styles['Normal'].paragraph_format.space_after = Pt(5)
styles['Normal'].paragraph_format.line_spacing = 1.04
for nm, size, color in [('Title', 32, NAVY), ('Heading 1', 19, NAVY), ('Heading 2', 12.5, TEAL), ('Heading 3', 10.5, NAVY)]:
    st = styles[nm]
    st.font.name = 'Aptos Display' if nm in ('Title','Heading 1') else 'Aptos'
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor.from_string(color)
    st.paragraph_format.space_before = Pt(7 if nm != 'Title' else 0)
    st.paragraph_format.space_after = Pt(5)

# Header
header = sec.header.paragraphs[0]
header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
rr = header.add_run('ZIPPTO NIGHT OWL   /   INDIA AI OPEN - ROUND 2')
rr.font.name = 'Aptos'
rr.font.size = Pt(7.5)
rr.font.bold = True
rr.font.color.rgb = RGBColor.from_string(MUTED)

# Footer with page number field
footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
fr = footer.add_run('PRELIMINARY ANALYSIS  •  21 DEC 2026  •  ')
fr.font.size = Pt(7.5)
fr.font.color.rgb = RGBColor.from_string(MUTED)
fld = OxmlElement('w:fldSimple')
fld.set(qn('w:instr'), 'PAGE')
footer._p.append(fld)

# PAGE 1: Executive summary
p = doc.add_paragraph()
p.paragraph_format.space_before = Pt(24)
r = p.add_run('ZIPPTO')
r.bold = True; r.font.size = Pt(11); r.font.color.rgb = RGBColor.from_string(TEAL)
p = doc.add_paragraph(style='Title')
p.add_run('Night Owl')
p = doc.add_paragraph()
r = p.add_run('Night-time unit economics & free-delivery experiment')
r.font.size = Pt(16); r.font.color.rgb = RGBColor.from_string(MUTED)
p = doc.add_paragraph()
r = p.add_run('Decision report  |  Data period: 28 Sep–22 Nov 2026  |  Prepared: 21 Dec 2026')
r.font.size = Pt(8.5); r.font.color.rgb = RGBColor.from_string(MUTED)
add_callout(doc, 'PRELIMINARY - M3 IS NOT COMPLETE: The exact 12 official business questions were not included in the supplied brief text or dataset ZIP.', fill='FFF3D6', accent='8B5A00', size=9.2)
add_heading(doc, 'Executive summary', 1)
doc.add_paragraph(
    'Do not scale the current 00:00–04:00 delivery model or blanket free-delivery offer unchanged. '
    'Night operations create positive variable contribution before fixed store costs, but current order density '
    'does not cover the ₹2,300 per enabled store-night. Total Night Owl contribution margin is -₹694,984 '
    '(-₹23.68 per delivered night order) over 56 days.'
)
doc.add_paragraph(
    'Free delivery increases night orders by 0.0966 and all-hour orders by 0.1292 per assigned customer, but does not '
    'create a statistically significant night or all-order conversion lift, nor an AOV lift. Night variable contribution '
    'falls by ₹12.29 per assigned customer before fixed store costs; fully allocated night contribution margin falls by ₹18.99. '
    'The frequency lift declines to effectively zero by week 8.'
)
add_heading(doc, 'Decision at a glance', 2)
add_table(doc, ['Measure', 'Observed result', 'What it means'], [
    ('Night contribution margin', '-₹694,984', 'Night service loses money after fixed store-night costs.'),
    ('CM per delivered night order', '-₹23.68', 'Current average order does not cover allocated fixed costs.'),
    ('Night orders / store-night', '32.75', 'Below the estimated 49–50 break-even density.'),
    ('Free-delivery CM effect / user', '-₹18.99', 'Subsidy worsens economics despite more repeat orders.'),
    ('Week-8 frequency lift', '-0.03%; p = 0.994', 'No measurable treatment lift remains by week 8.'),
], widths=[1.65, 1.35, 3.55], font_size=8.5)
add_heading(doc, 'Recommended operating response', 2)
add_bullet(doc, 'Stop the blanket night fee waiver; test a paid or partially subsidized fee with contribution margin per assigned customer as the primary guardrail.')
add_bullet(doc, 'Retain only a tightly controlled high-density pilot. Bengaluru is closest to break-even; Gurugram and Hyderabad require deeper operating-model changes.')
add_bullet(doc, 'Do not interpret higher order frequency as durable habit without the week-by-week decay and margin impact.')

# PAGE 2: M1 Data quality
doc.add_page_break()
add_heading(doc, '1. Data quality and cleaning decisions', 1)
doc.add_paragraph('The archive contains seven files: orders, customers, stores, riders, experiment assignments, hourly rider costs and the cost-sheet JSON. The orders file has 340,249 raw rows and 336,547 unique order IDs before cleaning. No separate items or promotions dimension is present.')
add_table(doc, ['Issue', 'Before', 'Fix / after'], [
    ('Order rows', '340,249', '336,547 unique order IDs after deduplication.'),
    ('Duplicate IDs', '3,702 groups / 7,404 rows', 'Removed 3,702 excess rows after reconciliation.'),
    ('Exact duplicate rows', '1,133', 'Included in duplicate-ID reconciliation.'),
    ('Cross-source duplicate groups', '1,547', 'Keep one canonical row; prefer app when both sources exist.'),
    ('Same-source duplicate groups', '2,155', 'Keep one canonical row after attribute agreement.'),
    ('Duplicate business conflicts', '—', '0 after city/time normalization.'),
    ('City spellings', '13 variants', 'Mapped to Bengaluru, Mumbai, Gurugram, Hyderabad; 0 unmapped.'),
    ('Explicit UTC timestamps', '102,224', 'Parse UTC, convert to IST.'),
    ('Naive timestamps', '238,025', 'Interpret as IST for app source.'),
    ('Test orders', '917 rows / 900 IDs', 'Remove 900 unique test orders after deduplication.'),
    ('Negative GMV', '10,128 raw rows', 'All refunds; retain 10,005 clean refund rows as negative revenue.'),
    ('Final clean records', '—', '335,647 unique non-test orders.'),
], widths=[1.55, 1.55, 3.45], font_size=7.8)
add_heading(doc, 'Timestamp rule matters for the night window', 2)
doc.add_paragraph('Every app row has a naive timestamp; every legacy_pos row has a trailing Z. The pipeline interprets app timestamps as IST and converts legacy_pos timestamps from UTC to IST. Duplicate IDs across the two sources match on the same instant after this conversion. Applying utc=True to every row would shift app timestamps by 5 hours 30 minutes and misclassify orders around midnight.')
add_heading(doc, 'Refund, cancellation and missing-value treatment', 2)
add_bullet(doc, 'Negative-GMV records are REFUNDED. They reverse net revenue but are not counted as delivered orders and do not incur a second rider or packaging charge.')
add_bullet(doc, 'CANCELLED orders are not recognized as sales. Missing delivered_minutes on non-delivered statuses are not imputed.')
add_bullet(doc, 'Refund rows lack original_order_id. Their original purchase hour cannot be reconstructed. The 619 00:00–04:00 refund rows at non-night-enabled stores (-₹47,820.26) are shown separately, not attributed to Night Owl.')

# PAGE 3: M2 economics
doc.add_page_break()
add_heading(doc, '2. Night unit economics', 1)
doc.add_paragraph('The cost sheet specifies net revenue as 22% of GMV after discounts plus delivery-fee revenue. Contribution margin subtracts rider, packaging and allocated night-store costs. Rider cost is assigned by IST hour, packaging costs ₹7 per delivered order, and night store cost is ₹2,300 per enabled store-night.')
add_callout(doc, 'Night Owl CM = ₹3,273,111 net revenue − ₹1,701,894 rider − ₹205,401 packaging − ₹2,060,800 fixed store = -₹694,984.', fill=PALE, accent=NAVY, size=9)
add_table(doc, ['Metric', 'Result'], [
    ('Eligible delivered night orders', '29,343'),
    ('Net revenue after eligible refund adjustments', '₹3,273,110.60'),
    ('Rider cost', '₹1,701,894.00'),
    ('Packaging cost', '₹205,401.00'),
    ('Night-store fixed cost (896 store-nights)', '₹2,060,800.00'),
    ('Variable contribution before fixed store cost', '₹1,365,815.60'),
    ('Contribution margin after store cost', '-₹694,984.40'),
    ('Contribution margin / delivered order', '-₹23.68'),
    ('Average delivered orders / enabled store-night', '32.75'),
], widths=[3.65, 2.9], font_size=8.7)
add_heading(doc, 'City-level economics', 2)
city_rows = []
for _, row in city.iterrows():
    city_rows.append((row['city'], f"{int(row['night_delivered_orders']):,}", f"{row['orders_per_store_night']:.2f}", f"₹{row['contribution_margin_per_delivered_order_inr']:.2f}", f"{row['break_even_deliveries_per_store_night']:.1f}"))
add_table(doc, ['City', 'Night deliveries', 'Orders / store-night', 'CM / order', 'Break-even density'], city_rows, widths=[1.2, 1.1, 1.45, 1.1, 1.7], font_size=8)
add_picture(doc, city_fig, 6.45)


# PAGE 4: Experiment
doc.add_page_break()
add_heading(doc, '3. Free-delivery experiment', 1)
doc.add_paragraph('The randomization unit is the customer. All 42,000 assigned users remain in denominators, including users with zero orders. The experiment window is 28 September–22 November 2026, 56 complete days. The waiver applies only to eligible Night Owl orders at night-enabled stores, not to all daytime orders.')
add_heading(doc, 'Randomization and compliance', 2)
add_table(doc, ['Check', 'Control', 'Free delivery', 'Interpretation'], [
    ('Assigned users', '20,902', '21,098', '50.23% treatment; SRM p = 0.339.'),
    ('City distribution', '—', '—', 'Pearson chi-square p = 0.492; balanced.'),
    ('Signup tenure', '256.6 days', '253.6 days', 'Small 2.95-day difference; SMD = -0.0256.'),
    ('Pre-period orders / user', '3.414', '3.408', 'p = 0.826; balanced.'),
    ('Pre-period conversion', '85.77%', '86.82%', 'p = 0.0017; small absolute imbalance, adjusted sensitivity included.'),
    ('Eligible attempts / fee', '14,145 / ₹25', '16,451 / ₹0', 'Fee treatment implemented in eligible night window.'),
], widths=[1.4, 1.15, 1.35, 2.9], font_size=7.8)
add_heading(doc, 'Treatment effects (free delivery minus control)', 2)
add_table(doc, ['Outcome', 'Difference', '95% CI', 'p-value'], [
    ('Night successful conversion', '+0.353 pp', '-0.431 to +1.137 pp', '0.377'),
    ('All-order successful conversion', '+0.041 pp', '-0.546 to +0.628 pp', '0.891'),
    ('Night orders / assigned user', '+0.0966', '+0.0670 to +0.1262', '<0.001'),
    ('All orders / assigned user', '+0.1292', '+0.0635 to +0.1949', '<0.001'),
    ('Night variable contribution / user', '-₹12.29', '-₹13.99 to -₹10.60', '<0.001'),
    ('Night CM / assigned user', '-₹18.99', '-₹20.34 to -₹17.63', '<0.001'),
    ('Night AOV', '+₹0.99', '-₹4.21 to +₹5.93', '0.696'),
    ('All-order AOV', '+₹0.44', '-₹2.02 to +₹3.02', '0.753'),
], widths=[2.0, 1.15, 2.05, .9], font_size=7.5)
add_heading(doc, 'Interpretation', 2)
doc.add_paragraph('Free delivery increases order frequency, both at night (+0.0966 night orders per assigned customer) and across all hours (+0.1292), but neither night nor all-order conversion improves significantly. AOV is also unchanged. The margin penalty is not just the fixed-cost allocation: variable night contribution falls by ₹12.29 per assigned customer before store-night fixed cost, while fully allocated CM falls by ₹18.99. Baseline-adjusted HC3 estimates remain similar: -₹12.31 for variable contribution and -₹19.23 for fully allocated CM per assigned customer.')

# PAGE 5: Novelty / bonus
doc.add_page_break()
add_heading(doc, '4. Novelty, daytime spillover and forecast', 1)
add_picture(doc, novelty_fig, 6.65)
add_caption(doc, 'Figure 2. Relative lift in delivered Night Owl orders per assigned user by experiment week.')
novelty_rows = []
for _, row in weekly.iterrows():
    novelty_label = f"{row['lift_pct']:+.2f}%" if int(row['week']) == 8 else f"{row['lift_pct']:+.1f}%"
    novelty_rows.append((int(row['week']), novelty_label, '<0.001' if row['p_value'] < .001 else f"{row['p_value']:.3f}"))
add_table(doc, ['Week', 'Relative frequency lift', 'p-value'], novelty_rows, widths=[1.0, 2.2, 1.3], font_size=8)
doc.add_paragraph('The frequency lift falls from +36.6% in week 1 to approximately zero in week 8 (-0.03%; p = 0.994). This is consistent with novelty decay, not a durable lift across the full eight-week window.')
add_heading(doc, 'Daytime spillover', 2)
doc.add_paragraph('Night buyers averaged 3.439 daytime orders over the post-launch window, versus 3.437 for non-night buyers. This comparison is descriptive only. The randomized treatment effect on daytime orders per assigned customer is +0.033 (95% CI -0.026 to +0.091; p = 0.275), so there is no clear evidence of daytime spillover from the free-delivery treatment.')
add_heading(doc, 'Four-week demand forecast', 2)
add_picture(doc, forecast_fig, 6.65)
add_caption(doc, 'Figure 3. Expected daily delivered night orders and 95% prediction intervals for 23 Nov–20 Dec 2026.')
doc.add_paragraph('The weekday-plus-linear-trend baseline forecasts approximately 13,433 delivered night orders over four weeks. Summed daily prediction-interval bounds are 11,841–15,025; these are planning ranges, not a calibrated aggregate interval. The model uses only 56 daily observations and has no holiday, weather, stockout or marketing inputs. Demand forecasts do not establish profitability.')

# PAGE 6: One-page memo
doc.add_page_break()
p = doc.add_paragraph()
p.paragraph_format.space_before = Pt(3)
r = p.add_run('CFO DECISION MEMO')
r.bold = True; r.font.size = Pt(10); r.font.color.rgb = RGBColor.from_string(TEAL)
p = doc.add_paragraph(style='Heading 1')
p.add_run('Do not scale Night Owl unchanged')
p = doc.add_paragraph()
r = p.add_run('To: Zippto CFO  |  Subject: Midnight-to-4 AM delivery economics  |  Period: 28 Sep–22 Nov 2026')
r.font.size = Pt(8); r.font.color.rgb = RGBColor.from_string(MUTED)
add_callout(doc, 'Decision: stop the blanket night fee waiver. Retain only a tightly controlled, high-density pilot while testing paid / partial delivery fees and store-night cost changes.', fill='FFF3D6', accent='8B5A00', size=9.4)
add_heading(doc, 'Three pieces of evidence', 2)
for txt in [
    'Night operations lose money after fixed store cost. Across 29,343 eligible delivered orders over 56 days, contribution margin is -₹694,984 (-₹23.68 per delivered order). Fixed night-store costs are ₹2,060,800 across 896 store-nights. Current density averages 32.75 delivered orders per store-night versus an estimated 49–50 required to break even.',
    'Free delivery increases frequency, not conversion or basket size. Night orders rise by 0.0966 per assigned customer and all-hour orders by 0.1292 (both p < 0.001). Yet night conversion lift is +0.353 pp (95% CI -0.431 to +1.137; p = 0.377), all-order conversion lift is +0.041 pp (95% CI -0.546 to +0.628; p = 0.891), and neither night nor all-order AOV changes significantly.',
    'The subsidy erodes contribution before fixed costs and its frequency effect fades. Night variable contribution falls by ₹12.29 per assigned customer (95% CI -₹13.99 to -₹10.60; p < 0.001), with fully allocated CM down ₹18.99 (95% CI -₹20.34 to -₹17.63). Relative frequency lift declines from +36.6% in week 1 to -0.03% in week 8 (p = 0.994).',
]:
    add_bullet(doc, txt)
add_heading(doc, 'Recommended action', 2)
doc.add_paragraph('Stop the blanket night fee waiver and do not expand the four-city model unchanged. Keep a controlled pilot only where demand can approach 49–50 deliveries per enabled store-night. Test a paid or partial fee and store-hour consolidation. Bengaluru is closest to break-even (44.96 orders per store-night); Gurugram and Hyderabad average 23.39 and 22.59 respectively. Use contribution margin per assigned customer as the experiment guardrail, not order lift alone.')
add_heading(doc, 'Risks and caveats', 2)
add_bullet(doc, 'A small pre-period conversion imbalance exists; baseline-adjusted HC3 sensitivity leaves the margin result materially unchanged.')
add_bullet(doc, 'Refunds have no original-order link. Items and promotions dimensions are absent; acquisition, shrinkage, support and LTV costs are not supplied. This is contribution margin under the provided cost sheet, not fully loaded company profit.')
add_bullet(doc, 'Break-even assumes observed variable contribution per order is stable as volume scales. The 12 official business questions remain to be answered before this memo is final.')

# PAGE 7: M3 gap and AI judgment
doc.add_page_break()
add_heading(doc, '5. Remaining submission requirements', 1)
add_callout(doc, 'M3 — 12 business questions is the only major analytical section still blocked by missing source text.', fill='FFF3D6', accent='8B5A00', size=9.4)
doc.add_paragraph('The supplied problem statement says the analysis must answer 12 business questions with their queries in an answer table. The exact question wording was not in the brief pasted into the conversation and no questions file exists in the dataset ZIP. The report therefore does not invent those questions. Insert each official prompt and one validated SQL query / answer in `reports/12_business_questions.md` and `sql/12_business_questions_template.sql` before submission.')
add_heading(doc, 'AI judgment and verification', 2)
add_bullet(doc, 'AI helped scaffold the repeatable cleaning pipeline, SQL structure, statistical comparison checks, dashboard and report drafts.')
add_bullet(doc, 'The first generic timestamp-parsing idea was wrong: treating every timestamp as UTC would shift the app records by 5 hours 30 minutes. Source-specific parsing was verified against cross-system duplicate order matches and corrected.')
add_bullet(doc, 'Duplicate order groups were compared on normalized timestamp and business attributes before deduplication. Join coverage, city mapping, cost-sheet arithmetic, store-night allocations and customer-level experiment denominators were checked.')
add_bullet(doc, 'The project cannot infer original order times for refund rows, SKU economics without item data, or full profitability without missing cost categories. These are disclosed rather than imputed.')
add_heading(doc, 'Final publishing checklist', 2)
for text in [
    'Complete all 12 exact official questions with query-backed answers.',
    'Review and understand every transformation and statistic before the AI walkthrough.',
    'Create the new public GitHub repository and push the SQL, Python, tests, reports and dashboard.',
    'Deploy `dashboard/app.py` on Streamlit Community Cloud and verify filters / drill-down in an incognito window.',
    'Publish the final report PDF or Google Doc with public viewing enabled.',
    'Reconcile dashboard metrics against the report and SQL outputs before locking the submission links.',
]:
    add_bullet(doc, text)

# Set core properties to generic author / project label.
doc.core_properties.title = 'Zippto Night Owl - Preliminary Analysis Report'
doc.core_properties.subject = 'India AI Open Round 2 - Data Analyst Gen AI'
doc.core_properties.author = 'Zippto Night Owl Analysis'
doc.core_properties.keywords = 'unit economics, experiment analysis, data quality, night delivery'

out = REPORTS / 'Zippto_Night_Owl_Analysis_Report.docx'
doc.save(out)
print(out)
