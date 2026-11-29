# ======================================================================
# config.py — .env から環境変数を読み込み、アプリ全体へ提供する
# ======================================================================

import os
from dotenv import load_dotenv


# .env は config.py と同じディレクトリから絶対パスで読み込む。
# 引数なしの load_dotenv() はカレントディレクトリ基準のため、PythonAnywhere の
# WSGI 経由で import されるとプロジェクト外から探して読み込めないことがある。
_BASEDIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(_BASEDIR, '.env'))


# PostgreSQL 接続情報（ローカル開発用・任意。SQLite 運用では未設定でよい）
postgre_user     = os.getenv("POSTGRES_USER")
postgre_password = os.getenv("POSTGRES_PASSWORD")
postgre_DB       = os.getenv("POSTGRES_DB")


# 管理者認証情報
#   ADMIN_PASSWORD   : ハッシュ済み・平文どちらも可（init_db.py が処理する）
#   ADMIN_LOGIN_PATH : ログインページの URL パス（推測されにくいランダム文字列）
ADMIN_USERNAME   = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD   = os.getenv("ADMIN_PASSWORD")
ADMIN_LOGIN_PATH = os.getenv("ADMIN_LOGIN_PATH")


# 設定漏れをアプリ起動前の最も早い段階で検出する（フェイルクローズ）
if not ADMIN_LOGIN_PATH:
    raise ValueError("【重大なエラー】環境変数 'ADMIN_LOGIN_PATH' が設定されていません。")
