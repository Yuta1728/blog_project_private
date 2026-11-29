# ======================================================================
# views/admin.py — 管理者専用ページ（ログイン必須）
# ======================================================================
# 担当機能: /create（新規投稿）/ /<id>/update（編集）/ /<id>/delete（削除）/
#           /mypage（投稿一覧・ニックネーム変更）。
#
# 画像・ハッシュタグ・キャプションのドメインロジックは services/ に分離しており、
# ビューは「フォームを受け取り → サービスを呼び → 結果を返す」ことに専念する。
# services.images は重い Pillow / filetype を関数内で遅延 import するため、
# このビューを import してもアプリ起動時には Pillow を読み込まない。
#
# 本文 HTML は投稿・編集時に rendering.render_post_body() で生成して Post.body_html /
# toc_html に保存し（本文・画像確定後に生成して [imgN] 置換まで含めた最終形をキャッシュ）、
# 生成に使った RENDER_VERSION を Post.render_version に記録する。
# commit 失敗や画像処理エラーは except で捕まえ、flash でユーザーに通知しつつ
# current_app.logger でサーバー側に原因を残す（出力先は app.py の _configure_logging）。
# ======================================================================

from flask import Blueprint, render_template, request, redirect, flash, current_app
from flask_login import current_user, login_required
from datetime import datetime
from urllib.parse import urlparse  # Open Redirect 対策のための URL パース
import pytz
from extensions import db
from models import Post
from constants import DEFAULT_GENRES
from rendering import render_post_body, RENDER_VERSION
import config

from services.images import save_images, delete_images, save_thumbnail
from services.hashtags import (parse_hashtag_input, sync_hashtags,
                               delete_orphaned_hashtags)
from services.captions import parse_img_captions

admin_bp = Blueprint('admin', __name__)


# マイページの1ページあたり表示件数（トップ側 POSTS_PER_PAGE と揃えている）
POSTS_PER_PAGE = 5


def _get_genre_list(user_id: int, current_genre: str | None = None) -> list[str]:
    """投稿フォームのジャンル選択肢リストを生成する。

    プリセット（DEFAULT_GENRES）とユーザーが過去に使ったジャンルの和集合を、
    プリセット順 → 独自ジャンル辞書順で並べて返す。'未分類' は select の先頭に
    固定で置くため除外する。current_genre は編集中の記事のジャンル（update 時のみ）。
    """
    # ユーザーが過去に使ったジャンル名を取得（重複なし）
    existing = (
        db.session.query(Post.genre)
        .filter(Post.user_id == user_id,
                Post.genre != '未分類',
                Post.genre != None,
                Post.genre != '')
        .distinct()
        .all()
    )
    user_genres_list = [g[0] for g in existing]

    all_genres_set = set(DEFAULT_GENRES) | set(user_genres_list)

    # 編集中の記事のジャンルが選択肢になければ追加（整合性維持）
    if current_genre:
        all_genres_set.add(current_genre)

    all_genres_set.discard('未分類')

    # プリセット順 → 独自ジャンル辞書順で並べて返す
    return sorted(
        list(all_genres_set),
        key=lambda x: (0, DEFAULT_GENRES.index(x)) if x in DEFAULT_GENRES else (1, x)
    )


@admin_bp.route('/create', methods=['GET', 'POST'])
@login_required  # 未ログイン時は app.py の unauthorized_handler により 404 を返す
def create():
    """新規記事の投稿フォーム表示（GET）と保存処理（POST）を行う。"""
    # 管理者チェック
    if current_user.username != config.ADMIN_USERNAME:
        return redirect('/')

    if request.method == 'POST':
        # フォーム入力の取得とバリデーション
        title          = request.form.get('title', '').strip()
        body           = request.form.get('body', '').strip()
        selected_genre = request.form.get('genre_select')           # プリセットから選択したジャンル
        new_genre      = request.form.get('genre_new', '').strip()  # 新規入力したジャンル名
        hashtag_input  = request.form.get('hashtag_input', '')

        if not title or not body:
            flash('タイトルと内容はどちらも入力必須です。', 'danger')
            return redirect('/create')

        # ジャンルの優先順位: 新規入力 > プリセット選択 > 未分類
        final_genre = new_genre if new_genre else (selected_genre or '未分類')

        # デフォルトサムネイル（'none' が選ばれた場合は NULL）
        selected_default_thumb = request.form.get('default_thumb_select')
        if selected_default_thumb == 'none':
            selected_default_thumb = None

        # 本文画像の保存（検証 + 最適化）。検証エラー詳細は services 側で記録済み。
        try:
            filename_list = save_images(request.files.getlist('img[]'))
        except ValueError as e:
            flash(str(e), 'danger')
            return redirect('/create')

        # ファイル名はカンマ区切り、キャプションはタブ区切りで1文字列にまとめて保存
        img_name_str = ','.join(filename_list) if filename_list else None

        captions         = parse_img_captions(len(filename_list))
        img_captions_str = '\t'.join(captions) if captions else None

        # サムネイル専用画像の保存（失敗時は保存済みの本文画像を掃除）
        try:
            thumbnail_name = save_thumbnail(request.files.get('thumbnail_img'))
        except ValueError as e:
            if img_name_str:
                delete_images(img_name_str)
            flash(str(e), 'danger')
            return redirect('/create')

        # 公開設定（hidden フィールドが 'true' なら公開）
        is_published = request.form.get('is_published') == 'true'

        # 本文・画像が確定した後に本文 HTML・目次 HTML を事前生成する
        # （[imgN] 置換まで含めた最終形をキャッシュし、detail はそのまま出力するだけになる）
        body_html, toc_html = render_post_body(body, img_name_str, img_captions_str)

        # Post を作成。updated_at は新規投稿時 NULL（未更新を明示）、render_version には
        # この HTML を生成したバージョンを記録（RENDER_VERSION を上げると detail で自動再生成）。
        post = Post(
            title          = title,
            body           = body,
            body_html      = body_html,
            toc_html       = toc_html,
            render_version = RENDER_VERSION,
            user_id        = current_user.id,
            img_name       = img_name_str,
            default_thumb  = selected_default_thumb,
            thumbnail_img  = thumbnail_name,
            genre          = final_genre,
            is_published   = is_published,
            img_captions   = img_captions_str,
            updated_at     = None,
        )
        db.session.add(post)

        # flush で post.id を確定させてからハッシュタグを同期
        db.session.flush()

        sync_hashtags(post, parse_hashtag_input(hashtag_input))

        # commit（失敗時は rollback + 保存済み画像を掃除）
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            # 原因は多岐にわたるため記事を特定できる情報を添えて記録する
            current_app.logger.exception(
                '記事の保存に失敗しました (user_id=%s, title=%r, images=%s)',
                current_user.id, title, img_name_str
            )
            if img_name_str:
                delete_images(img_name_str)
            if thumbnail_name:
                delete_images(thumbnail_name)
            flash('投稿の保存中にエラーが発生しました。もう一度お試しください。', 'danger')
            return redirect('/create')

        current_app.logger.info(
            '記事を新規投稿しました (post_id=%s, user_id=%s, published=%s)',
            post.id, current_user.id, is_published
        )
        return redirect('/')

    # GET: 投稿フォームを表示
    genres = _get_genre_list(current_user.id)
    return render_template('create.html', genres=genres)


@admin_bp.route('/<int:id>/update', methods=['GET', 'POST'])
@login_required
def update(id):
    """記事の編集フォーム表示（GET）と更新処理（POST）を行う。"""
    # 管理者チェック + 記事の取得・権限チェック
    if current_user.username != config.ADMIN_USERNAME:
        return redirect('/')

    post = db.session.get(Post, id)
    if not post or post.user_id != current_user.id:
        flash("指定された記事が見つからないか、アクセス権限がありません。", 'danger')
        return redirect('/')

    # GET: 既存データを整えて編集フォームを表示
    if request.method == 'GET':
        genres = _get_genre_list(current_user.id, post.genre)

        # 既存ハッシュタグを "#Flask #Python" 形式に、既存キャプションを配列に変換
        existing_hashtag_str = ' '.join(f'#{t.name}' for t in post.hashtags)
        existing_captions = post.img_captions.split('\t') if post.img_captions else []

        return render_template('update.html', post=post, genres=genres,
                               existing_hashtag_str=existing_hashtag_str,
                               existing_captions=existing_captions)

    # POST: バリデーションと基本項目の更新
    title = request.form.get('title', '').strip()
    body  = request.form.get('body', '').strip()
    if not title or not body:
        flash('タイトルと内容はどちらも入力必須です。', 'danger')
        return redirect(f'/{id}/update')

    post.title = title
    post.body  = body

    # デフォルトサムネイルの更新
    selected_default_thumb = request.form.get('default_thumb_select')
    post.default_thumb = None if selected_default_thumb == 'none' else selected_default_thumb

    # 公開設定の更新
    is_published_form = request.form.get('is_published')
    if is_published_form is not None:
        post.is_published = (is_published_form == 'true')

    # ジャンルの更新
    new_genre      = request.form.get('genre_new', '').strip()
    selected_genre = request.form.get('genre_select')
    post.genre = new_genre if new_genre else (selected_genre or '未分類')

    # ハッシュタグの同期 + 孤立タグの削除予約
    sync_hashtags(post, parse_hashtag_input(request.form.get('hashtag_input', '')))
    delete_orphaned_hashtags()

    # 本文画像の更新。3パターンを扱う:
    #   A) 新しい画像あり              → 全画像を差し替え
    #   B) 新画像なし + 個別削除フラグ  → 指定された既存画像だけ削除
    #   C) 新画像なし + 削除フラグなし  → キャプションのみ更新
    files = request.files.getlist('img[]')
    old_img_name  = None   # commit 成功後に物理削除する画像
    new_filenames = []     # commit 失敗時に掃除する新規保存ファイル

    if files and files[0].filename != '':
        # パターン A: 全差し替え（検証 + 最適化保存）
        try:
            new_filenames = save_images(files)
        except ValueError as e:
            flash(str(e), 'danger')
            return redirect(f'/{id}/update')

        old_img_name  = post.img_name           # 旧画像名を退避（commit 後に削除）
        post.img_name = ','.join(new_filenames)
        captions = parse_img_captions(len(new_filenames), prefix='new_img_caption_')
        post.img_captions = '\t'.join(captions) if captions else None

    elif post.img_name:
        # パターン B / C: 既存画像の個別削除 + キャプション更新
        existing_imgs = post.img_name.split(',')
        kept_imgs     = []
        kept_captions = []
        removed_imgs  = []

        for i, img in enumerate(existing_imgs, start=1):
            caption = request.form.get(f'img_caption_{i}', '').replace('\t', ' ').strip()

            # keep_img_N が '0' なら削除予定。未送信時は '1'（残す）扱い（安全側・後方互換）。
            if request.form.get(f'keep_img_{i}', '1') == '0':
                removed_imgs.append(img)
            else:
                kept_imgs.append(img)
                kept_captions.append(caption)

        if removed_imgs:
            old_img_name = ','.join(removed_imgs)

        # 残った画像だけで DB 上の参照を再構築する
        post.img_name     = ','.join(kept_imgs) if kept_imgs else None
        post.img_captions = '\t'.join(kept_captions) if kept_imgs else None

    # サムネイル専用画像の更新（差し替え / 削除 / 維持）
    old_thumbnail_name  = None   # commit 成功後に物理削除する旧サムネイル
    new_thumbnail_saved = None   # commit 失敗時に掃除する新規保存サムネイル

    thumb_file = request.files.get('thumbnail_img')
    if thumb_file and thumb_file.filename != '':
        # 差し替え（検証 + WebP 縮小）
        try:
            new_thumbnail_saved = save_thumbnail(thumb_file)
        except ValueError as e:
            # 今回新規保存した本文画像があれば掃除してから戻る
            if new_filenames:
                delete_images(','.join(new_filenames))
            flash(str(e), 'danger')
            return redirect(f'/{id}/update')

        old_thumbnail_name = post.thumbnail_img   # 旧サムネイルを退避（commit 後に削除）
        post.thumbnail_img = new_thumbnail_saved

    elif request.form.get('keep_thumbnail', '1') == '0':
        # 現在のサムネイルを削除
        old_thumbnail_name = post.thumbnail_img
        post.thumbnail_img = None

    # 本文・画像の確定後に本文 HTML・目次 HTML を再生成し、生成バージョンも更新する
    # （古いバージョンで作られた記事を編集した場合もここで最新版に揃う）
    post.body_html, post.toc_html = render_post_body(
        post.body, post.img_name, post.img_captions
    )
    post.render_version = RENDER_VERSION

    # 更新日時をセットして commit
    post.updated_at = datetime.now(pytz.timezone('Asia/Tokyo'))

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            '記事の更新に失敗しました (post_id=%s, user_id=%s, title=%r)',
            id, current_user.id, title
        )
        # commit 失敗 → 今回新規保存したファイルを掃除（DB は旧状態のまま無傷）
        if new_filenames:
            delete_images(','.join(new_filenames))
        if new_thumbnail_saved:
            delete_images(new_thumbnail_saved)
        flash('更新の保存中にエラーが発生しました。もう一度お試しください。', 'danger')
        return redirect(f'/{id}/update')

    # commit 成功後に初めて削除対象の旧ファイルを物理削除する
    if old_img_name:
        delete_images(old_img_name)
    if old_thumbnail_name:
        delete_images(old_thumbnail_name)

    current_app.logger.info(
        '記事を更新しました (post_id=%s, user_id=%s)', id, current_user.id
    )

    return redirect(f'/{id}/detail')


@admin_bp.route('/<int:id>/delete', methods=['POST'])
@login_required
def delete(id):
    """記事を削除する（POST のみ。URL を直接叩くだけでは削除できず CSRF トークンも必要）。"""
    # 管理者チェック + 記事の取得・権限チェック
    if current_user.username != config.ADMIN_USERNAME:
        return redirect('/')

    post = db.session.get(Post, id)
    if not post or post.user_id != current_user.id:
        flash("指定された記事が見つからないか、アクセス権限がありません。", 'danger')
        return redirect('/')

    # 削除対象の画像名（本文画像 + サムネイル）を退避。物理削除は commit 成功後に行う。
    files_to_delete = []
    if post.img_name:
        files_to_delete.append(post.img_name)
    if post.thumbnail_img:
        files_to_delete.append(post.thumbnail_img)
    img_name_to_delete = ','.join(files_to_delete) if files_to_delete else None

    # 削除後はログに出せなくなるのでタイトルを控えておく
    deleted_title = post.title

    # ハッシュタグのリレーションをクリアし、中間テーブルの削除を反映してから孤立タグを判定する
    post.hashtags = []
    db.session.flush()

    delete_orphaned_hashtags()

    # 記事を削除予約して commit
    db.session.delete(post)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        # 外部キー制約などで落ちた場合の調査用に記録する
        current_app.logger.exception(
            '記事の削除に失敗しました (post_id=%s, user_id=%s, title=%r)',
            id, current_user.id, deleted_title
        )
        flash('削除中にエラーが発生しました。もう一度お試しください。', 'danger')
        return redirect('/')

    # commit 成功後に初めて関連画像ファイルを物理削除する
    delete_images(img_name_to_delete)

    current_app.logger.info(
        '記事を削除しました (post_id=%s, user_id=%s, title=%r)',
        id, current_user.id, deleted_title
    )

    # リダイレクト先（Open Redirect 対策: 同一オリジンの referer のみ許可）
    referrer = request.referrer
    if referrer:
        parsed_ref = urlparse(referrer)
        parsed_req = urlparse(request.url)
        same_origin = (
            parsed_ref.scheme == parsed_req.scheme and
            parsed_ref.netloc == parsed_req.netloc
        )
        if same_origin:
            return redirect(referrer)

    return redirect('/')  # referer がない or 別オリジンならトップへ


@admin_bp.route('/mypage', methods=['GET', 'POST'])
@login_required
def mypage():
    """マイページの表示（GET）とニックネーム変更（POST）を行う。

    自分の投稿は index と同じくサーバーサイドページネーション（1ページ POSTS_PER_PAGE 件）
    で取得し、selectinload(Post.hashtags) で N+1 を防ぐ。総投稿数は pagination.total を使う。
    """
    # 管理者チェック
    if current_user.username != config.ADMIN_USERNAME:
        return redirect('/')

    # POST: ニックネーム変更（空欄なら None に戻す）
    if request.method == 'POST':
        new_nickname = request.form.get('nickname', '').strip()
        current_user.nickname = new_nickname or None

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                'ニックネームの更新に失敗しました (user_id=%s, nickname=%r)',
                current_user.id, new_nickname
            )
            flash('ニックネームの更新中にエラーが発生しました。もう一度お試しください。', 'danger')
            return redirect('/mypage')

        flash('ニックネームを更新しました！' if new_nickname else 'ニックネームを解除しました。', 'info')
        return redirect('/mypage')

    # GET: 自分の記事をページネーションで取得（カードのタグバッジ用に selectinload で先読み）
    page = request.args.get('page', 1, type=int)
    pagination = (
        Post.query
        .filter(Post.user_id == current_user.id)
        .options(db.selectinload(Post.hashtags))
        .order_by(Post.created_at.desc())
        .paginate(page=page, per_page=POSTS_PER_PAGE, error_out=False)
    )
    user_posts = pagination.items

    # 使用ジャンル一覧（サイドバー用。'未分類' は末尾へ）
    user_genres_raw = (
        db.session.query(Post.genre)
        .filter(Post.user_id == current_user.id,
                Post.genre != None,
                Post.genre != '')
        .distinct()
        .all()
    )
    user_genres = sorted({g[0] for g in user_genres_raw if g[0] != '未分類'})
    if any(g[0] == '未分類' for g in user_genres_raw):
        user_genres.append('未分類')

    return render_template(
        'mypage.html',
        posts       = user_posts,       # 現在ページ分の記事
        pagination  = pagination,       # ページ送りナビ生成用
        total_count = pagination.total, # 「総投稿数」表示用（全件数）
        user_genres = user_genres,
    )
