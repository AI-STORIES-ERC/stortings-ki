"""
Tester som kjører uten nett (trenger verken spaCy eller Pangram-nøkkel).

Kjør fra prosjektmappen:
    python -m unittest discover tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_pangram  # noqa: E402
import common  # noqa: E402
import fetch_stortinget  # noqa: E402
import plot_comparison  # noqa: E402
import plot_ministers  # noqa: E402
import textgroups  # noqa: E402

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss xmlns:dc="http://purl.org/dc/elements/1.1/" version="2.0"><channel><title>t</title>
<item><guid>g1</guid>
<title>Skriftlig spørsmål fra Marian Hussein (SV) til utenriksministeren. Besvart: 16.11.2026 av utenriksminister Espen Barth Eide</title>
<link>https://www.stortinget.no/x/?qnid=130175&amp;utm_medium=rss</link>
<description>Hei&lt;br/&gt;du</description><dc:date>2026-11-16</dc:date></item>
</channel></rss>""".encode()

DETAIL = """<?xml version="1.0" encoding="utf-8"?>
<detaljert_sporsmal xmlns:i="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://data.stortinget.no">
  <begrunnelse>Begrunnelse</begrunnelse>
  <besvart_av><etternavn>Barth Eide</etternavn><fornavn>Espen</fornavn><id>EBE</id></besvart_av>
  <besvart_av_minister_tittel>utenriksministeren</besvart_av_minister_tittel>
  <besvart_dato>2026-11-16T10:00:00</besvart_dato>
  <datert_dato>2026-11-09T15:47:20.31</datert_dato>
  <id>130175</id>
  <sendt_dato>2026-11-10T20:22:55</sendt_dato>
  <sesjon_id>2026-2027</sesjon_id>
  <sporsmal>Vil ministeren gjøre noe?</sporsmal>
  <sporsmal_fra><etternavn>Hussein</etternavn><fornavn>Marian</fornavn><id>MH</id>
    <parti><id>SV</id><navn>Sosialistisk Venstreparti</navn></parti></sporsmal_fra>
  <sporsmal_nummer>566</sporsmal_nummer>
  <sporsmal_til_minister_tittel>utenriksministeren</sporsmal_til_minister_tittel>
  <status>besvart</status>
  <svar>Første linje.&lt;br/&gt;&lt;br/&gt;Andre &amp;amp; siste.&lt;br/&gt;a\tb\tc\td&lt;br/&gt;1\t2\t3\t4</svar>
</detaljert_sporsmal>""".encode()

SESSION_LIST = """<sporsmal_oversikt xmlns="https://data.stortinget.no"><sporsmal_liste>
<sporsmal><id>1</id><status>besvart</status><sporsmal_fra><id>XX</id></sporsmal_fra></sporsmal>
<sporsmal><id>2</id><status>trukket</status></sporsmal>
</sporsmal_liste></sporsmal_oversikt>""".encode()


class FetchTests(unittest.TestCase):
    def test_parse_rss(self):
        items = fetch_stortinget.parse_rss(RSS)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "130175")
        self.assertEqual(items[0]["tittel"],
                         "Skriftlig spørsmål fra Marian Hussein (SV) til utenriksministeren")
        self.assertEqual(items[0]["besvart"], "16.11.2026 av utenriksminister Espen Barth Eide")

    def test_parse_detail_document_number_dates_and_answer(self):
        record = fetch_stortinget.parse_detail(DETAIL, fetch_stortinget.parse_rss(RSS)[0])
        self.assertEqual(record["dokument_nr"], "15:566 (2026-2027)")
        self.assertEqual(record["innlevert"], "09.11.2026")
        self.assertEqual(record["sendt"], "10.11.2026")
        self.assertEqual(record["besvart_dato"], "2026-11-16")
        self.assertEqual(record["sesjon"], "2026-2027")
        self.assertIn("Første linje.\n\nAndre & siste.", record["svar"])
        self.assertIn("[tabell utelatt]", record["svar"])
        self.assertNotIn("\t", record["svar"])

    def test_title_and_besvart_are_built_when_there_is_no_rss(self):
        record = fetch_stortinget.parse_detail(DETAIL)
        self.assertEqual(record["tittel"],
                         "Skriftlig spørsmål fra Marian Hussein (SV) til utenriksministeren")
        self.assertEqual(record["besvart"], "16.11.2026 av utenriksminister Espen Barth Eide")

    def test_session_list_keeps_only_answered(self):
        self.assertEqual(fetch_stortinget.parse_session_list(SESSION_LIST), [{"id": "1"}])

    def test_existing_records_are_never_changed(self):
        existing = [{"id": "1", "svar": "gammelt svar", "detaljer_hentet": True,
                     "svar-pangram": {"fraction_ai": 0.9}}]
        new = [{"id": "1", "svar": "nytt svar"}, {"id": "2", "svar": "x"}]
        merged, added = fetch_stortinget.merge_new(existing, new)
        self.assertEqual(added, 1)
        self.assertEqual(merged[0]["svar"], "gammelt svar")
        self.assertIn("svar-pangram", merged[0])

    def test_needs_fetching_skips_downloaded_but_retries_failed(self):
        existing = [{"id": "1", "svar": "a", "detaljer_hentet": True},
                    {"id": "2", "svar": "", "detaljer_hentet": False}]
        todo = fetch_stortinget.needs_fetching([{"id": "1"}, {"id": "2"}, {"id": "3"}], existing)
        self.assertEqual([i["id"] for i in todo], ["2", "3"])


class MasterFileTests(unittest.TestCase):
    def test_save_load_roundtrip_sorts_newest_first_and_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            common.save_records([
                {"id": "1", "besvart_dato": "2026-10-01"},
                {"id": "3", "besvart_dato": "2026-11-01"},
                {"id": "2", "besvart_dato": "2026-11-01"},
            ], path)
            self.assertEqual([r["id"] for r in common.load_records(path)], ["3", "2", "1"])
            self.assertFalse(path.with_suffix(".tmp").exists())

    def test_normalise_adds_date_and_session_to_old_records(self):
        record = common.normalise({"id": "1", "besvart": "16.11.2026 av x",
                                   "dokument_nr": "15:5 (2026-2027)"})
        self.assertEqual(record["besvart_dato"], "2026-11-16")
        self.assertEqual(record["sesjon"], "2026-2027")


class PangramTests(unittest.TestCase):
    def test_categorize(self):
        self.assertEqual(check_pangram.categorize("Human Written"), "menneske")
        self.assertEqual(check_pangram.categorize("AI-Generated"), "ki")
        self.assertEqual(check_pangram.categorize("AI-Assisted"), "ki_assistert")
        self.assertEqual(check_pangram.categorize("Moderately AI-Assisted"), "ki_assistert")
        self.assertEqual(check_pangram.categorize("???"), "ukjent")

    def test_enrich_adds_fields_and_keeps_pangram_data(self):
        result = check_pangram.enrich({"windows": [
            {"text": "a", "label": "AI-Generated", "confidence": "High"},
            {"text": "b", "label": "Human Written"},
        ]})
        self.assertEqual([w["nr"] for w in result["windows"]], [0, 1])
        self.assertEqual([w["kategori"] for w in result["windows"]], ["ki", "menneske"])
        self.assertEqual(result["windows"][0]["confidence"], "High")


class GroupingTests(unittest.TestCase):
    RECORDS = [
        {"id": "1", "svar-pangram": {"windows": [
            {"text": "ki-bit", "kategori": "ki"},
            {"text": "menneske-bit", "kategori": "menneske"}]}},
        {"id": "2", "svar-pangram": {"windows": [
            {"text": "assistert-bit", "kategori": "ki_assistert"}]}},
        {"id": "3"},
    ]

    def test_segment_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(self.RECORDS), encoding="utf-8")
            pairs = textgroups.load_texts(path, "text", ["svar-pangram.windows"])
        groups, unmatched = textgroups.split_into_groups(pairs, [
            "Menneske=kategori==menneske", "KI=kategori==ki", "KI-assistert=kategori==ki_assistert"])
        self.assertEqual(groups["KI"], ["ki-bit"])
        self.assertEqual(groups["Menneske"], ["menneske-bit"])
        self.assertEqual(groups["KI-assistert"], ["assistert-bit"])
        self.assertEqual(unmatched, 0)

    def test_numeric_and_contains_rules(self):
        record = {"name": "GPT-essay", "p": {"fraction_ai": 0.8}}
        self.assertTrue(textgroups.rule_matches(record, *textgroups.parse_rule("KI=p.fraction_ai>=0.5")[1:]))
        self.assertFalse(textgroups.rule_matches(record, *textgroups.parse_rule("KI=p.fraction_ai<0.5")[1:]))
        self.assertTrue(textgroups.rule_matches(record, *textgroups.parse_rule("KI=name~gpt")[1:]))


class ComparisonTests(unittest.TestCase):
    # Substantiv: A (20 stk) tiltak 50 %, hus 10 %, bil 5 %.  B (200 stk) tiltak 10 %, hus 25 %, båt 20 %.
    A = {"total_words": 100, "word_class_counts": {"NOUN": 20},
         "word_frequencies": {"NOUN": {"tiltak": 10, "hus": 2, "bil": 1}}}
    B = {"total_words": 1000, "word_class_counts": {"NOUN": 200},
         "word_frequencies": {"NOUN": {"tiltak": 20, "hus": 50, "båt": 40}}}

    def words(self, top, **kwargs):
        rows = plot_comparison.compare_words(self.A, self.B, "NOUN", top, **kwargs)
        return [r["word"] for r in rows]

    def test_shares_are_percent_of_words_in_the_same_word_class(self):
        rows = {r["word"]: r for r in plot_comparison.compare_words(self.A, self.B, "NOUN", 10)}
        self.assertAlmostEqual(rows["tiltak"]["share_a"], 50.0)   # 10 av 20 substantiv
        self.assertAlmostEqual(rows["tiltak"]["share_b"], 10.0)   # 20 av 200 substantiv
        self.assertAlmostEqual(rows["tiltak"]["diff"], 40.0)
        self.assertAlmostEqual(rows["tiltak"]["ratio"], 5.0)
        self.assertIsNone(rows["bil"]["ratio"])                    # bare gruppe A bruker "bil"

    def test_base_all_uses_all_words_in_the_group(self):
        rows = {r["word"]: r for r in
                plot_comparison.compare_words(self.A, self.B, "NOUN", 10, base="all")}
        self.assertAlmostEqual(rows["tiltak"]["share_a"], 10.0)   # 10 av 100 ord
        self.assertAlmostEqual(rows["tiltak"]["share_b"], 2.0)    # 20 av 1000 ord

    def test_default_selects_largest_absolute_difference_in_either_direction(self):
        # |diff|: tiltak 40, båt 20, hus 15, bil 5
        self.assertEqual(self.words(3), ["tiltak", "båt", "hus"])

    def test_sort_signed_puts_group_a_overuse_first_and_group_b_overuse_last(self):
        self.assertEqual(self.words(4, sort="signed"), ["tiltak", "bil", "hus", "båt"])

    def test_select_ratio_drops_rare_words_and_ranks_by_relative_difference(self):
        # "bil" har bare 1 forekomst og utelates med min_count=5
        self.assertEqual(self.words(10, select="ratio", min_count=5), ["båt", "tiltak", "hus"])
        self.assertIn("bil", self.words(10, select="ratio", min_count=1))

    def test_select_frequency_in_group_b(self):
        self.assertEqual(self.words(2, select="freq-b"), ["hus", "båt"])
        self.assertEqual(self.words(2, select="freq-a"), ["tiltak", "hus"])

    def test_ratio_labels(self):
        rows = {r["word"]: r for r in plot_comparison.compare_words(self.A, self.B, "NOUN", 10)}
        label = lambda w: plot_comparison.ratio_label(rows[w], "KI", "Menneske")
        self.assertEqual(label("tiltak"), "5,0x")        # KI bruker det 5 ganger oftere
        self.assertEqual(label("hus"), "−2,5x")          # KI bruker det 2,5 ganger sjeldnere
        self.assertEqual(label("bil"), "kun KI")
        self.assertEqual(label("båt"), "kun menneske")
        big = {"share_a": 100.0, "share_b": 1.0}
        self.assertEqual(plot_comparison.ratio_label(big, "KI", "Menneske"), "100x")
        small = {"share_a": 1.0, "share_b": 100.0}
        self.assertEqual(plot_comparison.ratio_label(small, "KI", "Menneske"), "−100x")


class MinisterTests(unittest.TestCase):
    @staticmethod
    def record(title, windows, **pangram):
        return {"id": "1", "tittel": title,
                "svar-pangram": {"windows": windows, **pangram}}

    def test_minister_is_taken_from_the_title(self):
        title = "Skriftlig spørsmål fra Marian Hussein (SV) til helse- og omsorgsministeren"
        self.assertEqual(plot_ministers.addressed_minister({"tittel": title}),
                         "Helse- og omsorgsminister")
        self.assertEqual(plot_ministers.addressed_minister({"tittel": "uten mønster"}), "Ukjent")

    def test_counts_words_segments_and_answers_per_minister(self):
        windows = [{"kategori": "ki", "word_count": 10}, {"kategori": "menneske", "word_count": 30},
                   {"kategori": "ki_assistert", "word_count": 99}]
        record = self.record("... til finansministeren", windows, fraction_ai=0.25, fraction_human=0.75)
        by_unit = {u: plot_ministers.count_by_minister([record], u)["Finansminister"]
                   for u in ("words", "segments", "answers")}
        self.assertEqual(by_unit["words"], {"ki": 10, "menneske": 30})   # KI-assistert telles ikke
        self.assertEqual(by_unit["segments"], {"ki": 1, "menneske": 1})
        self.assertEqual(by_unit["answers"], {"ki": 0, "menneske": 1})

    def test_shares_sum_to_100_per_group_and_small_ministers_are_grouped(self):
        counts = {"A": {"ki": 6, "menneske": 1}, "B": {"ki": 3, "menneske": 1},
                  "C": {"ki": 1, "menneske": 2}}
        rows, total_a, total_b = plot_ministers.shares(counts, top_n=2)
        self.assertEqual((total_a, total_b), (10, 4))
        self.assertAlmostEqual(sum(r["share_a"] for r in rows), 100.0)
        self.assertAlmostEqual(sum(r["share_b"] for r in rows), 100.0)
        self.assertEqual(rows[-1]["minister"], plot_ministers.OTHER)
        self.assertEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main()
