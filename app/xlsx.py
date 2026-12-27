"""最小的 .xlsx 讀寫（只用標準函式庫）。"""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_UNZIPPED = 200 * 1024 * 1024
BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def col_name(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def _cell(ref: str, v, style: int) -> str:
    if v is None or v == "":
        return f'<c r="{ref}" s="{style}"/>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f'<c r="{ref}" s="{style}"><v>{v!r}</v></c>'
    text = escape(BAD_CHARS.sub("", str(v)))[:32767]
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def write(sheets: list[dict]) -> bytes:
    """sheets: [{name, header, rows, widths, choices: {欄位索引: [選項]}, plain: bool}]"""
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Microsoft JhengHei"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Microsoft JhengHei"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF17324D"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    pkg = "http://schemas.openxmlformats.org/package/2006"
    off = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    n = len(sheets)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", head + f'<Types xmlns="{pkg}/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(n))
                   + "</Types>")
        z.writestr("_rels/.rels", head + f'<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{off}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        filters = "".join(
            f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">\'{escape(s["name"])}\'!$A$1:${col_name(len(s["header"]) - 1)}${len(s["rows"]) + 1}</definedName>'
            for i, s in enumerate(sheets) if not s.get("plain"))
        z.writestr("xl/workbook.xml", head + f'<workbook xmlns="{main}" xmlns:r="{off}"><sheets>'
                   + "".join(f'<sheet name="{escape(s["name"])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, s in enumerate(sheets))
                   + f"</sheets>{f'<definedNames>{filters}</definedNames>' if filters else ''}</workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", head + f'<Relationships xmlns="{pkg}/relationships">'
                   + "".join(f'<Relationship Id="rId{i + 1}" Type="{off}/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(n))
                   + f'<Relationship Id="rId{n + 1}" Type="{off}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", styles)
        for i, s in enumerate(sheets):
            last = col_name(len(s["header"]) - 1)
            body = [f'<row r="1" ht="22" customHeight="1">' + "".join(_cell(f"{col_name(k)}1", h, 1) for k, h in enumerate(s["header"])) + "</row>"]
            for r, row in enumerate(s["rows"], 2):
                body.append(f'<row r="{r}">' + "".join(_cell(f"{col_name(k)}{r}", v, 2) for k, v in enumerate(row)) + "</row>")
            checks = "".join(
                f'<dataValidation type="list" errorStyle="warning" allowBlank="1" showErrorMessage="1" sqref="{col_name(k)}2:{col_name(k)}5000">'
                f'<formula1>"{escape(",".join(opts))}"</formula1></dataValidation>' for k, opts in (s.get("choices") or {}).items())
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", head + f'<worksheet xmlns="{main}">'
                       '<sheetViews><sheetView workbookViewId="0"' + (' tabSelected="1"' if i == 0 else "") + '>'
                       '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                       "<cols>" + "".join(f'<col min="{k + 1}" max="{k + 1}" width="{w}" customWidth="1"/>' for k, w in enumerate(s["widths"])) + "</cols>"
                       f'<sheetData>{"".join(body)}</sheetData>'
                       + ("" if s.get("plain") else f'<autoFilter ref="A1:{last}{len(s["rows"]) + 1}"/>')
                       + (f'<dataValidations count="{len(s["choices"])}">{checks}</dataValidations>' if checks else "")
                       + "</worksheet>")
    return buf.getvalue()


class XlsxError(ValueError):
    pass


def read(blob: bytes) -> dict[str, list[list]]:
    """回傳 {工作表名稱: [[儲存格…]…]}；文字為 str、數字為 float、空白為 None。"""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            raise XlsxError("檔案解壓縮後太大")
        parse = lambda name: ET.fromstring(z.read(name))
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in parse("xl/sharedStrings.xml").iter(NS + "si"):
                shared.append(_text(si))
        rels = {r.get("Id"): r.get("Target") for r in parse("xl/_rels/workbook.xml.rels")}
        out = {}
        for sh in parse("xl/workbook.xml").iter(NS + "sheet"):
            target = (rels.get(sh.get(RNS + "id")) or "").lstrip("/")
            path = target if target.startswith("xl/") else "xl/" + target
            if path in names and "worksheets" in path:
                out[sh.get("name")] = _rows(parse(path), shared)
        return out
    except XlsxError:
        raise
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError, ValueError, RuntimeError) as e:
        raise XlsxError("無法讀取這個檔案，請確認是 .xlsx 格式的 Excel 檔") from e


def _text(node) -> str:
    # 略過注音標示（rPh），只取本文
    parts = [t.text or "" for t in node.findall(NS + "t")]
    parts += [t.text or "" for r in node.findall(NS + "r") for t in r.findall(NS + "t")]
    return "".join(parts)


def _rows(root, shared) -> list[list]:
    rows = []
    for row in root.iter(NS + "row"):
        at = int(row.get("r") or len(rows) + 1)
        if at > 100000:
            break
        while len(rows) < at - 1:
            rows.append([])
        cells: list = []
        for c in row.findall(NS + "c"):
            m = re.match(r"([A-Z]+)", c.get("r") or "")
            k = len(cells)
            if m:
                k = 0
                for ch in m[1]:
                    k = k * 26 + ord(ch) - 64
                k -= 1
            if k > 200:
                continue
            while len(cells) < k:
                cells.append(None)
            v, t = c.find(NS + "v"), c.get("t")
            if t == "inlineStr":
                node = c.find(NS + "is")
                value = _text(node) if node is not None else None
            elif v is None or v.text is None:
                value = None
            elif t == "s":
                value = shared[int(v.text)]
            elif t in ("str", "e", "d"):
                value = v.text
            elif t == "b":
                value = "1" if v.text == "1" else "0"
            else:
                value = float(v.text)
            cells.append(value)
        rows.append(cells)
    return rows
