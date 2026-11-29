# ======================================================================
# PythonAnywhere の WSGI 設定ファイルに貼り付ける内容のサンプル
# ======================================================================
# Web タブの WSGI 設定ファイル
#   /var/www/<ユーザー名>_pythonanywhere_com_wsgi.py
# を開き、中身を以下の内容に置き換える（<ユーザー名> と project_home は自分の環境に合わせる）。
# これは貼り付け用サンプルで、PythonAnywhere 上で直接実行されるわけではない。
# ======================================================================

import sys

# 1) プロジェクトのパス（git clone 先）を検索パスに追加する
project_home = '/home/<ユーザー名>/mysite'   # ← 自分の clone 先に合わせて変更
if project_home not in sys.path:
    sys.path.insert(0, project_home)

# 2) （任意）環境変数をここで直接設定することもできる。
#    プロジェクト直下に .env を置けば config.py が自動で読み込むため通常は不要。
#
# import os
# os.environ['FLASK_ENV']        = 'production'
# os.environ['USE_SQLITE']       = '1'
# os.environ['SECRET_KEY']       = '<ランダムな長い文字列>'
# os.environ['ADMIN_USERNAME']   = 'admin'
# os.environ['ADMIN_PASSWORD']   = '<パスワード（平文またはハッシュ）>'
# os.environ['ADMIN_LOGIN_PATH'] = 'secret-login-xxxxxxxx'
# os.environ['ADMIN_GATE_KEY']   = '<ランダムな長い文字列>'

# 3) アプリを生成し application として公開する（PythonAnywhere はこの名前を探す）
from app import create_app
application = create_app()
