"""
Batch 43 — live check after Batches 40-42 (13 Dec 2026): a Roman Urdu answer showed the heading "Ahm نکات:".
A short Roman line whose only Urdu-script words are heading words is now written in Roman letters.
Whole Urdu sentences and other Urdu words in a Roman line are still left alone.

    python manage.py test TaxBuddyApp.tests_batch43 --settings=TaxBuddy.settings.local
"""
from django.test import SimpleTestCase

from . import ai_cards


class HeadingWordTests(SimpleTestCase):
    def test_heading(self):
        self.assertEqual(ai_cards.fix_script("Ahm نکات:", "roman"), "Ahm nukaat:")
        self.assertEqual(ai_cards.fix_script("**Ahm نکات:**", "roman"), "**Ahm nukaat:**")
        self.assertEqual(ai_cards.fix_script("Mukhtasar خلاصہ", "roman"), "Mukhtasar khulasa")

    def test_left_alone(self):
        self.assertEqual(ai_cards.fix_script("Urdu: ٹیکس ok", "roman"), "Urdu: ٹیکس ok")
        self.assertEqual(ai_cards.fix_script("یہ پورا اردو جملہ ہے۔", "roman"), "یہ پورا اردو جملہ ہے۔")
        self.assertEqual(ai_cards.fix_script("اہم نکات", "ur"), "اہم نکات")
