#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["textual>=1.0,<5"]
# ///
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The hive board: a Kanban view of the hive's work, for a terminal pane.

    uv run board.py [--repo OWNER/NAME] [--view dev|po]

board_model.py decides what goes where; this file only draws it.
"""
import argparse
import datetime as dt
import webbrowser

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Label, ListItem, ListView, Static

import board_model as bm

REFRESH_SECONDS = 60
KEYS = "   ".join(f"[#b58900]{key} [/]{what}" for key, what in (
    ("v", "view"), ("←→", "columns"), ("⏎", "detail"), ("o", "open"),
    ("r", "refresh"), ("q", "quit")))


class CardItem(ListItem):
    def __init__(self, card):
        note = f"\n  [#7f848e]{card.note}[/]" if card.note else ""
        classes = " ".join(c for c in (card.tone, card.column) if c)
        # Titles and comments are other people's text: never read as markup.
        super().__init__(Label(f"#{card.number} {escape(card.title)}{note}"),
                         classes=classes)
        self.card = card


class BoardApp(App):
    TITLE = "hive board"
    ENABLE_COMMAND_PALETTE = False
    AUTO_FOCUS = None  # show() places focus once there are cards
    # A muted palette: One Half Dark's text and warm tones, with the pane
    # border colors of a Solarized tmux. The background is the terminal's own,
    # so tmux's dimming of an inactive pane still shows.
    CSS = """
    $hb-text: #abb2bf;
    $hb-bright: #dcdfe4;
    $hb-dim: #5c6370;
    $hb-frame: #586e75;
    $hb-focus: #b58900;
    $hb-select: #3e4451;
    $hb-stop: #c5676f;
    $hb-you: #d19a66;

    Screen, ListView, ListItem, Static {
        background: ansi_default;
        color: $hb-text;
    }
    .columns { height: 1fr; }
    #po, Screen.po #dev { display: none; }
    Screen.po #po { display: block; }
    ListView { border: round $hb-frame; border-title-color: $hb-text; }
    ListView:focus { border: round $hb-focus; }
    ListView { scrollbar-size-vertical: 1; scrollbar-background: ansi_default;
               scrollbar-background-hover: ansi_default;
               scrollbar-background-active: ansi_default;
               scrollbar-color: $hb-frame; scrollbar-color-hover: $hb-dim;
               scrollbar-color-active: $hb-focus; }
    .columns ListView { width: 1fr; }
    ListItem Label { width: 1fr; background: transparent; }
    ListView > ListItem.-highlight { background: #2c313a; }
    ListView:focus > ListItem.-highlight { background: $hb-select; }
    ListItem, ListItem Label { text-style: none; }
    ListItem.stop Label { color: $hb-stop; }
    ListItem.you Label { color: $hb-you; }
    ListItem.done Label { color: $hb-dim; }
    ListView:focus > ListItem.-highlight Label { color: $hb-bright; }
    ListView:focus > ListItem.-highlight.stop Label { color: $hb-stop; }
    ListView:focus > ListItem.-highlight.you Label { color: $hb-you; }
    #held { height: auto; max-height: 5; }
    #held.empty { display: none; }
    #detail { height: 1fr; border: round $hb-focus; padding: 0 1;
              border-title-color: $hb-text; border-subtitle-color: $hb-dim;
              display: none; }
    Screen.reading #detail { display: block; }
    Screen.reading .columns, Screen.reading #held { display: none; }
    #bottom { height: 1; padding: 0 1; }
    #status { width: 1fr; color: $hb-dim; }
    #status.stopped { color: $hb-stop; }
    #keys { width: auto; color: $hb-dim; }
    """
    BINDINGS = [
        Binding("r", "refresh", "Refresh"),
        Binding("o", "open", "Open in browser"),
        Binding("v", "switch_view", "Switch view"),
        Binding("left", "column(-1)", "←", show=False),
        Binding("right", "column(1)", "→", show=False),
        Binding("escape", "hide_detail", "Hide detail", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, repo, view="dev"):
        super().__init__()
        self.view = view
        # The ANSI theme lets ansi_default through, so the terminal's own
        # background shows instead of Textual's black.
        self.theme = "textual-ansi"
        self.repo = repo
        self.detail_for = None
        self.came_from = None

    def compose(self) -> ComposeResult:
        for view, (_, columns) in bm.VIEWS.items():
            with Horizontal(id=view, classes="columns"):
                for column, _ in columns:
                    yield ListView(id=column)
        yield ListView(id=bm.HELD, classes="empty")
        yield Static(id="detail")
        with Horizontal(id="bottom"):
            yield Static("Reading…", id="status")
            yield Static(KEYS, id="keys")

    def on_mount(self):
        for column, title in self.all_columns():
            self.query_one(f"#{column}").border_title = title
        self.screen.set_class(self.view == "po", "po")
        self.action_refresh()
        self.set_interval(REFRESH_SECONDS, self.action_refresh)

    # --- refresh ------------------------------------------------------------

    @work(thread=True, exclusive=True)
    def action_refresh(self):
        try:
            board, error = bm.fetch(self.repo), None
        except Exception as err:  # keep the last board; say what broke
            board, error = None, str(err).strip().splitlines()[-1]
        self.call_from_thread(self.show, board, error)

    async def show(self, board, error):
        if board is not None:
            for column, title in self.all_columns():
                await self.fill(column, title, board.column(column))
            self.query_one(f"#{bm.HELD}").set_class(
                not board.column(bm.HELD), "empty")
            self.board = board
            # An empty column can't keep focus: move to the first with cards.
            has_cards = (isinstance(self.focused, ListView)
                         and self.focused.children)
            if not has_cards and self.detail_for is None:
                self.move_focus(0, 1)
        status = self.query_one("#status")
        board = getattr(self, "board", None)
        parts = [bm.VIEWS[self.view][0]]
        if board is not None:
            parts.append(f"in flight {board.in_flight}/{bm.IN_FLIGHT_LIMIT}")
            if board.stops:
                parts.append("STOPPED: " + ", ".join(board.stops))
        parts.append("as of " + dt.datetime.now().strftime("%H:%M"))
        if error:
            parts.append(f"refresh failed: {error}")
        status.update("  ·  ".join(parts))
        status.set_class(bool(error or (board and board.stops)), "stopped")

    async def fill(self, column, title, cards):
        view = self.query_one(f"#{column}", ListView)
        kept = self.highlighted(view)
        await view.clear()
        await view.extend(CardItem(c) for c in cards)
        view.border_title = f"{title} [#5c6370]{len(cards)}[/]"
        numbers = [c.number for c in cards]
        view.index = numbers.index(kept) if kept in numbers else (
            0 if numbers else None)

    # --- moving around ------------------------------------------------------

    @staticmethod
    def highlighted(view):
        item = view.highlighted_child
        return item.card.number if isinstance(item, CardItem) else None

    def focused_card(self):
        view = self.focused
        if isinstance(view, ListView) and isinstance(view.highlighted_child,
                                                      CardItem):
            return view.highlighted_child.card
        return None

    @staticmethod
    def all_columns():
        return [c for _, columns in bm.VIEWS.values() for c in columns] + [
            (bm.HELD, "Needs you")]

    # Left and right walk the view's columns, then Needs you, skipping empty
    # ones (an empty list can't hold focus) and stopping at either end.
    @property
    def order(self):
        return [c for c, _ in bm.VIEWS[self.view][1]] + [bm.HELD]

    def action_switch_view(self):
        if self.detail_for is not None:
            self.action_hide_detail()
        self.view = "po" if self.view == "dev" else "dev"
        self.screen.set_class(self.view == "po", "po")
        self.move_focus(0, 1)
        self.call_later(self.show, None, None)  # the status names the view

    def action_column(self, step):
        current = self.focused.id if self.focused else None
        if current in self.order:
            self.move_focus(self.order.index(current) + step, step)

    def move_focus(self, start, step):
        at = start
        while 0 <= at < len(self.order):
            view = self.query_one(f"#{self.order[at]}", ListView)
            if view.children:
                view.focus()
                return
            at += step

    def action_open(self):
        card = self.focused_card()
        if card:
            webbrowser.open(card.url)

    # --- detail: the issue's latest comment ---------------------------------

    def on_list_view_selected(self, event):
        card = event.item.card
        if self.detail_for == card.number:
            self.action_hide_detail()
            return
        self.detail_for = card.number
        self.came_from = event.list_view
        detail = self.query_one("#detail")
        detail.border_title = f"#{card.number} {escape(card.title)}"
        detail.border_subtitle = "latest comment · esc to go back"
        detail.update("[#5c6370]Reading the latest comment…[/]")
        self.screen.add_class("reading")
        self.load_detail(card.number)

    @work(thread=True, exclusive=True, group="detail")
    def load_detail(self, number):
        try:
            last = bm.last_comment(self.repo, number)
            text = ("No comments yet." if last is None else
                    f"[b]{last[0]}[/] [#5c6370]{last[1]}[/]\n{escape(last[2])}")
        except Exception as err:
            text = f"Couldn't read it: {err}"
        self.call_from_thread(self.show_detail, number, text)

    def show_detail(self, number, text):
        if self.detail_for == number:
            self.query_one("#detail").update(text)

    def action_hide_detail(self):
        self.detail_for = None
        self.screen.remove_class("reading")
        if self.came_from is not None:
            self.came_from.focus()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="OWNER/NAME; default: this checkout's")
    parser.add_argument("--view", choices=bm.VIEWS, default="dev",
                        help="the view to start in: dev or po (v switches)")
    args = parser.parse_args()
    BoardApp(args.repo or bm.current_repo(), args.view).run()


if __name__ == "__main__":
    main()
