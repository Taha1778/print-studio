"""Small, conservative XLSX-to-Sheets patch builder; never replace a native file."""
import datetime as dt
import math
from copy import copy
from io import BytesIO
import openpyxl
from openpyxl.utils.cell import range_boundaries
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet.formula import ArrayFormula


def cell_value(cell):
    value = cell.value
    if isinstance(value, ArrayFormula):
        if value.ref != cell.coordinate:
            raise ValueError('Multi-cell array formulas require manual spreadsheet reconciliation.')
        return value.text
    return value


def entered_value(cell, epoch):
    value = cell_value(cell)
    if value is None:
        return {}
    if cell.data_type == 'f':
        return {'formulaValue': value}
    if isinstance(value, bool):
        return {'boolValue': value}
    if isinstance(value, (dt.datetime, dt.date, dt.time, dt.timedelta)):
        value = to_excel(value, epoch)
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError('Non-finite spreadsheet numbers cannot be synced.')
        return {'numberValue': value}
    if cell.data_type == 'e':
        raise ValueError('Literal spreadsheet errors cannot be written; fix the source cell.')
    return {'stringValue': str(value)}


def grid_range(sheet_id, address):
    c1, r1, c2, r2 = range_boundaries(address)
    if None in (c1, r1, c2, r2):
        raise ValueError('Named ranges must use finite rectangular cell ranges.')
    return dict(sheetId=sheet_id, startRowIndex=r1-1, endRowIndex=r2,
                startColumnIndex=c1-1, endColumnIndex=c2)


def style_key(cell, include_number_format=True):
    # Style IDs are workbook-local; compare the actual properties instead.
    alignment = copy(cell.alignment)
    alignment.vertical = alignment.vertical or 'bottom'
    alignment.horizontal = alignment.horizontal or 'general'
    return tuple(copy(v) for v in (cell.font, cell.fill, cell.border, alignment,
                                 cell.protection, cell.number_format if include_number_format else None))


def build_requests(before_payload, after_payload, metadata):
    before = openpyxl.load_workbook(BytesIO(before_payload))
    after = openpyxl.load_workbook(BytesIO(after_payload))
    props = {s['properties']['title']: s['properties'] for s in metadata['sheets']}
    if before.sheetnames != after.sheetnames or set(after.sheetnames) != set(props):
        raise ValueError('Sheet structure changed; reconcile sheet names before syncing.')
    requests = []
    for old, new in zip(before, after):
        if set(map(str, old.merged_cells.ranges)) != set(map(str, new.merged_cells.ranges)):
            raise ValueError('Merged ranges changed; reconcile the layout in Google Sheets first.')
        sid = props[new.title]['sheetId']
        cells = set(old._cells) | set(new._cells)
        styles = None
        for row, col in sorted(cells):
            a, b = old.cell(row, col), new.cell(row, col)
            av, bv = entered_value(a, before.epoch), entered_value(b, after.epoch)
            if av == bv:
                continue
            grid = props[new.title]['gridProperties']
            if row > grid['rowCount'] or col > grid['columnCount']:
                raise ValueError('The target grid is too small; expand it in Google Sheets before syncing.')
            # Existing fields/styles remain untouched. New SKU rows inherit a matching format.
            if style_key(a) != style_key(b):
                if styles is None:
                    styles = {}
                    for cell in old._cells.values():
                        if not isinstance(cell, openpyxl.cell.cell.MergedCell):
                            styles.setdefault(style_key(cell), cell)
                source = styles.get(style_key(b))
                if source is not None:
                    requests.append({'copyPaste': {
                        'source': grid_range(sid, source.coordinate),
                        'destination': grid_range(sid, b.coordinate),
                        'pasteType': 'PASTE_FORMAT'}})
                elif isinstance(cell_value(b), (dt.datetime, dt.date, dt.time)) and style_key(a, False) == style_key(b, False):
                    value = cell_value(b)
                    kind = 'DATE_TIME' if isinstance(value, dt.datetime) else 'TIME' if isinstance(value, dt.time) else 'DATE'
                    requests.append({'repeatCell': {
                        'range': grid_range(sid, b.coordinate),
                        'cell': {'userEnteredFormat': {'numberFormat': {'type': kind, 'pattern': b.number_format}}},
                        'fields': 'userEnteredFormat.numberFormat'}})
                else:
                    raise ValueError(f'A new cell format in {new.title}!{b.coordinate} requires manual reconciliation in Google Sheets.')
            requests.append({'updateCells': {
                'start': {'sheetId': sid, 'rowIndex': row-1, 'columnIndex': col-1},
                'rows': [{'values': [{'userEnteredValue': bv} if bv else {}]}],
                'fields': 'userEnteredValue'}})
    old_names = {n: v.attr_text for n, v in before.defined_names.items()}
    new_names = {n: v.attr_text for n, v in after.defined_names.items()}
    native_names = {n['name']: n for n in metadata.get('namedRanges', [])}
    for name in sorted(old_names.keys() | new_names.keys()):
        if old_names.get(name) == new_names.get(name):
            continue
        existing = native_names.get(name)
        if name not in new_names:
            if existing:
                requests.append({'deleteNamedRange': {'namedRangeId': existing['namedRangeId']}})
            continue
        destinations = list(after.defined_names[name].destinations)
        if len(destinations) != 1 or destinations[0][0] not in props:
            raise ValueError('Only single-sheet rectangular named ranges can be synced.')
        title, address = destinations[0]
        definition = {'name': name, 'range': grid_range(props[title]['sheetId'], address)}
        if existing:
            definition['namedRangeId'] = existing['namedRangeId']
            requests.append({'updateNamedRange': {'namedRange': definition, 'fields': 'range'}})
        else:
            requests.append({'addNamedRange': {'namedRange': definition}})
    return requests
