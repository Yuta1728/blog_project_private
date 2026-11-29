# ======================================================================
# services/hashtags.py — ハッシュタグの解析・同期・掃除
# ======================================================================

import re
from extensions import db
from models import Post, Hashtag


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
