import unittest

from focus_text_counter import (
    PUNCTUATION_ALL,
    PUNCTUATION_CUSTOM,
    PUNCTUATION_NONE,
    Settings,
    build_announcement,
    count_lines,
    count_total_characters,
    is_chinese_character,
)


class CountingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = "中文 A! \r\n"

    def test_line_count_includes_trailing_empty_line(self) -> None:
        self.assertEqual(count_lines(self.text), 2)

    def test_all_mode_counts_every_character(self) -> None:
        self.assertEqual(count_total_characters(self.text, PUNCTUATION_ALL, ""), len(self.text))

    def test_custom_mode_counts_only_selected_punctuation(self) -> None:
        self.assertEqual(count_total_characters(self.text, PUNCTUATION_CUSTOM, "!"), 4)
        self.assertEqual(count_total_characters(self.text, PUNCTUATION_CUSTOM, "。"), 3)

    def test_none_mode_excludes_punctuation_and_whitespace(self) -> None:
        self.assertEqual(count_total_characters(self.text, PUNCTUATION_NONE, "!"), 3)

    def test_chinese_ranges(self) -> None:
        self.assertTrue(is_chinese_character("中"))
        self.assertFalse(is_chinese_character("A"))

    def test_announcement_obeys_selected_metrics(self) -> None:
        settings = Settings(
            read_lines=True,
            read_total_chars=False,
            read_chinese_chars=True,
        )
        self.assertEqual(build_announcement(self.text, settings), "总行数 2 行，中文字数 2 个。")

    def test_announcement_is_empty_when_no_metrics_are_selected(self) -> None:
        settings = Settings(
            read_lines=False,
            read_total_chars=False,
            read_chinese_chars=False,
        )
        self.assertEqual(build_announcement(self.text, settings), "")


if __name__ == "__main__":
    unittest.main()
