"""翻譯模組中不碰網路的部分：請求驗證、提示詞、預設組、後處理、VRAM 推薦。"""

import dataclasses
import unittest
from unittest import mock

from kikitori.languages import WHISPER_CODES, get_language, language_codes
from kikitori.translate.errors import InvalidRequestError
from kikitori.translate.glossary import Term
from kikitori.translate.languages import (
    ALL_LANGUAGE_CODES,
    SAKURA_PAIRS,
    normalize_language,
    validate_request,
)
from kikitori.translate.postprocess import (
    clean_subtitle,
    finalize_translation,
    simplified_characters,
    strip_thinking,
    to_taiwan_traditional,
)
from kikitori.translate.presets import (
    PRESETS,
    NoSupportingModelError,
    TranslationModelChoice,
    preset_for_model,
    recommend_translation_models,
    supports,
)
from kikitori.translate.prompts import build_messages
from kikitori.translate.types import TranslationRequest


class NormalizeLanguageTest(unittest.TestCase):
    def test_accepts_known_codes_case_insensitively(self) -> None:
        self.assertEqual(normalize_language("JA"), "ja")
        self.assertEqual(normalize_language(" en "), "en")
        self.assertEqual(normalize_language("zh_tw"), "zh-TW")
        self.assertEqual(normalize_language("zh-Hant"), "zh-TW")
        self.assertEqual(normalize_language("zh-cn"), "zh-CN")
        self.assertEqual(normalize_language("KO"), "ko")

    def test_rejects_unknown_codes(self) -> None:
        # "zh" 不分繁簡，不能當譯文語言（原文語言另由 Whisper 語言碼處理）。
        for code in ["xx", "", "japanese", "zh", "nn", "x" * 50]:
            with self.subTest(code=code), self.assertRaises(InvalidRequestError):
                normalize_language(code)

    def test_rejects_non_string(self) -> None:
        with self.assertRaises(InvalidRequestError):
            normalize_language(None)  # type: ignore[arg-type]


class ValidateRequestTest(unittest.TestCase):
    def test_normalizes_supported_request(self) -> None:
        req = validate_request(
            TranslationRequest("  おはよう ", "JA", "zh_TW", ("", " 前の文 "))
        )
        self.assertEqual(
            req, TranslationRequest("おはよう", "ja", "zh-TW", ("前の文",))
        )

    def test_traditional_chinese_source_is_treated_as_zh(self) -> None:
        req = validate_request(TranslationRequest("你好", "zh-TW", "ja"))
        self.assertEqual((req.source_language, req.target_language), ("zh", "ja"))

    def test_any_catalog_pair_with_different_whisper_languages(self) -> None:
        for source in WHISPER_CODES:
            for target in language_codes():
                if get_language(target).whisper_code == source:
                    continue
                with self.subTest(pair=(source, target)):
                    req = validate_request(TranslationRequest("x", source, target))
                    self.assertEqual(
                        (req.source_language, req.target_language), (source, target)
                    )

    def test_catalog_source_codes_become_whisper_codes(self) -> None:
        req = validate_request(TranslationRequest("你好", "zh-CN", "ko"))
        self.assertEqual((req.source_language, req.target_language), ("zh", "ko"))
        req = validate_request(TranslationRequest("hola", "ES", "zh_cn"))
        self.assertEqual((req.source_language, req.target_language), ("es", "zh-CN"))

    def test_rejects_empty_or_blank_text(self) -> None:
        for text in ["", "   ", "\n\t"]:
            with self.subTest(text=text), self.assertRaises(InvalidRequestError):
                validate_request(TranslationRequest(text, "ja"))

    def test_rejects_too_long_text(self) -> None:
        with self.assertRaises(InvalidRequestError):
            validate_request(TranslationRequest("あ" * 2001, "ja"))

    def test_rejects_same_whisper_language(self) -> None:
        # 同一個 Whisper 語言（含繁↔簡）不送翻譯模型，由 pipeline 只做字形轉換。
        for src, tgt in [
            ("zh", "zh-TW"),
            ("zh-CN", "zh-TW"),
            ("ja", "ja"),
            ("en", "en"),
        ]:
            with self.subTest(pair=(src, tgt)), self.assertRaises(InvalidRequestError):
                validate_request(TranslationRequest("x", src, tgt))

    def test_rejects_unsupported_language_code(self) -> None:
        for src, tgt in [("nn", "zh-TW"), ("ja", "zh"), ("ja", "sw"), (None, "en")]:
            with self.subTest(pair=(src, tgt)), self.assertRaises(InvalidRequestError):
                validate_request(TranslationRequest("x", src, tgt))  # type: ignore[arg-type]

    def test_respects_restricted_pairs(self) -> None:
        with self.assertRaises(InvalidRequestError):
            validate_request(
                TranslationRequest("hello", "en"), pairs=frozenset({("ja", "zh-TW")})
            )
        req = validate_request(
            TranslationRequest("はい", "ja", "zh-CN"),
            pairs=frozenset({("ja", "zh-TW"), ("ja", "zh-CN")}),
        )
        self.assertEqual(req.target_language, "zh-CN")

    def test_respects_restricted_languages(self) -> None:
        languages = frozenset({"ja", "zh-TW", "zh-CN"})
        for src, tgt in [("en", "zh-TW"), ("ja", "ko")]:
            with self.subTest(pair=(src, tgt)), self.assertRaises(InvalidRequestError):
                validate_request(TranslationRequest("x", src, tgt), languages=languages)
        # 原文 "zh" 只要清單中有任一個中文就算支援
        req = validate_request(
            TranslationRequest("你好", "zh", "ja"), languages=languages
        )
        self.assertEqual(req.source_language, "zh")

    def test_all_languages_is_the_catalog(self) -> None:
        self.assertEqual(ALL_LANGUAGE_CODES, frozenset(language_codes()))

    def test_rejects_wrong_types(self) -> None:
        bad = [
            TranslationRequest(123, "ja"),  # type: ignore[arg-type]
            TranslationRequest("x", "ja", context="前の文"),  # type: ignore[arg-type]
            TranslationRequest("x", "ja", context=(1,)),  # type: ignore[arg-type]
        ]
        for req in bad:
            with self.subTest(req=req), self.assertRaises(InvalidRequestError):
                validate_request(req)
        with self.assertRaises(InvalidRequestError):
            validate_request("おはよう")  # type: ignore[arg-type]

    def test_background_is_trimmed_and_checked(self) -> None:
        # v0.3 G5：本場資訊（直播主、遊戲名…）；空白時視為沒有
        req = validate_request(TranslationRequest("x", "ja", background="  ぺこら\n "))
        self.assertEqual(req.background, "ぺこら")
        self.assertEqual(validate_request(TranslationRequest("x", "ja")).background, "")
        with self.assertRaises(InvalidRequestError):
            validate_request(TranslationRequest("x", "ja", background=3))  # type: ignore[arg-type]

    def test_keeps_only_last_context_lines(self) -> None:
        req = validate_request(
            TranslationRequest("x", "ja", context=("a", "b", "c", "d")),
            max_context_lines=2,
        )
        self.assertEqual(req.context, ("c", "d"))
        req = validate_request(
            TranslationRequest("x", "ja", context=("a",)), max_context_lines=0
        )
        self.assertEqual(req.context, ())


class HistoryAndPrefixValidationTest(unittest.TestCase):
    """T3 的多輪歷史與 T4 的譯文前綴：正規化與型別檢查。"""

    def test_history_is_trimmed_and_limited(self) -> None:
        req = validate_request(
            TranslationRequest(
                "x",
                "ja",
                history=(("a", "A"), (" b ", " B "), ("", "C"), ("d", " "), ("e", "E")),
            ),
            max_context_lines=2,
        )
        # 空白的原文或譯文略過，只留最後 max_context_lines 輪
        self.assertEqual(req.history, (("b", "B"), ("e", "E")))
        req = validate_request(
            TranslationRequest("x", "ja", history=(("a", "A"),)), max_context_lines=0
        )
        self.assertEqual(req.history, ())

    def test_history_types(self) -> None:
        for bad in ("ab", (("a",),), (("a", 1),), [("a", "b", "c")]):
            with self.subTest(bad=bad), self.assertRaises(InvalidRequestError):
                validate_request(TranslationRequest("x", "ja", history=bad))  # type: ignore[arg-type]

    def test_prefix_is_kept_verbatim(self) -> None:
        # 英文前綴結尾的空白有意義（送出時才處理），這裡不動
        req = validate_request(TranslationRequest("x", "ja", "en", prefix="I think "))
        self.assertEqual(req.prefix, "I think ")
        with self.assertRaises(InvalidRequestError):
            validate_request(TranslationRequest("x", "ja", prefix=3))  # type: ignore[arg-type]


class MultiTurnMessagesTest(unittest.TestCase):
    """T3：generic 格式帶歷史時改成多輪對話（每輪一句原文＋模型自己的譯文）。"""

    def test_history_becomes_alternating_turns(self) -> None:
        req = TranslationRequest(
            "行くよ",
            "ja",
            context=("準備できた？", "うん"),
            history=(("準備できた？", "準備好了嗎？"), ("うん", "嗯")),
            background="主播：ぺこら",
        )
        msgs = build_messages("generic", req, (Term("行く", "走"),))
        plain = build_messages("generic", TranslationRequest("行くよ", "ja"))
        self.assertEqual(msgs[0], plain[0])  # system 不變
        self.assertEqual(
            [m["role"] for m in msgs],
            ["system", "user", "assistant", "user", "assistant", "user"],
        )
        self.assertEqual(msgs[1]["content"], "請翻譯成繁體中文：\n準備できた？")
        self.assertEqual(msgs[2]["content"], "準備好了嗎？")
        self.assertEqual(msgs[3]["content"], "請翻譯成繁體中文：\nうん")
        self.assertEqual(msgs[4]["content"], "嗯")
        last = msgs[5]["content"]
        # 本場資訊與術語只放在最後一輪；歷史已涵蓋前文，不再重複「前文」區塊
        self.assertTrue(
            last.startswith("本場資訊（只供參考，不要翻譯）：\n主播：ぺこら")
        )
        self.assertIn("行く → 走", last)
        self.assertNotIn("前文", last)
        self.assertTrue(last.endswith("請翻譯成繁體中文：\n行くよ"))
        # 早先的輪次與本場資訊、術語無關：同一段歷史在下一句的請求裡逐字相同
        self.assertNotIn("主播", msgs[1]["content"])

    def test_official_templates_ignore_history(self) -> None:
        req = TranslationRequest("おはよう", "ja", history=(("a", "A"),))
        for style in ("hunyuan_mt", "sakura"):
            with self.subTest(style=style):
                msgs = build_messages(style, req)
                self.assertNotIn("assistant", [m["role"] for m in msgs])
                self.assertEqual(
                    msgs, build_messages(style, TranslationRequest("おはよう", "ja"))
                )


class BuildMessagesTest(unittest.TestCase):
    def test_hunyuan_without_context_uses_official_template(self) -> None:
        msgs = build_messages("hunyuan_mt", TranslationRequest("おはよう", "ja"))
        self.assertEqual(
            msgs,
            [
                {
                    "role": "user",
                    "content": "将以下文本翻译为繁体中文，注意只需要输出翻译后的结果，"
                    "不要额外解释：\n\nおはよう",
                }
            ],
        )

    def test_hunyuan_with_context_uses_contextual_template(self) -> None:
        msgs = build_messages(
            "hunyuan_mt", TranslationRequest("行こう", "zh", "ja", ("先輩", "早く"))
        )
        self.assertEqual(len(msgs), 1)
        self.assertEqual(
            msgs[0]["content"],
            "先輩\n早く\n参考上面的信息，把下面的文本翻译成日语，"
            "注意不需要翻译上文，也不要额外解释：\n行こう",
        )

    def test_hunyuan_mt3_with_context_uses_the_background_template(self) -> None:
        # Hy-MT3 model card 的「Structured Data 2」範本；translate_eval 的 hy3-7-bg 用的就是它。
        for target, name in (("zh-TW", "繁体中文"), ("en", "英语")):
            with self.subTest(target=target):
                msgs = build_messages(
                    "hunyuan_mt3",
                    TranslationRequest("行こう", "ja", target, ("先輩", "早く")),
                )
                self.assertEqual(
                    msgs,
                    [
                        {
                            "role": "user",
                            "content": "【背景信息】\n先輩\n早く\n\n"
                            f"请结合背景信息将以下文本翻译为{name}。\n\n"
                            "【待翻译文本】\n行こう",
                        }
                    ],
                )

    def test_hunyuan_mt3_without_context_matches_hunyuan_mt(self) -> None:
        for request in (
            TranslationRequest("おはよう", "ja"),
            TranslationRequest("おはよう", "ja", "en"),
            TranslationRequest("你好", "zh", "ja"),
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    build_messages("hunyuan_mt3", request),
                    build_messages("hunyuan_mt", request),
                )

    def test_hunyuan_mt3_terms_take_priority_over_context(self) -> None:
        # 官方沒有同時帶術語與背景的範本；術語直接決定譯名，所以有術語時不帶前文。
        request = TranslationRequest("スパチャありがとう", "ja", context=("前の文",))
        terms = [Term("スパチャ", "超級留言")]
        content = build_messages("hunyuan_mt3", request, terms)[0]["content"]
        self.assertEqual(
            content,
            build_messages(
                "hunyuan_mt", dataclasses.replace(request, context=()), terms
            )[0]["content"],
        )
        self.assertIn("スパチャ 翻译成 超級留言", content)
        self.assertNotIn("前の文", content)

    def test_hunyuan_mt3_rejects_unsupported_target(self) -> None:
        with self.assertRaises(InvalidRequestError):
            build_messages("hunyuan_mt3", TranslationRequest("a", "ja", "xx", ("b",)))

    def test_hunyuan_english_target_name(self) -> None:
        msgs = build_messages("hunyuan_mt", TranslationRequest("你好", "zh", "en"))
        self.assertIn("翻译为英语", msgs[0]["content"])

    def test_sakura_uses_official_system_prompt_and_ignores_context(self) -> None:
        msgs = build_messages(
            "sakura",
            TranslationRequest("この辺なら大丈夫かな？", "ja", context=("前",)),
        )
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        self.assertTrue(msgs[0]["content"].startswith("你是一个视觉小说翻译模型"))
        self.assertEqual(
            msgs[1]["content"],
            "参考以下术语表（可为空，格式为src->dst #备注）：\n\n"
            "根据以上术语表的对应关系和备注，结合历史剧情和上下文，"
            "将下面的文本从日文翻译成简体中文：\nこの辺なら大丈夫かな？",
        )
        self.assertNotIn("前", msgs[1]["content"].split("\n")[0])

    def test_sakura_rejects_non_japanese(self) -> None:
        with self.assertRaises(InvalidRequestError):
            build_messages("sakura", TranslationRequest("hi", "en"))

    def test_generic_zh_tw_instructions_are_in_traditional_chinese(self) -> None:
        # 實測：英文指示下 qwen3.5:9b 有 11/18 次直接輸出日文；改用譯文語言寫指示後 0/18。
        msgs = build_messages("generic", TranslationRequest("Hello there", "en"))
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        system = msgs[0]["content"]
        for phrase in ["英文", "繁體中文", "台灣", "簡體"]:
            self.assertIn(phrase, system)
        self.assertEqual(msgs[1]["content"], "請翻譯成繁體中文：\nHello there")

    def test_generic_includes_context_marked_do_not_translate(self) -> None:
        msgs = build_messages(
            "generic", TranslationRequest("行くよ", "ja", context=("準備できた？",))
        )
        user = msgs[1]["content"]
        self.assertIn("不要翻譯", user)
        self.assertLess(user.index("準備できた？"), user.index("行くよ"))
        self.assertTrue(user.endswith("請翻譯成繁體中文：\n行くよ"))

    def test_generic_includes_background_before_the_context(self) -> None:
        # v0.3 G5（IWSLT 2026 Extra Context）：本場資訊在前文之前，標「不要翻譯」
        msgs = build_messages(
            "generic",
            TranslationRequest(
                "行くよ", "ja", context=("準備できた？",), background="主播：兎田ぺこら"
            ),
        )
        user = msgs[1]["content"]
        self.assertTrue(
            user.startswith("本場資訊（只供參考，不要翻譯）：\n主播：兎田ぺこら\n\n")
        )
        self.assertLess(user.index("兎田ぺこら"), user.index("準備できた？"))
        self.assertTrue(user.endswith("請翻譯成繁體中文：\n行くよ"))
        # system prompt 不變（prompt cache 仍可命中）
        plain = build_messages("generic", TranslationRequest("行くよ", "ja"))
        self.assertEqual(msgs[0], plain[0])
        for target, header in (
            ("zh-CN", "本场信息"),
            ("ja", "この配信の情報"),
            ("en", "About this stream"),
            ("ko", "About this stream"),
        ):
            source = "en" if target == "ja" else "ja"
            req = TranslationRequest("x", source, target, background="info")
            with self.subTest(target=target):
                self.assertIn(header, build_messages("generic", req)[1]["content"])
        zh_ja = TranslationRequest("便當", "zh", "ja", background="info")
        self.assertIn("本場資訊", build_messages("generic", zh_ja)[1]["content"])

    def test_official_templates_do_not_take_the_background(self) -> None:
        # HY-MT、Sakura 照官方範本，不加本場資訊
        req = TranslationRequest("行くよ", "ja", background="主播：兎田ぺこら")
        for style in ("hunyuan_mt", "sakura"):
            with self.subTest(style=style):
                text = "".join(m["content"] for m in build_messages(style, req))
                self.assertNotIn("兎田ぺこら", text)

    def test_generic_japanese_target_instructions_in_japanese(self) -> None:
        msgs = build_messages(
            "generic", TranslationRequest("Hello", "en", "ja", ("Hi",))
        )
        self.assertIn("日本語", msgs[0]["content"])
        self.assertIn("英語", msgs[0]["content"])
        self.assertNotIn("台灣", msgs[0]["content"])
        self.assertIn("翻訳しない", msgs[1]["content"])
        self.assertTrue(
            msgs[1]["content"].endswith("日本語に翻訳してください：\nHello")
        )

    def test_generic_chinese_to_japanese_instructions_in_chinese(self) -> None:
        # 中文與日文共用漢字：用日文寫指示時，模型會用日文的讀法斷詞、理解同形詞
        # （「豬排便當」→「豚の排泄物」、「我娘」→「娘」）。改用中文寫指示，
        # qwen3.5:9b 陷阱句 16/24 → 22/24、沒有沒翻譯的句子（experiments/kanji_false_friends）。
        msgs = build_messages(
            "generic",
            TranslationRequest(
                "我娘做的菜",
                "zh",
                "ja",
                ("嗨",),
            ),
        )
        system, user = msgs[0]["content"], msgs[1]["content"]
        self.assertIn("中文", system)
        self.assertIn("日文", system)
        self.assertNotIn("日本語", system)
        self.assertIn("不要翻譯", user)
        self.assertLess(user.index("嗨"), user.index("我娘做的菜"))
        self.assertTrue(user.endswith("翻成日文：\n我娘做的菜"))
        terms = build_messages(
            "generic",
            TranslationRequest("我娘做的菜", "zh", "ja"),
            [Term("娘", "母")],
        )[1]["content"]
        self.assertIn("術語", terms)
        self.assertIn("娘 → 母", terms)

    def test_only_chinese_to_japanese_switches_the_instruction_language(self) -> None:
        # 日翻中用日文指示沒有改善、還多一句沒翻（同一個實驗），維持譯文語言的指示
        ja_zh = build_messages("generic", TranslationRequest("手紙", "ja", "zh-TW"))
        self.assertTrue(ja_zh[1]["content"].endswith("請翻譯成繁體中文：\n手紙"))
        ja_en = build_messages("generic", TranslationRequest("你好", "zh", "en"))
        self.assertTrue(ja_en[1]["content"].endswith("Translate into English:\n你好"))

    def test_generic_english_target_instructions_in_english(self) -> None:
        msgs = build_messages(
            "generic", TranslationRequest("你好", "zh", "en", ("嗨",))
        )
        self.assertIn("English", msgs[0]["content"])
        self.assertIn("do not translate", msgs[1]["content"])
        self.assertTrue(msgs[1]["content"].endswith("Translate into English:\n你好"))

    def test_generic_zh_cn_instructions_are_in_simplified_chinese(self) -> None:
        msgs = build_messages(
            "generic", TranslationRequest("Hello", "en", "zh-CN", ("Hi",))
        )
        system = msgs[0]["content"]
        for phrase in ["英语", "简体中文", "不要用繁体字"]:
            self.assertIn(phrase, system)
        self.assertNotIn("台灣", system)
        self.assertIn("不要翻译", msgs[1]["content"])
        self.assertTrue(msgs[1]["content"].endswith("请翻译成简体中文：\nHello"))

    def test_generic_other_targets_use_english_with_both_names(self) -> None:
        msgs = build_messages("generic", TranslationRequest("おはよう", "ja", "ko"))
        system, user = msgs[0]["content"], msgs[1]["content"]
        self.assertIn("Japanese", system)
        self.assertIn("Korean (한국어)", system)
        self.assertIn("only", system)
        self.assertTrue(user.endswith("Translate into Korean (한국어):\nおはよう"))
        msgs = build_messages("generic", TranslationRequest("你好", "zh", "ar"))
        self.assertIn("Chinese", msgs[0]["content"])
        self.assertIn("Arabic (العربية)", msgs[0]["content"])

    def test_generic_source_names_in_target_language(self) -> None:
        cases = [
            (TranslationRequest("안녕", "ko", "zh-TW"), "韓文"),
            (TranslationRequest("Hola", "es", "zh-CN"), "西班牙语"),
            (TranslationRequest("Привет", "ru", "ja"), "ロシア語"),
            (TranslationRequest("Hallo", "nl", "en"), "Dutch"),
        ]
        for request, name in cases:
            with self.subTest(request=request):
                self.assertIn(name, build_messages("generic", request)[0]["content"])

    def test_every_catalog_pair_builds_prompts_for_supporting_presets(self) -> None:
        for preset in PRESETS.values():
            for source in WHISPER_CODES:
                for target in language_codes():
                    if not supports(preset, source, target):
                        continue
                    with self.subTest(model=preset.model, pair=(source, target)):
                        request = validate_request(
                            TranslationRequest("x", source, target, ("y",))
                        )
                        msgs = build_messages(preset.prompt_style, request)
                        self.assertTrue(msgs[-1]["content"].endswith("x"))

    def test_hunyuan_non_chinese_pair_uses_english_template(self) -> None:
        msgs = build_messages("hunyuan_mt", TranslationRequest("おはよう", "ja", "ko"))
        self.assertEqual(
            msgs,
            [
                {
                    "role": "user",
                    "content": "Translate the following segment into Korean, "
                    "without additional explanation.\n\nおはよう",
                }
            ],
        )

    def test_hunyuan_chinese_pairs_use_chinese_template_and_names(self) -> None:
        cases = [
            (TranslationRequest("hola", "es", "zh-CN"), "翻译为中文"),
            (TranslationRequest("hola", "es", "zh-TW"), "翻译为繁体中文"),
            (TranslationRequest("你好", "zh", "uk"), "翻译为乌克兰语"),
            (TranslationRequest("你好", "zh", "id"), "翻译为印尼语"),
        ]
        for request, phrase in cases:
            with self.subTest(request=request):
                content = build_messages("hunyuan_mt", request)[0]["content"]
                self.assertTrue(content.startswith("将以下文本翻译为"))
                self.assertIn(phrase, content)

    def test_sakura_also_translates_to_simplified(self) -> None:
        msgs = build_messages("sakura", TranslationRequest("はい", "ja", "zh-CN"))
        self.assertTrue(msgs[1]["content"].endswith("翻译成简体中文：\nはい"))
        with self.assertRaises(InvalidRequestError):
            build_messages("sakura", TranslationRequest("はい", "ja", "ko"))

    def test_sakura_prompt_and_preset_share_one_pair_list(self) -> None:
        # 提示詞與預設組必須用同一份方向清單，改一邊不會讓另一邊悄悄不一致
        sakura = preset_for_model("hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS")
        self.assertIs(sakura.pairs, SAKURA_PAIRS)
        for source, target in SAKURA_PAIRS:
            with self.subTest(pair=(source, target)):
                build_messages("sakura", TranslationRequest("はい", source, target))

    def test_unknown_style_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_messages("nope", TranslationRequest("x", "ja"))  # type: ignore[arg-type]


class StripThinkingTest(unittest.TestCase):
    def test_removes_closed_block(self) -> None:
        self.assertEqual(strip_thinking("<think>\nhmm\n</think>\n\n早安"), "\n\n早安")

    def test_removes_thinking_tag_variant_case_insensitive(self) -> None:
        self.assertEqual(strip_thinking("<Thinking>x</Thinking>早安"), "早安")

    def test_unclosed_block_drops_rest(self) -> None:
        self.assertEqual(strip_thinking("<think>still reasoning"), "")
        self.assertEqual(strip_thinking("早安<think>oops"), "早安")

    def test_orphan_closing_tag_drops_prefix(self) -> None:
        self.assertEqual(strip_thinking("reasoning...</think>早安"), "早安")

    def test_plain_text_unchanged(self) -> None:
        self.assertEqual(strip_thinking("早安"), "早安")

    def test_partial_opening_tag_at_end_is_hidden(self) -> None:
        # 串流時 "<thi" 可能是 <think> 的開頭，先不要顯示。
        self.assertEqual(strip_thinking("<thi"), "")


class CleanSubtitleTest(unittest.TestCase):
    def test_strips_whitespace_and_wrapping_quotes(self) -> None:
        cases = {
            "  早安  ": "早安",
            "「早安」": "早安",
            '"Good morning"': "Good morning",
            "“早安”": "早安",
            "『早安』": "早安",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_subtitle(raw), want)

    def test_keeps_inner_quotes(self) -> None:
        self.assertEqual(clean_subtitle("「走吧」他說「快點」"), "「走吧」他說「快點」")

    def test_strips_leading_labels(self) -> None:
        for raw in [
            "譯文：早安",
            "翻譯: 早安",
            "Translation: 早安",
            "译文：早安",
            "翻訳：早安",
            "번역: 早安",
            "Traducción: 早安",
            "Перевод: 早安",
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(clean_subtitle(raw), "早安")

    def test_strips_leaked_special_tokens(self) -> None:
        # 實測 HY-MT 1.8B 偶爾在句尾吐出特殊 token 的碎片。
        for raw in [
            "早安<|",
            "早安<|eos|>",
            "早安<|extra_0|>",
            "<|startoftext|>早安",
            "早安<|eo",
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(clean_subtitle(raw), "早安")

    def test_keeps_ordinary_angle_brackets(self) -> None:
        self.assertEqual(clean_subtitle("a < b"), "a < b")
        self.assertEqual(clean_subtitle("a<b>c | d"), "a<b>c | d")
        self.assertEqual(clean_subtitle("音量 <3 和 a|b"), "音量 <3 和 a|b")

    def test_strips_incomplete_special_token_fragments(self) -> None:
        # experiments/translate_eval 的 HY-MT 1.8B 輸出：特殊 token 沒有收尾的「|>」。
        for raw, expected in [
            ("原來如此<|/code>", "原來如此"),
            ("真是美不勝收。<|extra_0>", "真是美不勝收。"),
            ("不愧是三上博史<|extra_2>", "不愧是三上博史"),
            ("請各位繼續關注我們吧。<|tagline></tagline>", "請各位繼續關注我們吧。"),
            ("只會選不同的選項。<| recreation |", "只會選不同的選項。"),
            ("<|>將這些數字轉換成可理解的語言", "將這些數字轉換成可理解的語言"),
            ("<|extra_0>早安", "早安"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(clean_subtitle(raw), expected)

    def test_text_after_a_leaked_special_token_is_dropped(self) -> None:
        # 模型已越過回合結尾：實測特殊 token 之後幾乎都是把同一句再輸出一次或憑空續寫。
        for raw, expected in [
            (
                "那麼，選擇紅肉會比較好嗎？<|begin_quote>那麼，選擇紅肉會比較好嗎？</begin_quote>",
                "那麼，選擇紅肉會比較好嗎？",
            ),
            (
                "有木野的過去有點了解。<|text>有木野的過去有點了解。",
                "有木野的過去有點了解。",
            ),
            (
                "在日韓國人也相當多。<|重新開始文本|>在日韓國人也相當多。",
                "在日韓國人也相當多。",
            ),
            ("早安<|eos|>晚安", "早安"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(clean_subtitle(raw), expected)


class TraditionalConversionTest(unittest.TestCase):
    def test_converts_simplified_and_mainland_terms(self) -> None:
        self.assertEqual(to_taiwan_traditional("这个视频的软件"), "這個影片的軟體")

    def test_traditional_text_unchanged(self) -> None:
        # 實測：s2twp 會把正確的「傢伙」改成「傢夥」、「台」改成「臺」，所以沒有簡體字時
        # 完全不轉換。
        for text in [
            "這個影片很好看，我們走吧。",
            "那個傢伙才不是叛徒，這拉麵好好吃。",
            "台灣的皇后",
        ]:
            with self.subTest(text=text):
                self.assertEqual(to_taiwan_traditional(text), text)

    def test_mixed_text_is_converted(self) -> None:
        self.assertEqual(
            to_taiwan_traditional("老实說，你看到了吗？"), "老實說，你看到了嗎？"
        )

    def test_mixed_text_converts_only_around_simplified_characters(self) -> None:
        # translate_eval：整句 s2twp 會把句中其他正確的「台」改成「臺」、「傢伙」改成
        # 「傢夥」。繁體為主、只漏出幾個簡體字的句子只轉簡體字附近的片段。
        for raw, expected in [
            (
                "夏季時，可以從露台的躺椅上欣賞，真是非常惬意。",
                "夏季時，可以從露台的躺椅上欣賞，真是非常愜意。",
            ),
            (
                "結果完全答不上來……真是个有趣的傢伙。",
                "結果完全答不上來……真是個有趣的傢伙。",
            ),
            (
                "不過监察官這傢伙只會發出令人討厭的臭味。",
                "不過監察官這傢伙只會發出令人討厭的臭味。",
            ),
            ("哇，這個拉麵真的好吃，这个也是！", "哇，這個拉麵真的好吃，這個也是！"),
            ("大時代台词被認出來了", "大時代台詞被認出來了"),
            ("我們看视频吧", "我們看影片吧"),
            ("他的頭发很長", "他的頭髮很長"),
        ]:
            with self.subTest(raw=raw):
                result = to_taiwan_traditional(raw)
                self.assertEqual(result, expected)
                for wrong in ("臺", "傢夥", "喫"):
                    self.assertNotIn(wrong, result)

    def test_fully_simplified_text_keeps_whole_sentence_conversion(self) -> None:
        # 整句都是簡體（Sakura 一律輸出簡體）時維持整句 s2twp，才能轉台灣用語。
        self.assertEqual(
            to_taiwan_traditional("那家伙在看视频，好吃吗"), "那傢伙在看影片，好吃嗎"
        )

    def test_detects_only_simplified_only_characters(self) -> None:
        self.assertEqual(
            simplified_characters("这个视频才好吃"), ["这", "个", "视", "频"]
        )
        self.assertEqual(simplified_characters("那傢伙才不是，好吃，台灣"), [])
        self.assertEqual(simplified_characters("Hello, こんにちは"), [])
        self.assertEqual(simplified_characters("那么，由于"), ["么", "于"])

    def test_finalize_converts_zh_cn_to_simplified(self) -> None:
        raw = "這個軟體"
        self.assertEqual(finalize_translation(raw, "zh-CN", convert=True), "这个软体")
        self.assertEqual(finalize_translation(raw, "zh-CN", convert=False), raw)

    def test_finalize_converts_only_for_zh_tw(self) -> None:
        raw = "<think>x</think>「这个」"
        self.assertEqual(finalize_translation(raw, "zh-TW", convert=True), "這個")
        self.assertEqual(finalize_translation(raw, "zh-TW", convert=False), "这个")
        self.assertEqual(finalize_translation("「这个」", "ja", convert=True), "这个")


class PresetsTest(unittest.TestCase):
    def test_installed_models_have_presets(self) -> None:
        for name in [
            "hy-mt1.5-7b:latest",
            "hy-mt1.5-1.8b:latest",
            "qwen3.5:9b",
            "qwen3.5:4b",
            "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS",
        ]:
            with self.subTest(name=name):
                self.assertEqual(preset_for_model(name).model, name)

    def test_hy_mt15_builds_from_the_official_gguf(self) -> None:
        # Ollama 的 registry 沒有 hy-mt1.5-*（pull 回 "file does not exist"）：從騰訊官方
        # GGUF 下載，再套上實測過的範本建出這個名稱。量化與原本評測用的權重相同
        # （sha256 6789b06d…＝1.8B Q8_0、fc87637e…＝7B Q4_K_M，2026-12-14 比對）。
        for name, source in [
            ("hy-mt1.5-1.8b:latest", "hf.co/tencent/HY-MT1.5-1.8B-GGUF:Q8_0"),
            ("hy-mt1.5-7b:latest", "hf.co/tencent/HY-MT1.5-7B-GGUF:Q4_K_M"),
        ]:
            with self.subTest(name=name):
                build = PRESETS[name].ollama_build
                assert build is not None
                self.assertEqual(build.source, source)
                self.assertIn("{{ .Prompt }}<|extra_0|>", build.template)
                self.assertEqual(dict(build.parameters)["stop"], ("<|eos|>",))

    def test_deepseek_models_never_think(self) -> None:
        # DeepSeek 的 API 預設會先思考（docs：thinking 預設開啟，reasoning_effort "none" 關閉）；
        # 每句字幕都思考又慢又貴。Ollama 上的 DeepSeek-R1 蒸餾版同樣以 "none" 關掉。
        for model in (
            "deepseek-flash",
            "deepseek-v4-pro",
            "deepseek-r1:8b",
            "DeepSeek-Chat",
        ):
            with self.subTest(model=model):
                preset = preset_for_model(model)
                self.assertEqual(preset.reasoning_effort, "none")
                self.assertEqual(preset.prompt_style, "generic")
                self.assertEqual(preset.temperature, 0.0)
                # 文件：presence_penalty 已廢止、送了也沒作用
                self.assertIsNone(preset.presence_penalty)
                self.assertEqual(preset.model, model)
        # 不是內建可下載的模型：不會出現在 Ollama 的下載清單
        self.assertFalse(any(name.startswith("deepseek") for name in PRESETS))

    def test_other_unknown_models_send_no_thinking_control(self) -> None:
        preset = preset_for_model("some-server-model")
        self.assertIsNone(preset.reasoning_effort)

    def test_registry_names_need_no_build(self) -> None:
        for name, preset in PRESETS.items():
            if not name.startswith("hy-mt1.5-"):
                with self.subTest(name=name):
                    self.assertIsNone(preset.ollama_build)

    def test_lookup_tolerates_missing_latest_tag(self) -> None:
        self.assertEqual(preset_for_model("hy-mt1.5-7b").model, "hy-mt1.5-7b:latest")

    def test_unknown_model_gets_generic_preset(self) -> None:
        preset = preset_for_model("llama3.2:3b")
        self.assertEqual(preset.model, "llama3.2:3b")
        self.assertEqual(preset.prompt_style, "generic")
        self.assertIsNone(preset.reasoning_effort)
        self.assertEqual(preset.languages, ALL_LANGUAGE_CODES)
        self.assertIsNone(preset.pairs)

    def test_temperature_follows_translate_eval(self) -> None:
        # experiments/translate_eval：Qwen3.5 溫度 0 在 ja→zh 兩個資料集 chrF 都顯著提高、
        # 沒有任何資料集變差；HY-MT 0 與 0.7 沒有差別，改 0 換取可重現的輸出。
        # Sakura 沒有比較過，維持官方建議的 0.3。
        for model in [
            "qwen3.5:4b",
            "qwen3.5:9b",
            "hy-mt1.5-1.8b:latest",
            "hy-mt1.5-7b:latest",
        ]:
            with self.subTest(model=model):
                self.assertEqual(preset_for_model(model).temperature, 0.0)
        sakura = preset_for_model("hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS")
        self.assertEqual(sakura.temperature, 0.3)
        # 評測的溫度 0 設定保留了其他參數；presence_penalty 在 greedy 時仍會影響結果。
        self.assertEqual(preset_for_model("qwen3.5:9b").presence_penalty, 1.5)
        self.assertEqual(preset_for_model("qwen3.5:9b").top_p, 0.8)
        self.assertEqual(preset_for_model("hy-mt1.5-7b:latest").top_p, 0.6)

    def test_qwen_disables_thinking(self) -> None:
        self.assertEqual(preset_for_model("qwen3.5:4b").reasoning_effort, "none")

    def test_context_support_follows_benchmark(self) -> None:
        # 實測：HY-MT 1.8B 用官方前文範本時 11/12 次把前文或指令一起輸出；7B 在實測
        # 句組中也重現把前一句一起翻出來，所以兩者都不帶前文。
        self.assertFalse(preset_for_model("hy-mt1.5-1.8b:latest").supports_context)
        self.assertFalse(preset_for_model("hy-mt1.5-7b:latest").supports_context)
        self.assertTrue(preset_for_model("qwen3.5:4b").supports_context)
        self.assertFalse(
            preset_for_model(
                "hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"
            ).supports_context
        )
        self.assertTrue(preset_for_model("unknown:1b").supports_context)

    def test_license_flags(self) -> None:
        sakura = preset_for_model("hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS")
        self.assertFalse(sakura.commercial_use)
        self.assertEqual(sakura.pairs, frozenset({("ja", "zh-TW"), ("ja", "zh-CN")}))
        hy = preset_for_model("hy-mt1.5-7b:latest")
        self.assertEqual(hy.excluded_regions, ("EU", "UK", "KR"))
        self.assertTrue(preset_for_model("qwen3.5:9b").commercial_use)
        for preset in PRESETS.values():
            self.assertTrue(
                preset.license and preset.license_url.startswith("https://")
            )


class SupportsTest(unittest.TestCase):
    def test_general_models_support_every_catalog_pair(self) -> None:
        for model in ["qwen3.5:4b", "hy-mt1.5-7b:latest", "unknown:1b"]:
            preset = preset_for_model(model)
            with self.subTest(model=model):
                self.assertTrue(supports(preset, "ko", "es"))
                self.assertTrue(supports(preset, "zh", "uk"))
                self.assertTrue(supports(preset, "ar", "zh-CN"))

    def test_sakura_only_japanese_to_chinese(self) -> None:
        sakura = preset_for_model("hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS")
        self.assertTrue(supports(sakura, "ja", "zh-TW"))
        self.assertTrue(supports(sakura, "ja", "zh-CN"))
        self.assertFalse(supports(sakura, "en", "zh-TW"))
        self.assertFalse(supports(sakura, "zh", "ja"))

    def test_same_whisper_language_or_unknown_codes_are_not_translatable(self) -> None:
        preset = preset_for_model("qwen3.5:4b")
        for source, target in [
            ("zh-CN", "zh-TW"),
            ("ja", "ja"),
            ("nn", "en"),
            ("ja", "zh"),
            ("ja", None),
        ]:
            with self.subTest(pair=(source, target)):
                self.assertFalse(supports(preset, source, target))  # type: ignore[arg-type]


GEMMA_MODEL = "gemma4:e4b-it-q4_K_M"
HY_MT3_MODEL = "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"


class RecommendTest(unittest.TestCase):
    def test_every_tier_returns_known_models(self) -> None:
        for vram in [None, 0.0, 2.0, 4.0, 8.0, 24.0]:
            with self.subTest(vram=vram):
                choice = recommend_translation_models(vram)
                self.assertIsInstance(choice, TranslationModelChoice)
                self.assertIn(choice.fast, PRESETS)
                self.assertIn(choice.final, PRESETS)

    def test_never_recommends_non_commercial_model(self) -> None:
        for vram in [None, 2.0, 4.0, 8.0, 24.0]:
            choice = recommend_translation_models(vram)
            for model in (choice.fast, choice.final):
                self.assertTrue(PRESETS[model].commercial_use)

    def test_prefers_installed_models(self) -> None:
        choice = recommend_translation_models(24.0, installed=["qwen3.5:4b"])
        self.assertEqual(choice, TranslationModelChoice("qwen3.5:4b", "qwen3.5:4b"))

    def test_installed_hy_mt_is_not_recommended(self) -> None:
        # translate_eval：HY-MT 1.8B 每個資料集 COMET 都顯著較低且會幻覺，7B 的直播用語也
        # 明顯比 Qwen 差，所以 HY-MT 只給使用者自選；裝了（名稱不帶標籤也一樣）也不推薦。
        for installed in (["hy-mt1.5-1.8b"], ["hy-mt1.5-7b:latest", "hy-mt1.5-1.8b"]):
            for vram in [None, 2.0, 4.0, 8.0]:
                with self.subTest(installed=installed, vram=vram):
                    choice = recommend_translation_models(
                        vram, installed=installed, allow_restricted=True
                    )
                    self.assertTrue(choice.final.startswith("qwen3.5:"), choice)
                    self.assertTrue(choice.fast.startswith("qwen3.5:"), choice)

    def test_hy_mt_is_never_recommended_regardless_of_allow_restricted(self) -> None:
        for vram in [None, 0.0, 1.0, 2.0, 3.9, 4.0, 7.4, 7.5, 24.0]:
            for allow in (True, False):
                with self.subTest(vram=vram, allow_restricted=allow):
                    choice = recommend_translation_models(vram, allow_restricted=allow)
                    for model in (choice.fast, choice.final):
                        self.assertNotIn("hy-mt", model)

    def test_restricted_models_can_be_excluded(self) -> None:
        for vram in [None, 2.0, 4.0, 8.0, 24.0]:
            choice = recommend_translation_models(vram, allow_restricted=False)
            for model in (choice.fast, choice.final):
                self.assertEqual(PRESETS[model].excluded_regions, ())

    def test_bigger_budget_never_picks_smaller_final_model(self) -> None:
        small = recommend_translation_models(2.0)
        big = recommend_translation_models(24.0)
        self.assertGreaterEqual(
            PRESETS[big.final].approx_vram_gb, PRESETS[small.final].approx_vram_gb
        )

    def test_tier_choices_follow_benchmark(self) -> None:
        # GPU 上延遲都遠低於字幕需求，所以同一個模型同時負責即時與完整路徑，省 VRAM。
        self.assertEqual(
            recommend_translation_models(8.0),
            TranslationModelChoice("qwen3.5:9b", "qwen3.5:9b"),
        )
        self.assertEqual(
            recommend_translation_models(4.0),
            TranslationModelChoice("qwen3.5:4b", "qwen3.5:4b"),
        )
        # 預算不到 4 GB（含沒有 GPU）也推薦 4B：比 HY-MT 1.8B 好得多，Ollama 會部分放到 CPU
        self.assertEqual(
            recommend_translation_models(None),
            TranslationModelChoice("qwen3.5:4b", "qwen3.5:4b"),
        )
        self.assertEqual(
            recommend_translation_models(2.0, allow_restricted=True),
            TranslationModelChoice("qwen3.5:4b", "qwen3.5:4b"),
        )
        self.assertEqual(
            recommend_translation_models(None, allow_restricted=False),
            TranslationModelChoice("qwen3.5:4b", "qwen3.5:4b"),
        )

    def test_gemma_preset_matches_the_evaluated_settings(self) -> None:
        # experiments/translate_eval（2026-12-06）的 g4e-ctx：溫度 0、不送 presence_penalty、
        # reasoning_effort="none" 關掉預設開啟的 thinking、帶前文。
        gemma = PRESETS[GEMMA_MODEL]
        self.assertEqual(gemma.prompt_style, "generic")
        self.assertEqual(gemma.temperature, 0.0)
        self.assertIsNone(gemma.presence_penalty)
        self.assertEqual(gemma.reasoning_effort, "none")
        self.assertTrue(gemma.supports_context)
        self.assertFalse(gemma.outputs_simplified)
        self.assertEqual(gemma.license, "Apache-2.0")
        self.assertTrue(gemma.commercial_use)
        self.assertEqual(gemma.excluded_regions, ())
        self.assertTrue(supports(gemma, "ja", "en"))
        self.assertTrue(supports(gemma, "ja", "zh-TW"))

    def test_gemma_vram_estimate_is_the_measured_one_not_the_file_size(self) -> None:
        # 權重檔 6.6 GB 含音訊與視覺 encoder；純文字載入實測約 4.6 GB。下載大小仍是檔案大小。
        gemma = PRESETS[GEMMA_MODEL]
        self.assertEqual(gemma.approx_vram_gb, 6.6)
        self.assertEqual(gemma.loaded_vram_gb, 4.6)
        # 沒有另外量過的模型沿用權重檔大小
        for name in ("qwen3.5:9b", "qwen3.5:4b", "hy-mt1.5-7b:latest"):
            self.assertEqual(PRESETS[name].loaded_vram_gb, PRESETS[name].approx_vram_gb)
        self.assertEqual(preset_for_model("unknown:1b").loaded_vram_gb, 0.0)

    def test_hy_mt3_preset_matches_the_evaluated_settings(self) -> None:
        # experiments/translate_eval（2026-12-06）的 hy3-7-bg：溫度 0、帶前文（官方背景信息
        # 範本）。Apache-2.0，沒有 HY-MT1.5 的地區限制。
        preset = PRESETS[HY_MT3_MODEL]
        self.assertEqual(preset.prompt_style, "hunyuan_mt3")
        self.assertEqual(preset.temperature, 0.0)
        self.assertIsNone(preset.reasoning_effort)
        self.assertTrue(preset.supports_context)
        self.assertEqual(preset.license, "Apache-2.0")
        self.assertTrue(preset.commercial_use)
        self.assertEqual(preset.excluded_regions, ())
        self.assertEqual(preset.languages, PRESETS["hy-mt1.5-7b:latest"].languages)
        self.assertTrue(supports(preset, "ja", "zh-TW"))
        self.assertTrue(supports(preset, "ja", "en"))
        # 下載大小是權重檔；VRAM 用實測值（RTX 5070、num_ctx 4096）
        self.assertEqual(preset.approx_vram_gb, 5.15)
        self.assertEqual(preset.loaded_vram_gb, 5.6)

    def test_hy_mt3_is_never_recommended_automatically(self) -> None:
        # 和 qwen3.5:9b 同級但沒有比較好（ADR-0009），所以只給自選；裝了也不推薦。
        for vram in (None, 4.0, 7.5, 24.0):
            for installed in ([HY_MT3_MODEL], [HY_MT3_MODEL, "qwen3.5:9b"]):
                with self.subTest(vram=vram, installed=installed):
                    choice = recommend_translation_models(
                        vram, installed=installed, pairs=[("ja", "zh-TW")]
                    )
                    self.assertTrue(choice.fast.startswith("qwen3.5:"), choice)
                    self.assertTrue(choice.final.startswith("qwen3.5:"), choice)

    def test_gemma_is_never_recommended_automatically(self) -> None:
        # translate_eval（2026-12-06）：chrF／BLEU／COMET-22 在 ja→en 偏向 Gemma 4 E4B，但
        # MetricX-24 在 CoVoST 2 與 BSD 都看不出它和 Qwen3.5 9B 的差別；ja→zh 三種指標都
        # 是 Qwen 較好。證據不一致，所以只給使用者自選（ADR-0009）。裝了也不推薦。
        for vram in (None, 0.0, 4.0, 7.5, 8.0, 24.0):
            for pairs in (
                None,
                [("ja", "en")],
                [("ja", "zh-TW")],
                [("en", "ja")],
                [("ja", "en"), ("en", "ja")],
            ):
                for installed in (None, [GEMMA_MODEL], [GEMMA_MODEL, "qwen3.5:9b"]):
                    with self.subTest(vram=vram, pairs=pairs, installed=installed):
                        choice = recommend_translation_models(
                            vram, installed=installed, pairs=pairs
                        )
                        self.assertTrue(choice.fast.startswith("qwen3.5:"), choice)
                        self.assertTrue(choice.final.startswith("qwen3.5:"), choice)

    def test_rejects_negative_or_non_finite_budget(self) -> None:
        for bad in [-1.0, float("nan"), float("inf")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                recommend_translation_models(bad)

    def test_language_pairs_filter_candidates(self) -> None:
        # 全部預設組都支援 20 種語言時，語言組合不影響 VRAM 順序
        self.assertEqual(
            recommend_translation_models(8.0, pairs=[("ko", "es")]),
            TranslationModelChoice("qwen3.5:9b", "qwen3.5:9b"),
        )
        # 只支援部分語言的模型被略過，改選下一個支援的
        qwen9 = PRESETS["qwen3.5:9b"]
        narrow = dataclasses.replace(qwen9, languages=frozenset({"ja", "zh-TW"}))
        with mock.patch.dict(PRESETS, {"qwen3.5:9b": narrow}):
            self.assertEqual(
                recommend_translation_models(8.0, pairs=[("ko", "es")]).final,
                "qwen3.5:4b",
            )
            self.assertEqual(
                recommend_translation_models(8.0, pairs=[("ja", "zh-TW")]).final,
                "qwen3.5:9b",
            )

    def test_both_directions_must_be_supported(self) -> None:
        # Sakura 只做日 → 中；就算允許也不會被選（非商用），這裡改用假的單向預設組
        one_way = dataclasses.replace(
            PRESETS["qwen3.5:4b"], pairs=frozenset({("ja", "zh-TW")})
        )
        with mock.patch.dict(PRESETS, {"qwen3.5:4b": one_way}):
            self.assertEqual(
                recommend_translation_models(4.0, pairs=[("ja", "zh-TW")]).final,
                "qwen3.5:4b",
            )
            # 4 GB 等級只推薦 4B；它只支援單向時這個等級沒有可推薦的模型
            with self.assertRaises(NoSupportingModelError):
                recommend_translation_models(4.0, pairs=[("ja", "zh-TW"), ("zh", "ja")])

    def test_no_supporting_model_raises(self) -> None:
        narrow = {
            name: dataclasses.replace(p, languages=frozenset({"ja", "zh-TW"}))
            for name, p in PRESETS.items()
        }
        with (
            mock.patch.dict(PRESETS, narrow),
            self.assertRaises(NoSupportingModelError) as ctx,
        ):
            recommend_translation_models(8.0, pairs=[("ko", "es")])
        self.assertEqual(ctx.exception.pairs, (("ko", "es"),))
        self.assertTrue(issubclass(NoSupportingModelError, ValueError))

    def test_sakura_label_has_no_localized_suffix(self) -> None:
        # 非商用標示由 UI 依 commercial_use 顯示（介面多語系），名稱本身不帶中文
        label = PRESETS["hf.co/SakuraLLM/Sakura-GalTransl-7B-v3:IQ4_XS"].label
        self.assertEqual(label, "Sakura-GalTransl 7B v3")
        for preset in PRESETS.values():
            self.assertTrue(preset.label.isascii(), preset.label)


if __name__ == "__main__":
    unittest.main()
