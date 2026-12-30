# ======================================================================
# services/hashtags.py — ハッシュタグの解析・同期・掃除・並び替え
# ======================================================================
# 公開 API:
#   parse_hashtag_input      … 入力文字列 → タグ名リスト
#   sync_hashtags            … post.hashtags を同期
#   delete_orphaned_hashtags … 孤立タグの削除
#   sort_hashtags_by_kana    … Hashtag オブジェクト列をあいうえお順に並べる
#   kana_sort_key            … 文字列1件分のソートキー（sorted(key=...) 用）
#
# 【あいうえお順の並び替えについて】
#   DB の ORDER BY は Unicode コードポイント順なので、ひらがな→カタカナ→漢字
#   →英数字が混在するタグ一覧では「あいうえお順」にならない（例: カタカナの
#   「アート」がひらがなの「ん」より後ろに来る）。そのため並び順は SQL ではなく
#   Python 側で決める。Hashtag.name は unique なので、キーの末尾に name を
#   置けば並びは一意に定まり、DB 側の ORDER BY は不要になる。
# ======================================================================

import re
import unicodedata

from extensions import db
from models import Post, Hashtag


# ======================================================================
# あいうえお順ソート用のテーブル群（モジュール読み込み時に1度だけ構築）
# ======================================================================

# ---- カタカナ → ひらがな ----------------------------------------------
# 'ァ'(U+30A1)〜'ヶ'(U+30F6) は 'ぁ'(U+3041)〜'ゖ'(U+3096) と 0x60 ずれで
# 1対1に対応する。'ヴ'(U+30F4) も 'ゔ'(U+3094) に正しく変換される。
_KATAKANA_START, _KATAKANA_END = 0x30A1, 0x30F6
_KANA_OFFSET = 0x60

# ひらがなに対応がない片仮名と、読みを持たない繰り返し記号。
# 繰り返し記号は空文字に落として「直前の文字の続き」として扱わない。
_KANA_EXTRA = {
    'ヷ': 'わ', 'ヸ': 'ゐ', 'ヹ': 'ゑ', 'ヺ': 'を',
    'ゝ': '', 'ゞ': '', 'ヽ': '', 'ヾ': '',
}

# ---- 小書き（拗音・促音）→ 大書き -------------------------------------
# 第1キーでは「きゃ」も「きや」も同じ『きや』に寄せ、第2キーで区別する
# （国語辞典の慣習に合わせ、直音を拗音より先に置くため）。
_SMALL_TO_LARGE = str.maketrans({
    'ぁ': 'あ', 'ぃ': 'い', 'ぅ': 'う', 'ぇ': 'え', 'ぉ': 'お',
    'っ': 'つ', 'ゃ': 'や', 'ゅ': 'ゆ', 'ょ': 'よ', 'ゎ': 'わ',
    'ゕ': 'か', 'ゖ': 'け',
})

# ---- 濁音・半濁音 → 清音 ----------------------------------------------
# 第1キーでは「は・ば・ぱ」を同じ『は』に寄せ、第2キーで
# 清音 → 濁音 → 半濁音 の順に並べる（こちらも国語辞典の慣習）。
_VOICED_TO_BASE = str.maketrans({
    'が': 'か', 'ぎ': 'き', 'ぐ': 'く', 'げ': 'け', 'ご': 'こ',
    'ざ': 'さ', 'じ': 'し', 'ず': 'す', 'ぜ': 'せ', 'ぞ': 'そ',
    'だ': 'た', 'ぢ': 'ち', 'づ': 'つ', 'で': 'て', 'ど': 'と',
    'ば': 'は', 'び': 'ひ', 'ぶ': 'ふ', 'べ': 'へ', 'ぼ': 'ほ',
    'ぱ': 'は', 'ぴ': 'ひ', 'ぷ': 'ふ', 'ぺ': 'へ', 'ぽ': 'ほ',
    'ゔ': 'う',
})

# 第2キー（字体の違い）用の分類。清音 0 < 濁音 1 < 半濁音 2 < 小書き 3。
_SMALL_KANA       = frozenset('ぁぃぅぇぉっゃゅょゎゕゖ')
_VOICED_KANA      = frozenset('がぎぐげござじずぜぞだぢづでどばびぶべぼゔ')
_SEMI_VOICED_KANA = frozenset('ぱぴぷぺぽ')

# 長音記号として扱う文字（全角・半角のダッシュ類を含む）。
# NFKC 正規化で '－'(全角ハイフン) は '-' に、'ｰ'(半角長音) は 'ー' になる。
_CHOONPU = frozenset('ー—―–‐−-')

# 「直前のかなの母音」を引くための表（長音記号の展開に使う）。
# 例: 'ケーキ' → 'けえき'、'コーヒー' → 'こおひい'
_VOWEL_OF = {}
for _row, _vowel in (
    ('あかさたなはまやらわ', 'あ'),
    ('いきしちにひみり',     'い'),
    ('うくすつぬふむゆる',   'う'),
    ('えけせてねへめれ',     'え'),
    ('おこそとのほもよろを', 'お'),
):
    for _char in _row:
        _VOWEL_OF[_char] = _vowel

# 並び順のグループ。かな → 英数字 → 漢字/記号 の順に並べる。
# （この3つの数値を入れ替えれば、グループの前後関係を変更できる）
_GROUP_KANA  = 0   # ひらがな・カタカナ始まり
_GROUP_ALNUM = 1   # 半角英数字始まり（全角は NFKC で半角に寄る）
_GROUP_OTHER = 2   # 漢字・記号など
_GROUP_EMPTY = 3   # 読みが空（並びの最後へ）


def to_hiragana(text: str) -> str:
    """文字列中のカタカナをひらがなに変換する（かな以外はそのまま返す）。"""
    out = []
    for char in text:
        if char in _KANA_EXTRA:
            out.append(_KANA_EXTRA[char])
            continue
        code = ord(char)
        if _KATAKANA_START <= code <= _KATAKANA_END:
            out.append(chr(code - _KANA_OFFSET))
        else:
            out.append(char)
    return ''.join(out)


def _expand_choonpu(reading: str) -> str:
    """長音記号を直前のかなの母音に置き換える。

    'けーき' → 'けえき'。直前が濁音・小書きでも母音を引けるよう、
    母音表を引く前に清音・大書きへ寄せる。先頭に来た長音記号など、
    母音を決められない場合はその文字のまま残す。
    """
    out = []
    for char in reading:
        if char in _CHOONPU and out:
            base = out[-1].translate(_SMALL_TO_LARGE).translate(_VOICED_TO_BASE)
            out.append(_VOWEL_OF.get(base, char))
        else:
            out.append(char)
    return ''.join(out)


def _variant_rank(char: str) -> str:
    """第2キー用に、かなの字体を 清音 0 / 濁音 1 / 半濁音 2 / 小書き 3 で表す。"""
    if char in _SMALL_KANA:
        return '3'
    if char in _SEMI_VOICED_KANA:
        return '2'
    if char in _VOICED_KANA:
        return '1'
    return '0'


def kana_sort_key(name: str, reading: str | None = None):
    """タグ名1件分の「あいうえお順」ソートキーを返す。

    sorted(names, key=kana_sort_key) のように使う。返すキーはタプルで、
    前から順に次の優先度で比較される。

      1. グループ      かな → 英数字 → 漢字・記号 → 読みなし
      2. 読み（清音）  濁点・半濁点・小書きを落としたひらがな。
                       ひらがなは Unicode 上で五十音順に並んでいるため、
                       この文字列の比較がそのまま「あいうえお順」になる。
      3. 字体          同じ読みの中での 清音 → 濁音 → 半濁音 → 小書きの順。
                       例: はん → ばん → ぱん、しやしん → しゃしん
      4. 元の文字列    表記違い（ねこ / ネコ）を一意に決めるための最終比較。

    前処理として NFKC 正規化（全角英数 → 半角、半角カナ → 全角カナ）、
    カタカナ → ひらがな、長音記号の母音展開、英字の小文字化を行う。

    @param reading: 読み仮名。将来 Hashtag に読みカラムを持たせた場合に
                    渡すと、漢字のタグも正しい位置に並ぶ。省略時は name を使う。
    """
    source = (reading or name or '').strip()

    # NFKC: 'ＡＩ' → 'AI'、'ｶﾞｼﾞｪｯﾄ' → 'ガジェット' のように表記ゆれを吸収する
    normalized = unicodedata.normalize('NFKC', source)
    yomi = _expand_choonpu(to_hiragana(normalized)).casefold()

    if not yomi:
        return (_GROUP_EMPTY, '', '', name or '')

    head = yomi[0]
    if 'ぁ' <= head <= 'ゖ' or head == 'ゔ':
        group = _GROUP_KANA
    elif head.isascii() and head.isalnum():
        group = _GROUP_ALNUM
    else:
        group = _GROUP_OTHER

    primary  = yomi.translate(_SMALL_TO_LARGE).translate(_VOICED_TO_BASE)
    variants = ''.join(_variant_rank(char) for char in yomi)

    return (group, primary, variants, name or '')


def sort_hashtags_by_kana(hashtags) -> list:
    """Hashtag オブジェクトの列を、タグ名のあいうえお順に並べて返す。

    漢字のタグは読みを持たないため（Hashtag に読みカラムがない）、かな・英数字の
    後ろにまとめ、その中ではコードポイント順に並べる。将来 Hashtag に 'reading'
    カラムを追加すれば、この関数を変更せずに漢字も正しい位置へ並ぶ。
    """
    return sorted(
        hashtags,
        key=lambda tag: kana_sort_key(tag.name, getattr(tag, 'reading', None)),
    )


def parse_hashtag_input(raw: str) -> list[str]:
    """ハッシュタグ入力文字列を「# なしのタグ名リスト」に変換する。

    半角/全角スペース・カンマ・読点で区切り、先頭の '#' を除去する。
    重複を除き、50文字以下のタグ名のみを返す。
      "#Flask #Python ブログ" → ['Flask', 'Python', 'ブログ']
    """
    raw = raw.strip()
    if not raw:
        return []

    tokens = re.split(r'[\s　,、]+', raw)

    names, seen = [], set()
    for token in tokens:
        name = token.lstrip('#').strip()
        if name and name not in seen and len(name) <= 50:
            names.append(name)
            seen.add(name)

    return names


def sync_hashtags(post: Post, tag_names: list[str]) -> None:
    """post.hashtags を tag_names と同期する（既存タグは再利用、無ければ新規作成）。

    中間テーブルの更新は SQLAlchemy がリレーション代入から自動処理する。
    """
    new_tags = []
    for name in tag_names:
        tag = Hashtag.query.filter_by(name=name).first()
        if not tag:
            tag = Hashtag(name=name)
            db.session.add(tag)
        new_tags.append(tag)

    post.hashtags = new_tags


def delete_orphaned_hashtags() -> None:
    """どの記事にも紐付かない孤立タグを削除対象としてセッションに乗せる。

    記事の削除・編集後、commit の前に呼ぶ。
    ~Hashtag.posts.any() は ix_post_hashtags_hashtag_id が効く NOT EXISTS。
    """
    orphaned = Hashtag.query.filter(~Hashtag.posts.any()).all()
    for tag in orphaned:
        db.session.delete(tag)