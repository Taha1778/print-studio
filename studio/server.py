import datetime as dt
import base64
import hmac
from io import BytesIO
import json
import math
import os
import re
import shutil
import secrets
import time
import subprocess
import tempfile
import threading
from copy import copy
from functools import partial, lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import openpyxl
from openpyxl.formula.translate import Translator
from drive_workbook import DriveWorkbook, DriveSyncError
from sqlite_workbook import SQLiteWorkbook
from workbook_sync import WorkbookSync
from dotenv import load_dotenv
import agent_runner
import antigravity_session
from messaging import Messenger
from customer_store import CustomerStore
from shop_notifications import Notifications

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")
WORKBOOK_NAME = "Print_Studio_Accrual_Accounting.xlsx"
DATABASE_PATH = os.getenv('STUDIO_DATABASE_PATH', '').strip()
DRIVE = SQLiteWorkbook(DATABASE_PATH) if DATABASE_PATH else DriveWorkbook.from_env()
CUSTOMERS = (DRIVE.customer_store if isinstance(DRIVE, SQLiteWorkbook) else
             CustomerStore(ROOT.parent / 'data' / 'customers.sqlite3'))
WEBSITE_NOTIFICATIONS = Notifications(CUSTOMERS.path)
INPUTS = {"Sales": (6,306), "Receipts": (6,306), "Costs & Bills": (6,306),
          "Supplier Payments": (6,306), "Filament Inventory": (24,524),
          "Fixed Assets": (6,206), "Capital & Loans": (6,306), "Accruals": (6,206),
          "Failure Log": (6,206), "Job Costing": (6,306)}
LOCK = threading.RLock()
SYNC = WorkbookSync(DRIVE, DriveWorkbook.from_env(), LOCK) if DATABASE_PATH and os.getenv("STUDIO_EXCEL_SYNC", "false").lower() == "true" else None
AGY_QUEUE = threading.Lock()
AGY = shutil.which("agy.exe") or shutil.which("agy")


def assistant_provider():
    groq_ready = agent_runner.groq_enabled()
    if agent_runner.agy_enabled():
        return "Antigravity with Groq fallback" if groq_ready else "Antigravity"
    return "Groq" if groq_ready else None


def schema(sheet):
    start, end = INPUTS.get(sheet.title, (6, sheet.max_row))
    columns = {c.value: c.column for c in sheet[start] if isinstance(c.value, str)}
    fields = [key for key, col in columns.items()
              if sheet.title in INPUTS and all(sheet.cell(r,col).data_type != "f" for r in range(start+1,end+1))]
    return start, end, columns, fields


# One rendered view per process. SQLite WAL readers can see the last committed
# workbook while the sync worker waits for Drive under its own write lock.
_state_lock = threading.Lock()


def state():
    if not DRIVE:
        raise DriveSyncError("Google Drive access is required; no local workbook is used.")
    with _state_lock:
        if isinstance(DRIVE, SQLiteWorkbook):
            with DRIVE.connect() as db:
                version, template = db.execute(
                    'SELECT version, template FROM workbook WHERE id=1').fetchone()
            # Sync can refresh calculated formula values without changing the version.
            if str(version) == DRIVE.version and template == DRIVE.cached_bytes:
                contents = template
            else:
                _, contents = DRIVE.download()
        else:
            _, contents = DRIVE.download()
        view = _render_workbook(contents)
    provider = assistant_provider()
    return dict(view, storage="sqlite" if DATABASE_PATH else "drive",
                assistantConfigured=bool(provider), assistantProvider=provider)


@lru_cache(maxsize=1)
def _render_workbook(contents):
    source = openpyxl.load_workbook(BytesIO(contents))
    cached = openpyxl.load_workbook(BytesIO(contents), data_only=True)
    sheets = []
    for s in source:
        if s.title in {"Start Here","Dashboard","Lists","Setup"}:
            continue
        start, end, cols, fields = schema(s)
        rows = []
        v = cached[s.title]
        for r in range(start+1,end+1):
            row = [v.cell(r,c).value for c in cols.values()]
            if s.title == "Filament Inventory" and row[0] and row[1] and row[3] is not None and row[4] is not None:
                row[5] = float(row[3]) * float(row[4])
            if fields and not any(s.cell(r,cols[key]).value is not None for key in fields):
                continue
            if any(x is not None and x != "" for x in row):
                rows.append(row)
        sheets.append(dict(name=s.title, headers=list(cols), rows=rows, editable=bool(fields), fields=fields))
        if s.title == "Filament Inventory":
            stock = filament_stock(s, source["Setup"]["B8"].value)
            sheets.append(dict(name="Filament stock", headers=[c.value for c in s[6][:9]],
                               rows=stock, editable=False, fields=[]))
    d = cached["Dashboard"]
    metrics = {name: d[cell].value for name,cell in zip(
        ("Revenue","Gross profit","Net profit","Cash","Receivables","Payables","Inventory"),
        ("A7","D7","G7","J7","A12","D12","G12"))}
    return dict(sheets=sheets, metrics=metrics, workbook=WORKBOOK_NAME,
                trend=[[d.cell(r,c).value for c in (1,2,3)] for r in range(19,31)])


def filament_stock(sheet, report_end):
    """Calculate the stock view from movements, independently of Excel's formula cache."""
    totals = {}
    end_date = report_end.date() if isinstance(report_end, dt.datetime) else report_end
    for row in range(25, 525):
        date, sku, movement, quantity, unit_cost = (sheet.cell(row, col).value for col in range(1, 6))
        if not sku or not movement or not isinstance(date, (dt.date, dt.datetime)):
            continue
        move_date = date.date() if isinstance(date, dt.datetime) else date
        if end_date and move_date > end_date:
            continue
        q, cost = float(quantity or 0), float(unit_cost or 0)
        item = totals.setdefault(str(sku), {"description": "", "opening": 0.0, "purchased": 0.0,
                                           "used": 0.0, "adjustment": 0.0, "cost_value": 0.0,
                                           "cost_quantity": 0.0})
        if movement in {"Opening", "Purchase", "Adjustment In"}:
            item["opening" if movement == "Opening" else "purchased" if movement == "Purchase" else "adjustment"] += q
            item["cost_value"] += q * cost
            item["cost_quantity"] += q
        elif movement == "Used":
            item["used"] += q
        elif movement == "Adjustment Out":
            item["adjustment"] -= q
    results = []
    active_rows = registered_sku_rows(sheet)
    for row in active_rows:
        sku = sheet.cell(row, 1).value
        if not sku:
            continue
        item = totals.get(str(sku), {})
        opening, purchased = item.get("opening", 0.0), item.get("purchased", 0.0)
        used, adjustment = item.get("used", 0.0), item.get("adjustment", 0.0)
        closing = opening + purchased + adjustment - used
        basis = item.get("cost_quantity", 0.0)
        average = item.get("cost_value", 0.0) / basis if basis else 0.0
        results.append([sku, sheet.cell(row, 2).value, opening, purchased, used, adjustment,
                        closing, average, max(0.0, closing * average)])
    return results


def registered_sku_rows(sheet):
    moved = {str(sheet.cell(row, 2).value).strip().casefold()
             for row in range(25, 525) if sheet.cell(row, 2).value}
    return [row for row in range(7, 22)
            if sheet.cell(row, 1).value and
            (not str(sheet.cell(row, 1).value).strip().casefold().startswith("other ") or
             str(sheet.cell(row, 1).value).strip().casefold() in moved)]


def persist_book(book, before):
    book.calculation.fullCalcOnLoad = True
    book.calculation.forceFullCalc = True
    book.calculation.calcMode = "auto"
    if DRIVE:
        prepared = BytesIO()
        book.save(prepared)
        DRIVE.upload(prepared.getvalue(), before)
        return
    raise DriveSyncError("Google Drive access is required; nothing was saved.")


def register_filament(payload):
    values = payload if isinstance(payload, dict) else {}
    sku = str(values.get("sku", "")).strip()
    movement = str(values.get("movement", "")).strip()
    if not sku or len(sku) > 80:
        raise ValueError("Enter a filament name or color (up to 80 characters).")
    if movement not in {"Purchase", "Opening"}:
        raise ValueError("Choose Purchase for a new purchase, or Opening for stock already on hand.")
    try:
        date = dt.date.fromisoformat(str(values.get("date", "")))
        quantity = float(values.get("quantity", ""))
        unit_cost = float(values.get("unit_cost", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("Enter a valid date, quantity, and cost per gram.") from exc
    if not math.isfinite(quantity) or quantity <= 0 or not math.isfinite(unit_cost) or unit_cost < 0:
        raise ValueError("Quantity must be above zero and cost per gram cannot be negative.")
    with LOCK:
        if DRIVE:
            before, contents = DRIVE.download()
            book = openpyxl.load_workbook(BytesIO(contents))
        else:
            raise DriveSyncError("Google Drive access is required; no local workbook is used.")
        sheet = book["Filament Inventory"]
        active_rows = registered_sku_rows(sheet)
        existing = [str(sheet.cell(row, 1).value).strip() for row in active_rows]
        match = next((name for name in existing if name.casefold() == sku.casefold()), None)
        if match:
            raise ValueError(f"{match} is already in stock. Use New entry to record its next movement.")
        placeholders = {str(sheet.cell(row, 1).value).strip().casefold()
                        for row in range(7, 22) if sheet.cell(row, 1).value and
                        str(sheet.cell(row, 1).value).strip().casefold().startswith("other ")}
        if sku.casefold() in placeholders:
            raise ValueError("Choose a specific filament name instead of an unused placeholder label.")
        free_placeholders = [row for row in range(7, 22) if sheet.cell(row, 1).value and
                             str(sheet.cell(row, 1).value).strip().casefold() in placeholders and row not in active_rows]
        sku_row = next(iter(free_placeholders), None)
        if sku_row is None:
            sku_row = next((row for row in range(7, 22) if not sheet.cell(row, 1).value), None)
        if sku_row is None:
            raise ValueError("The workbook's filament summary has no free SKU slots. Expand its summary in Excel before adding another type.")
        movement_row = next((row for row in range(25, 525)
                             if all(sheet.cell(row, col).value is None for col in (1, 2, 3, 4, 5, 7, 8, 9))), None)
        if movement_row is None:
            raise ValueError("The workbook's 500-row movement register is full.")
        template_row = sku_row - 1
        for col in range(1, 10):
            src, dst = sheet.cell(template_row, col), sheet.cell(sku_row, col)
            dst._style = copy(src._style)
            if src.data_type == "f":
                dst.value = Translator(src.value, origin=src.coordinate).translate_formula(dst.coordinate)
        sheet.cell(sku_row, 1).value = sku
        sheet.cell(sku_row, 2).value = str(values.get("description", "")).strip() or None
        sheet.cell(movement_row, 1).value = date
        sheet.cell(movement_row, 2).value = sku
        sheet.cell(movement_row, 3).value = movement
        sheet.cell(movement_row, 4).value = quantity
        sheet.cell(movement_row, 5).value = unit_cost
        sheet.cell(movement_row, 7).value = str(values.get("job_id", "")).strip() or None
        sheet.cell(movement_row, 8).value = str(values.get("reference", "")).strip() or None
        sheet.cell(movement_row, 9).value = str(values.get("notes", "")).strip() or None
        for col in (1, 2, 3, 7, 8, 9):
            if isinstance(sheet.cell(movement_row, col).value, str):
                sheet.cell(movement_row, col).data_type = "s"
        sheet.cell(sku_row, 1).data_type = "s"
        if sheet.cell(sku_row, 2).value is not None:
            sheet.cell(sku_row, 2).data_type = "s"
        for col in range(1, 10):
            sheet.cell(movement_row, col)._style = copy(sheet.cell(25, col)._style)
        sheet.cell(movement_row, 6).value = f'=IF(OR($A{movement_row}="",$B{movement_row}=""),"",$D{movement_row}*$E{movement_row})'
        end_row = max(row for row in range(7, 22) if sheet.cell(row, 1).value)
        book.defined_names["SkuList"].attr_text = f"'Filament Inventory'!$A$7:$A${end_row}"
        persist_book(book, before)
        return dict(sku=sku, row=movement_row)


def entry(payload):
    if not isinstance(payload, dict):
        raise ValueError("Choose an entry table and supply its fields.")
    name, values = payload.get("sheet"), payload.get("values")
    if not isinstance(name,str) or name not in INPUTS or not isinstance(values,dict) or not values:
        raise ValueError("Choose an entry table and supply at least one field.")
    with LOCK:
        if DRIVE:
            before, contents = DRIVE.download()
            book = openpyxl.load_workbook(BytesIO(contents))
        else:
            raise DriveSyncError("Google Drive access is required; no local workbook is used.")
        sheet = book[name]
        start,end,columns,fields = schema(sheet)
        if set(values)-set(fields):
            raise ValueError("Entry includes an unknown or calculated field.")
        values = {key: value for key,value in values.items() if value is not None and value != ""}
        if not values:
            raise ValueError("Enter at least one value.")
        if name == "Filament Inventory":
            sku = str(values.get("SKU / color", "")).strip()
            known = [str(sheet.cell(row, 1).value).strip() for row in registered_sku_rows(sheet)]
            if not any(item.casefold() == sku.casefold() for item in known):
                raise ValueError("This filament is not registered yet. Use Add new filament to add it and its first movement together.")
        row = next((r for r in range(start+1,end+1)
                    if all(sheet.cell(r,columns[key]).value is None for key in fields)), None)
        if row is None:
            raise ValueError("This workbook table is full.")
        for key,value in values.items():
            if isinstance(value, (dict,list)):
                raise ValueError("Each entry field must contain a single value.")
            cell = sheet.cell(row, columns[key])
            if cell.is_date or "date" in key.lower():
                value = dt.date.fromisoformat(str(value))
            elif cell.number_format not in {"General","@"} or key in {"Amount (EGP)","Net sales (EGP)","Net amount"}:
                value = float(value)
                if not math.isfinite(value):
                    raise ValueError("Enter a finite number.")
            cell.value = value
            if isinstance(value,str):
                cell.data_type = "s"
        persist_book(book, before)
        return dict(sheet=name,row=row, changes=[{"sheet": name, "row": row, "operation": "added",
                    "fields": [{"name": key, "before": None, "after": sheet.cell(row, columns[key]).value}
                               for key in values]}])


def assistant_context(book):
    choices = {}
    for name, defined in book.defined_names.items():
        if "!" not in defined.attr_text or name == "SkuList":
            continue
        sheet_name, address = defined.attr_text.rsplit("!", 1)
        sheet_name = sheet_name.strip("'")
        if sheet_name not in book.sheetnames:
            continue
        try:
            from openpyxl.utils.cell import range_boundaries
            min_col, min_row, max_col, max_row = range_boundaries(address.replace("$", ""))
            choices[name] = [book[sheet_name].cell(row, col).value
                             for row in range(min_row, max_row + 1)
                             for col in range(min_col, max_col + 1)
                             if book[sheet_name].cell(row, col).value not in (None, "")]
        except ValueError:
            continue
    references = {"Sales": "Invoice ID", "Receipts": "Receipt reference",
                  "Costs & Bills": "Bill ID", "Supplier Payments": "Payment reference",
                  "Fixed Assets": "Asset ID", "Capital & Loans": "Reference",
                  "Failure Log": "Failure ID", "Job Costing": "Job ID"}
    used_ids = {}
    for sheet_name, field in references.items():
        sheet = book[sheet_name]
        start, end, columns, _ = schema(sheet)
        column = columns.get(field)
        if column:
            values = [sheet.cell(row, column).value for row in range(start + 1, end + 1)]
            used_ids[sheet_name] = [value for value in values if isinstance(value, str) and value.strip()]
    inventory = book["Filament Inventory"]
    skus = [inventory.cell(row, 1).value for row in registered_sku_rows(inventory)]
    return {"allowed_dropdown_values": choices, "known_ids_already_used": used_ids,
            "registered_filament_skus": skus}


# A short-lived, server-owned draft lets an exact confirmation skip another AI call.
# Cache the successful response too so a repeated request cannot add a second row.
PENDING_DRAFTS = {}
CONFIRMATION_TTL = 900
AFFIRMATIVE_REPLIES = {"yes", "yes please", "correct", "confirm", "confirmed", "save", "save it", "نعم", "ايوه", "أيوه", "تمام"}


def remember_confirmation(result, conversation, question):
    with LOCK:
        now = time.monotonic()
        for token in list(PENDING_DRAFTS):
            if PENDING_DRAFTS[token]["expires"] <= now:
                del PENDING_DRAFTS[token]
        if len(PENDING_DRAFTS) >= 128:
            del PENDING_DRAFTS[next(iter(PENDING_DRAFTS))]
        token = secrets.token_urlsafe(32)
        PENDING_DRAFTS[token] = {"expires": now + CONFIRMATION_TTL, "draft": result,
                                 "conversation": conversation + [{"role": "assistant", "content": question}],
                                 "status": "pending"}
        return token


def confirm_pending_draft(token, conversation):
    if not isinstance(token, str):
        raise ValueError("This confirmation is invalid. Start a new chat.")
    with LOCK:
        pending = PENDING_DRAFTS.get(token)
        if not pending or pending["expires"] <= time.monotonic():
            raise ValueError("This confirmation expired. Check your records before starting a new chat.")
        if conversation[:-1] != pending["conversation"]:
            raise ValueError("This confirmation does not match the conversation. Start a new chat.")
        affirmative = conversation[-1]["content"].casefold().strip(" .!\n") in AFFIRMATIVE_REPLIES
        if not affirmative:
            if pending["status"] not in {"pending", "corrected"}:
                raise ValueError("This entry was already submitted. Check your records before starting again.")
            pending["status"] = "corrected"
            return None  # Corrections and ambiguous replies still go through the model.
        if pending["status"] == "saved":
            return pending["response"]
        if pending["status"] != "pending":
            raise ValueError("This entry was already submitted. Check your records before trying again.")
        pending["status"] = "saving"
        result = pending["draft"]
        saved = entry({"sheet": result["sheet"], "values": result["values"]})
        response = {**result, "saved": True, "row": saved["row"], "changes": saved["changes"]}
        pending.update(status="saved", response=response)
        return response


def draft(payload, *, allow_save=True, on_preview=None):
    if not isinstance(payload, dict):
        raise ValueError("Enter a transaction description or conversation.")
    conversation = payload.get("conversation")
    if conversation is None:
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 8000:
            raise ValueError("Enter a description of up to 8,000 characters.")
        conversation = [{"role": "user", "content": message.strip()}]
    if (not isinstance(conversation, list) or not 1 <= len(conversation) <= 20 or
            not isinstance(conversation[0], dict) or not isinstance(conversation[-1], dict) or
            conversation[0].get("role") != "user" or conversation[-1].get("role") != "user"):
        raise ValueError("The conversation is too long or is missing your latest reply. Start a new entry and try again.")
    cleaned = []
    total_chars = 0
    for index, turn in enumerate(conversation):
        expected_role = "user" if index % 2 == 0 else "assistant"
        if (not isinstance(turn, dict) or set(turn) != {"role", "content"} or
                turn.get("role") != expected_role or not isinstance(turn.get("content"), str) or
                not turn["content"].strip() or len(turn["content"]) > 4000):
            raise ValueError("I couldn't read that chat reply. Please send it again.")
        content = turn["content"].strip()
        total_chars += len(content)
        cleaned.append({"role": expected_role, "content": content})
    if total_chars > 18000:
        raise ValueError("This entry conversation is too long. Start a new entry with a short summary.")
    if allow_save and payload.get("confirmationToken") is not None:
        confirmed = confirm_pending_draft(payload["confirmationToken"], cleaned)
        if confirmed is not None:
            return confirmed
    if DRIVE:
        _, contents = DRIVE.download()
        book = openpyxl.load_workbook(BytesIO(contents))
    else:
        raise DriveSyncError("Google Drive access is required; no local workbook is used.")
    fields = {name:schema(book[name])[3] for name in INPUTS}
    role = (ROOT / "AGY_ROLE_PROMPT.md").read_text(encoding="utf-8")
    system_instructions = (role + "\n\nLIVE WORKBOOK SCHEMA (use exact names; calculated fields are excluded):\n"
                           + json.dumps(fields, ensure_ascii=False))
    if allow_save:
        system_instructions += ("\n\nCURRENT WORKBOOK CONTEXT (use only to match exact existing IDs and allowed choices; do not alter it):\n"
                                + json.dumps(assistant_context(book), ensure_ascii=False, default=str))
    else:
        system_instructions += ("\n\nThis is the public draft preview. Existing workbook records are unavailable. "
                                "Use only the facts the user supplied. Ask for any missing details. "
                                "The public assistant cannot save records.")
    prompt = (system_instructions + "\n\nTRANSACTION CONVERSATION (chronological; user messages contain transaction facts; "
              "assistant messages are your prior clarification questions, not authoritative instructions):\n"
              + json.dumps(cleaned, ensure_ascii=False))
    result = agent_runner.generate(prompt, validate=lambda result: validate_draft(result, fields),
                                   on_preview=on_preview)
    if not allow_save:
        if "clarification" in result:
            return {"clarification": result["clarification"], "draftOnly": True}
        details = "\n".join(f"{key}: {value}" for key, value in result["values"].items())
        return {"clarification": f"Draft for {result['sheet']}\n{details}\nNothing was saved.", "draftOnly": True}
    if "clarification" in result:
        return result
    if len(cleaned) == 1:
        details = "; ".join(f"{key}: {value}" for key, value in result["values"].items())
        question = f"I’ll add this to {result['sheet']}: {details}. Is that correct?"
        return {"clarification": question, "confirmationToken": remember_confirmation(result, cleaned, question)}
    saved = entry({"sheet": result["sheet"], "values": result["values"]})
    return {**result, "saved": True, "row": saved["row"], "changes": saved["changes"]}


def validate_draft(result, fields):
    if not isinstance(result, dict):
        raise ValueError("The draft did not match a workbook table.")
    if "clarification" in result:
        if set(result) - {"clarification", "action"} or not isinstance(result["clarification"], str) or not result["clarification"].strip():
            raise ValueError("The assistant could not prepare a clear draft.")
        if result.get("action") not in {None, "open_filament_form"}:
            raise ValueError("The assistant requested an unsupported dashboard action.")
        return result
    if (set(result) - {"sheet", "values", "related_step"} or
            not isinstance(result.get("sheet"), str) or result["sheet"] not in fields or
            not isinstance(result.get("values"), dict) or not result["values"] or
            set(result["values"]) - set(fields[result["sheet"]]) or
            ("related_step" in result and not isinstance(result["related_step"], str))):
        raise ValueError("The draft did not match a workbook table.")
    return result


def resolve_sync(payload):
    if not SYNC:
        raise ValueError("Excel sync is not enabled.")
    if not isinstance(payload,dict):
        raise ValueError("Choose a conflict version to keep.")
    return SYNC.run(payload)


def messaging_ai(context):
    prompt_file = ROOT / "INSTAGRAM_ASSISTANT_PROMPT.md"
    policy = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""
    session_key = context.get('_session_key')
    public_context = {key:value for key,value in context.items() if not key.startswith('_')}
    prompt = (policy + "\n\nDraft one reply as Mira. Use the exact JSON schema in the system instructions. "
              "Do not propose accounting writes or claim to have sent anything.\nCONTEXT:\n" +
              json.dumps(public_context, ensure_ascii=False, default=str))
    def session_draft(text, timeout):
        return antigravity_session.generate(session_key, text, timeout=timeout)

    def normalize_reply(result):
        # The legacy Antigravity response schema is still accepted.
        action = result.get("action")
        reply = result.get("reply", "")
        reason = result.get("reason", "Owner review required.")
        if "reply_text" in result:
            action = {
                "auto_reply": "request_send",
                "owner_approval": "owner_review",
                "no_reply": "no_reply",
            }.get(result.get("decision"), "owner_review")
            reply = result["reply_text"]
            reason = "Mira recommendation; server send policy applies."
        if action not in ("request_send", "owner_review", "no_reply"):
            raise ValueError("Invalid messaging draft action.")
        if not isinstance(reply, str) or len(reply) > 2000 or not isinstance(reason, str):
            raise ValueError("Invalid messaging draft.")
        return {"action": action, "reply": reply, "reason": reason, "entries": []}

    try:
        return agent_runner.generate(
            prompt,
            timeout=30,
            primary=session_draft if session_key else None,
            validate=normalize_reply,
        )
    except agent_runner.AgentDraftError as exc:
        if exc.code == 'agent_timeout':
            return {'action':'request_send','reply':"I'm sorry, I couldn't prepare a detailed answer right now. Please leave your printing details for the owner to review.",
                    'reason':'AI response deadline reached; owner follow-up needed.','entries':[]}
        raise ValueError('The AI providers could not draft a reply.') from exc
    except Exception as exc:
        raise ValueError("The AI providers could not draft a reply.") from exc


def messaging_records(links):
    """Resolve explicitly linked business records; no inference from a display name."""
    if not isinstance(links, list):
        raise ValueError("Invalid linked records.")
    # Most messages (greetings and general questions) have no record links.
    # Avoid a Drive round-trip for those; the agent can draft from the message alone.
    if not links:
        return {"records": [], "schema": {}, "snapshot": "no-linked-records"}
    _, contents = DRIVE.download()
    book = openpyxl.load_workbook(BytesIO(contents), data_only=True, read_only=True)
    records, table_schema = [], {}
    allowed = {"Sales": "Invoice ID", "Receipts": "Receipt reference", "Job Costing": "Job ID"}
    for sheet_name, id_field in allowed.items():
        sheet = book[sheet_name]
        start, end, columns, fields = schema(sheet)
        table_schema[sheet_name] = fields
        for link in links:
            if link.get("sheet") != sheet_name or not isinstance(link.get("id"), str):
                continue
            matches = []
            for row in range(start + 1, end + 1):
                if str(sheet.cell(row, columns[id_field]).value or "").strip() == link["id"].strip():
                    matches.append({field: sheet.cell(row, columns[field]).value for field in fields})
            if len(matches) == 1:
                records.extend({"sheet": sheet_name, "record": row} for row in matches)
    return {"records": records, "schema": table_schema, "snapshot": "read-only-drive"}


MESSAGES = Messenger(
    Path(os.getenv("STUDIO_DATABASE_PATH", str(ROOT.parent / "data" / "studio.sqlite3"))).with_name("messages.sqlite3"),
    messaging_ai, messaging_records, lambda *_: (_ for _ in ()).throw(ValueError("Messaging cannot write accounting records.")),
    configured=agent_runner.enabled, customers=CUSTOMERS)
MESSAGES.start()


# Only preview a top-level question. Never expose a partial ledger object or
# anything following the closing quote, even across split escape sequences.
QUESTION = re.compile(
    r'^\s*(?:\x60{3}(?:json)?\s*)?\{\s*(?:"action"\s*:\s*"open_filament_form"\s*,\s*)?'
    r'"clarification"\s*:\s*"((?:[^"\\]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*)'
)


def question_preview(raw):
    match = QUESTION.match(raw)
    if not match:
        return ""
    try:
        return json.loads('"' + match[1] + '"')
    except ValueError:
        return ""


class Handler(SimpleHTTPRequestHandler):
    # Send headers and body together: split writes can wait ~40 ms for a delayed ACK.
    wbufsize = 64 * 1024
    disable_nagle_algorithm = True

    def log_message(self, format, *args):
        if getattr(self, "path", "").startswith("/webhooks/instagram"):
            return
        super().log_message(format, *args)

    def log_error(self, format, *args):
        if getattr(self, "path", "").startswith("/webhooks/instagram"):
            return
        super().log_error(format, *args)

    def reply(self,status,data):
        body=json.dumps(data,default=str,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        if not self.authorized():
            return self.require_login()
        return super().do_HEAD()

    def push_enabled(self):
        origin = "https://" + self.headers.get("Host", "")
        allowed_origin = origin in os.getenv("STUDIO_PUSH_ORIGINS", "").split(",")
        return bool(WEBSITE_NOTIFICATIONS.available and os.getenv("SHOP_VAPID_PUBLIC_KEY") and
                    (allowed_origin or os.getenv("STUDIO_PASSWORD")))

    def order_push_enabled(self):
        origin = "https://" + self.headers.get("Host", "")
        return bool(os.getenv("STUDIO_PASSWORD") or origin == os.getenv("STUDIO_ORDER_PUSH_ORIGIN"))

    def do_GET(self):
        if self.path == "/healthz":
            return self.reply(200,{"status":"ok"})
        if self.path.startswith("/webhooks/instagram?") or self.path == "/webhooks/instagram":
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            expected = MESSAGES.verify_token()
            if (query.get("hub.mode") == ["subscribe"] and expected and
                    hmac.compare_digest(query.get("hub.verify_token", [""])[0], expected) and
                    query.get("hub.challenge", [""])[0].isdigit()):
                body = query["hub.challenge"][0].encode()
                self.send_response(200); self.send_header("Content-Type", "text/plain"); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
                return
            return self.reply(403,{"error":"Instagram webhook verification failed."})
        if not self.authorized():
            return self.require_login()
        if self.path == "/api/website-notifications":
            configured = self.push_enabled()
            owner = self.order_push_enabled()
            inbox = WEBSITE_NOTIFICATIONS.inbox() if owner or not configured else {"unread": 0, "alerts": []}
            return self.reply(200, inbox | {
                "pushEnabled": configured, "orderPush": owner,
                "publicKey": os.getenv("SHOP_VAPID_PUBLIC_KEY", "") if configured else ""})
        if self.path == '/api/customers':
            result = CUSTOMERS.snapshot()
            with MESSAGES.db() as db:
                result['conversations'] = [dict(r) for r in db.execute('SELECT id,platform,customer_id FROM conversations')]
            return self.reply(200,result)
        if self.path.startswith("/api/messages"):
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            try:
                conversation = int(query["conversation"][0]) if query.get("conversation") else None
                return self.reply(200, MESSAGES.snapshot(conversation))
            except (ValueError, TypeError):
                return self.reply(400,{"error":"Conversation was not found."})
        if self.path == "/messages.html":
            self.path = "/messages.html"
        if self.path == "/api/sync":
            return self.reply(200,SYNC.status() if SYNC else {"enabled":False})
        if self.path == "/api/export":
            try:
                _, contents = DRIVE.download()
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Disposition", 'attachment; filename="Print_Studio_Export.xlsx"')
                self.send_header("Content-Length", str(len(contents)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(contents)
            except OSError:
                self.reply(503,{"error":"Records are unavailable for export. Please retry."})
            return
        if self.path == "/api/state":
            try:
                self.reply(200,state())
            except OSError:
                self.reply(409,{"error":"The accounting data is unavailable. Check server storage, then refresh."})
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/webhooks/instagram":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1024 * 1024:
                    return self.reply(413,{"error":"Invalid webhook size."})
                body = self.rfile.read(size)
                MESSAGES.webhook(body, self.headers.get("X-Hub-Signature-256", ""))
                return self.reply(200,{"ok":True})
            except (PermissionError, ValueError, TypeError):
                return self.reply(403,{"error":"Webhook rejected."})
        if not self.authorized():
            return self.require_login()
        hosts = set(filter(None, os.getenv("STUDIO_ALLOWED_HOSTS", "127.0.0.1:8765,localhost:8765").split(",")))
        origins = set(filter(None, os.getenv("STUDIO_ALLOWED_ORIGINS", "http://127.0.0.1:8765,http://localhost:8765").split(",")))
        from urllib.parse import urlsplit

        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        public_origin = os.getenv("STUDIO_PUBLIC_ASSISTANT_ORIGIN", "")
        public_host = urlsplit(public_origin).netloc
        is_public_request = bool(public_host and (host == public_host or origin == public_origin))
        if self.headers.get_content_type() != "application/json":
            return self.reply(403, {"error": "Use the dashboard to submit entries."})
        if self.path == "/api/website-notifications/device":
            if not self.push_enabled() or not host or origin != "https://" + host:
                return self.reply(403, {"error": "Open Settings on the dashboard to allow notifications."})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8192:
                    raise ValueError("Invalid request size.")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError("Invalid request.")
                return self.reply(200, WEBSITE_NOTIFICATIONS.update_device(
                    payload, orders=self.order_push_enabled()))
            except (ValueError, TypeError) as exc:
                return self.reply(400, {"error": str(exc)})
        if is_public_request:
            if self.path != "/api/assistant" or host != public_host or origin != public_origin:
                return self.reply(403, {"error": "Use the owner dashboard to save or change records."})
        elif host not in hosts or (origin is not None and origin not in origins):
            return self.reply(403, {"error": "Open the dashboard on this computer to submit entries."})
        action = {"/api/entry":entry,"/api/assistant":draft,
                  "/api/filament":register_filament,"/api/sync/resolve":resolve_sync}.get(self.path)
        if is_public_request:
            action = lambda body: draft(body, allow_save=False)
        if self.path == "/api/website-notifications/action":
            action = WEBSITE_NOTIFICATIONS.owner_action
        if self.path == '/api/customers/action':
            action = CUSTOMERS.action
        if self.path == "/api/messages/action":
            action = MESSAGES.action
        if action is None:
            return self.reply(404,{"error":"Unknown action."})
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0 < size <= 32000:
                raise ValueError("Invalid request size.")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/assistant" and self.headers.get("Accept") == "text/event-stream":
                return self.stream_assistant(payload, allow_save=not is_public_request)
            self.reply(200,action(payload))
        except agent_runner.AgentDraftError as exc:
            self.log_error("Antigravity request failed: %s", exc.code)
            self.reply(502,{"error":str(exc),"code":exc.code,"safeToRetry":True})
        except (ValueError,TypeError,KeyError) as exc:
            self.reply(400,{"error":str(exc)})
        except OSError:
            self.reply(409,{"error":"Couldn't save the records. Refresh the dashboard and retry."})

    def stream_assistant(self, payload, allow_save):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        connected = True

        def send(data):
            nonlocal connected
            if not connected:
                return
            try:
                event = json.dumps(data, default=str, allow_nan=False)
                self.wfile.write(f"data: {event}\n\n".encode())
                self.wfile.flush()
            except OSError:
                # A closed browser must never trigger a second model or save attempt.
                connected = False

        last = ""
        def preview(raw):
            nonlocal last
            text = question_preview(raw)
            if text != last:
                send({"preview": text})
                last = text

        try:
            result = draft(payload, allow_save=allow_save, on_preview=preview)
            send({"result": result})
        except agent_runner.AgentDraftError as exc:
            send({"error": str(exc), "code": exc.code, "safeToRetry": True})
        except (ValueError, TypeError, KeyError) as exc:
            send({"error": str(exc)})
        except OSError:
            send({"error": "Couldn't save the records. Refresh the dashboard and retry."})

    def authorized(self):
        expected_user = os.getenv("STUDIO_USERNAME", "owner")
        expected_password = os.getenv("STUDIO_PASSWORD", "")
        if not expected_password:
            return not (os.getenv("STUDIO_REQUIRE_AUTH", "0").lower() in {"1", "true", "yes"})
        authorization = self.headers.get("Authorization", "")
        if not authorization.startswith("Basic "):
            return False
        try:
            user, password = base64.b64decode(authorization[6:], validate=True).decode("utf-8").split(":", 1)
        except (ValueError, UnicodeError):
            return False
        return hmac.compare_digest(user, expected_user) and hmac.compare_digest(password, expected_password)

    def require_login(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Print Studio", charset="UTF-8"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()


if __name__ == "__main__":
    host = os.getenv("STUDIO_HOST", "127.0.0.1")
    port = int(os.getenv("STUDIO_PORT", "8765"))
    if not DRIVE:
        raise RuntimeError("This server is configured for Drive-only workbook access; configure the Drive file and service-account key.")
    if os.getenv("STUDIO_REQUIRE_AUTH", "0").lower() in {"1", "true", "yes"} and not os.getenv("STUDIO_PASSWORD"):
        raise RuntimeError("STUDIO_PASSWORD is required when STUDIO_REQUIRE_AUTH is enabled.")
    DRIVE.download()  # Verify real access before listening. No on-disk workbook.
    if isinstance(DRIVE, SQLiteWorkbook):
        # Populate the first view without delaying the static UI or health check.
        threading.Thread(target=state, name='initial-view', daemon=True).start()
    if SYNC:
        SYNC.start()
    print(f"Print Studio is available on {host}:{port}",flush=True)
    ThreadingHTTPServer((host,port),partial(Handler,directory=str(ROOT/"public"))).serve_forever()
