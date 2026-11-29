# ======================================================================
# rendering.py — 記事本文（Markdown + 独自タグ）→ HTML 変換の共通モジュール
# ======================================================================
# 本文（Markdown + [imgN] / [map:] / [youtube:] / [link:] タグ）を HTML に変換する。
# 投稿・編集時に render_post_body() を呼び、結果を Post.body_html / toc_html に保存し、
# 詳細表示は保存済み HTML をそのまま出力する（閲覧ごとの再変換は発生しない）。
# 入力は body / img_name / img_captions のみで、リクエストやログイン状態に依存しない。
# ======================================================================

import re
import markdown
from urllib.parse import quote, urlparse  # 地図 URL のエンコード・リンクのドメイン抽出に使用
from markupsafe import escape             # HTML 直組み立て時のエスケープに使用


# RENDER_VERSION — レンダラのバージョン（キャッシュ無効化用）。
# body_html / toc_html はキャッシュされるため、出力 HTML を変更したら必ず +1 する。
# 各記事は生成時のバージョンを Post.render_version に持ち、detail() が
#     post.body_html is None or post.render_version != RENDER_VERSION
# で不一致を判定して再生成・保存する。一括再生成は `flask rerender-posts`（--all で全件）。
#
# 履歴: 1=初版 / 2=YouTubeサムネ高解像度化 / 3=[link:]対応 / 4=リンクカード2カラム化
RENDER_VERSION = 4


def render_post_body(body: str, img_name: str | None = None,
                     img_captions: str | None = None) -> tuple[str, str | None]:
    """記事本文（Markdown + 独自タグ）を HTML へ変換し (本文HTML, 目次HTML) を返す。

    toc_html は冒頭に表示する目次 HTML。本文中に [toc] マーカーがある場合は
    その位置へ展開済みのため None を返す。出力を変更したら RENDER_VERSION を +1 すること。
    """
    # STEP 1. 本文の前処理（連続空行の展開）
    body_content   = body or ''
    has_toc_marker = '[toc]' in body_content
    body_content   = _expand_blank_lines(body_content)

    # STEP 2. Markdown → HTML 変換
    md = markdown.Markdown(
        extensions=['toc', 'nl2br'],
        extension_configs={'toc': {'toc_depth': '2-3', 'marker': '[toc]'}}
    )
    display_body = md.convert(body_content)

    # STEP 3. 目次: [toc] があれば変換時に展開済みなので None、なければ冒頭用の目次 HTML
    toc_html = None if has_toc_marker else md.toc

    # STEP 4. 画像タグの埋め込み（[imgN] → <img> / <figure>）。
    # キャプションは | safe で出力される HTML に直接連結されるため escape() で無害化する。
    if img_name:
        images   = img_name.split(',')
        captions = img_captions.split('\t') if img_captions else []

        for index, img_file in enumerate(images):
            img_file    = re.sub(r'[/\\]', '', img_file.strip())
            raw_caption = captions[index].strip() if index < len(captions) else ''
            caption     = escape(raw_caption)  # HTML 特殊文字を無害化

            if caption:
                # キャプションあり → <figure> + <figcaption>
                img_tag = (
                    f'<figure class="post-figure">'
                    f'<img src="/static/img/posts/{img_file}" alt="{caption}" style="max-width:100%; height:auto;">'
                    f'<figcaption class="post-figcaption">{caption}</figcaption>'
                    f'</figure>'
                )
            else:
                # キャプションなし → 中央寄せの <img> のみ
                img_tag = (
                    f'<span style="display:block; text-align:center; margin: 15px 0;">'
                    f'<img src="/static/img/posts/{img_file}" style="max-width:100%; height:auto;">'
                    f'</span>'
                )

            display_body = display_body.replace(f'[img{index+1}]', img_tag)

    # STEP 5. 未使用の [imgN] タグを除去
    display_body = re.sub(r'<p>\[img\d+\]</p>\n?', '', display_body)
    display_body = re.sub(r'\[img\d+\]', '', display_body)

    # STEP 6. [map:場所名] → Google Maps iframe
    display_body = re.sub(r'\[map:([^\]]+)\]', _replace_map, display_body)

    # STEP 7. [youtube:] → ファサード埋め込み
    display_body = re.sub(
        r'(?:<p>)?\[youtube:([^\]]+)\](?:</p>)?',
        _replace_youtube,
        display_body
    )

    # STEP 8. [link:URL|タイトル|説明] → リンクカード。
    # 単独行のタグは Markdown が <p>...</p> で囲むため、その <p> ごと差し替える。
    display_body = re.sub(
        r'(?:<p>)?\[link:([^\]]+)\](?:</p>)?',
        _replace_link,
        display_body
    )

    return display_body, toc_html


# ======================================================================
# 内部ヘルパー関数群
# ======================================================================

def _is_structural_line(s: str) -> bool:
    """空行展開の対象外にすべき「構造行」かを判定する。

    構造行 = 見出し（#）・コードブロック（```）・目次マーカー（[toc]）。
    これらの前後の空行は Markdown 上の意味を持つため <br> に置き換えてはいけない。
    """
    stripped = s.strip()
    return (
        stripped.startswith('#') or
        stripped.startswith('```') or
        stripped == '[toc]'
    )


def _expand_blank_lines(text: str) -> str:
    """本文中の「2行以上の連続空行」を <br> に展開して意図的な行間を保持する。

    通常の Markdown は連続空行を段落区切り1つに潰すため、連続空行の2行目以降を
    <br> に置き換える。ただし前後が構造行、または空行1行だけの場合はそのまま維持する。
    """
    lines  = text.split('\n')
    result = []
    i      = 0

    while i < len(lines):
        line = lines[i]

        if line.strip() == '':
            blank_count = 0
            while i < len(lines) and lines[i].strip() == '':
                blank_count += 1
                i += 1

            prev_line = result[-1] if result else ''
            next_line = lines[i] if i < len(lines) else ''

            if (_is_structural_line(prev_line) or
                    _is_structural_line(next_line) or
                    blank_count == 1):
                result.extend([''] * blank_count)
            else:
                result.append('')
                result.extend(['<br>'] * (blank_count - 1))
        else:
            result.append(line)
            i += 1

    return '\n'.join(result)


def _replace_map(m: re.Match) -> str:
    """[map:場所名] を Google Maps の iframe 埋め込みに変換する。

    表示用の場所名は escape()、src の URL は quote() と用途別にエンコードし、
    属性値の突き破りやクエリパラメータ注入を防ぐ。
    """
    place = m.group(1).strip()

    place_label = escape(place)          # HTML 出力用（ラベル）
    encoded     = quote(place, safe='')  # URL クエリ用

    return (
        f'<div class="post-map-wrapper">'
        f'<div class="post-map-label">📍 {place_label}</div>'
        f'<iframe class="post-map-iframe"'
        f' src="https://maps.google.com/maps?q={encoded}&output=embed&hl=ja"'
        f' loading="lazy" allowfullscreen></iframe>'
        f'</div>'
    )


def _extract_youtube_id(raw: str) -> str | None:
    """YouTube の URL / 動画ID文字列から11文字の動画IDを抽出する（無ければ None）。

    通常URL / 短縮URL / ショート / 埋め込みURL / 動画ID単体に対応。
    ※ static/js/editor.js の extractYoutubeId() と同じ判定ロジック。片方を変えたら両方合わせること。
    """
    raw = raw.strip()

    m = re.search(r'[?&]v=([A-Za-z0-9_-]{11})', raw)
    if m:
        return m.group(1)

    m = re.search(r'youtu\.be/([A-Za-z0-9_-]{11})', raw)
    if m:
        return m.group(1)

    m = re.search(r'/shorts/([A-Za-z0-9_-]{11})', raw)
    if m:
        return m.group(1)

    m = re.search(r'/embed/([A-Za-z0-9_-]{11})', raw)
    if m:
        return m.group(1)

    m = re.fullmatch(r'[A-Za-z0-9_-]{11}', raw)
    if m:
        return raw

    return None


def _replace_youtube(m: re.Match) -> str:
    """[youtube:URL] をファサード形式の埋め込みに変換する。

    ファサード形式 = 最初はサムネイル + 再生ボタンだけを表示し、クリック時に
    初めて iframe を生成する軽量方式（iframe 生成は detail.html の ytPlay()）。

    サムネイルはまず高画質の maxresdefault.jpg を読み込み、存在しない場合は
    detail.html の ytThumbFallback() が data-fallback の hqdefault.jpg に差し替える。
    動画IDを認識できない場合のエラー表示内のユーザー入力は escape() で無害化する。
    """
    raw      = m.group(1)
    video_id = _extract_youtube_id(raw)

    if not video_id:
        return f'<p style="color:#c0392b;">[youtube: 動画IDを認識できませんでした → {escape(raw)}]</p>'

    thumb_url    = f'https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg'  # 高画質（優先）
    fallback_url = f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg'      # 代替（必ず存在する）
    embed_url    = f'https://www.youtube.com/embed/{video_id}?autoplay=1'

    return (
        f'<div class="post-youtube-wrapper" data-embed-url="{embed_url}">'
        f'  <div class="post-youtube-facade" onclick="ytPlay(this)">'
        f'    <img class="post-youtube-thumb"'
        f'         src="{thumb_url}"'
        f'         data-fallback="{fallback_url}"'
        f'         onerror="ytThumbFallback(this)"'
        f'         onload="ytThumbFallback(this, true)"'
        f'         alt="YouTube動画のサムネイル"'
        f'         loading="lazy"'
        f'         decoding="async">'
        f'    <button class="post-youtube-play-btn" aria-label="動画を再生">'
        f'      <svg viewBox="0 0 68 48" width="68" height="48">'
        f'        <path class="yt-btn-bg" d="M66.5 7.7a8.5 8.5 0 0 0-6-6C55.8.3 34 .3 34 .3S12.2.3 7.5 1.7a8.5 8.5 0 0 0-6 6C.1 11.4 0 24 0 24s.1 12.6 1.5 16.3a8.5 8.5 0 0 0 6 6C12.2 47.7 34 47.7 34 47.7s21.8 0 26.5-1.4a8.5 8.5 0 0 0 6-6C67.9 36.6 68 24 68 24s-.1-12.6-1.5-16.3z"/>'
        f'        <path class="yt-btn-icon" d="M45 24 27 14v20"/>'
        f'      </svg>'
        f'    </button>'
        f'  </div>'
        f'</div>'
    )


def _derive_domain(url: str) -> str:
    """URL から表示用ドメイン名を取り出す（先頭の 'www.' は省く。解析失敗時は空文字）。

    例: https://www.example.com/path?q=1 → example.com
    """
    try:
        netloc = urlparse(url).netloc
    except ValueError:
        return ''
    if netloc.lower().startswith('www.'):
        netloc = netloc[4:]
    return netloc


def _unescape_md(s: str) -> str:
    """Markdown が付けた実体参照を生の文字へ戻し、再 escape() 時の二重エスケープを防ぐ。

    _replace_link() は Markdown 変換「後」の HTML に働くため、タグの中身は既に
    & < > が &amp; &lt; &gt; 化されている。戻さず再 escape() すると URL のクエリ
    （?a=1&b=2）が壊れる。&amp; は誤復元（&amp;lt; → <）を避けるため最後に戻す。
    """
    return (
        s.replace('&lt;', '<')
         .replace('&gt;', '>')
         .replace('&quot;', '"')
         .replace('&#34;', '"')
         .replace('&#39;', "'")
         .replace('&amp;', '&')
    )


def _replace_link(m: re.Match) -> str:
    """[link:URL|タイトル|説明] を外部サイトへのリンクカードに変換する。

    中身は「|」区切りで最大3フィールド（URL必須 / タイトル任意=省略時ドメイン名 / 説明任意）。
    安全対策:
      ・URL は http/https スキームのみ許可（javascript: 等は弾く）。
      ・href / タイトル / 説明 / ドメインは escape() で無害化してから埋め込む。
      ・外部リンクに target="_blank" rel="noopener noreferrer nofollow" を付与。
      ・ファビコンは閲覧者側で読み込み、取得失敗時は onerror で非表示にする。
    """
    # Markdown が付けた実体参照を戻してから扱う（下で escape() し直すため）
    raw = _unescape_md(m.group(1))

    # 「|」で URL / タイトル / 説明 に分割（説明に | が含まれても安全なよう maxsplit=2）
    parts = raw.split('|', 2)
    url   = parts[0].strip()
    title = parts[1].strip() if len(parts) > 1 else ''
    desc  = parts[2].strip() if len(parts) > 2 else ''

    # スキーム検証（http/https のみ許可）
    if not re.match(r'^https?://', url, re.IGNORECASE):
        return f'<p style="color:#c0392b;">[link: 正しい URL ではありません（http:// か https:// で始めてください）→ {escape(url)}]</p>'

    domain        = _derive_domain(url)
    display_title = title if title else domain   # タイトル省略時はドメイン名を見出しにする

    url_attr    = escape(url)
    title_html  = escape(display_title)
    domain_html = escape(domain)
    # 右側に大きく表示するため、高解像度（sz=128）でファビコンを要求する。
    favicon_url = f'https://www.google.com/s2/favicons?domain={quote(domain, safe="")}&sz=128'

    # 説明文（任意）
    desc_html = f'<span class="post-link-card-desc">{escape(desc)}</span>' if desc else ''

    # 左: body（タイトル・説明・ドメイン）、右: thumb（ファビコン）を flex で横並びにする。
    # ファビコン取得失敗時は右パネルごと非表示にしてテキストだけのカードにフォールバックする。
    return (
        f'<a class="post-link-card" href="{url_attr}" target="_blank" rel="noopener noreferrer nofollow">'
        f'<span class="post-link-card-body">'
        f'<span class="post-link-card-title">{title_html}</span>'
        f'{desc_html}'
        f'<span class="post-link-card-domain">{domain_html}</span>'
        f'</span>'
        f'<span class="post-link-card-thumb">'
        f'<img class="post-link-card-favicon" src="{favicon_url}" alt="" loading="lazy"'
        f' onerror="this.closest(\'.post-link-card-thumb\').style.display=\'none\'">'
        f'</span>'
        f'</a>'
    )
