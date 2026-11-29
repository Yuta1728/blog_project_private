# ======================================================================
# init_db.py — データベース初期化スクリプト（SQLite / マイグレーション不要）
# ======================================================================
# flask db upgrade を使わない環境（PythonAnywhere 無料枠の SQLite 等）向けに、
# テーブル作成と管理者ユーザー登録を一括で行う。ログインには管理者ユーザーが
# DB に存在している必要があるため、テーブル作成と同時に作成する。
#
# create_all() の直後に Alembic 履歴を head へスタンプする。create_all() が作る
# スキーマは models.py の現在の状態（＝チェーン終端 head）と一致するため、
# 後から flask db upgrade に移行しても既適用分が再実行されず、SQLite（create_all）
# と PostgreSQL（Alembic）で alembic_version の状態が食い違わない。
#
# 実行方法: .env を設定し、プロジェクト直下で `python init_db.py`。
#           何度実行しても安全（既存のテーブル・ユーザーはスキップ）。
# ======================================================================

from werkzeug.security import generate_password_hash
from flask_migrate import stamp
from app import create_app
from extensions import db
from models import User
import config

# werkzeug が生成するパスワードハッシュの接頭辞（ハッシュ済みかの判定用）
_HASH_PREFIXES = ('pbkdf2:', 'scrypt:', 'argon2')


def _resolve_password_hash(raw: str) -> str:
    """ADMIN_PASSWORD を DB 保存用ハッシュに変換する。

    既にハッシュ済み（_HASH_PREFIXES で始まる）ならそのまま、平文ならハッシュ化する。
    どちらの形式も受け付けることで、平文を設定しても正しくログインできる。
    """
    raw = raw or ''
    if raw.startswith(_HASH_PREFIXES):
        return raw
    return generate_password_hash(raw)


def main():
    app = create_app()
    with app.app_context():
        # 1) 全テーブルを作成（既存テーブルはそのまま）
        db.create_all()
        print('[OK] テーブルを作成しました。')

        # 1.5) Alembic 履歴を head にスタンプ（alembic_version が無ければ作成、
        #      あれば head に更新するので冪等）。スタンプに失敗してもテーブルは
        #      作成済みで動作に支障はないため、警告にとどめる。
        try:
            stamp(revision='head')
            print('[OK] マイグレーション履歴を最新（head）にスタンプしました。')
        except Exception as e:
            print(f'[WARN] Alembic 履歴のスタンプをスキップしました: {e}')
            print('       （テーブルは作成済みのため動作に支障はありません。'
                  'マイグレーション運用へ移行する場合は migrations/ の存在を確認してください。）')

        # 2) 管理者ユーザーを作成（既に存在すれば作成しない）
        if not config.ADMIN_USERNAME:
            raise SystemExit('[ERROR] ADMIN_USERNAME が未設定です。.env を確認してください。')

        existing = User.query.filter_by(username=config.ADMIN_USERNAME).first()
        if existing:
            print(f'[SKIP] 管理者ユーザー "{config.ADMIN_USERNAME}" は既に存在します。')
        else:
            user = User(
                username=config.ADMIN_USERNAME,
                password=_resolve_password_hash(config.ADMIN_PASSWORD),
                nickname=None,
            )
            db.session.add(user)
            db.session.commit()
            print(f'[OK] 管理者ユーザー "{config.ADMIN_USERNAME}" を作成しました。')

        print('\n初期化が完了しました。Web タブから Reload してください。')


if __name__ == '__main__':
    main()
