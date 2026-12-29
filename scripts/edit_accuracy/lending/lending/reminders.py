"""The job that runs each morning."""

from lending import store

AHEAD = 2


def due_soon(today):
    return [loan for loan in store.LOANS if loan["due"] - today == AHEAD]


def send_reminders(today):
    return [f"{loan['member']}: {loan['book']} is due" for loan in due_soon(today)]
