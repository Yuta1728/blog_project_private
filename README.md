# MITO Blog

Flask 製の個人ブログアプリケーションです。日々の出来事や趣味・技術メモ・開発記録などを、
Markdown と独自記法（画像・地図・YouTube・リンクカード・目次）で投稿・公開できます。

単一の管理者（あなた）が記事を投稿・管理し、閲覧者は誰でも公開記事を読める構成です。
ログインページは秘密 URL ＋ 合言葉で隠蔽しており、個人運用でも安全に使えるようにしています。

---

## 目次

- [MITO Blog](#mito-blog)
  - [目次](#目次)
  - [主な機能（閲覧者 / 管理者）](#主な機能閲覧者--管理者)
    - [機能対応表](#機能対応表)
    - [閲覧者ができること（詳細）](#閲覧者ができること詳細)
    - [管理者ができること（詳細）](#管理者ができること詳細)
    - [画面（ルート）一覧](#画面ルート一覧)
  - [技術スタック](#技術スタック)
  - [ディレクトリ構成](#ディレクトリ構成)
  - [セットアップ](#セットアップ)
    - [1. リポジトリを取得して仮想環境を用意](#1-リポジトリを取得して仮想環境を用意)
    - [2. 依存パッケージをインストール](#2-依存パッケージをインストール)
    - [3. `.env` を作成](#3-env-を作成)
    - [4. データベースを用意](#4-データベースを用意)
  - [環境変数](#環境変数)
  - [起動方法](#起動方法)
  - [管理コマンド（CLI）](#管理コマンドcli)
  - [記事本文の独自記法](#記事本文の独自記法)
  - [セキュリティ設計](#セキュリティ設計)
  - [デプロイ](#デプロイ)
    - [PythonAnywhere（無料枠・SQLite）](#pythonanywhere無料枠sqlite)
    - [Docker（ローカル PostgreSQL）](#dockerローカル-postgresql)
  - [補足](#補足)

---

## 主な機能（閲覧者 / 管理者）

本アプリの利用者は次の 2 種類に分かれます。

- **閲覧者（未ログインユーザー）** … 誰でもアクセスできる一般公開ページを閲覧する人。
- **管理者（ログイン済みユーザー）** … 記事を投稿・編集・削除できる運営者。単一アカウントを想定。

管理者は閲覧者の機能をすべて含んだうえで、投稿管理の機能が追加で使えます。

### 機能対応表

| 機能 | 閲覧者 | 管理者 |
|------|:------:|:------:|
| トップページの記事一覧（公開記事） | ✅ | ✅ |
| キーワード検索（タイトル・ハッシュタグ） | ✅ | ✅ |
| ジャンル絞り込み／ハッシュタグ絞り込み | ✅ | ✅ |
| 記事詳細の閲覧（公開記事） | ✅ | ✅ |
| 目次・関連記事・地図/YouTube/リンクカード表示 | ✅ | ✅ |
| ジャンル一覧ページ | ✅ | ✅ |
| 自己紹介（About）ページ | ✅ | ✅ |
| ダークモード切り替え | ✅ | ✅ |
| robots.txt / sitemap.xml | ✅ | ✅ |
| **非公開記事の閲覧（自分の記事のみ）** | ❌ | ✅ |
| **管理者ログインページへのアクセス** | ❌（404で隠蔽） | ✅ |
| **記事の新規投稿** | ❌ | ✅ |
| **記事の編集** | ❌ | ✅ |
| **記事の削除** | ❌ | ✅ |
| **マイページ（投稿一覧・ニックネーム変更）** | ❌ | ✅ |

### 閲覧者ができること（詳細）

- **記事一覧（`/`）**: 公開記事を新しい順に 1 ページ 5 件で表示します（ページ番号ナビ付き）。
- **検索・絞り込み**: ページ上部の検索エリアから、タイトル／ハッシュタグのキーワード検索、
  ジャンル選択ができます。ジャンル選択中は、そのジャンル内で使われているハッシュタグの
  絞り込みバーも表示されます。
- **記事詳細（`/<id>/detail`）**: Markdown から変換された本文、見出しから自動生成される目次
  （PC では右サイドバーに常時表示、スマホでは記事冒頭に表示）、本文中の地図・YouTube・
  リンクカード、そして関連記事（最大 4 件）を閲覧できます。
- **ジャンル一覧（`/genre`）**: カテゴリ別のアコーディオンでジャンルを一覧できます。
- **About（`/about`）**: 管理者の自己紹介ページ。
- **その他**: 全ページ共通のダークモード切り替え、SEO 用の `robots.txt` / `sitemap.xml`
  （公開記事のみ掲載）。
- **制限**: 非公開記事は閲覧できません（アクセスするとトップへリダイレクト）。
  管理用ページ（投稿・編集・削除・マイページ）や管理者ログインページは、未ログインだと
  **404 Not Found** を返して存在自体を隠します。

### 管理者ができること（詳細）

閲覧者の全機能に加えて、以下が使えます（すべてログインが必要）。

- **ログイン（秘密 URL）**: ログインページの URL は `.env` の `ADMIN_LOGIN_PATH` で指定した
  推測されにくいパスです。さらに合言葉（`ADMIN_GATE_KEY`）付きの URL で初回アクセスすると
  Cookie が発行され、以降はその Cookie を持つブラウザだけがログイン画面に到達できます。
  連続してログインに失敗すると一定時間ロックアウトされます。
- **記事の新規投稿（`/create`）**:
  - タイトル・本文（Markdown）・ジャンル（プリセット選択 or 新規作成）・ハッシュタグを入力。
  - Markdown ツールバーから H2/H3 見出し・太字・目次・箇条書き・地図・YouTube・リンクカードを挿入。
  - 本文画像を複数アップロード（キャプション付き、`[imgN]` で本文に挿入）。
  - サムネイル専用画像のアップロード、またはプリセットのデフォルトサムネイルから選択。
  - 公開／非公開の切り替え。
- **記事の編集（`/<id>/update`）**: 上記項目の変更に加え、既存画像の個別削除・キャプション編集、
  サムネイルの差し替え・削除ができます。
- **記事の削除（`/<id>/delete`）**: 確認ダイアログ付き。POST ＋ CSRF トークンが必須のため、
  URL を直接叩くだけでは削除できません。削除時は関連画像ファイルも後片付けされます。
- **マイページ（`/mypage`）**: 自分の投稿一覧（ページネーション）、総投稿数、使用ジャンル一覧の確認、
  表示用ニックネームの変更。
- **非公開記事の扱い**: 自分の非公開記事は、一覧・詳細ともに管理者本人だけが閲覧できます。
  記事カードには編集・削除ボタンが表示されます。
- **ログアウト（`/logout`）**: 認証セッションを破棄してトップへ戻ります。

### 画面（ルート）一覧

| URL | メソッド | 対象 | 説明 |
|-----|----------|------|------|
| `/` | GET | 閲覧者 | トップ（記事一覧・検索・絞り込み） |
| `/about` | GET | 閲覧者 | 自己紹介ページ |
| `/<id>/detail` | GET | 閲覧者 | 記事詳細（非公開は管理者のみ） |
| `/genre` | GET | 閲覧者 | ジャンル一覧 |
| `/robots.txt`, `/sitemap.xml` | GET | 閲覧者 | SEO 用 |
| `/<ADMIN_LOGIN_PATH>` | GET/POST | 管理者 | ログイン（秘密 URL ＋ 合言葉） |
| `/logout` | GET | 管理者 | ログアウト |
| `/create` | GET/POST | 管理者 | 新規投稿 |
| `/<id>/update` | GET/POST | 管理者 | 記事編集 |
| `/<id>/delete` | POST | 管理者 | 記事削除 |
| `/mypage` | GET/POST | 管理者 | マイページ |

---

## 技術スタック

- **言語 / ランタイム**: Python 3.10.11
- **フレームワーク**: Flask 3.1
- **ORM / マイグレーション**: SQLAlchemy 2.0 / Flask-SQLAlchemy / Flask-Migrate（Alembic）
- **認証**: Flask-Login
- **フォーム / CSRF**: Flask-WTF（WTForms）
- **本文変換**: Markdown（`toc` / `nl2br` 拡張）＋ 独自タグ置換（`rendering.py`）
- **画像処理**: Pillow（縮小・再エンコード・WebP 変換）、filetype（MIME 判定）
- **データベース**: PostgreSQL（本番・ローカル）／ SQLite（無料ホスティング向け）
- **フロントエンド**: 素の HTML / CSS / JavaScript（ビルドツールなし）

詳細なバージョンは `requirements.txt`（PostgreSQL 運用）／
`requirements-pythonanywhere.txt`（SQLite 運用。psycopg を除外）を参照してください。

---

## ディレクトリ構成

```
.
├── app.py                 # アプリ生成（Application Factory）・ログ・CLI・エラーハンドラ
├── config.py              # .env の読み込みと環境変数の提供
├── constants.py           # ジャンル定義（唯一の情報源）
├── extensions.py          # db / login_manager / migrate インスタンス
├── models.py              # User / Post / Hashtag / 中間テーブル
├── rendering.py           # 本文 Markdown + 独自タグ → HTML 変換（キャッシュ対象）
├── init_db.py             # SQLite 向けの初期化スクリプト（テーブル作成 + 管理者作成）
├── wsgi_pythonanywhere.py # PythonAnywhere の WSGI 設定サンプル
├── docker-compose.yml     # ローカル開発用 PostgreSQL
├── requirements.txt
├── requirements-pythonanywhere.txt
├── migrations/            # Alembic マイグレーション
├── services/              # ドメインロジック層
│   ├── images.py          # 画像の検証・最適化・保存・削除
│   ├── hashtags.py        # ハッシュタグの解析・同期・孤立タグ掃除
│   └── captions.py        # 画像キャプションのフォーム取得
├── views/                 # ルート（Blueprint）
│   ├── auth.py            # ログイン・ログアウト
│   ├── blog.py            # 一般公開ページ
│   └── admin.py           # 管理者専用ページ
├── templates/             # Jinja2 テンプレート
└── static/                # CSS / JS / 画像 / favicon
    ├── css/
    ├── js/
    └── img/
        ├── posts/         # 投稿画像（UUID 名。Git 追跡外）
        └── thbnails/      # プリセットのデフォルトサムネイル
```

---

## セットアップ

### 1. リポジトリを取得して仮想環境を用意

```bash
git clone <このリポジトリ>
cd <プロジェクト>
python -m venv venv
source venv/bin/activate          # Windows は venv\Scripts\activate
```

### 2. 依存パッケージをインストール

```bash
# PostgreSQL を使う場合
pip install -r requirements.txt

# SQLite だけで動かす場合（PythonAnywhere 無料枠など）
pip install -r requirements-pythonanywhere.txt
```

### 3. `.env` を作成

プロジェクト直下に `.env` を作成します（[環境変数](#環境変数)参照）。
`.env` は `.gitignore` 済みで Git には含まれません。

### 4. データベースを用意

**(A) PostgreSQL（ローカル開発）**

```bash
docker compose up -d          # localhost:15432 で PostgreSQL が起動
flask db upgrade              # マイグレーションでテーブルを作成
```

**(B) SQLite（マイグレーション不要・手軽）**

```bash
python init_db.py             # instance/blog.db を作成し、管理者ユーザーも登録
```

`init_db.py` はテーブル作成と管理者ユーザー登録を一括で行い、Alembic の履歴も
最新（head）にスタンプするため、何度実行しても安全です。

---

## 環境変数

`.env` に設定します。`config.py` が起動時に読み込みます。

| 変数名 | 必須 | 説明 |
|--------|:----:|------|
| `ADMIN_USERNAME` | ✅ | 管理者のユーザー名（ログイン時に入力） |
| `ADMIN_PASSWORD` | ✅ | 管理者パスワード（平文・ハッシュ済みどちらも可） |
| `ADMIN_LOGIN_PATH` | ✅ | ログインページの URL パス（例: `secret-login-xxxx`） |
| `ADMIN_GATE_KEY` | ✅ | ログイン画面を開くための合言葉（長いランダム文字列） |
| `SECRET_KEY` | 本番必須 | セッション・CSRF トークンの署名キー。本番で未設定だと起動停止 |
| `USE_SQLITE` | 任意 | `1` にすると `instance/blog.db` を SQLite として使う |
| `DATABASE_URL` | 任意 | 明示指定の接続 URL（最優先。Postgres / SQLite いずれも可） |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | 任意 | ローカル PostgreSQL（docker-compose）用 |
| `FLASK_ENV` | 任意 | `production` で本番扱い（Secure Cookie 等が有効化） |
| `FLASK_DEBUG` | 任意 | 開発時 `1` でデバッグモード（本番では無視） |
| `LOG_LEVEL` | 任意 | ログレベル（未設定時は本番 INFO / 開発 DEBUG） |

ランダム文字列の生成例:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

`.env` の記述例:

```dotenv
ADMIN_USERNAME=admin
ADMIN_PASSWORD=your-password
ADMIN_LOGIN_PATH=secret-login-abcd1234
ADMIN_GATE_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
SECRET_KEY=yyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyy
# SQLite で動かす場合
USE_SQLITE=1
FLASK_ENV=production
# ローカル PostgreSQL（docker-compose）で動かす場合
POSTGRES_USER=blog
POSTGRES_PASSWORD=blog
POSTGRES_DB=blog
```

DB の接続先は次の優先順位で決まります:
`DATABASE_URL` → `USE_SQLITE=1`（`instance/blog.db`）→ ローカル PostgreSQL（`localhost:15432`）。

---

## 起動方法

```bash
# 開発サーバー
flask --app app run          # または python app.py

# デバッグモードで起動する場合
FLASK_DEBUG=1 flask --app app run
```

初回は管理者アカウントでログインできることを確認してください。
ログインは `http://localhost:5000/<ADMIN_LOGIN_PATH>?key=<ADMIN_GATE_KEY>` に
アクセスするところから始めます（合言葉で Cookie が発行され、key なしの URL へ移動します）。

---

## 管理コマンド（CLI）

```bash
# 本文 HTML キャッシュの再生成（rendering.py を変更したときに実行）
flask rerender-posts                 # 古いバージョンの記事だけ再生成
flask rerender-posts --all           # 全記事を強制再生成
flask rerender-posts --dry-run       # 対象を表示するだけ（保存しない）

# どの記事からも参照されていない孤児画像の掃除
flask clean-orphan-images            # 一覧表示のみ
flask clean-orphan-images --delete   # 実際に削除

# マイグレーション（PostgreSQL 運用）
flask db upgrade                     # 最新スキーマへ更新
flask db migrate -m "変更内容"       # モデル変更から差分を自動生成
```

記事本文の HTML は投稿・編集時に生成して DB にキャッシュしています（`body_html` / `toc_html`）。
`rendering.py` の出力を変えたときは `rendering.RENDER_VERSION` を 1 つ上げると、
各記事は次回アクセス時に自動で再生成されます。`flask rerender-posts` で一括更新も可能です。

---

## 記事本文の独自記法

本文は Markdown に加えて、次の独自タグが使えます（投稿フォームのツールバーからも挿入可）。

| 記法 | 用途 |
|------|------|
| `[toc]` | その位置に目次を展開（省略時は記事冒頭／サイドバーに自動表示） |
| `[imgN]` | アップロードした N 番目の本文画像を挿入（例: `[img1]`） |
| `[map:場所名]` | Google マップの埋め込み（例: `[map:東京スカイツリー]`） |
| `[youtube:URL]` | YouTube 動画の埋め込み（クリックで再生するファサード方式） |
| `[link:URL\|タイトル\|説明]` | リンクカード（タイトル・説明は省略可） |

連続した空行は `<br>` として行間が保持されます（通常の Markdown では 1 つに潰れます）。

---

## セキュリティ設計

- **ログインページの隠蔽**: 秘密 URL（`ADMIN_LOGIN_PATH`）＋ 合言葉 Cookie（`ADMIN_GATE_KEY`）。
  合言葉を持たない訪問者には 404 を返します。
- **ブルートフォース対策**: ログインの連続失敗でセッション単位のロックアウト。
- **パスワード**: Werkzeug でハッシュ化して保存（平文比較はしません）。
- **CSRF 対策**: Flask-WTF による全フォームへの CSRF トークン。削除は POST + トークン必須。
- **セッション Cookie**: `HttpOnly` / `SameSite=Lax`、本番（HTTPS）では `Secure` を付与。
- **セキュリティヘッダー**: `X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy`。
- **リバースプロキシ対応**: `ProxyFix` で HTTPS 判定を補正。
- **アップロード検証**: 拡張子＋先頭バイトの MIME 判定で偽装ファイルを拒否。合計 30MB 制限。
- **XSS 対策**: 本文 HTML 組み立て時にキャプション等をエスケープ、リンクは http/https のみ許可。
- **存在隠蔽**: 認証が必要なページは未ログイン時に 404 を返します。

---

## デプロイ

### PythonAnywhere（無料枠・SQLite）

1. リポジトリを clone し、仮想環境に `requirements-pythonanywhere.txt` をインストール。
2. `.env` を用意（`USE_SQLITE=1` と `FLASK_ENV=production` を設定）。
3. `python init_db.py` でテーブルと管理者を作成。
4. Web タブの WSGI 設定ファイルを `wsgi_pythonanywhere.py` の内容に置き換え、Reload。

詳細な手順は `deploy_pythonanywhere.md`、DB 周りの確認手順は `db_check.md` を参照してください。

### Docker（ローカル PostgreSQL）

`docker-compose.yml` でホスト `15432` 番ポートに PostgreSQL を起動します
（データは名前付きボリュームに永続化）。アプリ本体は仮想環境で `flask run` します。

---

## 補足

- 投稿画像（`static/img/posts/`）は UUID 名で保存され、Git の追跡対象外です
  （`.gitignore` 参照）。ディレクトリは `.gitkeep` で維持されます。
- プリセットのデフォルトサムネイル（`static/img/thbnails/`）は同梱アセットです。
- タイムゾーンは `Asia/Tokyo` を使用します。