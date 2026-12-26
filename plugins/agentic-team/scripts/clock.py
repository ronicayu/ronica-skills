"""Times as Taskgraph and run.py write them: ISO, in UTC, with a Z."""

import datetime


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def utc_text(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_stamp():
    return utc_text(now_utc())


def read_time(text):
    """The datetime of an ISO time with a Z or an offset, naive when it has neither. Raises ValueError."""
    return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def stamp_of(text):
    """read_time as an aware datetime (UTC when the text names no offset), or None for a text that is no time."""
    try:
        moment = read_time(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.timezone.utc)
