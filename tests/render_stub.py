# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""No test calls GitHub's renderer. A test module whose code builds a
role's context calls install() from setUpModule: the renderer then answers
with the text in a paragraph, and one that reaches the network fails."""
import html
import unittest
from unittest import mock

import hive_shown


def install():
    for name, effect in (
            ("fetch_rendered", lambda text: f"<p>{html.escape(text)}</p>"),):
        patcher = mock.patch.object(hive_shown, name, side_effect=effect)
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)
