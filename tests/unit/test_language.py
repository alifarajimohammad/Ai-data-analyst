"""Tests for language detection helpers."""

from src.utils.language import EN, FA, detect_language, instruction, language_name


class TestDetectLanguage:
    def test_english_question(self):
        assert detect_language("What was the total DL payload yesterday?") == EN

    def test_persian_question(self):
        assert detect_language("دیروز کل ترافیک دانلود چقدر بود؟") == FA

    def test_mixed_persian(self):
        assert detect_language("میزان استفاده PRB در تهران") == FA

    def test_empty(self):
        assert detect_language("") == EN

    def test_single_persian_char_defaults_english(self):
        assert detect_language("a") == EN


class TestInstruction:
    def test_persian_instruction(self):
        text = instruction(FA)
        assert "Persian" in text

    def test_english_instruction(self):
        assert "English" in instruction(EN)


class TestLanguageName:
    def test_names(self):
        assert "Persian" in language_name(FA)
        assert language_name(EN) == "English"
