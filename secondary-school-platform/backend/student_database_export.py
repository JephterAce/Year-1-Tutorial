"""Owner/admin student-database export (flat CSV + Excel .xlsx).

Privacy contract:
- Admin-session only, capability ``export.download`` (owner role only under
  admin_policy.ROLE_CAPABILITIES); every download is audit-logged with counts
  only, never student payloads.
- Allow-listed columns only. Password hashes, session/token material and any
  other secret columns are never selected, even if present in the schema.
- Optional profile columns (gender, date of birth, school, phone, parent
  email) are included automatically when the registration schema provides
  them and exported blank until then, so this module needs no change when
  those columns land.
- Responses are ``Cache-Control: no-store`` attachments.

Monthly delivery: ``python student_database_export.py monthly`` emails both
files to STUDENT_EXPORT_RECIPIENT (default the owner) through the existing
SMTP_* relay settings, but only when STUDENT_EXPORT_MONTHLY_ENABLED is true.
``monthly --write DIR`` writes the files instead (used by the scheduled
month-end job, which then emails them and uploads them to Google Drive).
The .xlsx writer is standard-library only, so no new dependency is needed.
"""
import csv
import io
import os
import re
import smtplib
import sys
import zipfile
from datetime import date, datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from xml.sax.saxutils import escape as _xml_escape

from flask import Blueprint, Response, current_app, jsonify, request

from admin_policy import require
from database import connection, table_columns
from export_serialization import _csv_safe

student_database_export = Blueprint("student_database_export", __name__)

DEFAULT_RECIPIENT = "emmanuelbjephter@gmail.com"

# (export header, candidate students columns in preference order)
_FIELD_SOURCES = (
    ("full_name", ("full_name", "display_name")),
    ("email", ("email",)),
    ("gender", ("gender", "sex")),
    ("date_of_birth", ("date_of_birth", "dob", "birth_date")),
    ("age", ("age",)),
    ("class", ("class_level", "class_name", "class")),
    ("school", ("school_name", "school")),
    ("phone", ("phone_number", "phone", "mobile_number", "mobile")),
    ("parent_email", ("parent_email", "guardian_email")),
    ("registration_date", ("created_at", "registered_at", "registration_date")),
)
HEADERS = [name for name, _ in _FIELD_SOURCES] + ["entitlements_summary"]
# Defence in depth: never select these even if a candidate list is edited.
_FORBIDDEN = ("password", "hash", "token", "secret", "session", "otp", "code")
_MAX_TOPIC_TITLES = 20


def _admin(capability):
    from admin_auth import authenticate_admin
    session = authenticate_admin(request.cookies.get("learnwise_admin_session"))
    if not session:
        return None, (jsonify({"error": "unauthenticated"}), 401)
    try:
        require(session["principal"], capability)
    except PermissionError:
        return None, (jsonify({"error": "forbidden"}), 403)
    return session, None


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _age_on(dob, today):
    if dob is None or dob > today:
        return ""
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return years if 0 <= years <= 120 else ""


def _entitlement_summaries(conn, columns):
    """{student_id: summary} from topic entitlements + bundle entitlements."""
    summaries = {}

    def add(student_id, part):
        summaries.setdefault(str(student_id), []).append(part)

    if {"student_id", "topic_id"} <= columns.get("entitlements", set()):
        revoked = "AND e.revoked_at IS NULL" if "revoked_at" in columns["entitlements"] else ""
        has_topics = {"id", "title"} <= columns.get("topics", set())
        if has_topics:
            sql = (
                "SELECT e.student_id, t.title, t.class_level FROM entitlements e "
                "JOIN topics t ON t.id = e.topic_id WHERE true " + revoked +
                " ORDER BY e.student_id, t.class_level, t.title"
            )
        else:
            sql = ("SELECT e.student_id, NULL AS title, NULL AS class_level "
                   "FROM entitlements e WHERE true " + revoked)
        per_student = {}
        for row in conn.execute(sql).fetchall():
            label = (row.get("title") or "").strip()
            if label and row.get("class_level"):
                label = f"{label} ({row['class_level']})"
            per_student.setdefault(str(row["student_id"]), []).append(label)
        for student_id, titles in per_student.items():
            shown = [t for t in titles if t][:_MAX_TOPIC_TITLES]
            extra = len(titles) - len(shown)
            detail = "; ".join(shown) + (f"; +{extra} more" if extra > 0 else "")
            add(student_id, f"Topics: {len(titles)} active" + (f" [{detail}]" if detail else ""))

    if {"student_id", "service_code", "expires_at"} <= columns.get("bundle_entitlements", set()):
        rows = conn.execute(
            "SELECT student_id, service_code, max(expires_at) AS expires_at "
            "FROM bundle_entitlements GROUP BY student_id, service_code "
            "ORDER BY student_id, service_code"
        ).fetchall()
        now = datetime.now(timezone.utc)
        per_student = {}
        for row in rows:
            expires = row["expires_at"]
            if isinstance(expires, datetime) and expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            state = "active" if isinstance(expires, datetime) and expires > now else "expired"
            until = expires.date().isoformat() if isinstance(expires, datetime) else ""
            per_student.setdefault(str(row["student_id"]), []).append(
                f"{row['service_code']} ({state}" + (f" until {until}" if until else "") + ")")
        for student_id, parts in per_student.items():
            add(student_id, "Bundles: " + "; ".join(parts))

    return {sid: " | ".join(parts) for sid, parts in summaries.items()}


def fetch_student_rows(conn=None, today=None):
    """Allow-listed student rows as dicts keyed by HEADERS. No secrets."""
    today = today or datetime.now(timezone.utc).date()
    own = conn is None
    if own:
        ctx = connection()
        conn = ctx.__enter__()
    try:
        columns = table_columns(
            conn, "students", "entitlements", "bundle_entitlements", "topics")
        student_columns = columns.get("students", set())
        select, sources = ["id"], {}
        for header, candidates in _FIELD_SOURCES:
            chosen = next(
                (c for c in candidates
                 if c in student_columns
                 and not any(bad in c for bad in _FORBIDDEN)),
                None)
            sources[header] = chosen
            if chosen:
                select.append(chosen)
        where = " WHERE is_synthetic_qa = false" if "is_synthetic_qa" in student_columns else ""
        order = "created_at, id" if "created_at" in student_columns else "id"
        rows = conn.execute(
            f"SELECT {', '.join(select)} FROM students{where} ORDER BY {order}"
        ).fetchall()
        summaries = _entitlement_summaries(conn, columns)
    finally:
        if own:
            ctx.__exit__(None, None, None)

    exported = []
    for row in rows:
        record = {}
        for header, _ in _FIELD_SOURCES:
            column = sources[header]
            value = row.get(column) if column else None
            if header == "date_of_birth":
                dob = _as_date(value)
                record[header] = dob.isoformat() if dob else ""
            elif header == "registration_date":
                stamp = value.isoformat() if isinstance(value, (datetime, date)) else (value or "")
                record[header] = str(stamp)[:10]
            elif header == "age":
                record[header] = value if isinstance(value, int) and 0 <= value <= 120 else ""
            else:
                record[header] = "" if value is None else str(value).strip()
        if record["age"] == "":
            record["age"] = _age_on(_as_date(record["date_of_birth"]), today)
        record["entitlements_summary"] = summaries.get(str(row["id"]), "None")
        exported.append(record)
    return exported


def rows_to_csv_bytes(rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(HEADERS)
    for row in rows:
        writer.writerow([_csv_safe(row.get(header, "")) for header in HEADERS])
    # BOM so Excel opens UTF-8 names correctly.
    return output.getvalue().encode("utf-8-sig")


def _column_letter(index):
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _xlsx_cell(ref, value, style=None):
    style_attr = f' s="{style}"' if style is not None else ""
    if isinstance(value, int) and not isinstance(value, bool):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    text = _INVALID_XML.sub("", str(value if value is not None else ""))
    # inlineStr is never evaluated as a formula, so =/+/-/@ values stay inert.
    return (f'<c r="{ref}" t="inlineStr"{style_attr}>'
            f'<is><t xml:space="preserve">{_xml_escape(text)}</t></is></c>')


def rows_to_xlsx_bytes(rows):
    """Minimal valid .xlsx (one sheet, bold header, freeze panes, filter)."""
    widths = [26, 30, 10, 14, 7, 10, 26, 16, 30, 16, 70]
    cols = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{widths[i] if i < len(widths) else 18}" customWidth="1"/>'
        for i in range(len(HEADERS)))
    sheet_rows = [
        '<row r="1">' + "".join(
            _xlsx_cell(f"{_column_letter(i)}1", header, style=1)
            for i, header in enumerate(HEADERS)) + "</row>"
    ]
    for number, row in enumerate(rows, start=2):
        sheet_rows.append(
            f'<row r="{number}">' + "".join(
                _xlsx_cell(f"{_column_letter(i)}{number}", row.get(header, ""))
                for i, header in enumerate(HEADERS)) + "</row>")
    last = f"{_column_letter(len(HEADERS) - 1)}{len(rows) + 1}"
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        f"<cols>{cols}</cols><sheetData>{''.join(sheet_rows)}</sheetData>"
        f'<autoFilter ref="A1:{last}"/></worksheet>'
    )
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Students" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            "</styleSheet>"),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content.encode("utf-8"))
    return buffer.getvalue()


def export_filename(extension, when=None):
    when = when or datetime.now(timezone.utc)
    return f"think-tank-students-{when:%Y-%m-%d}.{extension}"


def build_export(fmt, rows=None, when=None):
    rows = fetch_student_rows() if rows is None else rows
    if fmt == "csv":
        return rows_to_csv_bytes(rows), "text/csv; charset=utf-8", export_filename("csv", when)
    if fmt == "xlsx":
        return (rows_to_xlsx_bytes(rows),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                export_filename("xlsx", when))
    raise ValueError("format must be csv or xlsx")


@student_database_export.get("/api/v1/admin/student-database-export")
def download_student_database():
    session, error = _admin("export.download")
    if error:
        return error
    if os.environ.get("BULK_EXPORTS_PAUSED", "").strip().lower() in {"1", "true", "yes", "on"}:
        return jsonify({"error": "bulk_exports_paused",
                        "message": "Bulk exports are paused to protect the free database allowance. They resume in January."}), 503
    fmt = (request.args.get("format") or "xlsx").strip().lower()
    if fmt not in {"csv", "xlsx"}:
        return jsonify({"error": "invalid_format", "allowed": ["csv", "xlsx"]}), 400
    try:
        rows = fetch_student_rows()
        payload, content_type, filename = build_export(fmt, rows=rows)
    except Exception:
        current_app.logger.exception("Student database export failed")
        return jsonify({"error": "student_export_unavailable"}), 503
    try:
        from admin_auth import record_admin_audit
        record_admin_audit(
            session["admin_id"], "student_database_export_downloaded",
            "student_database_export", filename,
            {"format": fmt, "record_count": len(rows)})
    except Exception:
        current_app.logger.exception("Student database export audit failed")
        return jsonify({"error": "student_export_audit_unavailable"}), 503
    response = Response(payload, content_type=content_type)
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Record-Count"] = str(len(rows))
    return response


def _valid_email(value):
    if not isinstance(value, str):
        return False
    address = parseaddr(value.strip())[1]
    return bool(address and address == value.strip() and "@" in address)


def build_monthly_email(rows, when=None):
    when = when or datetime.now(timezone.utc)
    recipient = os.environ.get("STUDENT_EXPORT_RECIPIENT", DEFAULT_RECIPIENT).strip()
    if not _valid_email(recipient):
        raise RuntimeError("STUDENT_EXPORT_RECIPIENT is invalid")
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = f"Think Tank student database export - {when:%B %Y} ({len(rows)} students)"
    message.set_content(
        "Attached is the month-end Think Tank student database export "
        f"({len(rows)} students, generated {when:%Y-%m-%d %H:%M} UTC) in Excel "
        "(.xlsx) and CSV formats.\n\n"
        "Fields: full name, email, gender, date of birth, age, class, school, "
        "phone, parent email, registration date and entitlements summary. "
        "No passwords or secrets are included.\n\n"
        "This file contains personal data. Keep it private, do not forward it, "
        "and delete older copies you no longer need.\n")
    for fmt, subtype in (("xlsx", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                         ("csv", "csv")):
        payload, _, filename = build_export(fmt, rows=rows, when=when)
        message.add_attachment(payload, maintype="application", subtype=subtype,
                               filename=filename)
    return message


def send_monthly_export(rows=None, when=None):
    """Email the export via the configured SMTP relay. Off unless enabled."""
    if os.environ.get("STUDENT_EXPORT_MONTHLY_ENABLED", "").strip().lower() not in {"1", "true", "yes"}:
        raise RuntimeError(
            "Monthly student export email is disabled; set "
            "STUDENT_EXPORT_MONTHLY_ENABLED=true only when SMTP sending is approved.")
    host = os.environ.get("SMTP_HOST", "").strip()
    username = os.environ.get("SMTP_USERNAME", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    if not (host and username and password):
        raise RuntimeError("SMTP_HOST, SMTP_USERNAME and SMTP_PASSWORD must be configured.")
    sender = os.environ.get("SMTP_FROM", username).strip()
    if not _valid_email(sender):
        raise RuntimeError("SMTP_FROM is invalid")
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
    except ValueError:
        raise RuntimeError("SMTP_PORT must be an integer") from None
    if not 1 <= port <= 65535:
        raise RuntimeError("SMTP_PORT is out of range")
    rows = fetch_student_rows() if rows is None else rows
    message = build_monthly_email(rows, when=when)
    message["From"] = sender
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
            smtp.login(username, password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            smtp.login(username, password)
            smtp.send_message(message)
    return {"recipient": message["To"], "record_count": len(rows)}


def write_export_files(directory, rows=None, when=None):
    os.makedirs(directory, exist_ok=True)
    rows = fetch_student_rows() if rows is None else rows
    paths = []
    for fmt in ("xlsx", "csv"):
        payload, _, filename = build_export(fmt, rows=rows, when=when)
        path = os.path.join(directory, filename)
        with open(path, "wb") as handle:
            handle.write(payload)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        paths.append(path)
    return paths, len(rows)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"monthly", "csv", "xlsx"}:
        print("Usage: python student_database_export.py monthly [--write DIR] | csv|xlsx --write DIR",
              file=sys.stderr)
        return 2
    write_dir = None
    if "--write" in argv:
        index = argv.index("--write")
        if index + 1 >= len(argv):
            print("--write needs a directory", file=sys.stderr)
            return 2
        write_dir = argv[index + 1]
    try:
        if write_dir:
            paths, count = write_export_files(write_dir)
            print(f"Wrote {count} student(s) to: " + ", ".join(paths))
            return 0
        if argv[0] != "monthly":
            print("--write DIR is required for csv/xlsx", file=sys.stderr)
            return 2
        result = send_monthly_export()
        print(f"Sent {result['record_count']} student(s) to {result['recipient']}.")
        return 0
    except Exception as exc:
        # Error text only; never student data.
        print(f"Student export failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
