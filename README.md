# MITO Blog

Flask 製の個人ブログアプリケーションです。管理者のみが記事を投稿・編集できる「1 人運用」を想定しており、Markdown に独自タグ（画像・地図・YouTube・リンクカード・目次）を加えた記事執筆、画像の自動最適化、ハッシュタグ・ジャンル分類、多層防御の管理者認証などを備えています。

**Application Factory パターン**で構成され、**PostgreSQL（ローカル開発）**と **SQLite（PythonAnywhere 無料枠などの軽量ホスティング）**の両方で、接続設定を切り替えるだけで動作します。

---

## 主な機能

### 記事・コンテンツ
- 記事の投稿・編集・削除（管理者のみ）、公開 / 非公開（下書き）の切り替え
- Markdown 本文 ＋ 独自タグによる執筆
  - `[img1]`, `[img2]` … 本文中への画像埋め込み（キャプション対応）
  - `[map:場所名]` … Google マップの埋め込み
  - `[youtube:URL]` … YouTube のファサード埋め込み（クリックで再生する軽量方式）
  - `[link:URL|タイトル|説明]` … ファビコン付きリンクカード
  - `[toc]` … 目次の挿入（未指定時は記事冒頭に自動表示）
- 変換済み本文 HTML のキャッシュ（`body_html` / `toc_html`）による詳細ページの高速化
  - レンダラのバージョン（`RENDER_VERSION`）で、古い記事を次回アクセス時に自動再生成
- 画像アップロード：拡張子＋MIME の多層検証、Pillow による自動縮小・再圧縮、サムネイルの WebP 変換
- サムネイルの優先順位：アップロード専用サムネイル → プリセットのデフォルト → システム共通デフォルト

### 一覧・検索・分類
- トップページの記事一覧（ページネーション：5 件 / ページ）
- キーワード検索（タイトル・ハッシュタグの部分一致。PostgreSQL では `pg_trgm` GIN インデックスで高速化）
- ジャンル絞り込み／グループ化されたジャンル一覧ページ
- ハッシュタグ（多対多）による絞り込み、未使用タグの自動掃除
- 関連記事の表示、トップページの統計表示、自己紹介（hero / about）

### UI / UX
- ダークモード切り替え（`localStorage` で保存）
- モバイル向けドロワーナビ、スクロール連動ヘッダー、ページトップへ戻るボタン
- 静的ファイルのキャッシュバスティング（`?v=mtime`）＋長期キャッシュ
- SEO 対応：`robots.txt` / `sitemap.xml` の配信、OGP

### セキュリティ（管理者認証の多層防御）
突破には以下の 4 要素すべてが必要です。

1. **秘密のログイン URL**（`ADMIN_LOGIN_PATH`）
2. **ゲートキー Cookie**（`ADMIN_GATE_KEY`。合言葉を持たない訪問者にはログインページの存在ごと 404 で隠蔽）
3. **ユーザー名**（`ADMIN_USERNAME`）
4. **パスワード**（Werkzeug でハッシュ化して照合）

あわせて、ブルートフォース対策（5 回失敗で 5 分ロックアウト）、CSRF 保護（Flask-WTF）、セキュリティヘッダー（`X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy`）、`HttpOnly` / `SameSite` / 本番時 `Secure` な Cookie、アップロードサイズ制限（30MB）、オープンリダイレクト対策、独自タグ描画時の XSS 対策（エスケープ・スキーム検証）を実装しています。

---

## 技術スタック

- **言語**: Python 3.10
- **フレームワーク**: Flask 3.1
- **ORM / DB**: SQLAlchemy 2.0, Flask-SQLAlchemy, Flask-Migrate（Alembic）
- **認証**: Flask-Login, Werkzeug（パスワードハッシュ）
- **フォーム / CSRF**: Flask-WTF
- **本文変換**: Markdown（`toc` / `nl2br` 拡張）
- **画像処理**: Pillow, filetype
- **その他**: python-dotenv, pytz
- **DB**: PostgreSQL 18（ローカル・docker-compose）/ SQLite（軽量ホスティング）

---

## ディレクトリ構成

```
.
├── app.py                 # エントリーポイント（create_app ファクトリ、CLI コマンド登録）
├── config.py              # .env の読み込み・環境変数の提供
├── constants.py           # ジャンル定義（唯一の情報源）
├── extensions.py          # db / login_manager / migrate インスタンス（循環 import 回避）
├── models.py              # ORM モデル（Post / Hashtag / User ＋中間テーブル）
├── rendering.py           # Markdown ＋独自タグ → HTML 変換（RENDER_VERSION 管理）
├── init_db.py             # SQLite 向け：テーブル作成＋管理者ユーザー作成
├── views/
│   ├── auth.py            # ログイン / ログアウト（秘密 URL・ゲートキー・ロックアウト）
│   ├── blog.py            # 公開ページ（一覧・検索・詳細・ジャンル・SEO）
│   └── admin.py           # 管理ページ（投稿・編集・削除・マイページ）
├── services/              # ドメインロジック層
│   ├── images.py          # 画像の検証・最適化・保存・削除（Pillow を遅延 import）
│   ├── hashtags.py        # タグの解析・同期・孤立タグ掃除
│   └── captions.py        # 画像キャプションのフォーム取得
├── templates/             # Jinja2 テンプレート
├── static/                # CSS / JS / 画像 / favicon
├── migrations/            # Alembic マイグレーション
├── docker-compose.yml     # ローカル開発用 PostgreSQL
├── requirements.txt       # 依存パッケージ（PostgreSQL ドライバ含む）
└── requirements-pythonanywhere.txt  # SQLite 運用向け（psycopg 除外）
```

---

## 環境変数（`.env`）

プロジェクト直下に `.env` を作成します（`.gitignore` 済みのため Git には含めない）。

| キー | 必須 | 説明 |
|------|------|------|
| `SECRET_KEY` | 本番必須 | セッション・CSRF 署名用の秘密鍵。本番で未設定だと起動停止。開発時は固定値でフォールバック |
| `ADMIN_USERNAME` | ✓ | 管理者ログインのユーザー名 |
| `ADMIN_PASSWORD` | ✓ | ログインパスワード（平文・ハッシュ済みのどちらも可。`init_db.py` が処理） |
| `ADMIN_LOGIN_PATH` | ✓ | ログインページの URL パス（推測されにくいランダム文字列） |
| `ADMIN_GATE_KEY` | ✓ | ログインページを表示するための合言葉（別のランダム文字列） |
| `FLASK_ENV` | 本番で設定 | `production` で本番モード（Secure Cookie・SECRET_KEY 必須化）。**SQLite 運用でも必須** |
| `USE_SQLITE` | 任意 | `1` で `instance/blog.db` を SQLite として使用（パスは自動計算） |
| `DATABASE_URL` | 任意 | 明示指定（最優先）。PostgreSQL / SQLite いずれも可 |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | 任意 | ローカル PostgreSQL（docker-compose）接続用 |
| `LOG_LEVEL` | 任意 | ログレベル（既定：本番 `INFO` / 開発 `DEBUG`） |
| `FLASK_DEBUG` | 任意 | 開発時 `1` でデバッグモード |

> **DB 接続先の決定順位**: ① `DATABASE_URL` → ② `USE_SQLITE=1`（`instance/blog.db`）→ ③ ローカル PostgreSQL（`localhost:15432`）

ランダム文字列の生成例：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

## ローカル開発環境のセットアップ（PostgreSQL）

```bash
# 1. 依存パッケージのインストール
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. .env を作成（POSTGRES_* と ADMIN_* / SECRET_KEY を設定）

# 3. PostgreSQL を起動（docker-compose：ホスト側ポート 15432）
docker compose up -d

# 4. マイグレーションを適用
flask db upgrade

# 5. 管理者ユーザーを作成（init_db.py を使う場合はテーブル作成も一括）
#    ※ PostgreSQL では flask db upgrade 後、別途ユーザー登録が必要

# 6. 起動
python app.py
```

ブラウザで `http://127.0.0.1:5000/` を開きます。管理画面へは `http://127.0.0.1:5000/<ADMIN_LOGIN_PATH>?key=<ADMIN_GATE_KEY>` からアクセスします。

### SQLite で手軽に試す場合

`.env` に `USE_SQLITE=1`（＋ `ADMIN_*` / `SECRET_KEY`）を設定し、以下を実行するとテーブル作成と管理者ユーザー登録が一括で行われます（冪等・何度実行しても安全）。

```bash
python init_db.py
python app.py
```

---

## 管理用 CLI コマンド

```bash
# 本文キャッシュ HTML の再生成（rendering.py 変更後に使用）
flask rerender-posts            # 古いバージョンの記事だけ再生成
flask rerender-posts --all      # 全記事を強制再生成
flask rerender-posts --dry-run  # 対象の確認のみ（保存しない）

# 孤児画像ファイルの掃除（どの記事からも参照されていない画像）
flask clean-orphan-images           # 一覧表示のみ（ドライラン）
flask clean-orphan-images --delete  # 実際に削除

# マイグレーション
flask db migrate -m "変更内容"   # モデル変更の差分を検出
flask db upgrade                 # DB に適用
```

---

## デプロイ（PythonAnywhere 無料枠 / SQLite）

GitHub 経由で PythonAnywhere 無料枠に公開し、`USE_SQLITE=1` で SQLite 運用する手順は `deploy_pythonanywhere.md` に詳しくまとめています。概要は次のとおりです。

1. リポジトリを `git clone`
2. 仮想環境を作成し `pip install -r requirements-pythonanywhere.txt`（PostgreSQL ドライバを除いた依存一覧）
3. サーバー上に `.env` を手動作成（`FLASK_ENV=production` / `USE_SQLITE=1` ＋ 各種シークレット）
4. `python init_db.py` でテーブルと管理者ユーザーを初期化
5. Web タブで WSGI 設定（`wsgi_pythonanywhere.py` のサンプルを参照）・静的ファイルパスを設定し Reload

> DB 使用容量の確認手順は `db_check.md` を参照してください。

---

## データモデル

- **Post**（記事）: `title` / `body`（Markdown）/ `genre` / `created_at` / `updated_at` / `user_id` / 画像関連（`img_name` / `thumbnail_img` / `default_thumb` / `img_captions`）/ キャッシュ（`body_html` / `toc_html` / `render_version`）/ `is_published`
- **Hashtag**（ハッシュタグ）: `name`（ユニーク）。Post とは中間テーブル `post_hashtags` で多対多
- **User**（管理者）: `username` / `password`（ハッシュ）/ `nickname`

パフォーマンス向けに、`is_published` ×  `created_at` の複合インデックス、各種単体インデックス、中間テーブルの `hashtag_id` インデックス、PostgreSQL では `pg_trgm` によるトリグラム索引を設定しています。