"""
Every text a reporter receives, in one place (gameplan 8.5): the status page's sentences (through
GET /status/{code}) and every message the bots send. One wording on every channel.

Plain text only (the bots send no parse_mode). Never a dispatcher's reason or note, and never the
message the reporter sent: a reporter learns where their report stands, not what staff wrote.
"""

from app.models.crisis import Channel, MessageKind, RequestStatus

S = RequestStatus

# Every first reply and every acknowledgement carries this: a public bot could reach someone in
# real trouble (gameplan section 1, 2026-12-12).
DEMO_NOTICE = "This is a demo, not an emergency service. In an emergency, call 112."

# Where a report stands, in plain words for a reporter: not the dashboard's labels. A merged report
# shows the status of the one it repeats, so the duplicate sentence is only for the message sent
# when it is merged.
STATUS_SENTENCE: dict[RequestStatus, str] = {
    S.NEW: "Received, waiting for a dispatcher.",
    S.IN_PROGRESS: "Help is on the way.",
    S.FULFILLED: "The help asked for has been sent.",
    S.CLOSED: "Closed: a dispatcher has finished with this report.",
    S.CANCELLED: "Cancelled by a dispatcher.",
    S.DUPLICATE: "Merged with another report of the same need.",
}

MERGED_NOTE = (
    "This need was also reported by someone else, so the two reports were merged. "
    "This is where it stands:"
)

# After a report is stored: what happens next, in one line.
NEXT_STEP = "A dispatcher sees it in their queue, most urgent first. Keep this code to check on it."

# The statuses a reporter on a chat channel is messaged about, each as its message kind. Not new
# (the acknowledgement covers it) and not closed (fulfilled already said so).
STATUS_MESSAGE_KINDS: dict[RequestStatus, MessageKind] = {
    S.IN_PROGRESS: MessageKind.IN_PROGRESS,
    S.FULFILLED: MessageKind.FULFILLED,
    S.CANCELLED: MessageKind.CANCELLED,
    S.DUPLICATE: MessageKind.DUPLICATE,
}

# One answer for a malformed code and an unknown one, so it tells a guesser nothing.
NOT_FOUND = "No report has this code. Check it and try again."

EXAMPLE = "Need drinking water for 20 people at Dadar Station"

# How a reporter asks where their reports stand, on each chat channel: Telegram has commands,
# WhatsApp has none, so there the bot reads the whole message as a word (services/whatsapp.py).
STATUS_COMMAND: dict[Channel, str] = {Channel.TELEGRAM: "/status", Channel.WHATSAPP: "status"}


def acknowledgement(code: str, channel: Channel = Channel.TELEGRAM) -> str:
    return (
        f"Report received. Your reference code is {code}.\n"
        f"{NEXT_STEP} You'll get a message here when its status changes.\n"
        f"To check on it, send {STATUS_COMMAND[channel]}.\n\n"
        f"{DEMO_NOTICE}"
    )


def status_update(code: str, status: RequestStatus) -> str:
    return f"Report {code}: {STATUS_SENTENCE[status]}"


def help_text(channel: Channel = Channel.TELEGRAM) -> str:
    status = STATUS_COMMAND[channel]
    return (
        "SamarthanSathi passes a message about a need in Mumbai to the dispatchers who send help.\n"
        "To report, send one message saying what is needed and where, for example:\n"
        f'"{EXAMPLE}"\n'
        f"Send {status} to see your reports, or {status} CODE for one of them.\n\n"
        f"{DEMO_NOTICE}"
    )


def not_a_need() -> str:
    return (
        "I couldn't read that as a request for help. Please say what is needed and where, in one "
        f'message, for example: "{EXAMPLE}"'
    )


def text_only() -> str:
    return "I can only read text. Please describe the need and the place in words."


def edit_not_read() -> str:
    return (
        "I can't read edited messages, so please send the change as a new message, and a "
        "dispatcher will connect it to the report."
    )


def too_many() -> str:
    return "Too many messages from this chat. Please wait a minute and try again."


def no_reports(channel: Channel = Channel.TELEGRAM) -> str:
    return "You haven't sent a report from this chat yet. " + help_text(channel)


def status_line(code: str, status: RequestStatus, merged: bool) -> str:
    """One report in a status answer: its code and where it stands."""
    if merged:
        return f"{code}: {STATUS_SENTENCE[S.DUPLICATE]} {STATUS_SENTENCE[status]}"
    return f"{code}: {STATUS_SENTENCE[status]}"
