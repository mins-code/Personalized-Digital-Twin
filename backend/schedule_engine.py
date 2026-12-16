"""Gemini-assisted extraction for timetable grids and academic calendars."""
import json
import os
import re
from datetime import datetime

try:
    import fitz
    _FITZ_IMPORT_ERROR = None
except (ImportError, OSError) as exc:
    fitz = None
    _FITZ_IMPORT_ERROR = str(exc)
from google import genai
from google.genai import types

_PDF_READ_ERRORS = (OSError, RuntimeError) + ((fitz.FileDataError,) if fitz else ())

MAX_SCHEDULE_PAGES = 12
DAYS = {
    'monday': 0, 'mon': 0, 'tuesday': 1, 'tue': 1, 'tues': 1,
    'wednesday': 2, 'wed': 2, 'thursday': 3, 'thu': 3, 'thur': 3,
    'friday': 4, 'fri': 4, 'saturday': 5, 'sat': 5, 'sunday': 6, 'sun': 6,
}
EVENT_TYPES = {
    'class', 'internal_assessment', 'semester_exam', 'assignment_deadline',
    'project_deadline', 'holiday', 'other', 'exam', 'deadline',
}

EVENT_SCHEMA = {
    'type': 'OBJECT',
    'properties': {
        'title': {'type': 'STRING'},
        'subject': {'type': 'STRING'},
        'event_type': {'type': 'STRING'},
        'day': {'type': 'STRING'},
        'event_date': {'type': 'STRING'},
        'start_time': {'type': 'STRING'},
        'end_time': {'type': 'STRING'},
        'variant': {'type': 'STRING'},
        'page': {'type': 'INTEGER'},
        'confidence': {'type': 'NUMBER'},
        'notes': {'type': 'STRING'},
    },
    # Dated calendar items may be all-day events, so times are optional.
    'required': ['title', 'event_type', 'confidence'],
}
RESPONSE_SCHEMA = {
    'type': 'OBJECT',
    'properties': {
        'title': {'type': 'STRING'},
        'effective_from': {'type': 'STRING'},
        'effective_to': {'type': 'STRING'},
        'variants': {
            'type': 'ARRAY',
            'items': {
                'type': 'OBJECT',
                'properties': {
                    'label': {'type': 'STRING'},
                    'events': {'type': 'ARRAY', 'items': EVENT_SCHEMA},
                },
                'required': ['label', 'events'],
            },
        },
        'events': {'type': 'ARRAY', 'items': EVENT_SCHEMA},
        'warnings': {'type': 'ARRAY', 'items': {'type': 'STRING'}},
    },
    'required': ['title', 'events', 'variants', 'warnings'],
}


def _client():
    key = os.environ.get('GEMINI_API_KEY')
    if not key:
        raise RuntimeError('Set GEMINI_API_KEY to extract timetable or calendar documents.')
    return genai.Client(api_key=key)


def _time_value(value):
    raw = str(value or '').strip().upper().replace('.', ':')
    if not raw:
        return None
    match = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?', raw)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridian = match.group(3)
    if minute > 59 or hour > 24 or (hour == 24 and minute):
        return None
    if meridian:
        if hour < 1 or hour > 12:
            return None
        hour = hour % 12 + (12 if meridian == 'PM' else 0)
    if hour > 23:
        return None
    return f'{hour:02d}:{minute:02d}'


def _date_value(value):
    raw = str(value or '').strip()
    if not raw:
        return None
    for pattern in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y'):
        try:
            return datetime.strptime(raw[:10], pattern).date().isoformat()
        except ValueError:
            continue
    return None


def _source_parts(path, mime_type):
    parts = []
    extracted_text = []
    warnings = []
    if mime_type == 'application/pdf':
        if fitz is None:
            raise ValueError(
                "Reading timetable PDFs is unavailable because Windows blocked PyMuPDF's native component. "
                "Ask your administrator to allow the installed PyMuPDF package, then restart CogniSync."
            )
        try:
            with fitz.open(path) as document:
                if not document.page_count:
                    raise ValueError('The uploaded PDF is empty.')
                if document.page_count > MAX_SCHEDULE_PAGES:
                    warnings.append(f'Only the first {MAX_SCHEDULE_PAGES} of {document.page_count} PDF pages were processed.')
                for page_index, page in enumerate(document[:MAX_SCHEDULE_PAGES], start=1):
                    page_text = page.get_text('text').strip()
                    if page_text:
                        extracted_text.append(f'PAGE {page_index}\n{page_text[:12000]}')
                    # Send the page image as well as text so table geometry,
                    # merged cells, multi-period blocks and visual legends survive.
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(1.55, 1.55), alpha=False)
                    parts.append(types.Part.from_bytes(data=pixmap.tobytes('png'), mime_type='image/png'))
        except _PDF_READ_ERRORS as exc:
            raise ValueError(f'Could not read this PDF: {exc}') from exc
    else:
        with open(path, 'rb') as source:
            parts.append(types.Part.from_bytes(data=source.read(), mime_type=mime_type))
    return extracted_text, parts, warnings


def _generate(prompt, parts):
    primary = os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')
    fallback = os.environ.get('GEMINI_FALLBACK_MODEL', 'gemini-3.5-flash-lite')
    models = [primary] + ([fallback] if fallback and fallback != primary else [])
    errors = []
    with _client() as client:
        for model in models:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=[prompt, *parts],
                    config=types.GenerateContentConfig(
                        response_mime_type='application/json',
                        response_schema=RESPONSE_SCHEMA,
                        temperature=0.1,
                    ),
                )
                parsed = response.parsed
                if parsed is None:
                    parsed = json.loads(response.text or '{}')
                if hasattr(parsed, 'model_dump'):
                    parsed = parsed.model_dump()
                return dict(parsed)
            except Exception as exc:
                errors.append(f'{model}: {exc}')
    raise RuntimeError('Gemini could not extract the schedule. ' + ' | '.join(errors))


def _normalise_event(raw, category, default_variant, default_page=1):
    day = str(raw.get('day') or '').strip().lower()
    event_date = _date_value(raw.get('event_date'))
    event_type = str(raw.get('event_type') or ('class' if category == 'timetable' else 'other')).strip().lower()
    if event_type not in EVENT_TYPES:
        event_type = 'class' if category == 'timetable' else 'other'
    day_index = DAYS.get(day) if day else None
    # Class events are recurring; calendar items are dated one-off events.
    # Keep uncertain rows as editable drafts. Activation requires a missing
    # weekday or calendar date to be corrected in the review table.
    title = re.sub(r'\s+', ' ', str(raw.get('title') or '').strip())[:180]
    if not title:
        return None
    confidence = raw.get('confidence', 0.5)
    try:
        confidence = min(1.0, max(0.0, float(confidence)))
    except (TypeError, ValueError):
        confidence = 0.5
    notes = str(raw.get('notes') or '').strip()[:500]
    start_time = _time_value(raw.get('start_time'))
    end_time = _time_value(raw.get('end_time'))
    if start_time and end_time and start_time >= end_time:
        notes = (notes + ' Time range needs review.').strip()
        start_time = end_time = None
        confidence = min(confidence, 0.4)
    try:
        page = max(1, int(raw.get('page') or default_page))
    except (TypeError, ValueError):
        page = default_page
    return {
        'title': title,
        'subject': (str(raw.get('subject') or '').strip()[:120] or None),
        'event_type': event_type,
        'day_of_week': day_index,
        'event_date': event_date,
        'start_time': start_time,
        'end_time': end_time,
        'schedule_variant': (str(raw.get('variant') or default_variant or 'default').strip()[:100]),
        'source_page': page,
        'extraction_confidence': confidence,
        'extraction_notes': notes or None,
    }


def extract_schedule(path, mime_type, category='timetable'):
    """Extract recurring grid rows or dated calendar events from PDFs/images.

    Gemini Vision receives rendered PDF pages, allowing scanned files, ruled
    grids, merged periods, headers and course-code legends to be inspected.
    """
    if category not in ('timetable', 'calendar'):
        raise ValueError('Schedule category must be timetable or calendar.')
    text_pages, image_parts, source_warnings = _source_parts(path, mime_type)
    if not image_parts:
        raise ValueError('No readable pages or images were found in the upload.')
    if category == 'timetable':
        instructions = (
            'Extract a weekly recurring class timetable from the supplied page images and any text. '
            'Read the day rows and time column headers. Split merged cells into their full time range. '
            'Skip breaks, lunch, blank cells, room-only labels and approval signatures. Resolve course codes '
            'using the course-code legend on the page, retaining the code in the title when useful. '
            'Keep parallel timetable layouts (for example different sections/classrooms) as separate variants '
            'using the header label; never merge their events. Class meetings are recurring events with day names, '
            'start/end times, course subject, page number and confidence. Mark uncertain text/times in notes and '
            'lower confidence. Include the timetable effective date/range only when printed.'
        )
    else:
        instructions = (
            'Extract dated academic calendar events only. Include event title, event type, subject if shown, '
            'ISO event date, start/end time if shown, page number and confidence. Preserve exams, internal '
            'assessments, assignment/project deadlines, holidays and other academic events. Do not invent '
            'missing dates or times; explain ambiguity in notes and lower confidence.'
        )
    text_context = '\n\n'.join(text_pages)[:50000] or '(No selectable PDF text; inspect the page images.)'
    prompt = (
        'You are extracting a student timetable/calendar. Return only facts visible in the source. '
        'Use 24-hour HH:MM times, weekday names, and ISO YYYY-MM-DD dates. Confidence is a number from 0 to 1. '
        f'{instructions}\n\nSelectable source text:\n{text_context}'
    )
    result = _generate(prompt, image_parts)
    variants = result.get('variants') or []
    if category == 'timetable' and not variants and result.get('events'):
        variants = [{'label': 'default', 'events': result['events']}]
    if category == 'calendar' and not variants:
        variants = [{'label': 'default', 'events': result.get('events') or []}]
    normalised_variants = []
    for variant in variants:
        label = str(variant.get('label') or 'default').strip()[:100]
        rows = []
        for raw in variant.get('events') or []:
            item = _normalise_event(raw, category, label)
            if item:
                rows.append(item)
        if rows:
            normalised_variants.append({'label': label, 'events': rows})
    if not normalised_variants:
        raise ValueError('No class periods or dated academic events could be read. Use a clearer image/PDF or enter the timetable manually.')
    return {
        'title': str(result.get('title') or ('Weekly timetable' if category == 'timetable' else 'Academic calendar'))[:180],
        'effective_from': _date_value(result.get('effective_from')),
        'effective_to': _date_value(result.get('effective_to')),
        'variants': normalised_variants,
        'warnings': source_warnings + [str(item)[:500] for item in result.get('warnings') or []],
    }


def schedule_conflicts(events):
    """Return duplicate/overlapping recurring blocks for review before activation."""
    issues = []
    seen = {}
    for index, event in enumerate(events):
        key = (event.get('schedule_variant'), event.get('day_of_week'), event.get('event_date'),
               event.get('start_time'), event.get('end_time'), (event.get('title') or '').strip().casefold())
        if key in seen:
            issues.append({'row': index, 'type': 'duplicate', 'message': 'Duplicate class period.'})
        else:
            seen[key] = index
        if (str(event.get('event_type') or '').lower() == 'class'
                and event.get('day_of_week') is None and not event.get('event_date')):
            issues.append({'row': index, 'type': 'missing_day', 'message': 'Choose a weekday for this recurring class.'})
        if (str(event.get('event_type') or '').lower() != 'class'
                and not event.get('event_date')):
            issues.append({'row': index, 'type': 'missing_date', 'message': 'Enter a date for this calendar event.'})
    for left_index, left in enumerate(events):
        if str(left.get('event_type') or '').lower() == 'class' and (not left.get('start_time') or not left.get('end_time')):
            issues.append({'row': left_index, 'type': 'missing_time', 'message': 'Period needs a start and end time.'})
            continue
        if not left.get('start_time') or not left.get('end_time'):
            continue
        for right_index in range(left_index + 1, len(events)):
            right = events[right_index]
            if (left.get('schedule_variant') != right.get('schedule_variant')
                    or (left.get('event_date') != right.get('event_date') if left.get('event_date') or right.get('event_date')
                        else left.get('day_of_week') != right.get('day_of_week'))
                    or not right.get('start_time') or not right.get('end_time')):
                continue
            if left['start_time'] < right['end_time'] and right['start_time'] < left['end_time']:
                issues.append({'row': right_index, 'type': 'overlap',
                               'message': f"Overlaps with {left.get('title', 'another period')} on the same day."})
    return issues
