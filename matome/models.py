# ======================================================================
# models.py — データベースのテーブル定義（ORM モデル）
# ======================================================================
#   post_hashtags : Post ↔ Hashtag の多対多を実現する中間テーブル
#   Hashtag       : ハッシュタグ
#   Post          : ブログ記事
#   User          : 管理者
#
# 関係: User 1対多 Post、Post 多対多 Hashtag（post_hashtags 経由）。
# ======================================================================

from extensions import db
from flask_login import UserMixin
from datetime import datetime
import pytz  # タイムゾーン指定（Asia/Tokyo）に使用


# ----------------------------------------------------------------------
# 中間テーブル post_hashtags（モデルクラスを持たない純粋な関連テーブル）
# ----------------------------------------------------------------------
# hashtag_id 単体インデックスは「タグ → 記事」方向の検索（タグ絞り込み・
# ジャンル内タグ一覧・統計・関連記事・孤立タグ判定）を全表スキャンにしないため。
# 複合主キー (post_id, hashtag_id) は先頭カラムからしか使えず、hashtag_id 起点の
# 検索に効かない。DB 側への反映は add_post_hashtags_index.py が行う。
post_hashtags = db.Table(
    'post_hashtags',
    db.Column('post_id',    db.Integer, db.ForeignKey('post.id'),    primary_key=True),
    db.Column('hashtag_id', db.Integer, db.ForeignKey('hashtag.id'), primary_key=True),
    db.Index('ix_post_hashtags_hashtag_id', 'hashtag_id'),
)


class Hashtag(db.Model):
    __tablename__ = 'hashtag'

    id   = db.Column(db.Integer, primary_key=True)
    # '#' を除いたタグ文字列で保存。unique 制約は重複を防ぎ、暗黙のインデックスも張る。
    name = db.Column(db.String(100), nullable=False, unique=True)

    # posts リレーションは Post.hashtags の backref で定義される


class Post(db.Model):
    # __tablename__ 省略時はクラス名小文字の 'post' がテーブル名になる

    # 複合インデックス: トップの主経路「公開記事を新しい順に先頭N件」
    #   （WHERE is_published=True ORDER BY created_at DESC LIMIT/OFFSET）を
    #   インデックス走査だけで処理する。等値で絞る is_published を先、並べ替えの
    #   created_at を後に置く。昇順で作るが PostgreSQL / SQLite とも逆順走査可能。
    __table_args__ = (
        db.Index('ix_post_is_published_created_at', 'is_published', 'created_at'),
    )

    id         = db.Column(db.Integer, primary_key=True)
    title      = db.Column(db.TEXT, nullable=False)
    body       = db.Column(db.TEXT, nullable=False)  # マークダウン形式

    # genre: index=True はジャンル絞り込み（WHERE genre=?）・DISTINCT 取得のため
    genre      = db.Column(db.String(100), nullable=False, default='未分類', index=True)

    # created_at: 一覧・関連記事・統計のほぼ全てが ORDER BY created_at DESC を伴うため index=True
    created_at = db.Column(db.DateTime, nullable=False, index=True,
                           default=lambda: datetime.now(pytz.timezone('Asia/Tokyo')))

    # updated_at: 「未更新」を NULL で表現する（秒単位のズレによる誤表示を防ぐ）。
    #   新規投稿時は NULL、編集保存時に admin.update() が現在時刻をセットする。
    updated_at = db.Column(db.DateTime, nullable=True)

    # user_id: マイページ・権限チェック・一覧クエリで使うため index=True
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    # img_name: 本文画像のファイル名をカンマ区切りで保存（例 "uuid1.jpg,uuid2.png"）。
    #   本文の [imgN] タグに対応する画像で、サムネイル（thumbnail_img）とは無関係。
    #   UUID 名が複数で 100 文字を超えるため String(100) ではなく Text。
    img_name      = db.Column(db.Text, nullable=True)

    # default_thumb: 画像未アップロード時に使うプリセットサムネイルのファイル名
    default_thumb = db.Column(db.String(100), nullable=True)

    # thumbnail_img: サムネイル専用にアップロードされた画像のファイル名。
    #   表示優先順位は thumbnail_img → default_thumb → system-default.jpg。
    thumbnail_img = db.Column(db.String(100), nullable=True)

    # img_captions: 各画像のキャプションをタブ区切りで保存（img_name のカンマ区切りと順番が対応）
    img_captions  = db.Column(db.Text, nullable=True)

    # レンダリング済み本文のキャッシュ。投稿・編集時に rendering.render_post_body() で
    # 生成・保存し、detail() はそのまま出力する（アクセスごとの Markdown 変換を省く）。
    #   body_html : 変換 + 独自タグ置換まで済ませた本文 HTML
    #   toc_html  : 冒頭に表示する目次 HTML（本文に [toc] がある場合は None）
    # 導入前の既存記事は NULL のため detail() がその場生成し遅延バックフィルする。
    body_html = db.Column(db.Text, nullable=True)
    toc_html  = db.Column(db.Text, nullable=True)

    # render_version: HTML 生成時の rendering.RENDER_VERSION を記録する。
    #   detail() は body_html が None、または render_version != RENDER_VERSION のとき
    #   再生成・保存するため、rendering.py 変更時は RENDER_VERSION を +1 すれば
    #   既存記事も次アクセスで作り直される（一括再生成は `flask rerender-posts`）。
    #   既存レコードは NULL（必ず不一致 = 再生成対象）。
    render_version = db.Column(db.Integer, nullable=True)

    # is_published: True=全体公開 / False=非公開。公開ページはほぼ WHERE is_published=True で
    #   絞るため index=True（統計カウント等の並べ替えを伴わないフィルタで効く）。
    is_published = db.Column(db.Boolean, nullable=False, default=True, index=True)

    # user: Post → User の多対一（backref で user.posts も使える）。
    #   先読みはクエリ側に委ねる（detail() が joinedload(Post.user) で N+1 を回避）。
    user = db.relationship('User', backref=db.backref('posts', lazy=True))

    # hashtags: Post ↔ Hashtag の多対多（backref で hashtag.posts も使える）。
    #   ロード戦略はクエリ側（options）に一本化。タグを表示する一覧は
    #   selectinload で先読みし、タグを使わない取得では不要な IN クエリを避ける。
    hashtags = db.relationship(
        'Hashtag',
        secondary=post_hashtags,
        backref=db.backref('posts', lazy=True)
    )


class User(UserMixin, db.Model):
    # UserMixin が is_authenticated / is_active / is_anonymous / get_id() を提供する

    id       = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True)    # ログイン用ユーザー名（重複不可）
    password = db.Column(db.String(200))                # Werkzeug でハッシュ化したパスワード
    nickname = db.Column(db.String(60), nullable=True)  # 表示名（省略可。マイページから変更可能）
