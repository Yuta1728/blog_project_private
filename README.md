# MITO Blog

Flask 製の個人ブログアプリです。Markdown で記事を書き、画像・地図・YouTube・リンクカードを本文に埋め込めます。管理者 1 名での運用を前提に、ログイン画面を多層で隠蔽し、公開ページは画像最適化と HTML キャッシュで軽量に保つ設計にしています。

**公開 URL**: https://yuta1728.pythonanywhere.com

---

## 目次

- [MITO Blog](#mito-blog)
  - [目次](#目次)
  - [主な機能](#主な機能)
    - [閲覧者向け](#閲覧者向け)
    - [管理者向け（ログイン必須）](#管理者向けログイン必須)
  - [技術スタック](#技術スタック)
  - [画面・ルート一覧](#画面ルート一覧)
    - [公開ページ（`views/blog.py`）](#公開ページviewsblogpy)
    - [認証（`views/auth.py`）](#認証viewsauthpy)
    - [管理ページ（`views/admin.py`・すべてログイン必須）](#管理ページviewsadminpyすべてログイン必須)
  - [ディレクトリ構成](#ディレクトリ構成)
  - [データモデル](#データモデル)
    - [Post（記事）](#post記事)
    - [インデックス](#インデックス)
  - [記事本文の独自記法](#記事本文の独自記法)
  - [本文 HTML のキャッシュ](#本文-html-のキャッシュ)
  - [セキュリティ設計](#セキュリティ設計)
    - [ログイン画面の多層防御](#ログイン画面の多層防御)
    - [その他の対策](#その他の対策)
  - [パフォーマンス設計](#パフォーマンス設計)
  - [セットアップ（ローカル開発）](#セットアップローカル開発)
    - [1. リポジトリを取得して依存をインストール](#1-リポジトリを取得して依存をインストール)
    - [2. `.env` を作成](#2-env-を作成)
    - [3. データベースを用意](#3-データベースを用意)
    - [4. 起動](#4-起動)
  - [環境変数](#環境変数)
  - [管理コマンド](#管理コマンド)
  - [デプロイ（PythonAnywhere）](#デプロイpythonanywhere)
    - [概要](#概要)
    - [更新フロー 早見表](#更新フロー-早見表)
  - [更新履歴](#更新履歴)
    - [Blog リンクボタンの追加（今回の変更）](#blog-リンクボタンの追加今回の変更)
  - [今後の課題](#今後の課題)
  - [注意事項](#注意事項)

---

## 主な機能

### 閲覧者向け

| 機能 | 内容 |
|---|---|
| 記事一覧 | 新着順・1 ページ 7 件のサーバーサイドページネーション |
| 記事検索 | タイトル・ハッシュタグ名の部分一致（大文字小文字を区別しない） |
| ジャンル絞り込み | 6 グループ・27 種のプリセット + 独自ジャンルをアコーディオン表示 |
| ハッシュタグ絞り込み | タグバッジから同じタグの記事へ。ジャンル内タグ一覧は「あいうえお順」 |
| 記事詳細 | Markdown 本文 + 目次（PC は右サイドバーに追従、スマホは冒頭に展開） |
| 関連記事 | 同ジャンル・共通タグからスコア順に最大 4 件。足りない分は最新記事で補完 |
| サイト統計 | 総投稿数・ハッシュタグ数・最終更新日（トップの「更新状況」セクション） |
| ダークモード | ヘッダーのボタンで切り替え。`localStorage` に保存し、初回は OS 設定に追従 |
| レスポンシブ | PC はヘッダーナビ、スマホ（767px 以下）はハンバーガー + ドロワー |
| SEO | 記事ごとの `<title>` / OGP / Twitter Card、`robots.txt`、`sitemap.xml` を動的生成 |
| 固定ページ | About（自己紹介）／免責事項 |
| **Blog リンク** | **ヘッダー・ドロワー・フッター・About から、当ブログの紹介記事へ直接遷移（→ [更新履歴](#更新履歴)）** |

### 管理者向け（ログイン必須）

| 機能 | 内容 |
|---|---|
| 記事の投稿・編集・削除 | Markdown エディタ（ツールバー付き）、公開／非公開トグル |
| 画像アップロード | 本文画像は複数枚、キャプション付き。検証 → 最適化 → 保存を自動実行 |
| サムネイル | 専用画像のアップロード、またはプリセット 11 種から選択 |
| ハッシュタグ | `#タグ1 #タグ2` 形式で入力。孤立タグは自動削除 |
| 埋め込み挿入 | 地図・YouTube・リンクカードをモーダルから挿入 |
| マイページ | 自分の記事一覧（ページネーション）、ニックネーム変更 |

---

## 技術スタック

| 分類 | 使用技術 |
|---|---|
| 言語 | Python 3.10.11 |
| フレームワーク | Flask 3.1（Application Factory パターン + Blueprint） |
| ORM / マイグレーション | SQLAlchemy 2.0 / Flask-SQLAlchemy 3.1 / Flask-Migrate（Alembic） |
| 認証 | Flask-Login |
| CSRF 対策 | Flask-WTF（`CSRFProtect`） |
| DB | PostgreSQL 18（ローカル開発・Docker）/ SQLite（本番運用） |
| テンプレート | Jinja2 |
| 本文変換 | Markdown（`toc` / `nl2br` 拡張） |
| 画像処理 | Pillow（リサイズ・再エンコード）/ filetype（MIME 判定） |
| フロントエンド | 素の HTML / CSS / JavaScript（フレームワーク・ビルド不要） |
| ホスティング | PythonAnywhere 無料枠（Beginner） |

---

## 画面・ルート一覧

### 公開ページ（`views/blog.py`）

| メソッド | URL | エンドポイント | 内容 |
|---|---|---|---|
| GET | `/` | `blog.index` | 記事一覧（検索・ジャンル・タグ・ページ番号をクエリで受け取る） |
| GET | `/<id>/detail` | `blog.detail` | 記事詳細 |
| GET | `/about` | `blog.about` | 自己紹介ページ |
| GET | `/disclaimer` | `blog.disclaimer` | 免責事項ページ |
| GET | `/genre` | `blog.genre_list` | ジャンル一覧（件数バッジ付きアコーディオン） |
| GET | `/robots.txt` | `blog.robots_txt` | クロール許可 + サイトマップの絶対 URL |
| GET | `/sitemap.xml` | `blog.sitemap_xml` | 公開記事と主要固定ページの一覧 |

### 認証（`views/auth.py`）

| メソッド | URL | エンドポイント | 内容 |
|---|---|---|---|
| GET / POST | `/<ADMIN_LOGIN_PATH>` | `auth.secret_login` | 管理者ログイン（URL は環境変数で隠蔽） |
| GET | `/logout` | `auth.logout` | ログアウト |

### 管理ページ（`views/admin.py`・すべてログイン必須）

| メソッド | URL | エンドポイント | 内容 |
|---|---|---|---|
| GET / POST | `/create` | `admin.create` | 新規投稿 |
| GET / POST | `/<id>/update` | `admin.update` | 記事編集 |
| POST | `/<id>/delete` | `admin.delete` | 記事削除（POST のみ・CSRF トークン必須） |
| GET / POST | `/mypage` | `admin.mypage` | 投稿一覧・ニックネーム変更 |

> 未ログインで管理ページへアクセスすると、ログイン画面へ誘導せず **404** を返します（ページの存在自体を隠すため）。

---

## ディレクトリ構成

```
.
├── app.py                        # Application Factory（create_app）・ログ・CLI・エラーハンドラ
├── config.py                     # .env の読み込みと設定値の提供
├── constants.py                  # ジャンル定義・ABOUT_POST_ID（共有定数の一元管理）
├── extensions.py                 # db / login_manager / migrate のインスタンス置き場
├── models.py                     # ORM モデル（Post / Hashtag / User / post_hashtags）
├── rendering.py                  # Markdown + 独自タグ → HTML 変換（RENDER_VERSION 管理）
├── init_db.py                    # SQLite 向け初期化（テーブル作成 + 管理者ユーザー作成）
├── wsgi_pythonanywhere.py        # PythonAnywhere の WSGI 設定に貼り付けるサンプル
├── docker-compose.yml            # ローカル開発用 PostgreSQL（ポート 15432）
├── requirements.txt              # 依存一覧（PostgreSQL ドライバ込み）
├── requirements-pythonanywhere.txt  # 依存一覧（SQLite 運用・psycopg 系を除外）
│
├── views/                        # Blueprint（ルーティング層）
│   ├── blog.py                   #   公開ページ
│   ├── auth.py                   #   ログイン・ログアウト
│   └── admin.py                  #   管理ページ
│
├── services/                     # ドメインロジック層
│   ├── images.py                 #   画像の検証・最適化・保存・削除
│   ├── hashtags.py               #   タグの解析・同期・孤立タグ掃除・かな順ソート
│   └── captions.py               #   画像キャプションのフォーム取得
│
├── templates/                    # Jinja2 テンプレート
│   ├── base.html                 #   全ページ共通の土台（ヘッダー・ドロワー・フッター読み込み）
│   ├── _footer.html              #   共通フッター
│   ├── _macros.html              #   記事カード・サムネイル URL のマクロ
│   ├── _map_modal.html / _youtube_modal.html / _link_modal.html
│   ├── index.html / detail.html / genre.html / about.html / disclaimer.html
│   ├── create.html / update.html / mypage.html / login.html
│   ├── hero.html / search_area.html / stats.html
│   └── 404.html / 500.html
│
├── static/
│   ├── css/                      # ページ単位に分割した CSS（16 ファイル）
│   ├── js/                       # base.js / editor.js / editor-link.js / mobile-editor.js
│   ├── img/posts/                # アップロード画像（Git 管理外）
│   ├── img/thbnails/             # プリセットサムネイル 11 種 + システム既定
│   └── favicon/
│
└── migrations/                   # Alembic マイグレーション（12 リビジョン）
```

---

## データモデル

```
User ──1対多──> Post <──多対多──> Hashtag
                        (post_hashtags)
```

### Post（記事）

| カラム | 型 | 説明 |
|---|---|---|
| `id` | Integer | 主キー |
| `title` / `body` | Text | タイトル / 本文（Markdown 原文） |
| `genre` | String(100) | ジャンル（既定 `未分類`・index 付き） |
| `created_at` | DateTime | 投稿日時（Asia/Tokyo・index 付き） |
| `updated_at` | DateTime (nullable) | 更新日時。**未更新は NULL** で表す |
| `user_id` | FK → user.id | 投稿者（index 付き） |
| `img_name` | Text | 本文画像のファイル名をカンマ区切りで保存 |
| `img_captions` | Text | 各画像のキャプションをタブ区切りで保存 |
| `default_thumb` | String(100) | プリセットサムネイルのファイル名 |
| `thumbnail_img` | String(100) | サムネイル専用画像のファイル名 |
| `body_html` / `toc_html` | Text | 生成済み本文 HTML / 目次 HTML（キャッシュ） |
| `render_version` | Integer | 生成に使った `RENDER_VERSION` |
| `is_published` | Boolean | `True` = 全体公開 / `False` = 非公開（index 付き） |

サムネイルの表示優先順位は `thumbnail_img` → `default_thumb` → `system-default.jpg` です。

### インデックス

| 名前 | 対象 | 目的 |
|---|---|---|
| `ix_post_is_published_created_at` | `post(is_published, created_at)` | トップの主経路（公開記事を新着順）をインデックス走査で処理 |
| `ix_post_hashtags_hashtag_id` | `post_hashtags(hashtag_id)` | 「タグ → 記事」方向の検索（複合主キーでは効かない） |
| `ix_post_title_trgm` / `ix_hashtag_name_trgm` | GIN（pg_trgm） | 先頭 `%` を含む部分一致検索の高速化（**PostgreSQL のみ**。SQLite では no-op） |

---

## 記事本文の独自記法

Markdown に加えて、以下の独自タグを使えます（変換は `rendering.py`）。

| 記法 | 変換結果 |
|---|---|
| `[img1]` `[img2]` … | アップロード画像。キャプションがあれば `<figure>` + `<figcaption>` |
| `[map:場所名]` | Google Maps の iframe 埋め込み |
| `[youtube:URL または動画ID]` | サムネイル + 再生ボタンのファサード（クリック時に初めて iframe を生成） |
| `[link:URL\|タイトル\|説明]` | 外部サイトへのリンクカード（ファビコン付き・`rel="noopener noreferrer nofollow"`） |
| `[toc]` | その位置に目次を展開（無い場合は本文冒頭に自動表示） |
| 行頭の `•` / `●` | `<ul class="post-bullet-list">` + `<li>` に構造化 |
| 2 行以上の連続空行 | `<br>` に展開して意図した行間を保持 |

`[youtube:]` は通常 URL・短縮 URL・ショート・埋め込み URL・動画 ID 単体のいずれにも対応します。

---

## 本文 HTML のキャッシュ

閲覧のたびに Markdown を変換しないよう、**投稿・編集時に HTML を生成して DB に保存**し、詳細ページはそれをそのまま出力します。

```
投稿・編集 ──> render_post_body() ──> body_html / toc_html / render_version を保存
                                                    │
閲覧 ──> body_html が NULL  または  render_version != RENDER_VERSION ?
            ├─ いいえ ──> 保存済み HTML をそのまま出力（変換なし）
            └─ はい  ──> その場で再生成 → 保存（遅延バックフィル）→ 出力
```

`rendering.py` の出力を変更したときは **`RENDER_VERSION` を +1** してください。既存記事は次のアクセス時に自動で作り直されます。まとめて再生成する場合は `flask rerender-posts`（全件は `--all`）を使います。

現在のバージョンは **`RENDER_VERSION = 6`** です。

---

## セキュリティ設計

### ログイン画面の多層防御

```
① 秘密の URL        … ADMIN_LOGIN_PATH（推測されにくいランダム文字列）
② ゲートキー        … ADMIN_GATE_KEY。合言葉 Cookie が無い訪問者には 404 を返す
③ ユーザー名        … ADMIN_USERNAME と一致するユーザーのみ照合対象
④ パスワード        … Werkzeug のハッシュ照合（平文比較はしない）
⑤ ブルートフォース対策 … 5 回失敗で 300 秒（5 分）ロックアウト
```

ゲートキーは `秘密URL?key=合言葉` で初回アクセスすると HttpOnly Cookie（90 日）が発行され、以降は `?key=` なしの URL でアクセスできます。`ADMIN_GATE_KEY` が未設定の場合は安全側に倒して常に 404 を返します（フェイルクローズ）。

### その他の対策

| 項目 | 内容 |
|---|---|
| 存在隠蔽 | 未ログインの管理ページアクセスはリダイレクトせず 404 |
| CSRF | 全フォームに `CSRFProtect` を適用。削除は POST のみ |
| セッション Cookie | `HttpOnly` / `SameSite=Lax` / 本番のみ `Secure` |
| セキュリティヘッダー | `X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy` |
| 画像アップロード | 拡張子ホワイトリスト + 先頭バイトの MIME 判定で偽装を検出 |
| Decompression Bomb | 展開後 4,000 万ピクセルを超える画像を拒否 |
| アップロードサイズ | 合計 30MB 上限（超過時は 413 ハンドラが案内） |
| Open Redirect | 削除後・413 後のリダイレクト先は同一オリジンの Referer のみ許可 |
| XSS | キャプション・地図の場所名・リンクカードの各フィールドを `escape()` で無害化 |
| SECRET_KEY | 本番（`FLASK_ENV=production`）で未設定なら起動を停止 |
| リバースプロキシ | `ProxyFix` で `X-Forwarded-Proto` / `-Host` を信頼し HTTPS を正しく判定 |

> **既知の制限**: 記事本文の生 HTML はサニタイズしていません（管理者 1 名運用のため）。ブルートフォース対策はセッションベースのため、ブラウザを変えると回避できます。いずれも `improvement.md` に課題として記載しています。

---

## パフォーマンス設計

| 項目 | 内容 |
|---|---|
| 本文 HTML キャッシュ | 閲覧ごとの Markdown 変換をなくす（上記） |
| N+1 対策 | `joinedload(Post.user)` / `selectinload(Post.hashtags)` をクエリ側で指定 |
| インデックス | 主経路（公開記事を新着順）と中間テーブルの逆方向検索をカバー |
| 統計キャッシュ | サイト統計 3 クエリをプロセス内に 60 秒キャッシュ（`STATS_CACHE_TTL_SECONDS`） |
| ページネーション | 全件取得せず `paginate()` で 1 ページ 7 件だけ取得 |
| 画像の自動最適化 | 本文画像は 1200 x 1000px の枠へ縮小、サムネイルは横 400px + WebP 化 |
| レイアウトシフト防止 | 本文画像に実寸の `width` / `height` 属性を付与、`loading="lazy"` を併用 |
| YouTube ファサード | 初期表示はサムネイルのみ。クリックして初めて iframe を生成 |
| CSS の分割配信 | 共通 CSS + ページ固有 CSS（`{% block extra_css %}`）だけを読み込む |
| キャッシュバスティング | `static_url()` がファイルの mtime を `?v=` に付与（`max-age` は 1 年） |
| 遅延 import | Pillow / filetype は画像処理関数の内側で import し、起動時のメモリを節約 |

---

## セットアップ（ローカル開発）

### 1. リポジトリを取得して依存をインストール

```bash
git clone <リポジトリ URL>
cd <プロジェクトルート>

python -m venv venv
source venv/bin/activate        # Windows は venv\Scripts\activate
pip install -r requirements.txt
```

### 2. `.env` を作成

プロジェクト直下に `.env` を置きます（→ [環境変数](#環境変数)）。

```bash
# ランダム文字列の生成
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 3. データベースを用意

**A. PostgreSQL を使う場合（Docker）**

```bash
docker compose up -d            # localhost:15432 で起動
flask db upgrade                # マイグレーションを適用
```

**B. SQLite を使う場合（手軽・本番と同じ構成）**

```bash
# .env に USE_SQLITE=1 を追加してから
python init_db.py               # instance/blog.db 作成 + 管理者ユーザー作成
```

### 4. 起動

```bash
python app.py
```

`http://127.0.0.1:5000` で開きます。デバッグモードは `FLASK_ENV` が production でない、かつ `FLASK_DEBUG=1` のときだけ有効になります。

ログインは `http://127.0.0.1:5000/<ADMIN_LOGIN_PATH>?key=<ADMIN_GATE_KEY>` からアクセスしてください。

---

## 環境変数

`.env` はプロジェクト直下に置きます（`.gitignore` 済み・Git には含まれません）。

| キー | 必須 | 説明 |
|---|---|---|
| `ADMIN_LOGIN_PATH` | ✅ | ログイン画面の URL パス。**未設定だと起動しません** |
| `ADMIN_GATE_KEY` | ✅ | ログイン画面を表示するための合言葉。未設定だと常に 404 |
| `ADMIN_USERNAME` | ✅ | 管理者ログインのユーザー名 |
| `ADMIN_PASSWORD` | ✅ | ログインパスワード（平文・ハッシュ済みどちらでも可） |
| `SECRET_KEY` | 本番必須 | セッション・CSRF 署名用。本番で未設定なら起動停止、開発は既定値で代替 |
| `FLASK_ENV` | 本番必須 | `production` で Secure Cookie 有効化・`SECRET_KEY` 必須化 |
| `USE_SQLITE` | | `1` で `instance/blog.db` を使う |
| `DATABASE_URL` | | 指定すると最優先で使われる（Postgres / SQLite どちらも可） |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | | ローカル PostgreSQL（Docker）用 |
| `LOG_LEVEL` | | 既定は 本番 `INFO` / 開発 `DEBUG` |
| `FLASK_DEBUG` | | 開発時に `1` でデバッグモード |

**DB 接続先の優先順位**: `DATABASE_URL` → `USE_SQLITE=1` → ローカル PostgreSQL（`localhost:15432`）

---

## 管理コマンド

```bash
# 本文 HTML（body_html / toc_html）の再生成
flask rerender-posts                 # RENDER_VERSION が古い記事だけ
flask rerender-posts --all           # 全記事
flask rerender-posts --dry-run       # 対象の確認のみ（保存しない）

# どの記事からも参照されていない孤児画像の掃除
flask clean-orphan-images            # 一覧表示のみ（ドライラン）
flask clean-orphan-images --delete   # 実際に削除

# マイグレーション（PostgreSQL 運用時）
flask db migrate -m "説明"
flask db upgrade
```

---

## デプロイ（PythonAnywhere）

本番は PythonAnywhere 無料枠 + SQLite で運用しています。詳細な手順・設定値・トラブルシューティングは **[`deploy_pythonanywhere.md`](deploy_pythonanywhere.md)** を参照してください。

### 概要

```
[自分のPC]              [GitHub]           [PythonAnywhere]
コード修正 ──push──▶ リポジトリ ──git pull──▶ サーバーに反映 → Reload
```

- Web アプリは **Manual configuration**（`create_app()` 方式のため）
- WSGI 設定ファイルで `project_home` を `sys.path` に追加し、`application = create_app()` を公開
- Static files に `/static/` → `<プロジェクトルート>/static` を設定
- `.env` は Git に含まれないため、サーバー上で手動作成する

### 更新フロー 早見表

| 変更内容 | `git pull` 後に必要な作業 | 最後 |
|---|---|---|
| HTML / CSS / Python コードのみ | なし | **Reload** |
| ライブラリ追加 | `pip install -r requirements-pythonanywhere.txt` | **Reload** |
| `models.py`（DB 構造） | `rm instance/blog.db` → `python init_db.py` | **Reload** |

> コードを変えただけでは反映されません。最後に必ず Web タブの **Reload** を押してください。

---

## 更新履歴

### Blog リンクボタンの追加（今回の変更）

当ブログアプリの開発経緯・開発記録をまとめた紹介記事へ、サイト内の 4 か所から直接遷移できるようにしました。

**追加した導線**

| 場所 | 配置 |
|---|---|
| ヘッダー（PC） | `About` の右隣 |
| ドロワー（スマホ） | `About` の下 |
| フッター | `About` の右隣 |
| About ページ | 「📝 このブログについて」欄の末尾に「詳細はこちら」ボタン |

**設計上のポイント**

- リンク先の記事 ID は `constants.py` の **`ABOUT_POST_ID`** に一元化しました。テンプレート 3 か所とビュー 1 か所が同じ ID を参照するため、記事を作り直したときの直し漏れを防ぎます。記事を差し替える場合は **この定数だけ**を書き換えれば 4 か所すべてが追従します。
- テンプレートからは `app.py` の `_register_template_globals()` が Jinja グローバルとして渡しているため、`{{ url_for('blog.detail', id=ABOUT_POST_ID) }}` と import なしで書けます。
- **紹介記事が非公開・削除されている場合は 404（`templates/404.html`）を表示します。** 通常の記事は従来どおり「トップへリダイレクト + フラッシュメッセージ」のままで、ナビゲーションの固定リンクである紹介記事だけを「存在しないページ」として扱います。
- 投稿者本人がログイン中の場合は、非公開でも従来どおり閲覧できます（下書きの確認ができなくなるのを防ぐため）。

```
Blog リンク（4 か所）──▶ /<ABOUT_POST_ID>/detail
                                │
                        閲覧できる記事か（公開 または 投稿者本人）
                          ├─ はい  ──▶ detail.html（記事詳細）
                          └─ いいえ ──▶ 404.html
```

**変更ファイル**

| ファイル | 変更内容 |
|---|---|
| `constants.py` | `ABOUT_POST_ID` を追加 |
| `app.py` | `_register_template_globals()` を追加し Jinja グローバルに登録 |
| `views/blog.py` | `detail()` の閲覧可否判定を整理し、`ABOUT_POST_ID` の 404 分岐を追加 |
| `templates/base.html` | ヘッダー・ドロワーに Blog リンクを追加 |
| `templates/_footer.html` | フッターナビに Blog リンクを追加 |
| `templates/about.html` | 「詳細はこちら」ボタンを追加 |
| `static/css/top_sections.css` | `.info-section-actions` / `.info-detail-btn` を追加 |
| `static/css/dark-mode.css` | 上記ボタンのダークモード配色を追加 |
| `static/css/base.css` | タブレット幅（768〜1023px）のナビ間隔を調整 |

その後、「詳細はこちら」ボタンが本文より目立って読みづらかったため、サイズを **152 x 44px → 131 x 37px** に縮小しています（`padding` / `font-size` / 影を一段階ずつ縮小）。

---

## 今後の課題

`improvement.md` に調査結果と対処方針をまとめています。未対応の主な項目は以下のとおりです。

- 記事本文の生 HTML のサニタイズ（B-5）
- DB 接続プールの設定（B-7）
- 自動テストの整備（C-6）
- エディタ UI・ページネーション・DiceBear URL などの重複コード整理（D-1 〜 D-8）
- `sync_hashtags` の同名タグ同時作成レース、関連記事の連続クエリ、DiceBear への外部依存（前版からの引き継ぎ）

---

## 注意事項

- このアプリは**管理者 1 名での運用**を前提に設計しています（ユーザー登録機能はありません）。
- 学習目的の個人プロジェクトです。