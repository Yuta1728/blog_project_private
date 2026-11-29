# ======================================================================
# services/captions.py — 画像キャプションのフォーム取得
# ======================================================================

from flask import request


def parse_img_captions(file_count: int, prefix: str = 'img_caption_') -> list[str]:
    """フォームから各画像のキャプションを取得してリストにまとめる。

    入力フィールド名は {prefix}1, {prefix}2, ... の規則。
    prefix は新規投稿が 'img_caption_'、編集時の新規画像が 'new_img_caption_'。
    戻り値のインデックスが画像の順番に対応する。
    """
    captions = []
    for i in range(1, file_count + 1):
        caption = request.form.get(f'{prefix}{i}', '').replace('\t', ' ').strip()
        captions.append(caption)
    return captions
