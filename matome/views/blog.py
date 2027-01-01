# ======================================================================
# views/blog.py — 一般公開ページ（誰でも閲覧できるページ）
# ======================================================================
# 担当ページ: / (トップ一覧) / /about / /<id>/detail / /genre /
#             /robots.txt / /sitemap.xml
#
# 設計上のポイント:
#   ・本文 HTML は投稿・編集時に rendering.render_post_body() で生成して
#     Post.body_html / toc_html にキャッシュし、detail() はそのまま出力する
#     （閲覧ごとの再変換が発生しない）。render_version が古い記事は detail() が
#     その場で再生成・保存する（rendering.RENDER_VERSION を +1 すれば既存記事も自動更新）。
#   ・N+1 回避のため joinedload(Post.user) / selectinload(Post.hashtags) を使う。
#   ・統計（stats）は hero（更新状況）セクションとして一覧のどのページでも表示する
#     ため毎回渡す。統計 3 クエリは _get_site_stats() 内で一定時間キャッシュする。
#   ・SQL で「常に真」を表すときは Python の True ではなく sqlalchemy.true() を使う。
#   ・閲覧できない記事への detail() アクセスは原則「トップへリダイレクト＋
#     フラッシュメッセージ」だが、ナビゲーションの固定リンク（Blog ボタン）が
#     指す constants.ABOUT_POST_ID の記事だけは 404（templates/404.html）を返す。
# ======================================================================

import time                                 # 統計キャッシュの有効期限判定に使用

from flask import (Blueprint, render_template, request, redirect, flash,
                   current_app, url_for, Response, abort)
from flask_login import current_user
from sqlalchemy import func, true          # true(): SQL 式としての「常に真」
from xml.sax.saxutils import escape as xml_escape  # sitemap.xml の URL を XML エスケープ
from extensions import db
from models import Post, Hashtag, User
from constants import (DEFAULT_GENRES, GENRE_GROUPS,  # GENRE_GROUPS: ジャンル一覧のグループ描画に使用
                       ABOUT_POST_ID)               # ABOUT_POST_ID: 「Blog」リンク先の紹介記事 ID
from rendering import render_post_body, RENDER_VERSION  # 本文変換とそのバージョン
from services.hashtags import sort_hashtags_by_kana  # ジャンル内タグ一覧のあいうえお順並び替え
import config

blog_bp = Blueprint('blog', __name__)


# 1 ページあたりの表示件数（マイページ側 POSTS_PER_PAGE と揃えている）
POSTS_PER_PAGE = 7


# ======================================================================
# サイト統計（hero 内「📊 MITO Blog統計情報」）の取得とキャッシュ
# ======================================================================
# 【デザイン変更の経緯】
#   以前は「絞り込みなし かつ 1 ページ目」のときだけ統計を取得していたため、
#   記事一覧を 2・3 ページ目に送ると自己紹介欄から統計だけが消えていた。
#   統計はページ番号にも絞り込み条件にも依存しないサイト全体の情報なので、
#   一覧のどのページでも表示するように変更した。
#
#   そのぶん統計 3 クエリ（特に hashtag_count の JOIN + COUNT DISTINCT）が
#   全ページで走ることになるため、プロセス内に短時間のキャッシュを持たせて
#   実際の DB アクセスを間引く。flask-caching などの追加依存は増やさず、
#   標準ライブラリの time だけで完結させている。
#
# 【キャッシュの性質】
#   ・Web プロセスごとに別々のキャッシュを持つ（マルチプロセス環境では
#     プロセス数ぶん初回クエリが走るが、いずれも軽い COUNT 系なので問題ない）。
#   ・最大 STATS_CACHE_TTL_SECONDS 秒ぶん値が古くなる。投稿直後に総投稿数が
#     すぐ反映されないことはあるが、秒単位の正確さを要する表示ではない。
#     すぐ反映させたい場合は TTL を小さく（0 にすれば毎回取得）すればよい。
#   ・排他制御はしない。同時アクセスで 2 回計算されることはあり得るが、
#     結果が壊れるわけではないため許容する。
# ======================================================================

# 統計をキャッシュしておく秒数（0 にするとキャッシュ無効＝毎回 DB から取得）
STATS_CACHE_TTL_SECONDS = 60

# キャッシュ本体: {'expires_at': 期限の単調時刻, 'value': 統計 dict}
_stats_cache = {'expires_at': 0.0, 'value': None}


def _fetch_site_stats() -> dict:
    """サイト統計（公開記事数・タグ種類数・最終更新日）を DB から取得する。"""
    # (1) 公開記事の総数
    post_count = Post.query.filter(Post.is_published == True).count()

    # (2) 公開記事のタグ種類数（この中で最も重い JOIN + COUNT DISTINCT。
    #     中間テーブル走査に ix_post_hashtags_hashtag_id が効く）
    hashtag_count = (
        db.session.query(func.count(func.distinct(Hashtag.id)))
        .join(Hashtag.posts)
        .filter(Post.is_published == True)
        .scalar()
    )

    # (3) 最終更新日。max(coalesce(updated_at, created_at)) で「更新日時があれば
    #     それ、なければ投稿日時」の最大値を1クエリで取る（NULL の影響を受けない）。
    last_activity = (
        db.session.query(
            func.max(func.coalesce(Post.updated_at, Post.created_at))
        )
        .filter(Post.is_published == True)
        .scalar()
    )
    last_updated = last_activity.strftime('%Y/%m/%d') if last_activity else '---'

    return {
        'post_count':    post_count,
        'hashtag_count': hashtag_count,
        'last_updated':  last_updated,
    }


def _get_site_stats() -> dict:
    """サイト統計を返す。TTL 内ならプロセス内キャッシュをそのまま使う。

    time.monotonic() を使うのは、システム時刻が変更されても期限判定が
    おかしくならないようにするため（単調増加が保証される）。
    """
    now = time.monotonic()

    cached = _stats_cache['value']
    if cached is not None and now < _stats_cache['expires_at']:
        return cached

    stats = _fetch_site_stats()
    _stats_cache['value']      = stats
    _stats_cache['expires_at'] = now + STATS_CACHE_TTL_SECONDS
    return stats


def clear_site_stats_cache() -> None:
    """統計キャッシュを破棄する。

    記事の投稿・更新・削除の直後に呼べば、TTL を待たずに統計へ反映できる。
    今は呼び出し元を置いていないが、views/admin.py の保存処理などから
    `from views.blog import clear_site_stats_cache` して使える。
    """
    _stats_cache['value']      = None
    _stats_cache['expires_at'] = 0.0


@blog_bp.route('/', methods=['GET'])
def index():
    """記事一覧を表示する。

    URL クエリパラメータによるキーワード検索・ジャンル絞り込み・ハッシュタグ
    絞り込み・ページネーションに対応する。
    """
    # クエリパラメータ取得。page は統計クエリを打つか（1ページ目か）の判定にも使う。
    selected_genre   = request.args.get('genre')
    search_word      = request.args.get('search')
    selected_hashtag = request.args.get('hashtag')
    page = request.args.get('page', 1, type=int)

    # 絞り込み条件が1つでも指定されているか
    has_filter = bool(selected_genre or search_word or selected_hashtag)

    # ベースクエリ: ログイン中は「公開記事 + 自分の記事（非公開含む）」、未ログインは公開記事のみ
    if current_user.is_authenticated:
        query = Post.query.filter(
            (Post.is_published == True) | (Post.user_id == current_user.id)
        )
    else:
        query = Post.query.filter(Post.is_published == True)

    # キーワード検索: タイトル or タグ名の部分一致（大文字小文字無視）。
    # 先頭 % 付き ILIKE のため PostgreSQL では pg_trgm の GIN 索引
    # （ix_post_title_trgm / ix_hashtag_name_trgm）が効き全表スキャンを避ける。
    # Post.hashtags.any(...) の中間テーブル経由は ix_post_hashtags_hashtag_id が効く。
    if search_word:
        keyword = f'%{search_word.strip()}%'
        query = query.filter(
            Post.title.ilike(keyword) |
            Post.hashtags.any(Hashtag.name.ilike(keyword))
        )

    # ジャンル絞り込み（完全一致）
    if selected_genre:
        query = query.filter(Post.genre == selected_genre)

    # ハッシュタグ絞り込み（中間テーブルを JOIN してタグ名で完全一致）
    if selected_hashtag:
        query = query.join(Post.hashtags).filter(Hashtag.name == selected_hashtag)

    # 作成日時の降順でページネーション取得。カードはタグバッジを表示するため
    # selectinload でタグを一括先読みし N+1 を防ぐ（先読み指定はクエリ側に集約）。
    pagination = (
        query.options(db.selectinload(Post.hashtags))
        .order_by(Post.created_at.desc())
        .paginate(page=page, per_page=POSTS_PER_PAGE, error_out=False)
    )
    posts = pagination.items

    # 「最新の記事一覧」見出しの表示判定。
    # 「絞り込みなし かつ 1ページ目」で、index.html の描画条件と同一にする。
    # page は error_out=False が不正値を 1 に丸めた後の pagination.page を使う。
    #
    # 【デザイン変更】以前はこのフラグで統計（stats）の取得可否も兼ねていたが、
    # 2ページ目以降で統計だけが消える原因になっていたため、統計は切り離して
    # 全ページ共通で渡すようにした（下の stats = _get_site_stats() 参照）。
    # 現在このフラグが制御するのは見出しの有無だけ。
    show_top_sections = (not has_filter) and pagination.page == 1

    # ジャンル選択中: そのジャンル内で使われているタグ一覧（絞り込みバー用）。
    # Hashtag → post_hashtags → Post の JOIN で ix_post_hashtags_hashtag_id が効く。
    #
    # 並び順は SQL の ORDER BY ではなく Python 側（sort_hashtags_by_kana）で決める。
    # DB の ORDER BY は Unicode コードポイント順のため、ひらがな・カタカナ・漢字・
    # 英数字が混在するタグ一覧では「あいうえお順」にならない（カタカナがひらがなの
    # 後ろにまとまってしまう）。件数はジャンル内のタグ種類数にとどまり、
    # Python 側で並べ替えても負荷にならない。
    hashtags_in_genre = []
    if selected_genre:
        pub_filter = [] if current_user.is_authenticated else [Post.is_published == True]
        tags = (
            db.session.query(Hashtag)
            .join(Hashtag.posts)
            .filter(Post.genre == selected_genre, *pub_filter)
            .distinct()
            .all()
        )
        # かな → 英数字 → 漢字 の順。同じ読みは 清音 → 濁音 → 半濁音 → 小書きの順。
        hashtags_in_genre = sort_hashtags_by_kana(tags)

    # 検索エリアの <select> 用ジャンルリスト。実際に記事があるジャンルだけを残し、
    # DEFAULT_GENRES の並び順を優先、独自追加分は末尾に辞書順で足す。絞り込みや
    # ページ番号に関わらず常に表示されるため毎回実行する。
    # ログイン中は公開状態で絞らないので、SQL 式の「常に真」に sqlalchemy.true() を使う。
    pub_condition = (Post.is_published == True) if not current_user.is_authenticated else true()
    used_genres_raw = (
        db.session.query(Post.genre)
        .filter(pub_condition, Post.genre != None, Post.genre != '', Post.genre != '未分類')
        .distinct()
        .all()
    )
    used_genres_set = {g[0] for g in used_genres_raw}

    genre_list_all = [g for g in DEFAULT_GENRES if g in used_genres_set]
    extra_genres = sorted(used_genres_set - set(DEFAULT_GENRES))
    genre_list_all.extend(extra_genres)
    has_miscellaneous = any(g[0] == '未分類' for g in used_genres_raw)
    if has_miscellaneous:
        genre_list_all.append('未分類')

    # 【デザイン変更】hero.html から自己紹介（アバター・ブログ名・紹介文）を
    # 廃止したため、一覧ページでは admin_user を参照しなくなった。
    # 以前ここにあった
    #     admin_user = User.query.filter_by(username=config.ADMIN_USERNAME).first()
    # は全ページで 1 クエリ走っていたが、使い道がなくなったので削除した
    # （/about は about() 側で引き続き取得する）。

    # サイト統計は hero（更新状況）セクションとして一覧のどのページでも表示する。
    # ページ番号や絞り込み条件に依存しないサイト全体の情報なので条件分岐はせず、
    # 取得コストは _get_site_stats() のキャッシュ（STATS_CACHE_TTL_SECONDS 秒）で抑える。
    # ※ 絞り込み中（検索・ジャンル・タグ）は出したくない場合は、ここを
    #    `stats = None if has_filter else _get_site_stats()` に変えるだけでよい。
    stats = _get_site_stats()

    return render_template(
        'index.html',
        posts             = posts,
        pagination        = pagination,
        selected_genre    = selected_genre,
        search_word       = search_word,
        selected_hashtag  = selected_hashtag,
        hashtags_in_genre = hashtags_in_genre,
        genre_list_all    = genre_list_all,   # インページ検索エリア用
        stats             = stats,            # hero 内の統計（全ページ共通で渡す）
        # 「最新の記事一覧」見出しの表示可否のみを制御するフラグ。
        # hero（更新状況＝統計）はこのフラグに依存せず常に表示する。
        show_top_sections = show_top_sections,
    )


@blog_bp.route('/about')
def about():
    """管理者の自己紹介ページを表示する（アバター・ニックネーム用に admin_user を取得）。"""
    admin_user = User.query.filter_by(username=config.ADMIN_USERNAME).first()
    return render_template('about.html', admin_user=admin_user)


@blog_bp.route('/disclaimer')
def disclaimer():
    """免責事項ページを表示する。

    about.html と同じ .info-page-* レイアウトの静的ページ。
    DB もログイン状態も参照しない純粋な静的表示なので、about() と違って
    admin_user の取得は行わない（無駄なクエリを発生させない）。
    全ページ共通フッターの「免責事項」リンクから遷移する
    （hero.html にあったリンクボタンは自己紹介欄ごと廃止した）。
    """
    return render_template('disclaimer.html')


def _get_related_posts(post: Post, pub_filter, max_count: int = 4) -> list:
    """指定記事の関連記事を最大 max_count 件、関連スコアの高い順に返す。

    関連スコア = (ジャンル一致で +1) + (共通ハッシュタグ数)。同スコアは新しい順。
    まず「同ジャンル or 共通タグを1つ以上持つ」候補を created_at DESC で集め、
    スコアで安定ソートする。関連記事だけで max_count に満たない分は、関連のない
    最新記事（スコア0相当）で末尾を穴埋めする。
    Post.hashtags.any(...) は中間テーブル経由の EXISTS で ix_post_hashtags_hashtag_id が効く。

    @param pub_filter: 公開状態の絞り込み条件（SQLAlchemy フィルター式）
    """
    # 閲覧中記事のタグ名（照合を O(1) にするため集合も用意）
    tag_names = [t.name for t in post.hashtags]
    tag_set   = set(tag_names)

    # 候補収集: 「同ジャンル or 共通タグあり」の記事。スコア計算で各候補の hashtags を
    # 参照するため selectinload で先読みする（モデル lazy='select' のため未指定だと N+1）。
    # created_at DESC で取得しておくと、後の安定ソートで同スコア内が新しい順に保たれる。
    match_conditions = [Post.genre == post.genre]
    if tag_names:
        match_conditions.append(Post.hashtags.any(Hashtag.name.in_(tag_names)))

    candidates = (
        Post.query
        .options(db.selectinload(Post.hashtags))
        .filter(
            pub_filter,
            Post.id != post.id,
            db.or_(*match_conditions),
        )
        .order_by(Post.created_at.desc())
        .all()
    )

    # スコア降順に並べ替え（安定ソートなので同スコア内は created_at DESC が保たれる）
    def _relation_score(cand: Post) -> int:
        score = 1 if cand.genre == post.genre else 0
        score += sum(1 for t in cand.hashtags if t.name in tag_set)
        return score

    candidates.sort(key=_relation_score, reverse=True)

    results  = candidates[:max_count]
    seen_ids = {post.id} | {p.id for p in results}

    # 穴埋め: 関連候補だけで足りない分を、関連条件なしの最新記事で補う（末尾に付く）
    remaining = max_count - len(results)
    if remaining > 0:
        fillers = (
            Post.query
            .filter(
                pub_filter,
                Post.id.notin_(seen_ids),
            )
            .order_by(Post.created_at.desc())
            .limit(remaining)
            .all()
        )
        results += fillers

    return results


@blog_bp.route('/<int:id>/detail', methods=['GET'])
def detail(id):
    """記事とキャッシュ済み本文 HTML（body_html / toc_html）を表示する。

    非公開記事は投稿者のみ閲覧可。body_html が NULL、または render_version が
    現在の RENDER_VERSION と不一致のときはその場で生成し直し、ベストエフォートで
    保存（遅延バックフィル）してから表示する。

    閲覧できない（存在しない・非公開で投稿者以外）ときの挙動は記事によって違う:
      ・通常の記事            … トップへリダイレクト＋フラッシュメッセージ
      ・constants.ABOUT_POST_ID の記事 … 404（templates/404.html）
    後者はヘッダー・ドロワー・フッターの「Blog」ボタンと about.html の
    「詳細はこちら」が常に指している固定リンクであり、非公開化や削除のあとに
    踏まれたときは「サイト内に存在しないページ」として扱うほうが自然なため
    （毎回トップに飛ばされるより、404 ページのほうが利用者に状況が伝わる）。
    """
    # 記事取得。detail.html は post.user.nickname を参照するため joinedload(Post.user) で
    # 同一クエリ（LEFT JOIN）にまとめ、タグも selectinload で先読みして N+1 を避ける。
    post = (
        Post.query
        .options(
            db.joinedload(Post.user),
            db.selectinload(Post.hashtags),
        )
        .filter(Post.id == id)
        .first()
    )

    # ------------------------------------------------------------------
    # 閲覧可否の判定
    # ------------------------------------------------------------------
    # 閲覧できるのは「公開記事」か「非公開でも自分が書いた記事」のどちらか。
    # 判定を1つの変数にまとめることで、この下の分岐（通常記事＝リダイレクト /
    # Blog 紹介記事＝404）を記事の有無と非公開で共通化している。
    is_viewable = bool(post) and (
        post.is_published
        or (current_user.is_authenticated and post.user_id == current_user.id)
    )

    if not is_viewable:
        # 「Blog」リンクボタンが指す紹介記事（constants.ABOUT_POST_ID）は、
        # 非公開に設定された／記事ごと削除された場合に 404 を表示する。
        # ヘッダー・ドロワー・フッター・about.html から常時リンクされている
        # 固定 URL なので、トップへのリダイレクトではなく「存在しないページ」
        # として扱う（abort(404) → app.py の errorhandler → templates/404.html）。
        if id == ABOUT_POST_ID:
            current_app.logger.info(
                'Blog 紹介記事が閲覧不可のため 404 を返しました '
                '(post_id=%s, exists=%s)', id, bool(post)
            )
            abort(404)

        # 通常の記事は従来どおりトップへ戻す（理由をフラッシュで伝える）。
        if not post:
            flash("指定された記事が見つかりません。")
        else:
            flash("この記事は非公開に設定されているため閲覧できません。")
        return redirect('/')

    # キャッシュが使えるのは body_html が保存済み かつ render_version が現行値と一致する場合。
    # RENDER_VERSION を上げた後や、仕組み導入前の記事（render_version が NULL）は再生成する。
    is_cache_valid = (
        post.body_html is not None
        and post.render_version == RENDER_VERSION
    )

    if is_cache_valid:
        display_body = post.body_html
        toc_html     = post.toc_html
    else:
        display_body, toc_html = render_post_body(
            post.body, post.img_name, post.img_captions
        )
        # 遅延バックフィル: 生成結果を保存して次回以降の再変換を無くす（GET 中の書き込みだが
        # ウォームアップとして許容）。失敗しても本文は手元にあるため表示は続け、
        # 「詳細ページだけ毎回遅い」状態に気づけるようログに残す。
        try:
            post.body_html      = display_body
            post.toc_html       = toc_html
            post.render_version = RENDER_VERSION   # 生成に使ったバージョンを記録
            db.session.commit()
            current_app.logger.info(
                '本文 HTML を再生成して保存しました (post_id=%s, render_version=%s)',
                post.id, RENDER_VERSION
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                '本文 HTML の遅延バックフィルに失敗しました (post_id=%s)。'
                '表示は継続しますが、次回以降も毎回変換が発生します。', post.id
            )

    # 関連記事の取得（ログイン中は自分の非公開記事も対象）
    if current_user.is_authenticated:
        pub_filter = (Post.is_published == True) | (Post.user_id == current_user.id)
    else:
        pub_filter = Post.is_published == True

    related_posts = _get_related_posts(post, pub_filter, max_count=4)

    # 関連記事セクションのサブラベル（何を基準に関連付けたかの表示用テキスト）
    tag_names = [t.name for t in post.hashtags]
    if post.genre and post.genre != '未分類' and tag_names:
        related_sub_label = f'📂 {post.genre} / {"、".join(f"#{n}" for n in tag_names[:2])} を表示中'
    elif post.genre and post.genre != '未分類':
        related_sub_label = f'{post.genre} を表示中'
    elif tag_names:
        related_sub_label = f'{"、".join(f"#{n}" for n in tag_names[:2])} を表示中'
    else:
        related_sub_label = '最新記事を表示中'

    return render_template(
        'detail.html',
        post              = post,
        display_body      = display_body,
        toc_html          = toc_html,
        related_posts     = related_posts,
        related_sub_label = related_sub_label,
    )


@blog_bp.route('/genre', methods=['GET'])
def genre_list():
    """ジャンル一覧ページを表示する。

    グループ構造は constants.GENRE_GROUPS に一元化し、各ジャンルの投稿件数を
    付けてテンプレートへ渡す。DB に実在するがプリセットに無いジャンル（ユーザー
    独自作成分）は extra_genres として集約し、「その他」グループに表示する。

    テンプレートへ渡す形:
        genre_groups = [(大ジャンル名, 大ジャンル合計件数,
                         [(小ジャンル名, 件数), ...]), ...]
        extra_genres = [(ジャンル名, 件数), ...]        # 「その他」グループ用
        extra_total  = int                              # 「その他」の合計件数
    件数 0 のジャンルも一覧には残す（テンプレート側で件数バッジだけ出さない）。
    """
    # 記事で使われているジャンルを公開状態を考慮して取得。
    # ログイン中は「公開記事 OR 自分の記事」になるため index() と違い「常に真」は登場しない。
    if current_user.is_authenticated:
        pub_condition = (Post.is_published == True) | (Post.user_id == current_user.id)
    else:
        pub_condition = (Post.is_published == True)

    # ジャンルごとの投稿件数を 1 クエリ（GROUP BY）でまとめて取得する。
    # ジャンル数ぶん COUNT を投げると N+1 になるため、ここで辞書化して使い回す。
    # genre は index 付きなので GROUP BY もインデックス走査で済む。
    genre_count_rows = (
        db.session.query(Post.genre, func.count(Post.id))
        .filter(pub_condition, Post.genre != None, Post.genre != '')
        .group_by(Post.genre)
        .all()
    )
    genre_counts = {genre: count for genre, count in genre_count_rows}

    # 記事が 1 件以上あるジャンル名の集合（件数辞書のキーがそのまま該当する）
    used_genres_set = set(genre_counts)

    # プリセットのグループに件数を添える。
    # 大ジャンルの件数は、その中の小ジャンルの件数の合計。
    genre_groups_with_counts = []
    for group_name, group_genres in GENRE_GROUPS:
        genres_with_counts = [(g, genre_counts.get(g, 0)) for g in group_genres]
        group_total = sum(count for _g, count in genres_with_counts)
        genre_groups_with_counts.append((group_name, group_total, genres_with_counts))

    # 独自ジャンル（プリセット・未分類を除く）を辞書順に整理し、同様に件数を添える。
    # こちらは実在するジャンルだけなので件数は必ず 1 以上になる。
    known = set(DEFAULT_GENRES) | {'未分類'}
    extra_genre_names = sorted(used_genres_set - known)
    extra_genres = [(g, genre_counts.get(g, 0)) for g in extra_genre_names]
    extra_total  = sum(count for _g, count in extra_genres)

    return render_template(
        'genre.html',
        genre_groups = genre_groups_with_counts,  # (大ジャンル名, 合計件数, [(小ジャンル名, 件数), ...])
        extra_genres = extra_genres,              # [(ジャンル名, 件数), ...]
        extra_total  = extra_total,               # 「その他」グループの合計件数
    )


# ======================================================================
# SEO: robots.txt / sitemap.xml
# ======================================================================
# robots.txt には秘密のログイン URL（ADMIN_LOGIN_PATH）を絶対に書かない
# （Disallow に書くこと自体が存在を晒す。管理系ページは未ログインだと 404 で
#  sitemap にも載せないため拾われない）。sitemap には公開記事のみを載せる。

@blog_bp.route('/robots.txt')
def robots_txt():
    """全クローラにクロールを許可し、sitemap.xml の絶対 URL を伝える robots.txt を返す。"""
    lines = [
        'User-agent: *',
        'Allow: /',
        f'Sitemap: {url_for("blog.sitemap_xml", _external=True)}',
    ]
    body = '\n'.join(lines) + '\n'
    return Response(body, mimetype='text/plain')


@blog_bp.route('/sitemap.xml')
def sitemap_xml():
    """公開記事と主要な静的ページを列挙したサイトマップ（XML）を返す。

    lastmod は W3C 形式（YYYY-MM-DD）で、更新日時があればそれ、なければ投稿日時。
    URL は _external=True で絶対 URL にし、XML 特殊文字は xml_escape でエスケープする。
    """
    # 静的ページ（lastmod なし）。entries は (loc, lastmod|None) のタプルを積む。
    entries = []
    for endpoint in ('blog.index', 'blog.about', 'blog.disclaimer', 'blog.genre_list'):
        entries.append((url_for(endpoint, _external=True), None))

    # 公開記事（新着順）
    posts = (
        Post.query
        .filter(Post.is_published == True)
        .order_by(Post.created_at.desc())
        .all()
    )
    for post in posts:
        loc = url_for('blog.detail', id=post.id, _external=True)
        last_dt = post.updated_at or post.created_at
        lastmod = last_dt.strftime('%Y-%m-%d') if last_dt else None
        entries.append((loc, lastmod))

    # XML の組み立て
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod in entries:
        parts.append('  <url>')
        parts.append(f'    <loc>{xml_escape(loc)}</loc>')
        if lastmod:
            parts.append(f'    <lastmod>{lastmod}</lastmod>')
        parts.append('  </url>')
    parts.append('</urlset>')

    xml = '\n'.join(parts) + '\n'
    return Response(xml, mimetype='application/xml')