# ======================================================================
# app.py — Flask アプリケーションのエントリーポイント
# ======================================================================
# create_app() でアプリを組み立てる Application Factory パターン。
# extensions.py と組み合わせて循環インポートを避け、テスト時に設定を
# 変えた別アプリも作りやすくする。
#
# 主な構成: ログ設定 / static_url（キャッシュバスティング）/ テンプレート
#   グローバル（ABOUT_POST_ID）/ 管理コマンド（rerender-posts・
#   clean-orphan-images）/ create_app() 本体。
# ======================================================================

import os
import sys
import logging
import click                                       # CLI コマンドのオプション定義に使用
from urllib.parse import urlparse                  # 413 の遷移先判定（Open Redirect 対策）に使用
from flask import (Flask, flash, redirect, url_for, abort,
                   render_template, request)
from flask.logging import default_handler          # Flask が既定で付ける StreamHandler
from flask_login import current_user               # 413 の遷移先をログイン状態で分岐
from flask_wtf.csrf import CSRFProtect  # 全フォームへの CSRF トークン強制適用
from werkzeug.middleware.proxy_fix import ProxyFix  # リバースプロキシ配下での HTTPS 判定補正
from extensions import db, login_manager, migrate
from models import User, Post
from rendering import render_post_body, RENDER_VERSION
from constants import ABOUT_POST_ID   # テンプレートへ渡す「Blog」リンク先の記事 ID
import config

# Blueprint: 機能ごとにルートをまとめたモジュール（views/ 配下で定義）
from views.auth  import auth_bp   # ログイン・ログアウト関連
from views.blog  import blog_bp   # 一般公開ページ（一覧・詳細・ジャンル）
from views.admin import admin_bp  # 管理者専用ページ（投稿・編集・削除・マイページ）


def _is_production() -> bool:
    """実行環境が「本番」かどうかを判定する（判定式をここ1か所に集約）。

    DATABASE_URL が設定されている、または FLASK_ENV=production なら本番とみなす。
    SQLite 運用（USE_SQLITE=1）では DATABASE_URL を使わないため、必ず
    FLASK_ENV=production を設定して SECRET_KEY 必須化・Secure Cookie を有効にすること。
    """
    return (
        os.getenv("DATABASE_URL") is not None
        or os.getenv("FLASK_ENV") == "production"
    )


def _configure_logging(app: Flask, is_production: bool) -> None:
    """app.logger の出力先（stderr）とフォーマットを設定する。

    各ビューは current_app.logger.exception('...') を呼ぶだけで、メッセージと
    トレースバックがここへ流れる。PythonAnywhere は WSGI の stderr を Error log に
    書き出すため、追加設定なしで本番・開発の双方でログを確認できる。
    レベルは環境変数 LOG_LEVEL 優先、無ければ本番=INFO / 開発=DEBUG。
    """
    level_name = os.getenv('LOG_LEVEL', 'INFO' if is_production else 'DEBUG').upper()
    # 不正な値でも落ちないよう INFO にフォールバック
    level = getattr(logging, level_name, logging.INFO)

    # Flask 既定のハンドラを外す（残すと同じログが2行出る）
    app.logger.removeHandler(default_handler)

    # 自前ハンドラの多重登録を防ぐ（create_app はテスト等で複数回呼ばれ得る）。
    # 目印の属性を付けておき、既にあれば付け替える。
    for handler in list(app.logger.handlers):
        if getattr(handler, '_mitoblog_handler', False):
            app.logger.removeHandler(handler)

    formatter = logging.Formatter(
        '[%(asctime)s] %(levelname)s in %(module)s.%(funcName)s:%(lineno)d - %(message)s'
    )
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(level)
    stream_handler._mitoblog_handler = True   # 多重登録判定用の目印

    app.logger.addHandler(stream_handler)
    app.logger.setLevel(level)

    # ルートロガーへ伝播させない（環境によっては二重出力になる）
    app.logger.propagate = False

    app.logger.info('ログ設定を初期化しました (level=%s, production=%s)',
                    level_name, is_production)


def _register_static_url_helper(app: Flask) -> None:
    """テンプレート用の static_url() を登録し、静的ファイルのキャッシュ期間を延ばす。

    static_url はファイルの mtime を ?v=... として URL に付けるため、更新すると
    URL が変わって即反映される（長期キャッシュでも古い CSS が残らない）。
    あわせて SEND_FILE_MAX_AGE_DEFAULT を 1 年に設定する（?v= が付くので安全）。
    """
    app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 60 * 60 * 24 * 365  # 1 年（秒）

    @app.template_global()
    def static_url(filename: str) -> str:
        """url_for('static', ...) に ?v=mtime を付けて返す。

        使い方: href="{{ static_url('css/index.css') }}"
        ファイルが見つからない場合は v=0 とし、500 を避けて url_for 同等の URL を返す。
        """
        try:
            path = os.path.join(app.static_folder, filename)
            version = int(os.path.getmtime(path)) if os.path.exists(path) else 0
        except OSError:
            # 稀な I/O エラーでもテンプレート描画を止めない
            version = 0
        return url_for('static', filename=filename, v=version)


def _register_template_globals(app: Flask) -> None:
    """全テンプレートから import なしで参照できる定数を Jinja に登録する。

    ここで登録した名前は base.html / _footer.html / about.html など、
    どのテンプレートからでも `{{ ABOUT_POST_ID }}` のように参照できる。

    ABOUT_POST_ID:
        ヘッダー（PC）・ドロワー（スマホ）・フッターの「Blog」リンクと、
        about.html「📝 このブログについて」欄の「詳細はこちら」ボタンが指す
        紹介記事の投稿 ID。正本は constants.py にあり、リンク先を変えたい
        ときはそちらの数字だけを書き換える。

        テンプレート側では
            <a href="{{ url_for('blog.detail', id=ABOUT_POST_ID) }}">Blog</a>
        のように使う。context_processor（リクエストごとに辞書を作る仕組み）
        ではなく jinja_env.globals を使うのは、値がリクエストに依存しない
        ただの定数で、毎リクエストの辞書生成が不要なため。
    """
    app.jinja_env.globals['ABOUT_POST_ID'] = ABOUT_POST_ID


def _register_cli_commands(app: Flask) -> None:
    """`flask <コマンド名>` で実行できる管理コマンドを登録する。

    rerender-posts（本文 HTML の再生成）/ clean-orphan-images（孤児画像の掃除）。
    """

    # rendering.py 変更 + RENDER_VERSION 更新後に、既存記事のキャッシュ HTML を
    # まとめて作り直すコマンド。
    @app.cli.command('rerender-posts')
    @click.option('--all', 'rerender_all', is_flag=True, default=False,
                  help='バージョンに関係なく全記事を再生成する。')
    @click.option('--dry-run', 'dry_run', is_flag=True, default=False,
                  help='対象を表示するだけで DB には保存しない。')
    def rerender_posts(rerender_all: bool, dry_run: bool):
        """記事本文のキャッシュ HTML（body_html / toc_html）を再生成する。"""

        # 対象の絞り込み。render_version != RENDER_VERSION を SQL で書くと NULL 行が
        # 漏れるため、判定は Python 側で明示的に行う。
        posts = Post.query.order_by(Post.id).all()

        targets = [
            p for p in posts
            if rerender_all
            or p.body_html is None
            or p.render_version != RENDER_VERSION
        ]

        click.echo(f'全記事: {len(posts)} 件 / 再生成の対象: {len(targets)} 件 '
                   f'(RENDER_VERSION = {RENDER_VERSION})')

        if not targets:
            click.echo('再生成が必要な記事はありません。')
            return

        if dry_run:
            for p in targets:
                click.echo(f'  [dry-run] post_id={p.id} '
                           f'version={p.render_version} title={p.title[:30]!r}')
            click.echo('--dry-run のため保存は行いませんでした。')
            return

        # 1件ずつ再生成して render_version を更新。
        # updated_at は「記事内容の更新日時」なので HTML を作り直すだけのここでは触らない。
        for p in targets:
            p.body_html, p.toc_html = render_post_body(
                p.body, p.img_name, p.img_captions
            )
            p.render_version = RENDER_VERSION

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception('本文 HTML の一括再生成に失敗しました。')
            raise click.ClickException(
                '再生成の保存に失敗しました。詳細はログを確認してください。'
            )

        click.echo(f'{len(targets)} 件の記事を再生成しました。')

    @app.cli.command('clean-orphan-images')
    @click.option('--delete', 'do_delete', is_flag=True, default=False,
                  help='実際にファイルを削除する（付けないと一覧表示のみ）。')
    def clean_orphan_images(do_delete: bool):
        """static/img/posts/ 内の「どの記事からも参照されていない」孤児画像を掃除する。

        commit 失敗後の片付け漏れや手動配置などで残った未参照ファイルがディスクを
        食い潰すため、列挙・削除できるようにする。対象は本文画像（img_name）と
        サムネイル専用画像（thumbnail_img）が保存される static/img/posts/ のみで、
        プリセットの default_thumb（static/img/thbnails/）は対象外。
        既定は一覧表示のみ（ドライラン）で、--delete を付けたときだけ削除する。
        """
        posts_dir = os.path.join(app.static_folder, 'img', 'posts')
        if not os.path.isdir(posts_dir):
            click.echo(f'ディレクトリが見つかりません: {posts_dir}')
            return

        # DB が参照しているファイル名を集める（img_name のカンマ区切りと thumbnail_img）
        referenced: set[str] = set()
        rows = Post.query.with_entities(Post.img_name, Post.thumbnail_img).all()
        for img_name, thumbnail_img in rows:
            if img_name:
                referenced.update(x.strip() for x in img_name.split(',') if x.strip())
            if thumbnail_img and thumbnail_img.strip():
                referenced.add(thumbnail_img.strip())

        # 実ファイルを走査して孤児を判定
        orphans = []
        for entry in os.listdir(posts_dir):
            full = os.path.join(posts_dir, entry)
            if not os.path.isfile(full):
                continue          # サブディレクトリ等はスキップ
            if entry not in referenced:
                orphans.append(entry)

        if not orphans:
            click.echo(f'孤児画像はありません（DB 参照 {len(referenced)} 件）。')
            return

        click.echo(f'孤児画像: {len(orphans)} 件（DB 参照 {len(referenced)} 件）')
        for f in orphans:
            click.echo(f'  orphan: {f}')

        if not do_delete:
            click.echo('--delete を付けると実際に削除します。')
            return

        deleted = 0
        for f in orphans:
            try:
                os.remove(os.path.join(posts_dir, f))
                deleted += 1
            except OSError:
                app.logger.exception('孤児画像の削除に失敗しました (file=%s)', f)

        click.echo(f'{deleted} / {len(orphans)} 件を削除しました。')
        app.logger.info('孤児画像を掃除しました (deleted=%d, total=%d)',
                        deleted, len(orphans))


def create_app():
    """Flask アプリインスタンスを生成して返すファクトリ関数。"""

    app = Flask(__name__)

    # 本番判定（以降の設定で共用）
    is_production = _is_production()

    # ログ設定は、以降の初期化で問題が起きても記録が残るよう最初に済ませる
    _configure_logging(app, is_production)

    # ProxyFix: リバースプロキシ（Render / Heroku / PythonAnywhere 等）配下では
    # HTTPS がプロキシで終端され request.is_secure が False になるため、
    # X-Forwarded-Proto / X-Forwarded-Host を信頼して補正する。
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

    # SECRET_KEY（セッション・CSRF トークンの署名用）。
    # 本番は未設定を許さず起動を停止、開発はローカル用の固定値でフォールバックする。
    secret_key = os.getenv("SECRET_KEY")

    if not secret_key:
        if is_production:
            raise ValueError("【重大なエラー】本番環境の環境変数 'SECRET_KEY' が設定されていません。")
        else:
            secret_key = "dev-secret-key-for-local-use"

    app.config['SECRET_KEY'] = secret_key

    # セッション Cookie: HttpOnly で JS からの読み取りを防ぎ、SameSite=Lax で
    # 外部サイトからの送信を制限する。Secure は本番（HTTPS）でのみ有効。
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE']   = is_production

    # ファイルアップロードサイズ制限（30MB）
    app.config['MAX_CONTENT_LENGTH'] = 30 * 1024 * 1024  # 30MB

    # DB 接続 URL（優先順位）:
    #   (1) DATABASE_URL があれば最優先（Postgres / SQLite どちらでも可）
    #   (2) USE_SQLITE=1 なら instance/blog.db を SQLite として使う（PythonAnywhere 無料枠向け）
    #   (3) どちらも無ければローカル開発の PostgreSQL（docker-compose）に接続
    database_url = os.getenv("DATABASE_URL")
    use_sqlite   = os.getenv("USE_SQLITE", "").lower() in ("1", "true", "yes")

    if database_url:
        app.config['SQLALCHEMY_DATABASE_URI'] = database_url
        app.logger.info('DB 接続先: DATABASE_URL（明示指定）を使用します。')

    elif use_sqlite:
        # DB ファイルの絶対パスは app.py の位置から自動計算する
        basedir      = os.path.abspath(os.path.dirname(__file__))
        instance_dir = os.path.join(basedir, 'instance')
        os.makedirs(instance_dir, exist_ok=True)   # instance/ がなければ作成
        sqlite_path  = os.path.join(instance_dir, 'blog.db')
        app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{sqlite_path}"
        app.logger.info('DB 接続先: SQLite (%s)', sqlite_path)

    else:
        local_db_url = (
            f"postgresql+psycopg://{config.postgre_user}:{config.postgre_password}"
            f"@localhost:15432/{config.postgre_DB}"
        )
        app.config['SQLALCHEMY_DATABASE_URI'] = local_db_url
        app.logger.info('DB 接続先: ローカル PostgreSQL (localhost:15432)')

    # モデル変更イベント発行は使わないのでオフ（メモリ節約）
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # テンプレートが static_url('...') を呼べるようにする（未登録だと UndefinedError）
    _register_static_url_helper(app)

    # テンプレート共通の定数（ABOUT_POST_ID）を Jinja グローバルに登録する。
    # base.html / _footer.html / about.html の「Blog」リンクがこれを参照する。
    _register_template_globals(app)

    # 拡張機能の初期化（extensions.py のインスタンスを app に紐付け）
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    # CSRF 保護
    csrf = CSRFProtect()
    csrf.init_app(app)

    # Flask-Login の詳細設定
    login_manager.login_view = None

    @login_manager.unauthorized_handler
    def unauthorized():
        # 未ログインで @login_required ページへのアクセスは、ログインへ誘導せず
        # 404 を返して存在を偽装する。
        abort(404)

    @login_manager.user_loader
    def load_user(user_id):
        # セッションの user_id から User を取得（無ければ None）。get() は主キー取得の推奨 API。
        return db.session.get(User, int(user_id))

    # セキュリティヘッダー: MIME スニッフィング防止・クリックジャッキング防止・
    # リファラ制限（既に付いていれば上書きしない）
    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return response

    # カスタムエラーハンドラー（404 / 500 / 413）

    @app.errorhandler(404)
    def page_not_found(error):
        # 未ログインでの @login_required アクセス（unauthorized_handler → abort(404)）も
        # ここに来る。存在隠蔽の意図を保ったまま見た目だけ整える。
        return render_template('404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        # 例外発生時はセッションが中途半端な状態のことがあるため必ず戻す。
        db.session.rollback()
        # errorhandler 内では例外情報が有効なので exception() でトレースバックを記録できる
        app.logger.exception('500 Internal Server Error が発生しました。')
        return render_template('500.html'), 500

    @app.errorhandler(413)
    def request_entity_too_large(error):
        app.logger.warning('アップロードサイズ超過を検出しました (limit=%s bytes)',
                           app.config.get('MAX_CONTENT_LENGTH'))
        flash("アップロードされたファイルの合計サイズが30MBを超えています。", "danger")

        # ログイン済みはマイページへ。未ログインだと admin.mypage は 404 になるため、
        # 直前ページ（同一オリジンのみ）かトップへ戻す。
        if current_user.is_authenticated:
            return redirect(url_for('admin.mypage'))

        referrer = request.referrer
        if referrer:
            ref = urlparse(referrer)
            req = urlparse(request.url)
            same_origin = (ref.scheme == req.scheme and ref.netloc == req.netloc)
            if same_origin:
                return redirect(referrer)

        return redirect(url_for('blog.index'))

    # Blueprint の登録
    app.register_blueprint(auth_bp)   # /login, /logout 系
    app.register_blueprint(blog_bp)   # /, /about, /genre, /<id>/detail 系
    app.register_blueprint(admin_bp)  # /create, /<id>/update, /<id>/delete, /mypage 系

    # 管理コマンドの登録（flask rerender-posts / clean-orphan-images）
    _register_cli_commands(app)

    app.logger.info('アプリケーションの初期化が完了しました。')

    return app


# ======================================================================
# 直接実行時のエントリポイント（python app.py で起動）
# ======================================================================
# PythonAnywhere は WSGI ファイルから create_app() を呼んで application として
# 公開するため app.run() は使わない。この __main__ ブロックはローカル開発でのみ実行される。

if __name__ == '__main__':
    app = create_app()

    # デバッグモードは「本番でない」かつ FLASK_DEBUG=1/true のときだけ有効にする
    debug_mode = (
        not _is_production()
        and os.getenv("FLASK_DEBUG", "").lower() in ("1", "true")
    )

    app.run(debug=debug_mode)