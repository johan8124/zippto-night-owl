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
city_hour = pd.read_csv(PROC / 'economics_by_city_and_hour.csv')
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
fr = footer.add_run('INDIA AI OPEN | ZIP P T O NIGHT OWL  •  27 DEC 2026  •  ')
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
r = p.add_run('Decision report  |  Data period: 28 Sep–22 Nov 2026  |  Prepared: 27 Dec 2026')
r.font.size = Pt(8.5); r.font.color.rgb = RGBColor.from_string(MUTED)
add_callout(doc, 'FINAL ANALYSIS | All 12 official business questions are answered with query references in Section 5 and sql/12_business_questions.sql.', fill=PALE, accent=TEAL, size=9.2)
add_heading(doc, 'Executive summary', 1)
doc.add_paragraph(
    'Do not scale the current 00:00–04:00 delivery model or blanket free-delivery offer unchanged. '
    'Night operations create positive variable contribution before fixed store costs, but current order density '
    'does not cover the ₹2,300 per enabled store-night. After linking refunds to their original orders, total Night Owl contribution margin is -₹714,893 '
    '(-₹24.36 per delivered night order) over 56 days.'
)
doc.add_paragraph(
    'Free delivery increases night orders by 0.0966 and all-hour orders by 0.1292 per assigned customer, but does not '
    'create a statistically significant night or all-order conversion lift, nor an AOV lift. Night variable contribution '
    'falls by ₹12.73 per assigned customer before fixed store costs. The -₹19.43 fully allocated CM/user comparison '
    'is an allocation view of shared store-night costs, not an incremental fixed-cost effect. The frequency lift declines '
    'to effectively zero by week 8.'
)
add_heading(doc, 'Decision at a glance', 2)
add_table(doc, ['Measure', 'Observed result', 'What it means'], [
    ('Night contribution margin', '-₹714,893', 'Night service loses money after fixed store-night costs.'),
    ('CM per delivered night order', '-₹24.36', 'Current average order does not cover allocated fixed costs.'),
    ('Night orders / store-night', '32.75', 'Below the city break-even range of 48.8–51.3.'),
    ('Variable CM / assigned user', '-₹12.73', 'Causal variable-contribution impact of free delivery.'),
    ('Allocated CM / assigned user', '-₹19.43', 'Allocation view only; shared store cost is unchanged.'),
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
    ('City spellings', '13 raw labels; 102,359 rows use aliases', '9 noncanonical aliases mapped to 4 cities; 0 unmapped.'),
    ('Explicit UTC timestamps', '102,224', 'Parse UTC, convert to IST.'),
    ('Naive timestamps', '238,025', 'Interpret as IST for app source.'),
    ('Test orders', '917 rows / 900 IDs', 'Remove 900 unique test orders after deduplication.'),
    ('Negative GMV refunds', '10,128 raw rows', '10,005 clean refunds retained; all linked to delivered parents.'),
    ('Refund linkage', '10,005 clean refund rows', '10,005 linked by -R order_id suffix; 0 orphans.'),
    ('Final clean records', '—', '335,647 unique non-test orders.'),
], widths=[1.55, 1.55, 3.45], font_size=7.8)
add_heading(doc, 'Timestamp rule matters for the night window', 2)
doc.add_paragraph('Every app row has a naive timestamp; every legacy_pos row has a trailing Z. The pipeline interprets app timestamps as IST and converts legacy_pos timestamps from UTC to IST. Duplicate IDs across the two sources match on the same instant after this conversion. Applying utc=True to every row would shift app timestamps by 5 hours 30 minutes and misclassify orders around midnight.')
add_heading(doc, 'Refund, cancellation and missing-value treatment', 2)
add_bullet(doc, 'Negative-GMV records are REFUNDED. All 10,005 clean refund rows link to a delivered parent by the -R order_id suffix (0 orphans); negative revenue is attributed to the parent order city, time, week and experiment group.')
add_bullet(doc, 'CANCELLED orders are not recognized as sales. Missing delivered_minutes on non-delivered statuses are not imputed. Refund rows reverse revenue but do not add a second rider or packaging charge.')
add_bullet(doc, 'The -R suffix provides the parent-order link in this dataset. Refunds are classified using the original order timestamp, not the later refund-event timestamp.')

# PAGE 3: M2 economics
doc.add_page_break()
add_heading(doc, '2. Night unit economics', 1)
doc.add_paragraph('The cost sheet specifies net revenue as 22% of GMV after discounts plus delivery-fee revenue. Contribution margin subtracts rider, packaging and allocated night-store costs. Rider cost is assigned by IST hour, packaging costs ₹7 per delivered order, and night store cost is ₹2,300 per enabled store-night.')
add_callout(doc, 'Night Owl CM = ₹3,253,202 net revenue after linked refunds − ₹1,701,894 rider − ₹205,401 packaging − ₹2,060,800 fixed store = -₹714,893.', fill=PALE, accent=NAVY, size=9)
add_table(doc, ['Metric', 'Result'], [
    ('Eligible delivered night orders', '29,343'),
    ('Net revenue after linked refund adjustments', '₹3,253,201.95'),
    ('Rider cost', '₹1,701,894.00'),
    ('Packaging cost', '₹205,401.00'),
    ('Night-store fixed cost (896 store-nights)', '₹2,060,800.00'),
    ('Variable contribution before fixed store cost', '₹1,345,906.95'),
    ('Contribution margin after store cost', '-₹714,893.05'),
    ('Contribution margin / delivered order', '-₹24.36'),
    ('Average delivered orders / enabled store-night', '32.75'),
], widths=[3.65, 2.9], font_size=8.7)
add_heading(doc, 'City-level economics', 2)
city_rows = []
for _, row in city.iterrows():
    city_rows.append((row['city'], f"{int(row['night_delivered_orders']):,}", f"{row['orders_per_store_night']:.2f}", f"₹{row['contribution_margin_per_delivered_order_inr']:.2f}", f"{row['break_even_deliveries_per_store_night']:.1f}"))
add_table(doc, ['City', 'Night deliveries', 'Orders / store-night', 'CM / order', 'Break-even density'], city_rows, widths=[1.2, 1.1, 1.45, 1.1, 1.7], font_size=8)
add_heading(doc, 'Contribution margin per order by city and hour band (₹)', 2)
hour_order = ['00-03', '04-07', '08-11', '12-15', '16-19', '20-23']
city_hour_rows = []
for city_name in ['Bengaluru', 'Gurugram', 'Hyderabad', 'Mumbai']:
    part = city_hour[city_hour['city'].eq(city_name)].set_index('hour_band')
    city_hour_rows.append([city_name] + [f"{part.loc[h, 'contribution_margin_per_delivered_order_inr']:.2f}" for h in hour_order])
add_table(doc, ['City'] + hour_order, city_hour_rows, widths=[1.15, .88, .88, .88, .88, .88, .88], font_size=7.2)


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
    ('Night variable contribution / user', '-₹12.73', '-₹14.35 to -₹11.12', '<0.001'),
    ('Allocated Night CM / assigned user', '-₹19.43', '-₹20.81 to -₹18.05', '<0.001'),
    ('Night AOV', '+₹0.99', '-₹4.21 to +₹5.93', '0.696'),
    ('All-order AOV', '+₹0.44', '-₹2.02 to +₹3.02', '0.753'),
], widths=[2.0, 1.15, 2.05, .9], font_size=7.5)
add_heading(doc, 'Interpretation', 2)
doc.add_paragraph('Free delivery increases order frequency, both at night (+0.0966 night orders per assigned customer) and across all hours (+0.1292), but neither night nor all-order conversion improves significantly. AOV is also unchanged. Refunds are attributed to parent orders. The causal variable-contribution impact is -₹12.73 per assigned customer before fixed costs. The -₹19.43 fully allocated CM/user comparison includes an allocation of shared store-night cost; total store-night cost does not increase under treatment, so this is not an incremental fixed-cost effect. Baseline-adjusted HC3 effects remain similar at -₹12.75 for variable contribution and -₹19.67 for the allocated view.')

# PAGE 5: Novelty / bonus
doc.add_page_break()
add_heading(doc, '4. Novelty, daytime spillover and forecast', 1)
chart_pair = doc.add_table(rows=1, cols=2)
chart_pair.autofit = False
chart_pair.columns[0].width = Inches(3.15)
chart_pair.columns[1].width = Inches(3.15)
for cell, path, caption in [
    (chart_pair.cell(0, 0), novelty_fig, 'Frequency lift by experiment week'),
    (chart_pair.cell(0, 1), forecast_fig, 'Four-week forecast with 95% prediction interval'),
]:
    para = cell.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.add_run().add_picture(str(path), width=Inches(3.0))
    cap = cell.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(0)
    run = cap.add_run(caption)
    run.italic = True
    run.font.size = Pt(7.2)
    run.font.color.rgb = RGBColor.from_string(MUTED)
novelty_rows = []
for _, row in weekly.iterrows():
    novelty_label = f"{row['lift_pct']:+.2f}%" if int(row['week']) == 8 else f"{row['lift_pct']:+.1f}%"
    novelty_rows.append((int(row['week']), novelty_label, '<0.001' if row['p_value'] < .001 else f"{row['p_value']:.3f}"))
add_table(doc, ['Week', 'Relative frequency lift', 'p-value'], novelty_rows, widths=[1.0, 2.2, 1.3], font_size=7.6)
doc.add_paragraph('The frequency lift falls from +36.6% in week 1 to approximately zero in week 8 (-0.03%; p = 0.994), consistent with novelty decay rather than a durable lift.')
add_heading(doc, 'Daytime spillover', 2)
doc.add_paragraph('Night buyers averaged 3.439 daytime orders over the post-launch window, versus 3.437 for non-night buyers. This is descriptive only. The randomized treatment effect on daytime orders per assigned customer is +0.033 (95% CI -0.026 to +0.091; p = 0.275), so there is no clear causal daytime spillover.')
add_heading(doc, 'Four-week demand forecast', 2)
doc.add_paragraph('The weekday-plus-linear-trend baseline forecasts approximately 13,433 delivered Night orders for 23 Nov–20 Dec 2026. Summed daily prediction-interval bounds are 11,841–15,025 (planning range, not a calibrated aggregate interval). The model uses 56 daily observations and has no holiday, weather, stockout or marketing inputs. Demand forecasts do not establish profitability.')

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
    'Night operations lose money after fixed store cost. Across 29,343 eligible delivered orders over 56 days, contribution margin is -₹714,893 (-₹24.36 per delivered order) after parent-linked refund adjustments. Fixed night-store costs are ₹2,060,800 across all 896 store-nights. Current density averages 32.75 orders/store-night versus city break-even densities of roughly 49–51.',
    'Free delivery increases frequency, not conversion or basket size. Night orders rise by 0.0966 per assigned customer and all-hour orders by 0.1292 (both p < 0.001). Yet night conversion lift is +0.353 pp (95% CI -0.431 to +1.137; p = 0.377), all-order conversion lift is +0.041 pp (95% CI -0.546 to +0.628; p = 0.891), and neither night nor all-order AOV changes significantly.',
    'The subsidy erodes variable contribution and its frequency effect fades. Night variable contribution falls by ₹12.73 per assigned customer (95% CI -₹14.35 to -₹11.12; p < 0.001). The fully allocated CM/user comparison is ₹19.43 lower (95% CI -₹20.81 to -₹18.05), but this includes an allocation of shared store-night cost and is not an incremental fixed-cost effect because total store-night cost is unchanged. Relative frequency lift declines from +36.6% in week 1 to -0.03% in week 8 (p = 0.994).' ,
]:
    add_bullet(doc, txt)
add_heading(doc, 'Recommended action', 2)
doc.add_paragraph('Stop the blanket night fee waiver and do not expand the four-city model unchanged. Keep a controlled pilot only where demand can approach the city break-even range of 48.8–51.3 deliveries per enabled store-night (approximately 49–51). Test a paid or partial fee and store-hour consolidation. Bengaluru is closest to break-even (44.96 orders per store-night); Gurugram and Hyderabad average 23.39 and 22.59 respectively. Use variable contribution margin per assigned customer as the causal experiment guardrail, not order lift alone.')
add_heading(doc, 'Risks and caveats', 2)
add_bullet(doc, 'A small pre-period conversion imbalance exists; baseline-adjusted HC3 sensitivity leaves the margin result materially unchanged.')
add_bullet(doc, 'No separate items/promotions dimensions, acquisition, shrinkage, support or LTV costs are supplied. This is contribution margin under the provided cost sheet, not fully loaded company profit.')
add_bullet(doc, 'Break-even assumes observed variable contribution per order remains stable as volume scales. Refunds are linked by -R suffix and assigned to original-order time and city.')

# M3 helper and question-answer pages

def add_question_block(number, question, answer, query):
    p = doc.add_paragraph(style='Heading 3')
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(1)
    r = p.add_run(f'Q{number}. {question}')
    r.font.size = Pt(8.9)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(1)
    r = p.add_run('Answer: '); r.bold = True; r.font.color.rgb = RGBColor.from_string(TEAL)
    p.add_run(answer)
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(.18)
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run('Query: '); r.bold = True; r.font.size = Pt(7.3)
    r = p.add_run(query); r.font.name = 'Consolas'; r.font.size = Pt(7.0); r.font.color.rgb = RGBColor.from_string(MUTED)


doc.add_page_break()
add_heading(doc, '5. Twelve official business questions', 1)
doc.add_paragraph('The exact official prompts are reproduced below. Each answer includes its core query expression; the full executable DuckDB query is in `sql/12_business_questions.sql` under the matching Q01-Q12 label. Launch-cohort refunds are attributed to their linked original delivered order.')
add_question_block(1, 'How many delivered orders are there after cleaning (all 16 weeks)?',
    '316,981 delivered orders after deduplication and test-order exclusion.',
    "SELECT COUNT(DISTINCT order_id) FROM clean_orders WHERE status = 'DELIVERED';")
add_question_block(2, 'What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.',
    '1 Bengaluru ₹32,123,771.74; 2 Mumbai ₹29,164,027.49; 3 Gurugram ₹17,017,372.66; 4 Hyderabad ₹16,815,852.52. Total net GMV ₹95,121,024.41.',
    'SUM(delivered.gmv) + SUM(linked_refund.gmv), grouped by parent city; RANK() OVER (ORDER BY net_gmv DESC).')
add_question_block(3, 'What share of orders since launch are night orders (%)?',
    '29,343 Night orders / 173,726 total delivered orders = 16.89%. Night is 00:00-03:59 IST.',
    "100.0 * COUNT(*) FILTER (WHERE hour_ist BETWEEN 0 AND 3) / COUNT(*) FROM q_launched_delivered;")
add_question_block(4, 'What is the average order value (GMV) of night orders and of day orders since launch?',
    'Night AOV ₹475.08 (₹13,940,154.26 / 29,343); Day AOV ₹575.30 (₹83,063,651.18 / 144,383). AOV uses delivered GMV before refunds.',
    "SUM(gmv) / COUNT(DISTINCT order_id), grouped by CASE WHEN hour_ist BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END.")
add_question_block(5, 'What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?',
    'Night: 23,566 / 29,343 = 80.31%. Day: 96,136 / 144,383 = 66.58%.',
    '100 * COUNT(*) FILTER (WHERE delivered_minutes <= promised_minutes) / COUNT(*), among delivered orders, grouped by Night/Day.')
add_question_block(6, 'What is the contribution margin per order for night and for day orders since launch, including store-nights with no orders?',
    'Night: net revenue after linked refunds ₹3,253,201.95 - rider ₹1,701,894 - packaging ₹205,401 - all 896 store-nights ₹2,060,800 = CM -₹714,893.05, or -₹24.36/order. Day: net revenue after linked refunds ₹19,736,432.55 - rider ₹5,026,270 - packaging ₹1,010,681 = CM ₹13,699,481.55, or ₹94.88/order.',
    '(Delivered net revenue + linked refund net revenue - rider - packaging - 16*56*₹2,300 night-store cost) / delivered orders, separately Night/Day.')

# Page 8: Questions 7-12
doc.add_page_break()
add_heading(doc, '5. Twelve official business questions (continued)', 1)
add_question_block(7, 'Which city has the most negative contribution margin per night order?',
    'Hyderabad: -₹54.67 per delivered Night order (total Night CM -₹276,700.42 / 5,061 orders).',
    'City Night CM including parent-linked refunds and city store-night costs, divided by delivered Night orders; ORDER BY CM/order ASC LIMIT 1.')
add_question_block(8, 'What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?',
    '7,687 of 8,968 customers with at least one delivered Night order placed two or more: 85.72%.',
    '100 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*) FROM (GROUP BY customer_id over delivered Night orders).')
add_question_block(9, 'What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?',
    "Night: ₹378,998.28 refunded GMV / ₹13,940,154.26 delivered GMV = 2.72% (1,357 refund rows). Day: ₹1,503,782.75 / ₹83,063,651.18 = 1.81% (4,320 refund rows). Refunds use the original order's Night/Day bucket.",
    '100 * SUM(-linked_refund.gmv) / SUM(delivered.gmv), grouped by the original order Night/Day classification.')
add_question_block(10, 'How many duplicate order rows did you remove?',
    '3,702 excess duplicate rows removed after reconciling 3,702 duplicate order-ID groups (7,404 rows in those groups).',
    'SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM raw_orders;')
add_question_block(11, 'How many raw rows have timestamps stamped in UTC?',
    '102,224 raw rows have an explicit trailing Z UTC timestamp.',
    "COUNT(*) FILTER (WHERE RIGHT(TRIM(CAST(created_at AS VARCHAR)), 1) = 'Z') FROM raw_orders;")
add_question_block(12, 'Experiment: how many Night orders per assigned user did the free-delivery group and control group place since launch, and what is the % lift?',
    'Free delivery: 15,754 / 21,098 = 0.7467 Night orders per assigned user. Control: 13,589 / 20,902 = 0.6501. Relative lift = +14.85% (+0.0966 orders/user). Zero-order users remain in both denominators.',
    'LEFT JOIN all experiment_assignment users to delivered Night counts; AVG(COALESCE(night_orders,0)) by arm; (free_mean/control_mean - 1)*100.')
add_callout(doc, 'M3 complete: all 12 official questions have answers and matching query definitions in sql/12_business_questions.sql.', fill=PALE, accent=TEAL, size=9.2)

# PAGE 9: AI judgment and limitations
doc.add_page_break()
add_heading(doc, '6. AI judgment, validation and limitations', 1)
add_heading(doc, 'Where AI helped', 2)
add_bullet(doc, 'AI helped scaffold the reproducible Python/SQL pipeline, duplicate reconciliation, statistical analysis, dashboard, report structure and query review.')
add_bullet(doc, 'AI helped identify two important edge cases: source-aware timestamps and linking refund event rows back to the original delivered order.')
add_heading(doc, 'How the work was checked', 2)
add_bullet(doc, 'Duplicate groups were compared on normalized timestamps and business attributes before deduplication. All raw timestamps parsed; all nine city aliases were mapped; referential joins and final row counts were reconciled.')
add_bullet(doc, "All 10,005 clean refund rows were linked to a delivered parent using the -R suffix, with zero orphaned refunds. Refunds use the parent order's city, timestamp, time band and experiment group.")
add_bullet(doc, 'The contribution-margin build was recalculated from the supplied cost sheet and rider-hour table. All 896 enabled store-nights were costed, including a zero-order check.')
add_bullet(doc, 'Experiment outcomes use the customer as randomization unit; all 42,000 assigned users, including zero-order users, remain in the denominator. Confidence intervals, significance tests and baseline-adjusted HC3 sensitivity were checked.')
add_heading(doc, 'Where the first AI-assisted approach was wrong', 2)
add_bullet(doc, 'A generic first-pass timestamp parser treated every timestamp as UTC. That would shift naive app timestamps by 5 hours 30 minutes. The code was corrected to interpret app timestamps as IST and convert legacy_pos UTC timestamps to IST.')
add_bullet(doc, "A first-pass accounting approach bucketed refunds using refund-event time. The problem statement says refunds link to order_id, so the analysis was corrected to attribute each negative refund to its original delivered order. This changed Night Owl CM from -₹694,984 to -₹714,893 and the experiment's margin effects; all outputs were regenerated.")
add_heading(doc, 'Where AI was not used', 2)
add_bullet(doc, 'No LLM or external AI service runs inside the deployed Streamlit dashboard. Filters, KPIs, tables, charts, order drill-down and CSV export use deterministic Python, pandas, Plotly and Streamlit code.')
add_bullet(doc, 'No synthetic or AI-generated source rows were added. The analysis uses the supplied CSV/JSON records, with explicit programmatic rules for timestamp handling, duplicate reconciliation, city normalization and refund-parent linkage.')
add_bullet(doc, 'Numeric results are calculated by Python, DuckDB and scripted statistical routines. Confidence intervals and hypothesis tests are computed programmatically; the four-week forecast uses a weekday-plus-linear-trend OLS model, not a generative AI prediction.')
add_bullet(doc, 'AI assistance was used during development and review, but it does not make runtime row classifications or generate the published metrics.')
add_heading(doc, 'Known limitations', 2)
add_bullet(doc, 'The source ZIP has no separate items or promotions dimension, so SKU-level margin and detailed promotion mechanics cannot be measured.')
add_bullet(doc, 'Acquisition cost, inventory shrinkage, support costs and lifetime value were not supplied. Reported CM is not fully loaded company profit.')
add_bullet(doc, 'Break-even estimates assume current variable contribution per order remains stable as delivery density changes. The four-week forecast is an exploratory baseline based on 56 daily observations, with no weather, holiday or stockout inputs.')

# Set core properties to generic author / project label.
doc.core_properties.title = 'Zippto Night Owl - Final Analysis Report'
doc.core_properties.subject = 'India AI Open Round 2 - Data Analyst Gen AI'
doc.core_properties.author = 'Zippto Night Owl Analysis'
doc.core_properties.keywords = 'unit economics, experiment analysis, data quality, night delivery'

out = REPORTS / 'Zippto_Night_Owl_Analysis_Report.docx'
doc.save(out)
print(out)
