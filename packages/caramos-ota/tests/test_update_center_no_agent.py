"""pkexec with no polkit agent in the session (17/12, real computer: Cinnamon restarted from outside its session):
pkexec exits 127 with "Error creating textual authentication agent". Up to 1.5.4.12 the Update Center said the account
may not update; now it says the password window did not open and to log in again."""

import unittest

from caramos_ota_notifier import app, ui
from caramos_ota_notifier.constants import CANCELLED, NO_AGENT

NO_TTY = ("Error creating textual authentication agent: Error opening current controlling terminal for the process "
          "(`/dev/tty'): No such device or address")


class NoAgentTests(unittest.TestCase):
    def test_a_check_without_agent_is_no_agent(self):
        self.assertEqual(app.check_outcome(127, NO_TTY), NO_AGENT)

    def test_an_update_without_agent_is_no_agent(self):
        self.assertEqual(app.upgrade_outcome(127, NO_TTY), NO_AGENT)

    def test_a_closed_password_window_stays_cancelled(self):
        self.assertEqual(app.check_outcome(126, ""), CANCELLED)
        self.assertEqual(app.upgrade_outcome(126), CANCELLED)
        self.assertEqual(app.upgrade_outcome(127, "Not authorized"), CANCELLED)

    def test_the_text_says_to_log_in_again(self):
        for title, body in (ui.result_texts(NO_AGENT, None, can_ask_for_help=True),
                            ui.check_failed_texts(NO_AGENT, can_ask_for_help=True)):
            self.assertEqual(title, "The password window did not open")
            self.assertIn("Log out and log in again", body)
            self.assertNotIn("may not", body)


if __name__ == "__main__":
    unittest.main()
