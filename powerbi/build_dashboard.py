#!/usr/bin/env python3
"""
Rebuild the Power BI report (PBIP): two pages, modern/popping theme.
(Power BI is now the canonical dashboard; the former JS dashboard was removed.)

    Page 1 "Overview"  : header + 5 KPI cards
                         -> Attention-adoption gap (top 10) + installs by category + insight
                         -> Adoption-map scatter (installs vs stars, bubble = releases) + insight
    Page 2 "Detail"    : Adoption-vs-hype (top 10) + support-load (issues/1k stars) + insight
                         -> All-24-tools table -> method & caveats

Usage (from this folder):
    python build_dashboard.py

Then open AI-Tooling-2026/AI-Tooling-2026.pbip in Power BI Desktop and hit Refresh
(CSV data is embedded in the model queries -- no external file paths, so the
project works from any folder; the CSVs in AI-Tooling-2026/data are kept as a
readable export of the same rows).

What this script does:
  1. Regenerates the CSVs in AI-Tooling-2026/data from data.json in this folder
     (the scored dataset exported by src/analyze.py; single source of truth).
  2. Adds log10 measures to the Libraries table in the semantic model (native scatter axes are
     linear; the JS map is log-log, so we chart log10 installs / log10 stars).
  3. Writes a custom report theme (AIToolingPop.json) based on the bundled Fluent theme,
     with the JS category palette as dataColors.
  4. Rewrites every visual.json on both pages: layout, card chrome (white background, rounded
     border, shadow, bold titles/subtitles), conditional fills (gap chart: amber > 0 / teal < 0;
     issues chart: amber when > 100 issues per 1k stars), slicers (synced Category slicer).
  5. Validates every generated visual.json parses and sits inside the page bounds.
"""

import copy
import csv
import json
import math
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
PBIP = HERE / "AI-Tooling-2026"
REPORT_DEF = PBIP / "AI-Tooling-2026.Report" / "definition"
MODEL_DEF = PBIP / "AI-Tooling-2026.SemanticModel" / "definition"
DATA_JSON = HERE / "data.json"
DATA_DIR = PBIP / "data"

PAGE_W, PAGE_H = 1280, 900
MARGIN = 24
CONTENT_W = PAGE_W - 2 * MARGIN  # 1232

# ---- palette (from the original JS dashboard) ------------------------------
INK = "#17123B"        # deep indigo ink (JS --ink darkened for punch)
INDIGO = "#4F46E5"
INDIGO_PALE = "#C7C5F5"
TEAL = "#0D9488"
TEAL_DARK = "#0F766E"
AMBER = "#B45309"
VIOLET = "#7C3AED"
MAGENTA = "#C026D3"
CYAN = "#0891B2"
EVAL_ORANGE = "#D97706"
RAG_BLUE = "#2563EB"
SLATE = "#64748B"
MUTED = "#6B6D7A"
CANVAS = "#ECEAFF"
CARD_BORDER = "#D9D7F5"
HEADER_BG = "#17123B"
HEADER_SUB = "#C7C5F5"
EYEBROW = "#2DD4BF"
INSIGHT_BG = "#E4E2FB"

CAT = {
    "Agent framework": INDIGO,
    "Model SDK": TEAL,
    "Vector store": VIOLET,
    "Observability": MAGENTA,
    "Evaluation": EVAL_ORANGE,
    "Inference": CYAN,
    "RAG framework": RAG_BLUE,
    "Agent platform": SLATE,
}

# ----------------------------------------------------------------------------
# PBIR literal helpers
# ----------------------------------------------------------------------------

def lit(value):
    return {"expr": {"Literal": {"Value": value}}}


def lit_str(s):
    return lit("'" + str(s).replace("'", "''") + "'")


def lit_num(n):
    return lit(f"{n}D")


def solid(hex_color):
    return {"solid": {"color": lit_str(hex_color)}}


def obj(props, selector=None):
    entry = {"properties": props}
    if selector is not None:
        entry["selector"] = selector
    return entry


def title_obj(text, subtitle=None, size=13, color=INK, sub_color=MUTED):
    props = {
        "show": lit("true"),
        "text": lit_str(text),
        "fontSize": lit_num(size),
        "bold": lit("true"),
        "fontColor": solid(color),
        "fontFamily": lit_str("Segoe UI"),
    }
    container = {"title": [obj(props)]}
    if subtitle:
        container["subTitle"] = [obj({
            "show": lit("true"),
            "text": lit_str(subtitle),
            "fontSize": lit_num(9.5),
            "fontColor": solid(sub_color),
            "fontFamily": lit_str("Segoe UI"),
        })]
    return container


def card_chrome(bg="#FFFFFF", border=CARD_BORDER, radius=12, shadow=True, border_width=None):
    border_props = {
        "show": lit("true"),
        "color": solid(border),
        "radius": lit_num(radius),
    }
    if border_width is not None:
        border_props["width"] = lit_num(border_width)
    return {
        "background": [obj({"show": lit("true"), "color": solid(bg), "transparency": lit_num(0)})],
        "border": [obj(border_props)],
        "dropShadow": [obj({"show": lit("true" if shadow else "false")})],
        "padding": [obj({"left": lit_num(14), "right": lit_num(14),
                          "top": lit_num(10), "bottom": lit_num(12)})],
    }


def no_chrome():
    return {
        "title": [obj({"show": lit("false")})],
        "background": [obj({"show": lit("false")})],
        "border": [obj({"show": lit("false")})],
        "dropShadow": [obj({"show": lit("false")})],
    }


SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.15.0/schema.json"


def visual(name, x, y, w, h, z, vtype, query=None, objects=None, container=None,
           drill=True, extra_visual=None, schema=SCHEMA):
    v = {"visualType": vtype}
    if query is not None:
        v["query"] = query
    if objects is not None:
        v["objects"] = objects
    if container is not None:
        v["visualContainerObjects"] = container
    if extra_visual:
        v.update(extra_visual)
    v["drillFilterOtherVisuals"] = drill
    return {
        "$schema": schema,
        "name": name,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": v,
    }


def measure_proj(entity, prop, display=None, native=None):
    p = {
        "field": {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": native or prop,
    }
    if display:
        p["displayName"] = display
    return p


def column_proj(entity, prop, display=None, native=None, active=None):
    p = {
        "field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": native or prop,
    }
    if display:
        p["displayName"] = display
    if active is not None:
        p["active"] = active
    return p


def sort_by(entity, prop, is_measure=True, direction="Descending"):
    kind = "Measure" if is_measure else "Column"
    return {"sort": [{"field": {kind: {"Expression": {"SourceRef": {"Entity": entity}},
                                       "Property": prop}},
                      "direction": direction}],
            "isDefaultSort": True}


# ----------------------------------------------------------------------------
# Textbox helpers
# ----------------------------------------------------------------------------

def run(text, size=11, bold=False, color=None, italic=False):
    style = {"fontFamily": "Segoe UI", "fontSize": f"{size}pt"}
    if bold:
        style["fontWeight"] = "bold"
    if italic:
        style["fontStyle"] = "italic"
    if color:
        style["color"] = color
    return {"value": text, "textStyle": style}


def para(*runs, align=None):
    p = {"textRuns": list(runs)}
    if align:
        p["horizontalAlignment"] = align
    return p


def textbox(name, x, y, w, h, z, paragraphs, container=None):
    objects = {"general": [obj({"paragraphs": paragraphs})]}
    return visual(name, x, y, w, h, z, "textbox", objects=objects,
                  container=container or no_chrome(), drill=False)


def header_band(eyebrow, title, subtitle):
    paragraphs = [
        para(run(eyebrow, 9, bold=True, color=EYEBROW)),
        para(run(title, 22, bold=True, color="#FFFFFF")),
        para(run(subtitle, 10.5, color=HEADER_SUB)),
    ]
    container = {
        "title": [obj({"show": lit("false")})],
        "background": [obj({"show": lit("true"), "color": solid(HEADER_BG),
                             "transparency": lit_num(0)})],
        "border": [obj({"show": lit("false")})],
        "dropShadow": [obj({"show": lit("false")})],
        "padding": [obj({"left": lit_num(28), "right": lit_num(28),
                          "top": lit_num(10), "bottom": lit_num(10)})],
    }
    return textbox("header", 0, 0, PAGE_W, 96, 1000, paragraphs, container)


def canvas_visual():
    container = {
        "title": [obj({"show": lit("false")})],
        "background": [obj({"show": lit("true"), "color": solid(CANVAS),
                             "transparency": lit_num(0)})],
        "border": [obj({"show": lit("false")})],
        "dropShadow": [obj({"show": lit("false")})],
        "padding": [obj({"left": lit_num(0), "right": lit_num(0),
                          "top": lit_num(0), "bottom": lit_num(0)})],
    }
    return textbox("canvas", 0, 0, PAGE_W, PAGE_H, 0, [para(run(" ", 1))], container)


def section_label(name, text, hint):
    left = textbox(name, MARGIN, 192, 700, 28, 1000,
                   [para(run(text, 12, bold=True, color=INDIGO))])
    right = textbox(name + "Hint", 724, 192, 532, 28, 1000,
                    [para(run(hint, 9.5, color=MUTED), align="right")])
    return [left, right]


def insight_box(name, y, h, segments):
    """segments: list of (text, bold) runs in one paragraph."""
    paragraphs = [para(*[run(t, 10.5, bold=b, color=INK) for t, b in segments])]
    container = card_chrome(bg=INSIGHT_BG, border=INDIGO, radius=12, shadow=False, border_width=1.5)
    container["title"] = [obj({"show": lit("false")})]
    container["padding"] = [obj({"left": lit_num(18), "right": lit_num(18),
                                  "top": lit_num(10), "bottom": lit_num(8)})]
    return textbox(name, MARGIN, y, CONTENT_W, h, 1000, paragraphs, container)


# ----------------------------------------------------------------------------
# Chart formatting blocks
# ----------------------------------------------------------------------------

def axis_props(title=None, font_size=9.5, grid=True, units=None, start=None, end=None):
    props = {
        "show": lit("true"),
        "fontSize": lit_num(font_size),
        "labelColor": solid(MUTED),
        "showAxisTitle": lit("true" if title else "false"),
    }
    if start is not None:
        props["start"] = lit_num(start)
    if end is not None:
        props["end"] = lit_num(end)
    if units is not None:
        props["labelDisplayUnits"] = lit_num(units)
        props["displayUnits"] = lit_num(units)
        props["labelPrecision"] = lit("0L")
    if title:
        props["axisTitleText"] = lit_str(title)
        props["titleFontSize"] = lit_num(10)
    if grid:
        props["gridlineShow"] = lit("true")
        props["gridlineColor"] = solid("#ECEBF2")
    return [obj(props)]


def labels_props(show=True, size=9, units=None, precision=0):
    props = {
        "show": lit("true" if show else "false"),
        "fontSize": lit_num(size),
        "color": solid("#34353D"),
    }
    if units is not None:
        props["labelDisplayUnits"] = lit_num(units)
        props["labelPrecision"] = lit(f"{precision}L")
    return [obj(props)]


def legend_props(show=True, position="Bottom", size=9.5):
    return [obj({
        "show": lit("true" if show else "false"),
        "position": lit_str(position),
        "fontSize": lit_num(size),
        "showTitle": lit("false"),
    })]


def conditional_fill(entity, prop, cases, base_hex):
    """cases: list of (ComparisonKind, threshold, hex). 1=GT, 4=LT, 0=EQ."""
    case_exprs = []
    for kind, threshold, hex_color in cases:
        case_exprs.append({
            "Condition": {"Comparison": {
                "ComparisonKind": kind,
                "Left": {"Measure": {"Expression": {"SourceRef": {"Entity": entity}},
                                     "Property": prop}},
                "Right": {"Literal": {"Value": f"{threshold}D"}},
            }},
            "Value": {"Literal": {"Value": "'" + hex_color + "'"}},
        })
    wildcard = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
    return [
        obj({"fill": solid(base_hex)}),
        obj({"fill": {"solid": {"color": {"expr": {"Conditional": {"Cases": case_exprs}}}}}},
            selector=wildcard),
    ]


def series_fill(entity, prop, hex_color):
    return obj({"fill": solid(hex_color)}, selector={"metadata": f"{entity}.{prop}"})


# ----------------------------------------------------------------------------
# 1. Regenerate CSVs from powerbi/data.json
# ----------------------------------------------------------------------------

def load_dataset():
    text = DATA_JSON.read_text(encoding="utf-8")
    if text.lstrip().startswith("window.DATA"):
        # Legacy format from the former JS dashboard (window.DATA = {...};)
        text = text.split("=", 1)[1].strip().rstrip(";")
    return json.loads(text)


def fmt(n):
    """Port of the JS fmt() helper."""
    if n is None:
        return "-"
    if n >= 1e9:
        return f"{n / 1e9:.2f}B"
    if n >= 1e6:
        return f"{n / 1e6:.1f}M"
    if n >= 1e3:
        return f"{n / 1e3:.0f}k"
    return f"{n:,}"


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def num(v):
    return "" if v is None else v


def regenerate_csvs(D):
    tools = D["tools"]
    libs = [t for t in tools if t["has_package"] == 1]
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    write_csv(DATA_DIR / "Tools.csv",
              ["Tool", "Category", "Repo", "Stars", "MonthlyInstalls", "InstallsPerStar",
               "Releases12m", "DaysSincePush", "OpenIssuesPer1k", "AdoptionScore", "HypeScore",
               "HypeGap", "Quadrant", "HasPackage", "AgeYears"],
              [[t["name"], t["category"], t["repo"], t["stars"], t["monthly_downloads"],
                num(t["downloads_per_star"]), t["releases_12m"], t["days_since_push"],
                num(t["open_issues_per_1k_stars"]), num(t["adoption_score"]), t["hype_score"],
                num(t["hype_gap"]), t["quadrant"], t["has_package"], t["age_years"]] for t in tools])

    write_csv(DATA_DIR / "Libraries.csv",
              ["Tool", "Category", "MonthlyInstalls", "Stars", "Releases12m", "AdoptionScore", "HypeGap"],
              [[t["name"], t["category"], t["monthly_downloads"], t["stars"], t["releases_12m"],
                num(t["adoption_score"]), num(t["hype_gap"])] for t in libs])

    cats = {}
    for t in libs:  # JS category chart: libraries only (platforms excluded)
        c = cats.setdefault(t["category"], {"tools": 0, "installs": 0, "stars": 0})
        c["tools"] += 1
        c["installs"] += t["monthly_downloads"]
        c["stars"] += t["stars"]
    write_csv(DATA_DIR / "Categories.csv", ["Category", "Tools", "Installs", "Stars"],
              [[k, v["tools"], v["installs"], v["stars"]]
               for k, v in sorted(cats.items(), key=lambda kv: -kv[1]["installs"])])

    quads = {}
    for t in tools:
        q = quads.setdefault(t["quadrant"], {"tools": 0, "installs": 0, "stars": 0})
        q["tools"] += 1
        q["installs"] += t["monthly_downloads"]
        q["stars"] += t["stars"]
    write_csv(DATA_DIR / "Quadrants.csv", ["Quadrant", "Tools", "Installs", "Stars"],
              [[k, v["tools"], v["installs"], v["stars"]] for k, v in quads.items()])

    top_gap = sorted(libs, key=lambda t: -abs(t["hype_gap"]))[:10]
    write_csv(DATA_DIR / "TopGap.csv", ["Tool", "HypeGap"],
              [[t["name"], t["hype_gap"]] for t in top_gap])

    top_adoption = sorted(libs, key=lambda t: -t["adoption_score"])[:10]
    write_csv(DATA_DIR / "TopAdoption.csv", ["Tool", "AdoptionScore", "HypeScore"],
              [[t["name"], t["adoption_score"], t["hype_score"]] for t in top_adoption])

    top_issues = sorted(libs, key=lambda t: -t["open_issues_per_1k_stars"])[:10]
    write_csv(DATA_DIR / "TopIssues.csv", ["Tool", "OpenIssuesPer1k"],
              [[t["name"], t["open_issues_per_1k_stars"]] for t in top_issues])

    top_installs = sorted(libs, key=lambda t: -t["monthly_downloads"])[:10]
    write_csv(DATA_DIR / "TopInstalls.csv", ["Tool", "MonthlyInstalls"],
              [[t["name"], t["monthly_downloads"]] for t in top_installs])

    return tools, libs


# ----------------------------------------------------------------------------
# 2. Semantic model patches (TMDL)
# ----------------------------------------------------------------------------

def patch_libraries_tmdl():
    path = MODEL_DEF / "tables" / "Libraries.tmdl"
    text = path.read_text(encoding="utf-8")
    # Guard LOG10 against zero/blank sums (a category filter with no matching
    # library rows must blank the measure, not error the scatter visual).
    if "IF(SUM(Libraries[MonthlyInstalls]) > 0" not in text:
        text = text.replace(
            "LOG10(SUM(Libraries[MonthlyInstalls]))",
            "IF(SUM(Libraries[MonthlyInstalls]) > 0, LOG10(SUM(Libraries[MonthlyInstalls])))")
    if "IF(SUM(Libraries[Stars]) > 0" not in text:
        text = text.replace(
            "LOG10(SUM(Libraries[Stars]))",
            "IF(SUM(Libraries[Stars]) > 0, LOG10(SUM(Libraries[Stars])))")
    path.write_text(text, encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    # Log-scaled bubble size for the scatter: raw release counts span 0..10000+,
    # which would shrink every other bubble to a dot.
    if "Bubble Size" not in text:
        bguid = str(uuid.uuid5(uuid.NAMESPACE_URL, "ai-tooling-2026/libraries.bubblesize"))
        baddition = (
            "\tmeasure 'Bubble Size' = IF(ISBLANK(SUM(Libraries[Releases12m])), 1, LOG10(SUM(Libraries[Releases12m]) + 1))\n"
            f"\t\tlineageTag: {bguid}\n\n"
        )
        bmarker = "\tpartition Libraries = m"
        if bmarker not in text:
            raise RuntimeError("Libraries.tmdl: partition marker not found")
        text = text.replace(bmarker, baddition + bmarker, 1)
        path.write_text(text, encoding="utf-8")
        text = path.read_text(encoding="utf-8")
    if "Installs (log10)" in text:
        return
    def guid(name):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, "ai-tooling-2026/" + name))
    addition = (
        "\tmeasure 'Installs (log10)' = IF(SUM(Libraries[MonthlyInstalls]) > 0, LOG10(SUM(Libraries[MonthlyInstalls])))\n"
        "\t\tformatString: 0.0\n"
        f"\t\tlineageTag: {guid('libraries.installslog10')}\n\n"
        "\tmeasure 'Stars (log10)' = IF(SUM(Libraries[Stars]) > 0, LOG10(SUM(Libraries[Stars])))\n"
        "\t\tformatString: 0.0\n"
        f"\t\tlineageTag: {guid('libraries.starslog10')}\n\n"
    )
    marker = "\tpartition Libraries = m"
    if marker not in text:
        raise RuntimeError("Libraries.tmdl: partition marker not found")
    text = text.replace(marker, addition + marker, 1)
    path.write_text(text, encoding="utf-8")


def patch_categories_tmdl():
    # Raw #,0 format: the category chart applies display-units (millions) itself.
    # A pre-scaled format (0.00,,"M") double-scales into garble like "0.0,,bnM" / "0MM".
    path = MODEL_DEF / "tables" / "Categories.tmdl"
    text = path.read_text(encoding="utf-8")
    old = "\tmeasure 'Category Installs' = SUM(Categories[Installs])\n\t\tformatString: 0.00,,\"M\""
    new = "\tmeasure 'Category Installs' = SUM(Categories[Installs])\n\t\tformatString: #,0"
    if old in text:
        text = text.replace(old, new, 1)
        path.write_text(text, encoding="utf-8")


def patch_tools_tmdl():
    # Plain 0.00 formats: the card callout applies its own display units (bn / M)
    # and ignores comma-scaling, so pre-scaled formats double everything up
    # into garble like "1.24...bnB" / "1618539.00..M".
    path = MODEL_DEF / "tables" / "Tools.tmdl"
    text = path.read_text(encoding="utf-8")
    text = text.replace('formatString: 0.00,,,"B"', 'formatString: 0.00')
    text = text.replace('formatString: 0.00,,"M"', 'formatString: 0.00')
    # Blank (missing) Releases12m must not count as zero: DAX treats BLANK = 0
    # as true in plain filter comparisons, so use an explicit FILTER.
    text = text.replace(
        "CALCULATE(COUNTROWS(Tools), Tools[Releases12m] = 0, Tools[HasPackage] = 1)",
        "CALCULATE(COUNTROWS(Tools), FILTER(Tools, Tools[Releases12m] = 0 && NOT ISBLANK(Tools[Releases12m]) && Tools[HasPackage] = 1))")
    # Display measure for the table: counts at GitHub's 10,000-item pagination
    # cap are floors, so show "10,000+" instead of a false-exact 10000.
    if "Releases 12m (display)" not in text:
        guid = str(uuid.uuid5(uuid.NAMESPACE_URL, "ai-tooling-2026/tools.releasesdisplay"))
        addition = (
            "\tmeasure 'Releases 12m (display)' = IF(MAX(Tools[Releases12m]) >= 10000, \"10,000+\", "
            "IF(ISBLANK(MAX(Tools[Releases12m])), \"\", FORMAT(MAX(Tools[Releases12m]), \"#,0\")))\n"
            f"\t\tlineageTag: {guid}\n\n"
        )
        marker = "\tpartition Tools = m"
        if marker not in text:
            raise RuntimeError("Tools.tmdl: partition marker not found")
        text = text.replace(marker, addition + marker, 1)
    path.write_text(text, encoding="utf-8")


# ----------------------------------------------------------------------------
# 3. Custom theme
# ----------------------------------------------------------------------------

def write_theme():
    src = REPORT_DEF.parent / "StaticResources" / "SharedResources" / "BaseThemes" / "Fluent2-CY26SU10.json"
    theme = json.loads(src.read_text(encoding="utf-8"))
    theme["name"] = "AIToolingPop"
    # Order matters: category chart is sorted by installs desc, so colour 0 lands on
    # Model SDK, colour 1 on Agent framework, etc. -- matching the JS CAT map.
    theme["dataColors"] = [CAT["Model SDK"], CAT["Agent framework"], CAT["Vector store"],
                           CAT["Observability"], CAT["Inference"], CAT["Evaluation"],
                           CAT["RAG framework"], CAT["Agent platform"],
                           "#E044A7", "#118DFF", "#D9B300", "#1AAB40"]
    theme["foreground"] = "16104A"
    theme["background"] = "ECEAFF"
    theme["tableAccent"] = "4F46E5"
    theme["good"] = "0D9488"
    theme["neutral"] = "4F46E5"
    theme["bad"] = "B45309"
    theme["hyperlink"] = "4F46E5"
    # Default container chrome for every visual that does not override it.
    star = theme["visualStyles"]["*"]["*"]
    star["border"] = [{"show": True, "width": 1, "radius": 12,
                       "color": {"solid": {"color": "D9D7F5"}}}]
    star["title"] = [{"show": True, "fontSize": 13, "titleWrap": True}]
    out = src.parent / "AIToolingPop.json"
    out.write_text(json.dumps(theme, indent=2), encoding="utf-8")

    report_path = REPORT_DEF / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["themeCollection"]["baseTheme"]["name"] = "AIToolingPop"
    report["resourcePackages"] = [{
        "name": "SharedResources",
        "type": "SharedResources",
        "items": [{"name": "AIToolingPop", "path": "BaseThemes/AIToolingPop.json",
                   "type": "BaseTheme"}],
    }]
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


# ----------------------------------------------------------------------------
# 4. Visuals
# ----------------------------------------------------------------------------

def load_template(page, name):
    # Templates may live on either page after a previous build (e.g. scores moved
    # from Overview to Detail), so search both pages to keep this script re-runnable.
    for pg in (page, "Overview", "Detail"):
        p = REPORT_DEF / "pages" / pg / "visuals" / name / "visual.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"template visual not found anywhere: {name}")


def kpi_card(template, name, x, w, title, subtitle, color, units=None, precision=0):
    v = copy.deepcopy(template)
    v["name"] = name
    v["position"] = {"x": x, "y": 98, "z": 1000, "height": 101, "width": w, "tabOrder": 1000}
    label_props = {
        "color": solid(color),
        "fontSize": lit_num(20),
        "fontFamily": lit_str("Segoe UI"),
    }
    if units is not None:
        label_props["labelDisplayUnits"] = lit_num(units)
        label_props["labelPrecision"] = lit(f"{precision}L")
    v["visual"]["objects"] = {
        "labels": [obj(label_props)],
        "categoryLabels": [obj({"show": lit("false")})],
    }
    container = title_obj(title, subtitle, size=10.5)
    container.update(card_chrome(border=color, border_width=1.5))
    v["visual"]["visualContainerObjects"] = container
    return v


def slicer(name, x, w, field_entity, field_prop, title, sync_group=None, z=2000):
    # Dropdown-style header slicers (mode Dropdown, no slicer header row),
    # sitting in the header band at y=9, height 77.
    container = title_obj(title, size=10.5)
    container.update(card_chrome(radius=10))
    extra = None
    if sync_group:
        extra = {"syncGroup": {"groupName": sync_group,
                               "fieldChanges": True, "filterChanges": True}}
    dropdown_props = {
        "borderColor": {"solid": {"color": {"expr": {"ThemeDataColor": {"ColorId": 1, "Percent": 0}}}}},
        "borderRadius": lit("7L"),
    }
    if sync_group == "CategorySlicer1":
        dropdown_props["accentBarShow"] = lit("false")
    return visual(
        name, x, 9, w, 77, z, "slicer",
        query={"queryState": {"Values": {"projections": [
            column_proj(field_entity, field_prop, active=True)]}}},
        objects={
            "data": [obj({"mode": lit_str("Dropdown")})],
            "header": [obj({"show": lit("false")})],
            "general": [obj({"selfFilterEnabled": lit("true")})],
            "items": [obj({"textSize": lit("11D")})],
            "dropdown": [obj(dropdown_props)],
        },
        container=container, extra_visual=extra)


def chart_container(title, subtitle):
    c = title_obj(title, subtitle, size=13)
    c.update(card_chrome())
    return c


def build_page1(D, templates):
    tools, libs = D["tools"], [t for t in D["tools"] if t["has_package"] == 1]
    visuals = {}

    visuals["canvas"] = canvas_visual()
    visuals["header"] = header_band(
        "● SNAPSHOT · GITHUB + NPM + PYPI · DEC 2026",
        "AI tooling: attention is not adoption",
        "Stars measure attention. Installs measure adoption. The gap between them is the story.")
    visuals["slicerCat"] = slicer("slicerCat", 764, 239, "Tools", "Category",
                                  "Filter by category", sync_group="CategorySlicer1")
    visuals["slicerQuad"] = slicer("slicerQuad", 1014, 239, "Tools", "Quadrant",
                                   "Filter by Quadrant", sync_group="Quadrant")

    # KPI cards (templates carry the existing measure bindings)
    kpi_specs = [
        ("kpi1", "Tools tracked", "21 libraries · 3 platforms", INK, None, 0),
        ("kpi2", "Monthly installs", "npm + PyPI · last 30 days", INDIGO, 1000000000, 2),
        ("kpi3", "GitHub stars", "attention across all repos", TEAL_DARK, None, 0),
        ("kpi4", "Top-2 concentration", "of installs from 2 SDKs", AMBER, None, 0),
        ("kpi5", "No release in 12m", "of 21 libraries", AMBER, None, 0),
    ]
    gap = 12
    kw = (CONTENT_W - gap * 4) // 5
    for i, (tname, title, sub, color, units, prec) in enumerate(kpi_specs):
        visuals[tname] = kpi_card(templates[tname], tname, MARGIN + i * (kw + gap), kw,
                                  title, sub, color, units=units, precision=prec)

    # --- Gap chart -----------------------------------------------------------
    gv = copy.deepcopy(templates["gap"])
    gv["name"] = "gap"
    gv["position"] = {"x": MARGIN, "y": 206, "z": 1000, "height": 319, "width": 740, "tabOrder": 1000}
    gv["visual"]["objects"] = {
        "dataPoint": conditional_fill("TopGap", "Hype Gap",
                                      [(1, 0, AMBER), (4, 0, TEAL), (0, 0, MUTED)], TEAL),
        "labels": labels_props(True, 9, precision=0),
        "legend": legend_props(False),
        "layout": [obj({"clusteredGapSize": lit_num(6)})],
        "categoryAxis": axis_props(font_size=9),
        "valueAxis": axis_props(grid=True),
    }
    # No subtitle on this card: the freed height lets all 10 bars fit without scrolling.
    container = chart_container("Attention–adoption rank gap — top 10 by |gap|", None)
    container.update(card_chrome())
    gv["visual"]["visualContainerObjects"] = container
    visuals["gap"] = gv

    # --- Category installs ---------------------------------------------------
    cv = copy.deepcopy(templates["cat"])
    cv["name"] = "cat"
    cv["position"] = {"x": 776, "y": 206, "z": 1000, "height": 319, "width": 480, "tabOrder": 1000}
    # Single-series indigo bars. (A Legend role here turns each category into a
    # series and collapses the bars to hairlines -- verified in Desktop.)
    cv["visual"]["query"]["queryState"].pop("Legend", None)
    cv["visual"]["query"]["queryState"].pop("Series", None)
    cat_value_axis = axis_props(grid=True, units=1000000)
    cat_value_axis[0]["properties"].pop("displayUnits", None)
    cv["visual"]["objects"] = {
        "dataPoint": [obj({"fill": solid(INDIGO)})],
        "labels": labels_props(True, 9, units=1000000, precision=0),
        "legend": legend_props(False),
        "categoryAxis": axis_props(),
        "valueAxis": cat_value_axis,
    }
    container = chart_container("Monthly installs by category",
                                "Sum of npm + PyPI downloads · last 30 days · libraries only")
    container.update(card_chrome())
    cv["visual"]["visualContainerObjects"] = container
    visuals["cat"] = cv

    # --- Insight: gap ---------------------------------------------------------
    S = D["summary"]
    top2 = sorted(libs, key=lambda t: -t["monthly_downloads"])[:2]
    share = round(100 * (top2[0]["monthly_downloads"] + top2[1]["monthly_downloads"])
                  / S["combined_monthly_downloads"])
    biggest_hype = max(libs, key=lambda t: t["hype_gap"])
    biggest_use = min(libs, key=lambda t: t["hype_gap"])
    visuals["insightGap"] = insight_box("insightGap", 532, 60, [
        (f"Two SDKs absorb {share}% of all installs", True),
        (f" ({top2[0]['name']} {fmt(top2[0]['monthly_downloads'])}, {top2[1]['name']} "
         f"{fmt(top2[1]['monthly_downloads'])}). The largest positive gap is ", False),
        (f"{biggest_hype['name']} (+{biggest_hype['hype_gap']})", True),
        (f": {fmt(biggest_hype['stars'])} stars but {fmt(biggest_hype['monthly_downloads'])} installs. "
         f"The largest negative gap is ", False),
        (f"{biggest_use['name']} ({biggest_use['hype_gap']})", True),
        (" — used far more than it is discussed.", False),
    ])

    # --- Adoption map scatter --------------------------------------------------
    sv = copy.deepcopy(templates["scatter"])
    sv["name"] = "scatter"
    sv["position"] = {"x": MARGIN, "y": 595, "z": 1000, "height": 301, "width": CONTENT_W, "tabOrder": 1000}
    sv["visual"]["query"] = {
        "queryState": {
            "Category": {"projections": [column_proj("Libraries", "Tool", active=True)]},
            # Desktop's scatter legend well binds via the "Series" role (verified
            # empirically: "Legend" alone renders single-colour bubbles, no legend).
            "Series": {"projections": [column_proj("Libraries", "Category", active=True)]},
            "X": {"projections": [measure_proj("Libraries", "Installs (log10)",
                                               display="Monthly installs (log10)", native="Installs (log10)")]},
            "Y": {"projections": [measure_proj("Libraries", "Stars (log10)",
                                               display="GitHub stars (log10)", native="Stars (log10)")]},
            "Size": {"projections": [measure_proj("Libraries", "Bubble Size",
                                                  display="Releases (12m, log scale)", native="Bubble Size")]},
        }
    }
    # No reference lines / data labels here: fixed-value reference lines forced
    # the axes to stretch whenever a category filter moved the data away from the
    # medians (e.g. Model SDK at log-x 8.3-8.8 vs a line at 6.81), crushing the
    # bubbles into a corner -- the scatter looked broken under slicer filters.
    # Fixed axis ranges (global log10 ranges, as in the JS map) keep the map
    # stable when a category is selected.
    sv["visual"]["objects"] = {
        "bubbles": [obj({})],
        "legend": legend_props(True, "Bottom", 9),
        "categoryAxis": axis_props(start=5.4, end=9.0),
        "valueAxis": axis_props(start=4.0, end=5.4),
    }
    container = chart_container(
        "The adoption map — installs vs. attention (21 libraries)",
        "Bubble size = releases in last 12 months · colour = category · "
        "bottom-right = workhorses, top-left = hyped")
    container.update(card_chrome())
    sv["visual"]["visualContainerObjects"] = container
    visuals["scatter"] = sv

    langchain = next(t for t in tools if t["name"] == "LangChain")
    langgraph = next(t for t in tools if t["name"] == "LangGraph")
    llama = next(t for t in tools if t["name"] == "LlamaIndex")
    autogen = next(t for t in tools if t["name"] == "AutoGen")
    ratio = round(langchain["monthly_downloads"] / llama["monthly_downloads"])
    lg_ratio = round(langchain["monthly_downloads"] / langgraph["monthly_downloads"])
    visuals["insightQuad"] = insight_box("insightQuad", 832, 64, [
        ("LangChain, LangGraph and Browser Use are the Leaders-quadrant agent frameworks", True),
        (f" — LangChain stands apart on scale ({fmt(langchain['monthly_downloads'])} installs with "
         f"{fmt(langchain['stars'])} stars, about {lg_ratio}× LangGraph's installs). "
         f"LlamaIndex has {fmt(llama['stars'])} stars but only {fmt(llama['monthly_downloads'])} installs — "
         f"roughly {ratio}× fewer than LangChain. AutoGen sits furthest into “hyped” with ", False),
        (f"{autogen['releases_12m']} releases in 12 months", True),
        (". Excluded from install rankings: n8n (213k★), Dify (163k★), OpenHands (95k★) — Docker platforms.", False),
    ])
    return visuals


def build_page2(D, templates):
    tools = D["tools"]
    libs = [t for t in tools if t["has_package"] == 1]
    visuals = {}

    visuals["canvas"] = canvas_visual()
    visuals["header"] = header_band(
        "● 02 · ADOPTION MAP + MAINTENANCE + ALL 24 TOOLS",
        "Maintenance: one clear outlier",
        "Adoption vs. hype scores, support load, and the full 24-tool table — sorted most-adopted first")
    visuals["slicerCat2"] = slicer("slicerCat2", 758, 239, "Tools", "Category",
                                   "Filter by category", sync_group="CategorySlicer1")
    visuals["slicerQuad"] = slicer("slicerQuad", 1005, 239, "Tools", "Quadrant",
                                   "Filter by Quadrant", sync_group="Quadrant")

    # --- Adoption vs hype (columns) -------------------------------------------
    sc = copy.deepcopy(templates["scores"])
    sc["name"] = "scores"
    sc["position"] = {"x": MARGIN, "y": 104, "z": 1000, "height": 334, "width": 604, "tabOrder": 1000}
    sc["visual"]["visualType"] = "clusteredColumnChart"
    sc["visual"]["objects"] = {
        "dataPoint": [
            series_fill("TopAdoption", "Adoption", TEAL),
            series_fill("TopAdoption", "Hype", INDIGO_PALE),
        ],
        "labels": labels_props(False),
        "legend": legend_props(True, "Bottom", 9.5),
        "categoryAxis": axis_props(),
        "valueAxis": axis_props(grid=True),
    }
    container = chart_container("Adoption vs. hype score — top 10 by adoption", None)
    container.update(card_chrome())
    sc["visual"]["visualContainerObjects"] = container
    visuals["scores"] = sc

    # --- Support load -----------------------------------------------------------
    iv = copy.deepcopy(templates["issues"])
    iv["name"] = "issues"
    iv["position"] = {"x": 641, "y": 112, "z": 1000, "height": 327, "width": 604, "tabOrder": 1000}
    iv["visual"]["objects"] = {
        "dataPoint": conditional_fill("TopIssues", "Issues per 1k", [(1, 50, AMBER)], VIOLET),
        "labels": labels_props(True, 9, precision=0),
        "legend": legend_props(False),
        "layout": [obj({"clusteredGapSize": lit_num(6)})],
        "categoryAxis": axis_props(font_size=9),
        "valueAxis": axis_props(grid=True),
    }
    container = chart_container("Open issues per 1,000 stars — amber = over 50",
                                "Ratio metric: small-star tools (e.g. Phoenix) inflate it")
    container.update(card_chrome())
    iv["visual"]["visualContainerObjects"] = container
    visuals["issues"] = iv

    # --- Insight: maintenance -----------------------------------------------------
    n100 = len([t for t in tools if (t["releases_12m"] or 0) >= 100])
    zero = [t["name"] for t in libs if t["releases_12m"] == 0]
    visuals["insightMaint"] = insight_box("insightMaint", 446, 58, [
        (f"{n100} of 24 tools shipped 100+ releases in the last year. ", False),
        (f"{', '.join(zero)} is the only library with no release in 12 months", True),
        (" — the one clear maintenance outlier in this snapshot. "
         "Release counts are not quality: daily releases can also mean instability, "
         "and one snapshot says nothing about trajectory.", False),
    ])

    # --- Table: all 24 tools -------------------------------------------------------
    tv = copy.deepcopy(templates["tbl"])
    tv["name"] = "tbl"
    tv["position"] = {"x": MARGIN, "y": 520, "z": 1000, "height": 365, "width": CONTENT_W, "tabOrder": 1000}
    projections = tv["visual"]["query"]["queryState"]["Values"]["projections"]
    # JS column order: Tool, Category, Installs/mo, Stars, Installs/Star, Releases, Adoption, Hype, Gap, Quadrant
    keep = {(p["field"].get("Column", {}).get("Property")) for p in projections}
    order = ["Tool", "Category", "MonthlyInstalls", "Stars", "InstallsPerStar", "Releases12m",
             "AdoptionScore", "HypeScore", "HypeGap", "Quadrant"]
    by_prop = {}
    for p in projections:
        field = p["field"]
        if "Column" in field:
            by_prop[field["Column"]["Property"]] = p
        elif "Measure" in field:
            by_prop[field["Measure"]["Property"]] = p
    if "InstallsPerStar" not in keep:
        by_prop["InstallsPerStar"] = column_proj("Tools", "InstallsPerStar", native="Installs / star")
    by_prop["MonthlyInstalls"]["nativeQueryRef"] = "Installs / mo"
    if "Releases12m" in by_prop and "Column" in by_prop["Releases12m"]["field"]:
        by_prop["Releases12m"]["nativeQueryRef"] = "Releases 12m"
    # Bind the display measure instead of the raw column so capped counts
    # render as "10,000+" (and missing counts as blank) in the table.
    by_prop["Releases12m"] = measure_proj("Tools", "Releases 12m (display)",
                                          display="Releases 12m", native="Releases 12m")
    display_names = {"Tool": "Tool", "Category": "Category", "MonthlyInstalls": "Installs / mo",
                     "Stars": "Stars", "InstallsPerStar": "Installs / star",
                     "Releases12m": "Releases 12m", "AdoptionScore": "Adoption",
                     "HypeScore": "Hype", "HypeGap": "Gap", "Quadrant": "Quadrant"}
    for prop_name, label in display_names.items():
        by_prop[prop_name]["displayName"] = label
    tv["visual"]["query"]["queryState"]["Values"]["projections"] = [by_prop[p] for p in order]
    tv["visual"]["query"]["sortDefinition"] = sort_by("Tools", "AdoptionScore", is_measure=False)
    widths = {"Tool": 150, "Category": 140, "MonthlyInstalls": 150, "Stars": 105,
              "InstallsPerStar": 120, "Releases 12m (display)": 110, "AdoptionScore": 105,
              "HypeScore": 85, "HypeGap": 85, "Quadrant": 143}
    tv["visual"]["objects"] = {
        "grid": [obj({"gridVertical": lit("false"), "gridHorizontal": lit("true"),
                      "rowPadding": lit_num(1)})],
        # Totals toggle property is "totals" (not "show") on the total object.
        "total": [obj({"totals": lit("false")})],
        "values": [obj({"fontSize": lit_num(9), "fontFamily": lit_str("Segoe UI")})],
        "columnHeaders": [obj({
            "fontSize": lit_num(10),
            "bold": lit("true"),
            "fontColor": solid("#FFFFFF"),
            "backColor": solid(HEADER_BG),
            "fontFamily": lit_str("Segoe UI"),
            "columnAdjustment": lit_str("fitToContent"),
        })],
        "columnWidth": [obj({"value": lit_num(w)}, selector={"metadata": f"Tools.{p}"})
                        for p, w in widths.items()],
        "columnFormatting": [
            obj({
                "dataBars": {
                    "positiveColor": solid(INDIGO_PALE),
                    "negativeColor": solid("#F5C6A0"),
                    "axisColor": solid("#FFFFFF"),
                    "reverseDirection": lit("false"),
                    "hideText": lit("false"),
                },
            }, selector={"metadata": "Tools.AdoptionScore"}),
            obj({
                "labelDisplayUnits": lit_num(1000000),
                "labelPrecision": lit("2L"),
            }, selector={"metadata": "Tools.MonthlyInstalls"}),
            obj({
                "labelDisplayUnits": lit_num(1000),
                "labelPrecision": lit("1L"),
            }, selector={"metadata": "Tools.Stars"}),
        ],
    }
    container = chart_container("All 24 tools",
                                "Sorted by adoption score · platforms (Dify, n8n, OpenHands) are not scored on installs — see page 1")
    container.update(card_chrome())
    tv["visual"]["visualContainerObjects"] = container
    visuals["tbl"] = tv

    return visuals


def write_page(page_folder, page_display, visuals, interactions=None):
    page_dir = REPORT_DEF / "pages" / page_folder
    visuals_dir = page_dir / "visuals"
    # Remove stale visual folders not in the new layout.
    if visuals_dir.exists():
        for child in list(visuals_dir.iterdir()):
            if child.is_dir() and child.name not in visuals:
                import shutil
                shutil.rmtree(child)
    for name, v in visuals.items():
        out_dir = visuals_dir / name
        out_dir.mkdir(parents=True, exist_ok=True)
        pos = v["position"]
        assert pos["x"] >= 0 and pos["y"] >= 0, f"{page_folder}/{name} negative position"
        assert pos["x"] + pos["width"] <= PAGE_W + 1, f"{page_folder}/{name} overflows width"
        assert pos["y"] + pos["height"] <= PAGE_H + 1, f"{page_folder}/{name} overflows height"
        (out_dir / "visual.json").write_text(json.dumps(v, indent=2), encoding="utf-8")

    page_json = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
        "name": page_folder,
        "displayName": page_display,
        "displayOption": "FitToPage",
        "height": PAGE_H,
        "width": PAGE_W,
    }
    if interactions:
        page_json["visualInteractions"] = interactions
    (page_dir / "page.json").write_text(json.dumps(page_json, indent=2), encoding="utf-8")


def embed_csv_sources():
    # Embed each CSV's text directly in its M query instead of File.Contents at
    # a DataFolder path. Desktop rejects relative paths ("must be a valid
    # absolute path") and absolute paths break portability (any clone location,
    # Publish to web, other machines). Embedded literals need no files at all;
    # the CSVs in data/ remain as the readable export of the same rows.
    import re as _re
    exprs_path = MODEL_DEF / "expressions.tmdl"
    exprs = exprs_path.read_text(encoding="utf-8")
    exprs = exprs.replace(", IsParameterQueryRequired=true", "")
    exprs_path.write_text(exprs, encoding="utf-8")
    for table in ["Tools", "Libraries", "TopGap", "TopAdoption", "TopIssues",
                  "Quadrants", "TopInstalls", "Categories"]:
        csv_text = (DATA_DIR / f"{table}.csv").read_text(encoding="utf-8").strip("\r\n")
        assert '"' not in csv_text, f"{table}.csv contains a quote; extend escaping"
        lines = csv_text.splitlines()
        m_text = ' & "#(cr,lf)" & '.join(f'"{ln}"' for ln in lines)
        source_line = (
            f'Source = Csv.Document(Text.ToBinary({m_text}), '
            f'[Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),')
        path = MODEL_DEF / "tables" / f"{table}.tmdl"
        text = path.read_text(encoding="utf-8")
        new_text, n = _re.subn(
            r'(?m)^(\s*)Source = Csv\.Document\(.*\[Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle\.Csv\]\),',
            lambda mo: mo.group(1) + source_line, text)
        if n != 1:
            raise RuntimeError(f"{table}.tmdl: expected 1 Source line, replaced {n}")
        path.write_text(new_text, encoding="utf-8")


def main():
    D = load_dataset()
    regenerate_csvs(D)
    embed_csv_sources()
    patch_libraries_tmdl()
    patch_categories_tmdl()
    patch_tools_tmdl()
    write_theme()

    templates = {}
    for page, names in [
        ("Overview", ["kpi1", "kpi2", "kpi3", "kpi4", "kpi5", "gap", "cat", "scatter", "scores"]),
        ("Detail", ["issues", "tbl"]),
    ]:
        for n in names:
            templates[n] = load_template(page, n)

    write_page("Overview", "Overview \u2014 The Gap", build_page1(D, templates), interactions=[
        {"source": "slicerCat", "target": "scatter", "type": "DataFilter"},
        {"source": "slicerCat", "target": "cat", "type": "DataFilter"},
    ])
    write_page("Detail", "Adoption Map & Maintenance", build_page2(D, templates), interactions=[
        {"source": "slicerQuad", "target": "slicerCat2", "type": "DataFilter"},
        {"source": "slicerQuad", "target": "scores", "type": "DataFilter"},
        {"source": "issues", "target": "scores", "type": "HighlightFilter"},
        {"source": "slicerQuad", "target": "header", "type": "DataFilter"},
        {"source": "slicerQuad", "target": "tbl", "type": "DataFilter"},
        {"source": "issues", "target": "tbl", "type": "DataFilter"},
    ])

    pages_path = REPORT_DEF / "pages" / "pages.json"
    pages = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": ["Overview", "Detail"],
        "activePageName": "Overview",
    }
    pages_path.write_text(json.dumps(pages, indent=2), encoding="utf-8")

    # Validate every visual.json parses.
    count = 0
    for vf in REPORT_DEF.rglob("visual.json"):
        json.loads(vf.read_text(encoding="utf-8"))
        count += 1
    print(f"OK: rebuilt 2 pages, {count} visuals, theme + CSVs regenerated from data.json")
    print("Open AI-Tooling-2026.pbip in Power BI Desktop and hit Refresh.")


if __name__ == "__main__":
    main()
