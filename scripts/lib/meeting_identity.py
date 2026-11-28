#!/usr/bin/env python3
"""Which of the records sharing one meeting id belongs to a given meeting.

A meeting id is only unique per board on some platforms (CivicPlus, TeamMunicode),
so one place can publish the same id for two meetings - augusta/95 is both a
2026-12-01 commission meeting and a 2026-10-27 special call. The ids are published
and stay as they are; anything that looks a meeting up by id (the enrichers'
incremental cache, lib/text_cache.py, the lexicon scorer) settles which one it
found here, so one meeting is never handed another's text or tags.
"""

_URL_FIELDS = ('agendaUrl', 'agendaFileUrl', 'minutesUrl', 'minutesFileUrl')


def meeting_urls(meeting):
    """Every document URL a links-file meeting may have been read from."""
    return {meeting[f] for f in _URL_FIELDS if meeting.get(f)}


def find_meeting(records, date, body, urls):
    """The one of `records` (all under one meeting id) that is this meeting, or None.

    Date and body first: together with the id they are unique, and they survive a
    republished document. Then the document URL, which survives a rescheduled or
    relabelled meeting. A record carrying neither a date nor a URL has nothing to
    contradict the id, and a caller that supplies neither (a raw Legistar event,
    whose ids are unique) is asking by id alone.
    """
    if not records:
        return None
    if not date and not urls:
        return records[0]
    for rec in records:
        if date and rec.get('date') == date and rec.get('body') == body:
            return rec
    for rec in records:
        if rec.get('textSourceUrl') in urls:
            return rec
    for rec in records:
        if not rec.get('date') and not rec.get('textSourceUrl'):
            return rec
    return None
