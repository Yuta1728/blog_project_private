# データベース使用容量の確認手順（PythonAnywhere / SQLite）

## 前提

- このブログアプリは PythonAnywhere 上では **SQLite** で動作している（`USE_SQLITE=1` 運用）。
- SQLite はデータベースが **ファイル 1 つ** なので、「使用容量の確認」＝ **その DB ファイルのサイズを見る** こと。
- DB ファイルの場所（デプロイ手順書の値。環境が違えば読み替える）:

  ```
  /home/yuta1728/myblog/matome/instance/blog.db
  ```

---

## 方法1：Bash コンソールでファイルサイズを見る（最も簡単）

PythonAnywhere の「**Consoles**」→「**Bash**」を開いて実行する。

```bash
ls -lh /home/yuta1728/myblog/matome/instance/blog.db
```

- 表示行の 5 番目の値がサイズ（例：`2.3M` = 2.3 メガバイト）。
- 次でも同じ値が見られる。

  ```bash
  du -h /home/yuta1728/myblog/matome/instance/blog.db
  ```

---

## 方法2：SQLite の内部内訳まで見る

どのテーブルが容量を使っているかを調べたい場合。

### DB 全体のバイト数

```bash
cd ~/myblog/matome/instance
sqlite3 blog.db "PRAGMA page_count;" "PRAGMA page_size;"
```

- 出力された2つの数値を掛けた値が DB 全体のバイト数（`page_count × page_size`）。

### テーブル別の内訳

```bash
sqlite3 blog.db "SELECT name, SUM(pgsize) AS bytes FROM dbstat GROUP BY name ORDER BY bytes DESC;"
```

- `dbstat` が無効なビルドだとエラーになる。その場合は方法1で十分。

---

## 重要な注意：画像は DB には入っていない

- このアプリは **投稿画像を DB ではなくファイルとして `static/img/posts/` に保存** している。
- そのため `blog.db` のサイズは記事本文・メタデータのみ。記事を多く投稿していても **DB 自体は小さい** ことが多い。
- 画像フォルダの容量は別で確認する。

  ```bash
  du -sh /home/yuta1728/myblog/matome/static/img/posts
  ```

- アカウント全体のディスク使用量（DB＋画像＋コードの合計）は、PythonAnywhere ダッシュボード上部の残量バーで確認できる。
- 無料の Beginner プランはディスク容量に上限があるため、**実際に効いてくるのは `blog.db` より画像フォルダの容量**であることが多い。
