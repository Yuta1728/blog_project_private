# ======================================================================
# services/images.py — 画像の検証・最適化・保存・削除
# ======================================================================
# 重い Pillow / filetype は「実際に画像を処理する関数の内側」で遅延 import する。
# ビューはアプリ起動時に必ず import されるため、トップレベルで読み込むと
# 閲覧しかしないワーカーまで起動時に Pillow を抱えてしまう。遅延 import により
# 画像アップロード時に初めて読み込み、起動時間とベースメモリを節約する。
#
# 公開 API（views/admin.py から呼ぶ）: save_images / delete_images / save_thumbnail
# （validate_image / allowed_file はテスト等からも使える公開ユーティリティ）
# ======================================================================

import os
import uuid
from flask import current_app


# ---- アップロード検証用ホワイトリスト ---------------------------------
# 拡張子チェック（第1層）とファイル先頭バイトの MIME チェック（第2層）で
# 拡張子を偽装したファイルを弾く。
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ALLOWED_MIME_TYPES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}

# ---- 画像最適化パラメータ --------------------------------------------
# 本文画像は1サイズのみ配信。表示幅（detail.css の max-width 860px）と
# 高精細ディスプレイを考慮しても長辺 1200px あれば足りる。
# 大きすぎるとモバイル回線で転送量が無駄に増える。
# ※ 変更しても既存のアップロード済み画像は縮小し直されない。
BODY_IMAGE_MAX_EDGE = 1200
THUMBNAIL_MAX_WIDTH = 400
JPEG_QUALITY       = 85   # 再エンコード品質（0〜100。大きいほど高画質・大サイズ）
WEBP_QUALITY_BODY  = 82
WEBP_QUALITY_THUMB = 80


# Pillow のリサンプリング定数を初回だけ解決してキャッシュする。
# Pillow 9.1 以降は Image.Resampling 名前空間、それ以前はトップレベル定数。
_RESAMPLE = None


def _resample():
    """Pillow の高品質リサンプリング定数（LANCZOS）を遅延解決して返す。"""
    global _RESAMPLE
    if _RESAMPLE is None:
        from PIL import Image
        try:
            _RESAMPLE = Image.Resampling.LANCZOS
        except AttributeError:  # Pillow < 9.1 用のフォールバック
            _RESAMPLE = Image.LANCZOS
    return _RESAMPLE


def allowed_file(filename: str) -> bool:
    """ファイル名の拡張子がホワイトリストに含まれるかを返す。"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def validate_image(file) -> None:
    """アップロード1ファイルを多層検証する（拡張子 + 先頭バイトの MIME）。

    問題があれば ValueError を送出する。検証後はストリーム位置を先頭へ戻すので、
    続けて Image.open() / file.save() が読み込める。弾いた事実は偽装検知のため
    warning に記録する。
    """
    if not allowed_file(file.filename):
        current_app.logger.warning(
            '許可されていない拡張子のアップロードを拒否しました (filename=%r)', file.filename
        )
        raise ValueError('許可されていない拡張子が含まれています。(PNG, JPG, GIF, WebP のみ)')

    # 先頭バイトから MIME タイプを判定（拡張子偽装の検出）
    header = file.stream.read(2048)
    file.stream.seek(0)

    import filetype  # 画像アップロード時のみ遅延 import
    kind = filetype.guess(header)
    if kind is None or kind.mime not in ALLOWED_MIME_TYPES:
        current_app.logger.warning(
            '内容が画像でないファイルのアップロードを拒否しました '
            '(filename=%r, detected_mime=%s)',
            file.filename, kind.mime if kind else 'unknown'
        )
        raise ValueError('ファイルの内容が不正です。画像偽装の可能性があります。')


def _optimize_body_image_save(file, save_path: str, ext: str) -> None:
    """本文画像1枚を Pillow で最適化して save_path に保存する。

    EXIF の向きを反映し、長辺が BODY_IMAGE_MAX_EDGE を超える場合のみ縮小、
    元の形式を尊重して再エンコードする。アニメーション GIF は劣化を避けるため
    原本をそのまま保存する。画像処理に失敗した場合は ValueError を送出する。
    """
    # import 失敗（未インストール等）は下の except で握り潰さず表面化させたいため try の外に置く
    from PIL import Image, ImageOps

    ext = ext.lower()
    try:
        img = Image.open(file.stream)

        # アニメーション GIF は原本を保存してフレーム・ループを保持する
        if getattr(img, 'is_animated', False):
            file.stream.seek(0)
            file.save(save_path)
            return

        img = ImageOps.exif_transpose(img)  # 撮影時の回転情報を画素に焼き込む
        img.thumbnail((BODY_IMAGE_MAX_EDGE, BODY_IMAGE_MAX_EDGE), _resample())

        if ext in ('.jpg', '.jpeg'):
            img = img.convert('RGB')  # JPEG は透過を持てない
            img.save(save_path, 'JPEG', quality=JPEG_QUALITY, optimize=True, progressive=True)
        elif ext == '.png':
            img.save(save_path, 'PNG', optimize=True)
        elif ext == '.webp':
            img.save(save_path, 'WEBP', quality=WEBP_QUALITY_BODY, method=6)
        elif ext == '.gif':
            img.save(save_path, 'GIF')
        else:
            img.save(save_path)
    except ValueError:
        raise
    except Exception:
        # Pillow 由来の例外はユーザー向け ValueError に正規化するが、
        # 原因追跡のためトレースバックを記録しておく。
        current_app.logger.exception(
            '本文画像の変換に失敗しました (filename=%r, ext=%s, save_path=%s)',
            getattr(file, 'filename', None), ext, save_path
        )
        raise ValueError('画像の処理中にエラーが発生しました。別の画像でお試しください。')


def save_images(files: list) -> list[str]:
    """本文画像を検証・最適化・保存し、保存したファイル名のリストを返す。

    途中でエラーが出た場合は、それまで保存したファイルを掃除してから再送出する
    （全成功のときだけファイルを残すアトミック保証）。検証・画像処理エラーは ValueError。
    """
    filename_list = []

    try:
        for file in files:
            if not file or file.filename == '':
                continue

            validate_image(file)

            ext = '.' + file.filename.rsplit('.', 1)[1].lower()

            # UUID でファイル名をランダム化し、掃除対象へ先行登録
            filename  = f"{uuid.uuid4()}{ext}"
            filename_list.append(filename)
            save_path = os.path.join(current_app.static_folder, 'img', 'posts', filename)

            _optimize_body_image_save(file, save_path, ext)

    except Exception:
        # 途中まで保存したファイルを掃除する。例外詳細は送出元で記録済みのため、
        # ここでは後始末の事実だけを warning に残す。
        if filename_list:
            current_app.logger.warning(
                '本文画像の保存が中断されたため、保存済みの %d 件を削除します: %s',
                len(filename_list), ','.join(filename_list)
            )
            delete_images(','.join(filename_list))
        raise

    return filename_list


def delete_images(img_name_str: str) -> None:
    """カンマ区切りファイル名をもとに static/img/posts/ 以下の実ファイルを削除する。

    必ず DB の commit 成功後に呼ぶこと。この関数は後片付けなので、1ファイルの
    削除失敗で全体を止めず、失敗はログに残して次へ進む（DB の状態は確定済みで
    巻き戻すべきではなく、消し残しは `flask clean-orphan-images` で掃除できる）。

    @param img_name_str: post.img_name の値（例: "uuid1.jpg,uuid2.png"）
    """
    if not img_name_str:
        return

    for img_file in img_name_str.split(','):
        img_path = os.path.join(current_app.static_folder, 'img', 'posts', img_file.strip())
        try:
            if os.path.exists(img_path):
                os.remove(img_path)
        except OSError:
            current_app.logger.exception(
                '画像ファイルの削除に失敗しました。孤児ファイルとして残ります (path=%s)',
                img_path
            )


def save_thumbnail(file) -> str | None:
    """サムネイル専用画像を検証し、幅 THUMBNAIL_MAX_WIDTH の軽量 WebP に変換して保存する。

    保存したファイル名（.webp）を返す。ファイル未選択なら None。
    検証・画像処理エラーは ValueError。
    """
    if not file or file.filename == '':
        return None

    validate_image(file)

    from PIL import Image, ImageOps  # ファイル未選択なら上で return 済み

    filename  = f"{uuid.uuid4()}.webp"   # サムネイルは形式を WebP に統一
    save_path = os.path.join(current_app.static_folder, 'img', 'posts', filename)

    try:
        img = Image.open(file.stream)
        img = ImageOps.exif_transpose(img)

        # WebP は透過を保持したまま変換できる
        if img.mode in ('P', 'LA'):
            img = img.convert('RGBA')
        elif img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGB')

        # 幅が上限を超える場合のみアスペクト比を保って縮小（拡大しない）
        w, h = img.size
        if w > THUMBNAIL_MAX_WIDTH:
            new_h = max(1, round(h * THUMBNAIL_MAX_WIDTH / w))
            img = img.resize((THUMBNAIL_MAX_WIDTH, new_h), _resample())

        img.save(save_path, 'WEBP', quality=WEBP_QUALITY_THUMB, method=6)

    except ValueError:
        delete_images(filename)
        raise
    except Exception:
        current_app.logger.exception(
            'サムネイル画像の変換に失敗しました (filename=%r, save_path=%s)',
            getattr(file, 'filename', None), save_path
        )
        delete_images(filename)
        raise ValueError('サムネイル画像の処理中にエラーが発生しました。別の画像でお試しください。')

    return filename
