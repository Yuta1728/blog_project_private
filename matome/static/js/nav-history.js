/* ============================================================
   static/js/nav-history.js
   【対象ページ】 全ページ共通（base.html の </body> 直前で読み込み）
   ============================================================
   【役割】
   同一タブ内で「サイト内をどうたどってきたか」を記録し、
   detail.html の「前の画面に戻る」ボタン（[data-nav-back]）が
   1 つ前の画面へ正しく戻れるようにする。

   ------------------------------------------------------------
   【修正前の問題 ― 戻るボタンの無限ループ】
   ------------------------------------------------------------
   以前は detail.html に次のインライン関数が書かれていた。

       function goBack() {
           const referrer = document.referrer;
           if (referrer && new URL(referrer).origin === location.origin) {
               location.href = referrer;       // ← ループの原因
           } else {
               history.back();
           }
       }

   location.href への代入は「戻る」ではなく「新しい履歴を積む前進」である。
   そのため 一覧3ページ目 → 記事A → 記事B → 記事C とたどって C で戻ると、

       履歴: [一覧3, A, B, C]
         ↓ C で「前の画面に戻る」（location.href = B）
       履歴: [一覧3, A, B, C, B]   ← B を新しく積んでしまう

   となる。こうして積まれた B の document.referrer は「直前に見ていた C」
   なので、次に B で戻ると今度は C へ前進し、以後

       C → B → C → B → …

   を延々と繰り返していた。referrer は「どこから来たか」しか持たず、
   「どこへ戻るべきか」を表さないことが根本原因である。

   ------------------------------------------------------------
   【修正後の考え方】
   ------------------------------------------------------------
   1. 全ページで「このタブでたどった画面」を sessionStorage に記録する。
      さらに各履歴エントリへ history.replaceState() で通し番号（navIndex）を
      埋め込み、ブラウザの戻る / 進む / リロードでも現在位置を見失わない。

   2. 戻るボタンでは、記録上の「1 つ前の画面」までの距離を求め、
      history.go(-距離) で本物の戻る操作を行う。
        ・履歴を積まないのでループしない。
        ・ブラウザ標準の戻ると同じ扱いになるため、記事一覧のスクロール位置や
          ページ送りの状態（?page=3）もそのまま復元される。

      例）一覧3 → A → B → C とたどった場合
          C で押す → B へ（履歴は増えない）
          B で押す → A へ
          A で押す → 一覧3ページ目へ（スクロール位置も復元）

   3. 同一タブ内にサイト内の前の画面が無い（検索エンジンや SNS から直接
      記事に来た）場合は、ボタンの data-nav-back 属性に書いた URL
      （記事一覧トップ）へ移動する。サイト外へ出してしまわない。

   ------------------------------------------------------------
   【記録の寿命とプライバシー】
   ------------------------------------------------------------
   sessionStorage はタブを閉じれば消え、他のタブとも共有されない。
   保存するのはサイト内の相対 URL だけで、Cookie も外部送信も使わない。
   プライベートモード等で sessionStorage が使えない環境では、
   後述の referrer による簡易フォールバックに自動的に切り替わる
   （この場合もループは起きない。history.back() は履歴を積まないため）。

   ------------------------------------------------------------
   【公開 API】
   ------------------------------------------------------------
     window.goBack(fallbackUrl)          … 1 つ前の画面へ戻る
     window.MitoNavHistory.goBack(url)   … 同上
     window.MitoNavHistory.hasPrevious() … 戻れる画面があるか（真偽値）
     window.MitoNavHistory.syncUrl()     … replaceState で URL を書き換えた
                                           ときに記録を追従させる
     window.MitoNavHistory.debug()       … 記録中のスタックを取り出す（確認用）
   ============================================================ */

(function () {
    'use strict';

    /* ============================================================
       [1] 定数
       ============================================================ */

    // sessionStorage のキー（将来フォーマットを変える場合は v2, v3 と上げる）
    var STORAGE_KEY = 'mitoblog.navStack.v1';

    // history.state に埋め込む通し番号のキー
    var STATE_KEY = 'mitoBlogNavIndex';

    // 記録として保持する画面数。これより古い分は中身を null にして捨てる
    // （配列の長さ自体は変えない。長さを詰めると通し番号がずれるため）
    var MAX_ENTRIES = 50;

    // history.go(-n) が効かなかったときに通常遷移へ切り替えるまでの待ち時間(ms)。
    // 別タブで開かれた等で「戻る先が実在しない」ケースの保険。
    var GO_TIMEOUT_MS = 1200;

    // 戻り先が無いときの既定の移動先（data-nav-back 未指定時）
    var DEFAULT_FALLBACK = '/';


    /* ============================================================
       [2] URL ユーティリティ
       ============================================================ */

    /** 現在ページのサイト内 URL（パス + クエリ + ハッシュ）を返す。 */
    function here() {
        return location.pathname + location.search + location.hash;
    }

    /** URL からハッシュ（#見出し）を取り除く。 */
    function stripHash(url) {
        var i = url.indexOf('#');
        return i === -1 ? url : url.slice(0, i);
    }

    /**
     * 2 つの URL が「同じ画面」かを判定する。
     * 目次クリック等で付くハッシュだけの違いは同じ画面とみなす
     * （同じ記事内で戻るボタンが空振りするのを防ぐ）。
     */
    function isSamePage(a, b) {
        return !!a && !!b && stripHash(a) === stripHash(b);
    }


    /* ============================================================
       [3] sessionStorage の読み書き
       ------------------------------------------------------------
       保存形式: { stack: ["/?page=3", "/12/detail", ...], index: 2 }
         stack … このタブでたどった画面（古い順）。捨てた分は null
         index … stack の何番目が「今いる画面」か
       プライベートモードや容量超過で例外が出ても機能が止まらないよう、
       読み書きは必ず try/catch で包む。
       ============================================================ */

    // sessionStorage が実際に読み書きできたか。
    // 使えない環境（プライベートモード等）では記録に頼れないため、
    // 戻り先の判定を referrer による簡易版へ切り替える目印にする。
    var storageOk = true;

    /** 記録を読み出す（壊れていれば空の記録を返す）。 */
    function loadData() {
        var empty = { stack: [], index: -1 };
        try {
            var raw = sessionStorage.getItem(STORAGE_KEY);
            if (!raw) return empty;

            var parsed = JSON.parse(raw);
            if (!parsed || !Array.isArray(parsed.stack)) return empty;

            // 文字列と null 以外が混じっていたら null に寄せる（想定外データの防御）
            var stack = parsed.stack.map(function (url) {
                return typeof url === 'string' ? url : null;
            });

            var index = (typeof parsed.index === 'number') ? parsed.index : stack.length - 1;
            if (index > stack.length - 1) index = stack.length - 1;
            if (index < -1) index = -1;

            return { stack: stack, index: index };
        } catch (e) {
            storageOk = false;
            return empty;
        }
    }

    /** 記録を書き込む（失敗しても無視する）。 */
    function saveData() {
        try {
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(data));
        } catch (e) {
            /* 保存できない環境では referrer フォールバックで動く */
            storageOk = false;
        }
    }

    // このページでの作業用。以降の処理はすべてこの data を更新していく
    var data = loadData();


    /* ============================================================
       [4] history.state の読み書き
       ============================================================ */

    /**
     * 今いる履歴エントリに通し番号を埋め込む。
     * 他のスクリプトが入れた state を消さないよう、既存の値は引き継ぐ。
     */
    function markState(index) {
        try {
            var state = {};
            var current = history.state;
            if (current && typeof current === 'object') {
                for (var key in current) {
                    if (Object.prototype.hasOwnProperty.call(current, key)) {
                        state[key] = current[key];
                    }
                }
            }
            state[STATE_KEY] = index;
            history.replaceState(state, '', here());
        } catch (e) {
            /* replaceState が使えない環境では URL 推測にフォールバックする */
        }
    }

    /** 今いる履歴エントリに埋め込まれた通し番号を返す（無ければ null）。 */
    function readState() {
        var state = history.state;
        if (state && typeof state === 'object' && typeof state[STATE_KEY] === 'number') {
            var index = state[STATE_KEY];
            if (index >= 0 && index < data.stack.length) return index;
        }
        return null;
    }

    /**
     * このページの表示理由を返す。
     *   'navigate'      … リンククリック等の新しい遷移
     *   'reload'        … 再読み込み
     *   'back_forward'  … ブラウザの戻る / 進む
     *   ''              … 判定できない
     * history.state が失われていた場合の補助判定に使う。
     */
    function navigationType() {
        try {
            if (window.performance && performance.getEntriesByType) {
                var entries = performance.getEntriesByType('navigation');
                if (entries && entries.length && entries[0].type) return entries[0].type;
            }
            if (window.performance && performance.navigation) {
                var legacy = performance.navigation.type;
                if (legacy === 1) return 'reload';
                if (legacy === 2) return 'back_forward';
                return 'navigate';
            }
        } catch (e) { /* 判定できなければ '' を返す */ }
        return '';
    }


    /* ============================================================
       [5] 現在位置の記録（このファイルの中心処理）
       ============================================================ */

    /** 古くなった記録の中身を捨てる（通し番号を保つため長さは変えない）。 */
    function trimOldEntries() {
        var dropUntil = data.index - MAX_ENTRIES;
        for (var i = 0; i <= dropUntil && i < data.stack.length; i++) {
            data.stack[i] = null;
        }
    }

    /** 新しい履歴エントリとして現在ページを積む。 */
    function pushCurrent() {
        // 「進む」側に残っていた記録は、新しい遷移で無効になるので切り捨てる
        data.stack = data.stack.slice(0, data.index + 1);
        data.stack.push(here());
        data.index = data.stack.length - 1;
        trimOldEntries();
        markState(data.index);
    }

    /**
     * URL から現在位置を推測する（history.state が失われた戻る / 進む用）。
     * 現在位置の前後 → 全体の順に、同じ画面を指す記録を探す。
     */
    function guessIndexByUrl() {
        var url = here();
        var candidates = [data.index - 1, data.index + 1, data.index];
        var i;

        for (i = 0; i < candidates.length; i++) {
            var c = candidates[i];
            if (c >= 0 && c < data.stack.length && isSamePage(data.stack[c], url)) return c;
        }
        for (i = data.stack.length - 1; i >= 0; i--) {
            if (isSamePage(data.stack[i], url)) return i;
        }
        return null;
    }

    (function recordCurrentPage() {
        var navType = navigationType();

        // 別タブで開かれた直後は sessionStorage が複製されていることがある。
        // 履歴が 1 件しか無いのに記録が残っている場合は、その記録は
        // 開いた元のタブのものなので破棄する（存在しない履歴へ戻るのを防ぐ）。
        if (history.length <= 1 && readState() === null && data.stack.length > 0) {
            data = { stack: [], index: -1 };
        }

        var known = readState();

        if (known !== null) {
            // 通し番号が残っている＝位置が確実に分かる（最も普通の経路）
            data.index = known;
            data.stack[known] = here();

        } else if (navType === 'reload' && data.index >= 0) {
            // state だけ失われたリロード。現在位置は動かさず番号を振り直す
            data.stack[data.index] = here();
            markState(data.index);

        } else if (navType === 'back_forward') {
            // state が無い戻る / 進む。URL から位置を推測する
            var guessed = guessIndexByUrl();
            if (guessed !== null) {
                data.index = guessed;
                markState(guessed);
            } else {
                pushCurrent();
            }

        } else {
            // リンククリック・フォーム送信などの新しい遷移
            pushCurrent();
        }

        saveData();
    })();


    /* ============================================================
       [6] 戻り先の決定
       ============================================================ */

    /**
     * 「1 つ前の画面」を記録から探す。
     * 同じ記事が連続している分（ヘッダーの Blog ボタンで同じ記事を踏んだ等）は
     * 読み飛ばし、実際に別の画面だったところまで戻る。
     *
     * @return {{index:number, url:string}|null} 戻り先（無ければ null）
     */
    function findPrevious() {
        var current = data.stack[data.index] || here();

        for (var i = data.index - 1; i >= 0; i--) {
            var url = data.stack[i];
            if (!url) break;                       // 記録が古くて捨てられている
            if (!isSamePage(url, current)) {
                return { index: i, url: url };
            }
        }
        return null;
    }

    /**
     * sessionStorage が使えないときだけの保険。
     * 同一オリジンの referrer があれば「1 つ前」とみなす。
     * ここでは location.href ではなく history.go(-1) を使うため、
     * 修正前のような履歴の積み増し（＝ループ）は起きない。
     *
     * 記録が正常に動いている場合はこの関数を使ってはいけない。
     * 記録が「前の画面は無い（＝このタブの最初の画面）」と言っている状況で
     * referrer が残っていることがあり（戻る操作で復元された画面は、最初に
     * 読み込まれたときの referrer を保持し続ける）、それを 1 つ前と誤認して
     * 意図しない画面へ飛んでしまうため。
     */
    function sameOriginReferrer() {
        if (storageOk) return null;
        try {
            var ref = document.referrer;
            if (!ref) return null;
            var url = new URL(ref, location.href);      // 不正な文字列でも例外は catch する
            if (url.origin !== location.origin) return null;
            var path = url.pathname + url.search + url.hash;
            if (isSamePage(path, here())) return null;  // 同じ画面なら戻り先にしない
            return path;
        } catch (e) {
            return null;
        }
    }


    /* ============================================================
       [7] 戻る処理本体
       ============================================================ */

    /**
     * history.go(-steps) で戻る。
     * 万一その履歴が実在せず何も起きなかった場合に備え、一定時間後に
     * 通常遷移へ切り替える（別タブで開かれた直後などの保険）。
     */
    function goBackSteps(steps, fallbackUrl) {
        var finished = false;

        function cancel() {
            finished = true;
        }

        // 遷移が始まれば pagehide / popstate のいずれかが発火するので保険を解除する
        window.addEventListener('pagehide', cancel, { once: true });
        window.addEventListener('popstate', cancel, { once: true });

        setTimeout(function () {
            if (finished) return;
            if (fallbackUrl) location.href = fallbackUrl;
        }, GO_TIMEOUT_MS);

        try {
            history.go(-steps);
        } catch (e) {
            if (fallbackUrl) location.href = fallbackUrl;
        }
    }

    /**
     * 1 つ前の画面へ戻る。
     *
     * @param {string} [fallbackUrl] サイト内に前の画面が無いときの移動先
     *                               （detail.html は記事一覧の URL を渡す）
     */
    function goBack(fallbackUrl) {
        var fallback = fallbackUrl || DEFAULT_FALLBACK;

        // (1) 記録から戻り先が分かる場合 … 本物の「戻る」を行う
        var previous = findPrevious();
        if (previous) {
            goBackSteps(data.index - previous.index, previous.url);
            return;
        }

        // (2) 記録が使えない場合 … 同一オリジンの referrer を 1 つ前とみなす
        var referrerPath = sameOriginReferrer();
        if (referrerPath) {
            goBackSteps(1, referrerPath);
            return;
        }

        // (3) サイト内に前の画面が無い（検索エンジン・SNS からの直接訪問など）
        location.href = fallback;
    }

    /** 戻れるサイト内の画面があるか。ボタンの文言切り替えに使う。 */
    function hasPrevious() {
        return !!findPrevious() || !!sameOriginReferrer();
    }

    /**
     * replaceState で URL を書き換えたあと、記録を実際の URL に合わせる。
     * detail.html の目次ハイライト処理などから呼ぶ。
     */
    function syncUrl() {
        if (data.index < 0) return;
        data.stack[data.index] = here();
        saveData();
    }


    /* ============================================================
       [8] 戻るボタンへの割り当て
       ------------------------------------------------------------
       対象は data-nav-back 属性を持つ要素（detail.html の
       「前の画面に戻る」ボタン）。属性値は「前の画面が無いときの
       移動先 URL」で、テンプレート側から url_for() で渡す。

       ・イベント委譲にしているので、ボタンが無いページでは何もしない。
       ・data-nav-back-empty-label を添えておくと、戻り先が無いときだけ
         ラベル（[data-nav-back-label]）をその文言に差し替える。
       ============================================================ */

    document.addEventListener('click', function (event) {
        var target = event.target;
        if (!target || !target.closest) return;

        var button = target.closest('[data-nav-back]');
        if (!button) return;

        event.preventDefault();
        goBack(button.getAttribute('data-nav-back'));
    });

    /** 戻り先が無いボタンのラベルを差し替える（任意機能）。 */
    (function updateBackButtonLabels() {
        function apply() {
            if (hasPrevious()) return;   // 戻れるなら文言はそのまま

            var buttons = document.querySelectorAll('[data-nav-back][data-nav-back-empty-label]');
            for (var i = 0; i < buttons.length; i++) {
                var button = buttons[i];
                var label  = button.querySelector('[data-nav-back-label]');
                var text   = button.getAttribute('data-nav-back-empty-label');
                if (label && text) label.textContent = text;
            }
        }

        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', apply, { once: true });
        } else {
            apply();
        }
    })();


    /* ============================================================
       [9] 公開 API
       ============================================================ */

    window.goBack = goBack;          // detail.html の旧 onclick 互換

    window.MitoNavHistory = {
        goBack:      goBack,
        hasPrevious: hasPrevious,
        syncUrl:     syncUrl,
        debug:       function () {
            return { stack: data.stack.slice(), index: data.index };
        }
    };
})();